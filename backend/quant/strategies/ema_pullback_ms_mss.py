"""
EMA Trend Pullback + Market Structure (BOS/CHoCH) + MSS + D1 Daily Bias Strategy
--------------------------------------------------------------------------------
Combines:
  1. D1 Daily Bias (`ict_d1_daily_bias` / `_d1_bias` alignment)
  2. H1 & M5 Clean Market Structure (`CleanMarketStructure`: HH, LL, BOS, CHoCH, Sweeps)
  3. M5 EMA 20/50 Trend Pullback zone (`low <= ema_fast` in uptrend / `high >= ema_fast` in downtrend)
  4. Lower-timeframe Market Structure Shift (`MSS 1M` priority, `MSS 5M` fallback) confirmation
  5. ATR or Swing-bounded Stop-Loss, configurable Risk-to-Reward (`rr_ratio`), and Spread Guard
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from quant.indicators.market_structure import (
    CleanMarketStructure,
    MultiTimeframeIctAnalysisStrategy,
    _infer_tf_name,
    _to_unix_arr,
    _wilder_atr,
)

MODEL_ID = "ema_pullback_ms_mss"
DISPLAY_NAME = "EMA Pullback + Market Structure + MSS"
DESCRIPTION = (
    "M5 EMA 20/50 Trend Pullback filtered by H1/M5 Market Structure (BOS/CHoCH), "
    "D1 Daily Bias, and M1/M5 Market Structure Shift (MSS) confirmation."
)

REQUIRED_TIMEFRAMES = ["D1", "H1", "M5", "M1"]
MTF_WARMUP_BARS = {"D1": 90, "H1": 72, "M5": 160, "M1": 240}

DEFAULT_CONFIG: Dict[str, Any] = {
    "fast_ema": 20,
    "slow_ema": 50,
    "atr_period": 14,
    "atr_sl_multiplier": 1.5,
    "rr_ratio": 2.0,
    "max_spread_to_sl_pct": 0.15,
    "d1_swing_bars": 2,
    "h1_swing_bars": 2,
    "ltf_swing_bars": 2,
    "m1_swing_bars": 2,
    "sweep_confirm_bars": 2,
    "h1_align_mode": 1,         # 0=off, 1=non-opposing (allow INIT or match), 2=strict match
    "require_m5_bos": 1,        # 1=require M5 MS trend alignment (confirmed BOS/CHoCH)
    "strict_bos_only": 0,       # 1=only trade after BOS (skip initial CHoCH leg)
    "pullback_ttl_bars": 4,     # M5 bars after EMA touch to wait for M1 MSS
    "allow_mss_5m": 1,          # 1=allow M5 pullback/MSS fallback if M1 MSS didn't fire / no M1
    "use_swing_sl": 1,          # 1=MSS/Pullback Swing Extreme SL (bounded by min/max ATR), 0=Fixed ATR SL
    "min_sl_atr_mult": 1.0,
    "max_sl_atr_mult": 3.0,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "fast_ema", "label": "Fast EMA Period", "type": "integer", "step": 1, "min": 2, "default": 20, "help": "Fast EMA pullback level."},
        {"key": "slow_ema", "label": "Slow EMA Period", "type": "integer", "step": 1, "min": 5, "default": 50, "help": "Slow EMA trend filter."},
        {"key": "atr_period", "label": "ATR Period", "type": "integer", "step": 1, "min": 2, "default": 14, "help": "Wilder ATR period."},
        {"key": "atr_sl_multiplier", "label": "ATR SL Multiplier", "type": "number", "step": 0.1, "min": 0.2, "default": 1.5, "help": "ATR multiplier when Swing SL is disabled (use_swing_sl=0)."},
        {"key": "rr_ratio", "label": "Risk-to-Reward (1:X)", "type": "number", "step": 0.1, "min": 0.5, "default": 2.0, "help": "Take-Profit multiplier per 1R of SL."},
        {"key": "max_spread_to_sl_pct", "label": "Max Spread / SL Ratio", "type": "number", "step": 0.01, "min": 0.01, "max": 1.0, "default": 0.15, "help": "Skip entry if spread exceeds this fraction of SL."},
        {"key": "use_swing_sl", "label": "Swing / MSS Extreme SL (1/0)", "type": "integer", "step": 1, "min": 0, "max": 1, "default": 1, "help": "1=Place SL behind Pullback/MSS extreme bounded by 1.0x-3.0x ATR; 0=Fixed ATR SL."},
        {"key": "h1_align_mode", "label": "H1 Structure Align (0/1/2)", "type": "integer", "step": 1, "min": 0, "max": 2, "default": 1, "help": "0=Ignore H1 MS, 1=Do not oppose H1 MS, 2=Require H1 MS match."},
        {"key": "require_m5_bos", "label": "Require M5 Structure (1/0)", "type": "integer", "step": 1, "min": 0, "max": 1, "default": 1, "help": "1=Require M5 Market Structure direction match."},
        {"key": "strict_bos_only", "label": "Strict BOS Only (1/0)", "type": "integer", "step": 1, "min": 0, "max": 1, "default": 0, "help": "1=Require last M5 break to be BOS (not CHoCH)."},
        {"key": "pullback_ttl_bars", "label": "Pullback MSS Window (M5 bars)", "type": "integer", "step": 1, "min": 1, "max": 12, "default": 4, "help": "Max M5 bars after EMA touch to confirm MSS."},
        {"key": "allow_mss_5m", "label": "Allow M5 MSS Fallback (1/0)", "type": "integer", "step": 1, "min": 0, "max": 1, "default": 1, "help": "Allow M5 close/structure MSS if M1 MSS did not trigger."},
    ]
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if overrides:
        for k, v in overrides.items():
            if v is not None and k in cfg:
                if isinstance(cfg[k], int) and not isinstance(cfg[k], bool):
                    cfg[k] = int(v)
                elif isinstance(cfg[k], float):
                    cfg[k] = float(v)
                else:
                    cfg[k] = str(v)
    return cfg


class EmaPullbackMsMssStrategy(MultiTimeframeIctAnalysisStrategy):
    """EMA 20/50 Pullback + H1/M5 Market Structure (BOS/CHoCH) + M1/M5 MSS + D1 Daily Bias."""

    MODEL_ID = MODEL_ID
    DISPLAY_NAME = DISPLAY_NAME
    DESCRIPTION = DESCRIPTION
    model_id = MODEL_ID
    display_name = DISPLAY_NAME
    description = DESCRIPTION
    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = build_config(config)
        self._tf_cache: Dict[str, Dict[str, Any]] = {}
        from quant.daily_bias.ict_d1_daily_bias import IctD1DailyBiasModel
        self._d1_helper = IctD1DailyBiasModel({"d1_swing_bars": self.cfg["d1_swing_bars"]})
        sw_bars = int(self.cfg["sweep_confirm_bars"])
        self._structs: Dict[str, CleanMarketStructure] = {
            "H1": CleanMarketStructure("", 3600, int(self.cfg["h1_swing_bars"]), confirm_bars=sw_bars, max_visuals=600),
            "M5": CleanMarketStructure("", 300, int(self.cfg["ltf_swing_bars"]), confirm_bars=sw_bars, max_visuals=3000),
        }
        self._last_sig_end_unix: int = -1
        self._pending_pb: List[Dict[str, Any]] = []
        self._mss_visuals: List[Dict[str, Any]] = []
        self._last_entry_unix: int = -1

    def _reset_runtime_state(self) -> None:
        super()._reset_runtime_state()
        self._pending_pb = []
        self._mss_visuals = []
        self._last_entry_unix = -1

    def compute_mtf_indicators(self, tf: str, raw_df: pd.DataFrame) -> pd.DataFrame:
        out = raw_df.copy().reset_index(drop=True)
        out["atr"] = _wilder_atr(out, int(self.cfg["atr_period"]))
        tf_up = str(tf).upper()
        if tf_up == "M5":
            out["ema_fast"] = out["close"].ewm(span=int(self.cfg["fast_ema"]), adjust=False).mean()
            out["ema_slow"] = out["close"].ewm(span=int(self.cfg["slow_ema"]), adjust=False).mean()
        self._tf_cache[tf_up] = {
            "df": out,
            "unix": _to_unix_arr(out["time"]),
            "tf_sec": {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}.get(tf_up, 300),
        }
        return out

    def _last_m5_break(self) -> Optional[Dict[str, Any]]:
        for vis in reversed(self._structs["M5"].visuals):
            if vis.get("kind") in ("mss_bull", "mss_bear"):
                return vis
        return None

    def _detect_mss(
        self,
        pb: Dict[str, Any],
        m1_pack: Optional[Dict[str, Any]],
        sig_bar: Any,
        ema_f: float,
        sig_end_unix: int,
    ) -> Optional[Dict[str, Any]]:
        direction = pb["direction"]
        is_buy = direction == "BUY"
        bar_start = sig_end_unix - 300

        has_m1_cov = (
            m1_pack is not None
            and int(m1_pack["closed_idx"]) >= 4
            and len(m1_pack["unix"]) > 0
            and int(m1_pack["unix"][0]) <= pb["pb_unix"]
            and int(m1_pack["unix"][int(m1_pack["closed_idx"])]) >= sig_end_unix - 900
        )
        if has_m1_cov:
            m1_df = m1_pack["df"]
            m1_u = m1_pack["unix"]
            m1_end = min(int(m1_pack["closed_idx"]), len(m1_df) - 1)
            r_m1 = max(1, int(self.cfg["m1_swing_bars"]))
            pb_pos = int(np.searchsorted(m1_u, pb["pb_unix"], side="left"))
            start_pos = max(r_m1, int(np.searchsorted(m1_u, pb["pb_unix"] - 600, side="left")))
            if m1_end > pb_pos:
                hi = m1_df["high"].to_numpy(dtype=float)
                lo = m1_df["low"].to_numpy(dtype=float)
                cl = m1_df["close"].to_numpy(dtype=float)
                sw_lvl: Optional[float] = None
                sw_t1 = int(m1_u[pb_pos])
                mss_idx = -1
                for j in range(max(start_pos, 2 * r_m1), m1_end + 1):
                    p = j - r_m1
                    if p >= start_pos:
                        if is_buy:
                            if hi[p] >= float(np.max(hi[p - r_m1 : p + r_m1 + 1])) and hi[p] > float(np.max(hi[p - r_m1 : p])):
                                sw_lvl = float(hi[p])
                                sw_t1 = int(m1_u[p])
                        else:
                            if lo[p] <= float(np.min(lo[p - r_m1 : p + r_m1 + 1])) and lo[p] < float(np.min(lo[p - r_m1 : p])):
                                sw_lvl = float(lo[p])
                                sw_t1 = int(m1_u[p])
                    if j >= pb_pos and sw_lvl is not None:
                        c_time = int(m1_u[j]) + 60
                        broke = (is_buy and cl[j] > sw_lvl) or (not is_buy and cl[j] < sw_lvl)
                        if broke:
                            if c_time <= bar_start:
                                sw_lvl = None
                            elif c_time <= sig_end_unix:
                                mss_idx = j
                                break
                if mss_idx >= 0 and sw_lvl is not None:
                    ext_px = float(np.min(lo[pb_pos : mss_idx + 1])) if is_buy else float(np.max(hi[pb_pos : mss_idx + 1]))
                    swing_ext = min(pb["pb_ext"], ext_px) if is_buy else max(pb["pb_ext"], ext_px)
                    return {
                        "tf_label": "MSS 1M",
                        "tf_tag": "MSS_1M",
                        "mss_lvl": float(sw_lvl),
                        "mss_t1": sw_t1,
                        "mss_confirm": int(m1_u[mss_idx]) + 60,
                        "swing_ext": float(swing_ext),
                    }

        # Fallback: M5 reclaim confirmation when M1 didn't cover / allow_mss_5m=1
        if int(self.cfg["allow_mss_5m"]):
            op = float(sig_bar["open"])
            cl = float(sig_bar["close"])
            hi = float(sig_bar["high"])
            lo = float(sig_bar["low"])
            if is_buy and cl > ema_f and cl > op:
                return {
                    "tf_label": "MSS 5M",
                    "tf_tag": "MSS_5M",
                    "mss_lvl": float(max(ema_f, op)),
                    "mss_t1": bar_start,
                    "mss_confirm": sig_end_unix,
                    "swing_ext": float(min(pb["pb_ext"], lo)),
                }
            if (not is_buy) and cl < ema_f and cl < op:
                return {
                    "tf_label": "MSS 5M",
                    "tf_tag": "MSS_5M",
                    "mss_lvl": float(min(ema_f, op)),
                    "mss_t1": bar_start,
                    "mss_confirm": sig_end_unix,
                    "swing_ext": float(max(pb["pb_ext"], hi)),
                }
        return None

    def evaluate_mtf_bar(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        bid: float,
        ask: float,
    ) -> Dict[str, Any]:
        meta = mtf_ctx.get("_meta") or {}
        sig_end_unix = int(meta.get("sig_end_unix") or 0)
        if sig_end_unix <= 0:
            sig_t = sig_bar["time"]
            sig_bar_u = int((sig_t.tz_localize("UTC") if sig_t.tzinfo is None else sig_t.tz_convert("UTC")).timestamp())
            sig_end_unix = sig_bar_u + 300

        if sig_end_unix < self._last_sig_end_unix:
            self._reset_runtime_state()
        self._last_sig_end_unix = sig_end_unix

        for tf_code in ("H1", "M5"):
            pack = self._get_tf_pack(tf_code, mtf_ctx, sig_end_unix)
            if pack is not None and int(pack["closed_idx"]) >= 0:
                self._structs[tf_code].advance_until(pack["df"], pack["unix"], int(pack["closed_idx"]))

        bias_state = mtf_ctx.get("_d1_bias") or {}
        bias = str(bias_state.get("bias") or "NEUTRAL")
        h1_s = self._structs["H1"]
        m5_s = self._structs["M5"]

        ema_f = float(sig_bar["ema_fast"]) if "ema_fast" in sig_bar.index and pd.notna(sig_bar["ema_fast"]) else None
        ema_s = float(sig_bar["ema_slow"]) if "ema_slow" in sig_bar.index and pd.notna(sig_bar["ema_slow"]) else None
        atr_val = float(sig_bar["atr"]) if "atr" in sig_bar.index and pd.notna(sig_bar["atr"]) else 0.0
        lo_bar = float(sig_bar["low"])
        hi_bar = float(sig_bar["high"])

        if ema_f is None or ema_s is None or atr_val <= 0:
            return {"signal": "HOLD", "reason": "WARMUP_INDICATORS", "indicators": {}, "checks": []}

        # 1. Determine EMA + Market Structure direction
        ema_dir = "BUY" if ema_f > ema_s else ("SELL" if ema_f < ema_s else "HOLD")
        dir_sign = 1 if ema_dir == "BUY" else (-1 if ema_dir == "SELL" else 0)

        h1_mode = int(self.cfg["h1_align_mode"])
        h1_ok = True
        if h1_mode == 2:
            h1_ok = (h1_s.trend == dir_sign)
        elif h1_mode == 1:
            h1_ok = (h1_s.trend != -dir_sign)

        m5_ok = True if not int(self.cfg["require_m5_bos"]) else (m5_s.trend == dir_sign)
        last_brk = self._last_m5_break()
        bos_ok = True
        if int(self.cfg["strict_bos_only"]):
            bos_ok = (last_brk is not None and str(last_brk.get("label") or "") == "BOS")

        bias_ok = (bias == "NEUTRAL") or ((dir_sign == 1 and bias == "BULLISH") or (dir_sign == -1 and bias == "BEARISH"))

        # 2. Check EMA Pullback touch (without violating M5 protected structure level)
        if dir_sign != 0 and h1_ok and m5_ok and bos_ok and bias_ok:
            if dir_sign == 1:
                prot_intact = (m5_s.prot_lo is None) or (lo_bar > float(m5_s.prot_lo))
                if lo_bar <= ema_f and prot_intact:
                    self._pending_pb = [
                        p for p in self._pending_pb if p["direction"] != "BUY"
                    ]
                    self._pending_pb.append({
                        "direction": "BUY",
                        "pb_unix": sig_end_unix - 300,
                        "pb_ext": lo_bar,
                    })
            else:
                prot_intact = (m5_s.prot_hi is None) or (hi_bar < float(m5_s.prot_hi))
                if hi_bar >= ema_f and prot_intact:
                    self._pending_pb = [
                        p for p in self._pending_pb if p["direction"] != "SELL"
                    ]
                    self._pending_pb.append({
                        "direction": "SELL",
                        "pb_unix": sig_end_unix - 300,
                        "pb_ext": hi_bar,
                    })

        # Prune stale/invalidated pullbacks
        ttl_sec = max(1, int(self.cfg["pullback_ttl_bars"])) * 300
        alive_pb: List[Dict[str, Any]] = []
        for pb in self._pending_pb:
            if sig_end_unix - pb["pb_unix"] > ttl_sec:
                continue
            p_dir = pb["direction"]
            if p_dir == "BUY" and (ema_f <= ema_s or m5_s.trend == -1):
                continue
            if p_dir == "SELL" and (ema_f >= ema_s or m5_s.trend == 1):
                continue
            pb["pb_ext"] = min(pb["pb_ext"], lo_bar) if p_dir == "BUY" else max(pb["pb_ext"], hi_bar)
            alive_pb.append(pb)
        self._pending_pb = alive_pb

        # 3. Check MSS trigger on active EMA pullback
        m1_pack = self._get_tf_pack("M1", mtf_ctx, sig_end_unix)
        chosen_mss: Optional[Dict[str, Any]] = None
        chosen_pb: Optional[Dict[str, Any]] = None

        if dir_sign != 0 and h1_ok and m5_ok and bos_ok and bias_ok:
            for pb in self._pending_pb:
                if pb["direction"] != ema_dir:
                    continue
                mss = self._detect_mss(pb, m1_pack, sig_bar, ema_f, sig_end_unix)
                if mss is not None:
                    chosen_mss = mss
                    chosen_pb = pb
                    break

        ind: Dict[str, Any] = {
            "ema_fast": round(ema_f, 4),
            "ema_slow": round(ema_s, 4),
            "atr": round(atr_val, 4),
            "D1_Bias": bias,
            "H1_MS": "BULL" if h1_s.trend == 1 else ("BEAR" if h1_s.trend == -1 else "INIT"),
            "M5_MS": "BULL" if m5_s.trend == 1 else ("BEAR" if m5_s.trend == -1 else "INIT"),
        }
        checks = [
            {"lbl": "D1_Bias", "ok": bias_ok, "val": bias},
            {"lbl": "H1_MS", "ok": h1_ok, "val": ind["H1_MS"]},
            {"lbl": "M5_BOS", "ok": bool(m5_ok and bos_ok), "val": ind["M5_MS"]},
            {"lbl": "EMA_PB", "ok": len(self._pending_pb) > 0, "val": ema_dir},
            {"lbl": "MSS", "ok": chosen_mss is not None, "val": chosen_mss["tf_label"] if chosen_mss else "WAIT"},
        ]

        if chosen_mss is None or chosen_pb is None:
            return {"signal": "HOLD", "reason": f"EMA_{ema_dir}_WAIT_MS_MSS", "indicators": ind, "checks": checks}

        if sig_end_unix == self._last_entry_unix:
            return {"signal": "HOLD", "reason": "BAR_COOLDOWN", "indicators": ind, "checks": checks}

        is_buy = (ema_dir == "BUY")
        entry = float(ask) if is_buy else float(bid)
        spread = max(0.0, float(ask) - float(bid))

        atr_sl = atr_val * float(self.cfg["atr_sl_multiplier"])
        if int(self.cfg.get("use_swing_sl", 1)):
            buf = max(spread * 1.5, atr_val * 0.25)
            raw_sl_dist = (entry - (chosen_mss["swing_ext"] - buf)) if is_buy else ((chosen_mss["swing_ext"] + buf) - entry)
            min_d = atr_val * float(self.cfg["min_sl_atr_mult"])
            max_d = atr_val * float(self.cfg["max_sl_atr_mult"])
            sl_dist = min(max(raw_sl_dist, min_d), max_d)
        else:
            sl_dist = atr_sl

        if sl_dist <= 0 or (spread / sl_dist) > float(self.cfg["max_spread_to_sl_pct"]):
            return {"signal": "HOLD", "spread_blocked": True, "reason": "SPREAD_TOO_HIGH", "indicators": ind, "checks": checks}

        self._pending_pb = [p for p in self._pending_pb if p is not chosen_pb]
        self._last_entry_unix = sig_end_unix
        self._mss_visuals.append({
            "kind": "mss_bull" if is_buy else "mss_bear",
            "label": chosen_mss["tf_label"],
            "t1": int(chosen_mss["mss_t1"]),
            "confirm_time": int(chosen_mss["mss_confirm"]),
            "end_time": int(chosen_mss["mss_confirm"]),
            "low": round(float(chosen_mss["mss_lvl"]), 5),
            "high": round(float(chosen_mss["mss_lvl"]), 5),
        })
        if len(self._mss_visuals) > 200:
            del self._mss_visuals[0]

        rr = float(self.cfg["rr_ratio"])
        sl = entry - sl_dist if is_buy else entry + sl_dist
        tp = entry + sl_dist * rr if is_buy else entry - sl_dist * rr

        return {
            "signal": ema_dir,
            "entry_price": round(entry, 5),
            "sl_price": round(sl, 5),
            "tp_price": round(tp, 5),
            "sl_dist": round(sl_dist, 5),
            "rr_ratio": rr,
            "reason": f"EMA_PB_{ind['M5_MS']}_{chosen_mss['tf_tag']}",
            "indicators": ind,
            "checks": checks,
        }

    def get_mtf_visual_data(self, tf: str, view_df: pd.DataFrame) -> Dict[str, Any]:
        tf_up = str(tf).upper()
        prims = self._collect_primitives(tf_up, view_df)
        series: List[Dict[str, Any]] = []
        if tf_up == "M5":
            view_times = _to_unix_arr(view_df["time"])
            min_t = int(view_times[0]) if len(view_times) else 0
            for v in self._mss_visuals:
                if v["confirm_time"] >= min_t:
                    prims.append(copy.deepcopy(v))
            df_ind = self.compute_mtf_indicators("M5", view_df) if "ema_fast" not in view_df.columns else view_df
            series = [
                {
                    "key": "ema_fast",
                    "label": f"EMA {int(self.cfg['fast_ema'])}",
                    "color": "#2563EB",
                    "values": [round(float(x), 5) if pd.notna(x) else None for x in df_ind["ema_fast"]],
                },
                {
                    "key": "ema_slow",
                    "label": f"EMA {int(self.cfg['slow_ema'])}",
                    "color": "#F59E0B",
                    "values": [round(float(x), 5) if pd.notna(x) else None for x in df_ind["ema_slow"]],
                },
            ]
        return {"series": series, "primitives": prims}

    def get_visual_data(self, view_df: pd.DataFrame, chart_start: int = 0, loop_start: int = 0) -> Dict[str, Any]:
        return self.get_mtf_visual_data(_infer_tf_name(view_df), view_df)


MODEL_CLASS = EmaPullbackMsMssStrategy
