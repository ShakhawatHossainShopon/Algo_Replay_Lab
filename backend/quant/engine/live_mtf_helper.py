"""
Live & Historical Replay MTF + D1 Daily Bias + Market Analysis Helper
---------------------------------------------------------------------
Reuses `mtf_utils`, `ict_d1_daily_bias`, `quant.indicators`, and `quant.strategies`
with 100% VPS LiveAlgoEngine parity, supporting sub-bar Historical Replay with
ZERO lookahead (partial forming candles on higher timeframes + exact mss_tf stepping).
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from core.logger import get_logger
from quant.daily_bias import create_daily_bias_model
from quant.engine.backtest_engine import TIMEFRAME_MAP
from quant.indicators import create_indicator
from quant.strategies import create_strategy

logger = get_logger("quant.engine.live_mtf_helper")

MTF_PANE_BAR_LIMITS: Dict[str, int] = {
    "M1": 600,
    "M3": 500,
    "M5": 600,
    "M15": 500,
    "M30": 400,
    "H1": 400,
    "H4": 300,
    "D1": 250,
    "W1": 150,
    "MN1": 100,
}


def _as_dict(val: Any) -> Dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _is_prim_visible(pr: Dict[str, Any], min_unix: int, max_unix: int) -> bool:
    """Zero-lookahead visibility check: confirmed <= max_unix and overlaps [min_unix, max_unix]."""
    conf = pr.get("confirm_time")
    if conf is None:
        conf = pr.get("t1")
    if conf is not None and int(conf) > max_unix:
        return False
    if "end_time" in pr:
        end_t = pr.get("end_time")
        return end_t is None or int(end_t) >= min_unix
    return conf is None or int(conf) >= min_unix


def _safe_float(val: Any, digits: int = 5) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if pd.isna(f) or not np.isfinite(f):
            return None
        return round(f, digits)
    except Exception:
        return None


def _cfg_signature(cfg: Dict[str, Any], symbol: str, timeframe: str) -> str:
    relevant = {
        "symbol": symbol,
        "timeframe": timeframe,
        "strategy_id": cfg.get("strategy_id") or "custom_alpha_v1",
        "strategy_config": _as_dict(cfg.get("strategy_config")),
        "daily_bias_id": cfg.get("daily_bias_id") or "ict_d1_daily_bias",
        "daily_bias_config": _as_dict(cfg.get("daily_bias_config")),
        "market_analysis_id": cfg.get("market_analysis_id") or "market_structure_liquidity_marking",
        "market_analysis_config": _as_dict(cfg.get("market_analysis_config")),
    }
    raw = json.dumps(relevant, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _slice_mtf_bar_candles(
    pack: Dict[str, Any],
    sim_unix: int,
    step_df: Optional[pd.DataFrame],
    step_unix: Optional[np.ndarray],
    step_tf_sec: int,
    max_bars: int,
    digits: int,
    live_bid: float,
) -> Tuple[pd.DataFrame, np.ndarray, List[Dict[str, Any]], int]:
    """
    Build zero-lookahead candles up to `sim_unix` (closed bars + live partial forming bar
    synthesized strictly from `step_df` bars <= sim_unix).
    Returns `(sliced_df, sliced_unix, candles_out, closed_end_idx_in_full_df)`.
    """
    df_full: pd.DataFrame = pack["df"]
    u_full: np.ndarray = pack["unix"]
    tf_sec = int(pack["tf_sec"])
    if len(u_full) == 0:
        return df_full.iloc[0:0], u_full[:0], [], -1

    # Latest fully closed bar on this TF: (bar_open + tf_sec) <= sim_unix
    closed_idx = int(np.searchsorted(u_full + tf_sec, sim_unix, side="right")) - 1
    # Check if there is a currently forming bar whose open <= sim_unix - step_tf_sec < open + tf_sec
    owner_idx = int(np.searchsorted(u_full, sim_unix - 1, side="right")) - 1
    has_forming = owner_idx > closed_idx and owner_idx >= 0 and owner_idx < len(u_full)

    end_exclusive = (owner_idx + 1) if has_forming else (closed_idx + 1)
    if end_exclusive <= 0:
        return df_full.iloc[0:0], u_full[:0], [], -1

    start_pos = max(0, end_exclusive - max_bars)
    sub_df = df_full.iloc[start_pos:end_exclusive].copy().reset_index(drop=True)
    sub_u = u_full[start_pos:end_exclusive]

    # Synthesize partial forming candle strictly from step_df bars <= sim_unix (ZERO lookahead!)
    if has_forming and step_df is not None and step_unix is not None and len(step_unix) > 0:
        form_open_u = int(u_full[owner_idx])
        s0 = int(np.searchsorted(step_unix, form_open_u, side="left"))
        s1 = int(np.searchsorted(step_unix + step_tf_sec, sim_unix, side="right"))
        if s1 > s0:
            part = step_df.iloc[s0:s1]
            f_open = float(part["open"].iloc[0])
            f_high = float(part["high"].max())
            f_low = float(part["low"].min())
            f_close = float(part["close"].iloc[-1])
            last_i = len(sub_df) - 1
            sub_df.at[last_i, "open"] = f_open
            sub_df.at[last_i, "high"] = max(f_high, live_bid) if live_bid > 0 else f_high
            sub_df.at[last_i, "low"] = min(f_low, live_bid) if live_bid > 0 else f_low
            sub_df.at[last_i, "close"] = live_bid if live_bid > 0 else f_close
        else:
            # Drop forming bar if no step bar yet
            sub_df = sub_df.iloc[:-1].reset_index(drop=True)
            sub_u = sub_u[:-1]

    out_c: List[Dict[str, Any]] = []
    op_a = sub_df["open"].to_numpy(dtype=float)
    hi_a = sub_df["high"].to_numpy(dtype=float)
    lo_a = sub_df["low"].to_numpy(dtype=float)
    cl_a = sub_df["close"].to_numpy(dtype=float)
    for k in range(len(sub_df)):
        out_c.append({
            "time": int(sub_u[k]),
            "open": round(float(op_a[k]), digits),
            "high": round(float(hi_a[k]), digits),
            "low": round(float(lo_a[k]), digits),
            "close": round(float(cl_a[k]), digits),
        })
    return sub_df, sub_u, out_c, closed_idx


def _build_replay_telemetry(
    strategy: Any,
    sig_bar: Any,
    sig: Dict[str, Any],
    bias_state: Optional[Dict[str, Any]],
    spread_now: float,
    digits: int,
    tf: str,
    tf_sec: int,
    sim_unix: int,
    bid: float,
    ask: float,
    open_pos: List[Dict[str, Any]],
    analysis_model: Any,
    full_mtf_store: Dict[str, Dict[str, Any]],
    step_tf: str,
    step_tf_sec: int,
    resolved_sym: str,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    raw_ind = sig.get("indicators") or {}
    ind: Dict[str, Any] = {}
    for k, v in raw_ind.items():
        if str(k) == "candle_time":
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fv = _safe_float(v, digits)
            if fv is not None:
                ind[str(k)] = fv
        elif isinstance(v, str) and v.strip():
            ind[str(k)] = v.strip()
        elif v is not None:
            ind[str(k)] = v

    for k_col in ("ema_fast", "ema_slow", "atr"):
        if k_col not in ind and hasattr(sig_bar, "index") and k_col in sig_bar.index:
            fv = _safe_float(sig_bar[k_col], digits)
            if fv is not None:
                ind[k_col] = fv

    checks: List[Dict[str, Any]] = list(sig.get("checks") or [])
    if bias_state is not None:
        b_val = str(bias_state.get("bias") or "NEUTRAL")
        if not any(c.get("lbl") == "D1_Bias" for c in checks):
            checks.insert(0, {"lbl": "D1_Bias", "ok": b_val != "NEUTRAL", "val": b_val})
        if bias_state.get("pdh") is not None:
            ind.setdefault("PDH", _safe_float(bias_state["pdh"], digits))
        if bias_state.get("pdl") is not None:
            ind.setdefault("PDL", _safe_float(bias_state["pdl"], digits))

    atr_val = float(ind.get("atr") or 0.0)
    if atr_val <= 0 and hasattr(sig_bar, "index") and "atr" in sig_bar.index and pd.notna(sig_bar["atr"]):
        atr_val = float(sig_bar["atr"])
    sl_mult = float(strategy.cfg.get("min_sl_atr_mult", strategy.cfg.get("atr_sl_multiplier", 1.5)))
    est_sl = float(sig.get("sl_dist") or 0.0) or (atr_val * sl_mult)
    max_sp = float(strategy.cfg.get("max_spread_to_sl_pct", 0.15))
    sp_pct = round((100.0 * spread_now / est_sl), 2) if est_sl > 0 else 0.0
    spread_ok = est_sl > 0 and (spread_now / est_sl) <= max_sp

    sig_dir = str(sig.get("signal") or "HOLD")
    reason_str = str(sig.get("reason") or "MONITORING")
    em_state = sig.get("entry_mod_state")

    if sig_dir in ("BUY", "SELL"):
        state_label = "SIGNAL_READY" if spread_ok else "SPREAD_BLOCKED"
        headline = f"{sig_dir} Setup ({reason_str}) · Est SL ${est_sl:.{digits}f}"
        waiting_for = "Executing replay entry check"
    elif isinstance(em_state, dict) and em_state.get("status") == "WAIT_FIBO":
        state_label = "WAIT_50_FIBO"
        headline = f"{em_state.get('direction', '')} MSS Confirmed · Waiting 50% Fibo @ {em_state.get('fibo_50')} ({em_state.get('sl_source', 'FVG')} SL={em_state.get('sl_price')})"
        waiting_for = f"Waiting for price retrace to 50% Fibo @ {em_state.get('fibo_50')}"
    elif isinstance(em_state, dict) and em_state.get("status") == "TOUCHED":
        state_label = "POI_TOUCHED"
        w_lvl = em_state.get("watch_mss_level")
        headline = f"{em_state.get('direction', '')} EMA20 POI Touched · Watching {em_state.get('mss_tf', 'M1')} MSS" + (f" @ {w_lvl}" if w_lvl else "")
        waiting_for = f"Waiting for {em_state.get('mss_tf', 'M1')} candle close beyond MSS level"
    else:
        state_label = "WATCHING_SETUP"
        bias_txt = (bias_state or {}).get("bias") or "NEUTRAL"
        headline = f"{getattr(strategy, 'DISPLAY_NAME', 'MTF Strategy')} · D1 {bias_txt} · {reason_str}"
        waiting_for = f"Waiting for {tf} setup trigger ({reason_str})"

    strat_checks = [
        {
            "label": str(c.get("lbl") or ""),
            "passed": bool(c.get("ok")),
            "status": "YES" if c.get("ok") else "WAIT",
            "detail": str(c.get("val") or ""),
        }
        for c in checks
    ]

    strat_sup = {
        "headline": headline,
        "state_label": state_label,
        "waiting_for": waiting_for,
        "trend": ind.get("M5_MS") or ind.get("trend") or (bias_state or {}).get("bias") or "NEUTRAL",
        "atr": round(atr_val, digits),
        "live_sl_dist": round(est_sl, digits),
        "candle_time": str(sig_bar["time"]) if hasattr(sig_bar, "index") and "time" in sig_bar.index else "",
        "next_candle_close_unix": ((sim_unix // tf_sec) + 1) * tf_sec,
        "timeframe": tf,
        "timeframe_seconds": tf_sec,
        "entry_mod": em_state,
        "spread_check": {
            "passed": spread_ok,
            "label": "YES" if spread_ok else "NO",
            "spread": round(spread_now, digits),
            "sl_dist": round(est_sl, digits),
            "spread_pct_of_sl": sp_pct,
            "max_pct": round(max_sp * 100.0, 2),
            "detail": f"{sp_pct:.1f}% of SL <= {max_sp * 100:.0f}%" if spread_ok else f"Spread High: {sp_pct:.1f}%",
        },
        "strategy_checks": strat_checks,
    }

    step_pack = full_mtf_store.get(step_tf)
    step_df = step_pack["df"] if step_pack else None
    step_u = step_pack["unix"] if step_pack else None

    def _build_ema_series(pane_df: pd.DataFrame, out_c: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        s_out: List[Dict[str, Any]] = []
        if "ema_fast" in pane_df.columns:
            vals = [round(float(x), digits) if pd.notna(x) else None for x in pane_df["ema_fast"].tolist()]
            s_out.append({
                "id": "ema_fast",
                "label": f"EMA {int(strategy.cfg.get('fast_ema', 20))}",
                "color": "#2563EB",
                "lineWidth": 2,
                "lineStyle": 0,
                "data": [{"time": out_c[idx]["time"], "value": v} for idx, v in enumerate(vals) if v is not None],
                "_values": vals,
            })
        if "ema_slow" in pane_df.columns:
            vals = [round(float(x), digits) if pd.notna(x) else None for x in pane_df["ema_slow"].tolist()]
            s_out.append({
                "id": "ema_slow",
                "label": f"EMA {int(strategy.cfg.get('slow_ema', 50))}",
                "color": "#D97706",
                "lineWidth": 2,
                "lineStyle": 0,
                "data": [{"time": out_c[idx]["time"], "value": v} for idx, v in enumerate(vals) if v is not None],
                "_values": vals,
            })
        return s_out

    def _collect_pane_prims(
        tf_k: str,
        pane_df: pd.DataFrame,
        min_unix: int,
        a_cap: int,
        s_cap: int,
        is_sub_mss_pane: bool = False,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        # ICT Market Structure / LQ analysis overlays removed — keep chart 100% clean for simple strategies
        a_list: List[Dict[str, Any]] = []
        s_list: List[Dict[str, Any]] = []
        seen_keys = set()
        if hasattr(strategy, "get_mtf_visual_data"):
            try:
                s_vis = strategy.get_mtf_visual_data(tf_k, pane_df)
                for pr in (s_vis.get("primitives") or []):
                    kind_s = str(pr.get("kind") or "")
                    lbl = str(pr.get("label") or "")
                    key_s = (pr.get("t1"), pr.get("confirm_time"), kind_s, lbl)
                    if key_s in seen_keys:
                        continue
                    keep = (
                        kind_s in (
                            "fibo_zone", "fibo_50", "fibo_sl",
                            "mss_bull", "mss_bear",
                            "bull_fvg", "bear_fvg", "bull_ob", "bear_ob",
                            "struct_hh", "struct_ll",
                            "kill_zone", "liq_bsl", "liq_ssl",
                        )
                        or pr.get("color") is not None
                        or lbl.startswith("MSS")
                        or "Fibo" in lbl
                        or "OB" in lbl
                        or "FVG" in lbl
                        or "LQ" in lbl
                        or tf_k != tf
                    )
                    if keep and _is_prim_visible(pr, min_unix, sim_unix):
                        s_list.append(copy.deepcopy(pr))
                        seen_keys.add(key_s)
            except Exception:
                s_list = []
        return a_list[-a_cap:], s_list[-s_cap:]

    primary_pack = full_mtf_store[tf]
    tail_df, tail_u, candles_out, _ = _slice_mtf_bar_candles(
        primary_pack, sim_unix, step_df, step_u, step_tf_sec, 600, digits, bid
    )
    primary_series = _build_ema_series(tail_df, candles_out)

    price_chart = {
        "times": [c["time"] for c in candles_out[-90:]],
        "close": [c["close"] for c in candles_out[-90:]],
        "live_bid": round(bid, digits),
        "live_ask": round(ask, digits),
        "digits": digits,
        "timeframe_seconds": tf_sec,
        "overlays": [
            {"key": ov["id"], "label": ov["label"], "color": ov["color"], "values": ov["_values"][-90:]}
            for ov in primary_series
        ],
    }

    min_t = int(tail_u[0]) if len(tail_u) else 0
    analysis_prims, strategy_prims = _collect_pane_prims(tf, tail_df, min_t, 250, 250, is_sub_mss_pane=False)

    # Order MTF side panes cleanly from lowest to highest TF (supporting all 3 modes!)
    tf_order = ("M1", "M3", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1")
    mtf_panes: List[Dict[str, Any]] = []
    for sub_tf in tf_order:
        if sub_tf == tf or sub_tf not in full_mtf_store:
            continue
        pack_sub = full_mtf_store[sub_tf]
        sub_sec = int(pack_sub.get("tf_sec") or 300)
        sub_df, sub_u, sub_candles, _ = _slice_mtf_bar_candles(
            pack_sub, sim_unix, step_df, step_u, step_tf_sec, MTF_PANE_BAR_LIMITS.get(sub_tf, 120), digits, bid
        )
        if not sub_candles:
            continue
        sub_min_t = int(sub_u[0]) if len(sub_u) else 0
        is_sub_mss = sub_sec < tf_sec
        sub_a_prims, sub_s_prims = _collect_pane_prims(sub_tf, sub_df, sub_min_t, 200, 250, is_sub_mss_pane=is_sub_mss)
        sub_series = _build_ema_series(sub_df, sub_candles)
        mtf_panes.append({
            "timeframe": sub_tf,
            "timeframe_seconds": sub_sec,
            "digits": digits,
            "candles": sub_candles,
            "series": [{k: v for k, v in s.items() if k != "_values"} for s in sub_series],
            "analysis_primitives": sub_a_prims,
            "strategy_primitives": sub_s_prims,
            "entry_mod": em_state if is_sub_mss else None,
        })

    live_tracking = {
        "symbol": resolved_sym,
        "timeframe": tf,
        "timeframe_seconds": tf_sec,
        "digits": digits,
        "live_bid": round(bid, digits),
        "live_ask": round(ask, digits),
        "spread": round(spread_now, digits),
        "status_text": reason_str,
        "sim_unix": int(sim_unix),
        "next_candle_close_unix": ((sim_unix // tf_sec) + 1) * tf_sec,
        "d1_bias": {
            "bias": "NEUTRAL",
            "reason": "",
            "pdh": None,
            "pdl": None,
            "dol": None,
        },
        "entry_mod": em_state,
        "candles": candles_out,
        "series": [{k: v for k, v in s.items() if k != "_values"} for s in primary_series],
        "analysis_primitives": analysis_prims,
        "strategy_primitives": strategy_prims,
        "mtf_panes": mtf_panes,
        "ind": ind,
        "checks": checks,
        "open_positions": [
            {
                "ticket": p["ticket"],
                "direction": p["direction"],
                "entry": p["entry_price"],
                "sl": p["sl"],
                "tp": p["tp"],
                "lot": p["lot"],
                "time_unix": int(p.get("open_time_unix") or (tail_u[-1] if len(tail_u) else sim_unix)),
            }
            for p in open_pos
        ],
    }

    return strat_sup, price_chart, live_tracking


class LiveMtfEvaluator:
    """Maintains per-(client, symbol) stateful MTF strategy, D1 Bias, and Market Analysis instances for Historical Replay."""

    def __init__(self) -> None:
        self._runners: Dict[Tuple[int, str], Dict[str, Any]] = {}

    def invalidate(self, client_id: int) -> None:
        cid = int(client_id)
        for k in [key for key in self._runners.keys() if key[0] == cid]:
            self._runners.pop(k, None)

    def get_or_create_runner(
        self,
        client_id: int,
        cfg: Dict[str, Any],
        resolved_sym: str,
        tf: str,
        full_mtf_store: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        sig_key = _cfg_signature(cfg, resolved_sym, tf)
        runner_key = (int(client_id), str(resolved_sym))
        runner = self._runners.get(runner_key)
        if runner is not None and runner.get("sig_key") == sig_key:
            return runner

        strat = create_strategy(str(cfg.get("strategy_id") or "custom_alpha_v1"), _as_dict(cfg.get("strategy_config")))
        bias_id = str(cfg.get("daily_bias_id") or "ict_d1_daily_bias")
        bias_mod = create_daily_bias_model(bias_id, _as_dict(cfg.get("daily_bias_config"))) if bias_id.lower() != "none" else None
        ma_id = str(cfg.get("market_analysis_id") or "market_structure_liquidity_marking")
        ma_cfg = dict(_as_dict(cfg.get("market_analysis_config")))
        try:
            analysis_mod = create_indicator(ma_id, ma_cfg)
        except Exception:
            logger.exception("Failed to initialize Market Analysis model %r", ma_id)
            analysis_mod = None

        # Precompute indicators once on full historical MTF frames (zero lookahead causal indicators)
        for tf_k, pack in full_mtf_store.items():
            if hasattr(strat, "compute_mtf_indicators"):
                pack["df"] = strat.compute_mtf_indicators(tf_k, pack["df"])
            elif tf_k == tf and hasattr(strat, "compute_indicators"):
                pack["df"] = strat.compute_indicators(pack["df"])
            if analysis_mod is not None and hasattr(analysis_mod, "compute_mtf_indicators"):
                analysis_mod.compute_mtf_indicators(tf_k, pack["df"])

        if bias_mod is not None and "D1" in full_mtf_store:
            bias_mod.prepare_d1(full_mtf_store["D1"]["df"], full_mtf_store["D1"]["unix"])

        runner = {
            "sig_key": sig_key,
            "strategy": strat,
            "bias_model": bias_mod,
            "analysis_model": analysis_mod,
            "last_primary_closed_idx": -1,
            "last_step_unix": -1,
            "last_sig": {"signal": "HOLD", "reason": "WARMUP", "indicators": {}, "checks": []},
            "last_bias": None,
        }
        self._runners[runner_key] = runner
        return runner

    def evaluate_replay_step(
        self,
        client_id: int,
        cfg: Dict[str, Any],
        resolved_sym: str,
        tf: str,
        tf_sec: int,
        step_tf: str,
        step_tf_sec: int,
        sim_unix: int,
        full_mtf_store: Dict[str, Dict[str, Any]],
        bid: float,
        ask: float,
        digits: int,
        open_pos: List[Dict[str, Any]],
        build_visuals: bool = True,
    ) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Any, Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """
        Advance strictly causally to `sim_unix` without lookahead.
        When `step_tf < tf` (e.g. M1 inside M5), evaluates `entry_module` strategies on every
        closed `step_tf` bar so EMA20 POI touch -> MSS -> 50% Fibo retrace happens live bar-by-bar!
        """
        runner = self.get_or_create_runner(client_id, cfg, resolved_sym, tf, full_mtf_store)
        strategy = runner["strategy"]
        bias_model = runner["bias_model"]
        analysis_model = runner["analysis_model"]

        primary_pack = full_mtf_store[tf]
        df_ind = primary_pack["df"]
        primary_unix = primary_pack["unix"]

        # Latest closed primary bar <= sim_unix
        p_closed_idx = int(np.searchsorted(primary_unix + tf_sec, sim_unix, side="right")) - 1
        if p_closed_idx < 10:
            raise RuntimeError("Insufficient warmup bars before replay start date")

        # Build zero-lookahead MTF context at `sim_unix`
        ctx: Dict[str, Any] = {
            "_meta": {
                "sig_bar_unix": int(primary_unix[p_closed_idx]),
                "sig_end_unix": int(primary_unix[p_closed_idx]) + tf_sec,
                "primary_tf_sec": tf_sec,
                "sim_unix": int(sim_unix),
            }
        }
        sig_bar = df_ind.iloc[p_closed_idx]
        for tf_k, item in full_mtf_store.items():
            t_sec_k = int(item["tf_sec"])
            u_k = item["unix"]
            c_pos = int(np.searchsorted(u_k + t_sec_k, sim_unix, side="right")) - 1
            o_pos = int(np.searchsorted(u_k, sim_unix - 1, side="right")) - 1
            ctx[tf_k] = {
                "tf": tf_k,
                "tf_sec": t_sec_k,
                "closed_idx": c_pos,
                "closed_bar": item["df"].iloc[c_pos] if c_pos >= 0 else None,
                "df": item["df"],
                "unix": u_k,
                "owner_idx": o_pos,
                "primary_close": float(bid) if bid > 0 else float(sig_bar["close"]),
            }

        # Evaluate Bias + Market Analysis on new closed primary bars (and warm up analysis once on start)
        prev_p_idx = int(runner["last_primary_closed_idx"])
        bias_out = runner["last_bias"]
        if prev_p_idx < 0:
            warm_start = max(10, p_closed_idx - 160)
            for idx_w in range(warm_start, p_closed_idx + 1):
                bw = df_ind.iloc[idx_w]
                bu = int(primary_unix[idx_w])
                if bias_model is not None:
                    bias_out = bias_model.evaluate_at(bu + tf_sec, float(bw["high"]), float(bw["low"]), float(bw["close"]))
                if analysis_model is not None and hasattr(analysis_model, "evaluate_mtf_bar"):
                    ctx_w = {
                        "_meta": {"sig_bar_unix": bu, "sig_end_unix": bu + tf_sec, "primary_tf_sec": tf_sec},
                    }
                    for tf_k, item in full_mtf_store.items():
                        ts_k = int(item["tf_sec"])
                        uk = item["unix"]
                        cp = int(np.searchsorted(uk + ts_k, bu + tf_sec, side="right")) - 1
                        ctx_w[tf_k] = {
                            "tf": tf_k, "tf_sec": ts_k, "closed_idx": cp,
                            "closed_bar": item["df"].iloc[cp] if cp >= 0 else None,
                            "df": item["df"], "unix": uk, "owner_idx": cp,
                            "primary_close": float(bw["close"]),
                        }
                    analysis_model.evaluate_mtf_bar(bw, ctx_w, bid=float(bw["close"]), ask=float(bw["close"]))
            runner["last_primary_closed_idx"] = p_closed_idx
            runner["last_bias"] = bias_out
        elif p_closed_idx > prev_p_idx:
            for idx_w in range(prev_p_idx + 1, p_closed_idx + 1):
                bw = df_ind.iloc[idx_w]
                bu = int(primary_unix[idx_w])
                if bias_model is not None:
                    bias_out = bias_model.evaluate_at(bu + tf_sec, float(bw["high"]), float(bw["low"]), float(bw["close"]))
                if analysis_model is not None and hasattr(analysis_model, "evaluate_mtf_bar"):
                    analysis_model.evaluate_mtf_bar(bw, ctx, bid=bid, ask=ask)
            runner["last_primary_closed_idx"] = p_closed_idx
            runner["last_bias"] = bias_out

        if bias_out is not None:
            ctx["_d1_bias"] = bias_out

        # Strategy evaluation:
        # - For sub-bar entry_module strategies (e.g. ema_20_touch_entry_module), evaluate on every step_tf bar!
        # - For pure primary-bar strategies, evaluate whenever a new primary bar closes (or first tick).
        is_sub_bar_aware = hasattr(strategy, "_entry_mod")
        should_eval_strat = is_sub_bar_aware or (p_closed_idx != prev_p_idx) or (runner["last_step_unix"] < 0)

        sig_out = runner["last_sig"]
        if should_eval_strat:
            has_mtf = hasattr(strategy, "evaluate_mtf_bar") and callable(getattr(strategy, "evaluate_mtf_bar"))
            if has_mtf:
                sig_out = strategy.evaluate_mtf_bar(sig_bar, ctx, bid=bid, ask=ask)
            elif hasattr(strategy, "evaluate_bar") and callable(getattr(strategy, "evaluate_bar")):
                sig_out = strategy.evaluate_bar(sig_bar, bid=bid, ask=ask)
            else:
                sig_out = strategy.evaluate_latest(df_ind.iloc[: p_closed_idx + 1], bid=bid, ask=ask)
            runner["last_sig"] = sig_out

        runner["last_step_unix"] = int(sim_unix)

        sig_out = dict(sig_out)
        ind_dict = dict(sig_out.get("indicators") or {})
        ind_dict["candle_time"] = str(pd.to_datetime(sim_unix, unit="s", utc=True))
        sig_out["indicators"] = ind_dict

        if not build_visuals:
            return sig_out, bias_out, bias_model, None, None, None

        spread_now = max(0.0, float(ask) - float(bid))
        strat_sup, price_chart, live_tracking = _build_replay_telemetry(
            strategy=strategy,
            sig_bar=sig_bar,
            sig=sig_out,
            bias_state=bias_out,
            spread_now=spread_now,
            digits=digits,
            tf=tf,
            tf_sec=tf_sec,
            sim_unix=sim_unix,
            bid=bid,
            ask=ask,
            open_pos=open_pos,
            analysis_model=analysis_model,
            full_mtf_store=full_mtf_store,
            step_tf=step_tf,
            step_tf_sec=step_tf_sec,
            resolved_sym=resolved_sym,
        )
        return sig_out, bias_out, bias_model, strat_sup, price_chart, live_tracking
