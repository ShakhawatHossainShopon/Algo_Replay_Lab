"""
ICT Core Strategy (IDM) — Improved Liquidity Marking + `1:2` R:R Strategy
-------------------------------------------------------------------------
Built cleanly on top of `Market Structure and Liquidity Marking`:
  1. Improved Liquidity Marking (`MERGE_LQ_MULT = 0.30`, `SKIP_BORDER_DUPS = True`):
       - Merges overlapping `LQ` lines within `0.30 × median bar range`.
       - Skips duplicating structural `LL`/`HH` anchor lines as `LQ`.
  2. Strategy Execution (`1:2` Risk-to-Reward):
       - Monitors `M5 LQ` & `H1 LQ` sweeps (`M5 LQ Swept` / `H1 LQ Swept`).
       - Filters for valid rejection sweeps (`require_wick_rejection` option), intact
         structural trend (invalidates on `CHoCH`), `D1 Bias` & `H1` alignment (`require_h1_align`),
         and optional room-to-target check (`min_room_rr`).
       - Confirms reversal via causal `MSS 1M` (with `MSS 5M` fallback) and enters immediately
         with spread-buffered `SL` beyond sweep extreme and **`1:2` Risk-to-Reward** (`rr_ratio = 2.0`).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from quant.indicators.market_structure_liquidity_marking import (
    CONFIG_SCHEMA as _MARK_CONFIG_SCHEMA,
    DEFAULT_CONFIG as _MARK_DEFAULT_CONFIG,
    MTF_WARMUP_BARS,
    REQUIRED_TIMEFRAMES,
    MarketStructureLiquidityMarkingStrategy,
    _to_unix_arr,
)

MODEL_ID = "ict_core_idm_strategy"
DISPLAY_NAME = "ICT Core Strategy (IDM)"
DESCRIPTION = (
    "Improved Structural & FVG Liquidity Marking + Sweep Rejection -> "
    "MSS 1M/5M Immediate Entry with fixed 1:2 Risk-to-Reward."
)

DEFAULT_CONFIG: Dict[str, Any] = {
    **_MARK_DEFAULT_CONFIG,
    "rr_ratio": 2.0,
    "grab_window_minutes": 75,
    "m1_swing_bars": 2,
    "min_sl_atr_mult": 1.2,
    "max_sl_atr_mult": 3.5,
    "require_h1_align": 1,
    "allow_h1_triggers": 0,
    "allow_mss_5m": 0,
    "require_lq_reclaim": 1,
    "require_wick_rejection": 0,
    "min_room_rr": 1.2,
    "cooldown_minutes": 45,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        *_MARK_CONFIG_SCHEMA["fields"],
        {
            "key": "grab_window_minutes",
            "label": "MSS Confirm Window (Min)",
            "type": "integer",
            "step": 15,
            "min": 15,
            "max": 180,
            "default": 75,
            "help": "Minutes after LQ Swept to confirm MSS 1M/5M reversal.",
        },
        {
            "key": "m1_swing_bars",
            "label": "M1 Swing Bars (MSS 1M)",
            "type": "integer",
            "step": 1,
            "min": 1,
            "max": 4,
            "default": 2,
            "help": "Left/right 1M bars to detect causal MSS 1M swing break.",
        },
        {
            "key": "min_sl_atr_mult",
            "label": "Min SL Size (x ATR)",
            "type": "number",
            "step": 0.1,
            "min": 0.3,
            "max": 3.0,
            "default": 1.2,
            "help": "Minimum SL distance in M5 ATR units to avoid micro-stops.",
        },
        {
            "key": "max_sl_atr_mult",
            "label": "Max SL Size (x ATR)",
            "type": "number",
            "step": 0.25,
            "min": 1.5,
            "max": 6.0,
            "default": 3.5,
            "help": "Maximum SL distance in M5 ATR units to avoid over-wide sweeps.",
        },
        {
            "key": "require_h1_align",
            "label": "Require H1 Alignment (1/0)",
            "type": "integer",
            "step": 1,
            "min": 0,
            "max": 1,
            "default": 1,
            "help": "1 = only take setups aligned with H1 structure trend.",
        },
        {
            "key": "allow_h1_triggers",
            "label": "Allow Direct H1 LQ Triggers (1/0)",
            "type": "integer",
            "step": 1,
            "min": 0,
            "max": 1,
            "default": 0,
            "help": "0 = M5 LQ Swept triggers entries (H1 for alignment); 1 = also trigger directly off H1 LQ.",
        },
        {
            "key": "allow_mss_5m",
            "label": "Allow MSS 5M Fallback (1/0)",
            "type": "integer",
            "step": 1,
            "min": 0,
            "max": 1,
            "default": 0,
            "help": "0 = strict MSS 1M entry; 1 = also allow MSS 5M fallback.",
        },
        {
            "key": "require_lq_reclaim",
            "label": "Require LQ Reclaim / Rejection (1/0)",
            "type": "integer",
            "step": 1,
            "min": 0,
            "max": 1,
            "default": 1,
            "help": "1 = BUY enters above swept LQ, SELL enters below swept LQ.",
        },
        {
            "key": "require_wick_rejection",
            "label": "Require Wick Rejection Sweep (1/0)",
            "type": "integer",
            "step": 1,
            "min": 0,
            "max": 1,
            "default": 0,
            "help": "1 = sweep candle must close back inside the swept liquidity level.",
        },
        {
            "key": "min_room_rr",
            "label": "Min Room to Leg Extreme (R)",
            "type": "number",
            "step": 0.2,
            "min": 0.0,
            "max": 2.5,
            "default": 1.2,
            "help": "Minimum room toward current HH/LL extreme in R multiples (0 = off).",
        },
        {
            "key": "cooldown_minutes",
            "label": "Trade Cooldown (Min)",
            "type": "integer",
            "step": 5,
            "min": 0,
            "default": 45,
            "help": "Minimum minutes between IDM entries.",
        },
    ]
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if overrides:
        for k, v in overrides.items():
            if v is not None and k in cfg:
                cfg[k] = int(v) if isinstance(cfg[k], int) and not isinstance(cfg[k], bool) else float(v)
    return cfg


class IctCoreIdmStrategy(MarketStructureLiquidityMarkingStrategy):
    """
    Improved `ICT Core Strategy (IDM)`:
      Clean deduplicated H1/M5 LQ marking + Sweep -> `MSS 1M` / `MSS 5M` Entry (`1:2` R:R).
    """

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS
    MERGE_LQ_MULT = 0.30
    SKIP_BORDER_DUPS = True

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self._strat_cfg = build_config(config)
        super().__init__(config)
        self.cfg = self._strat_cfg
        self._pending_grabs: List[Dict[str, Any]] = []
        self._mss_visuals: List[Dict[str, Any]] = []
        self._m1_visuals: List[Dict[str, Any]] = []
        self._last_entry_unix: int = -1

    def _reset_runtime_state(self) -> None:
        super()._reset_runtime_state()
        self._pending_grabs = []
        self._mss_visuals = []
        self._m1_visuals = []
        self._last_entry_unix = -1

    def _add_mss_vis(self, target: List[Dict[str, Any]], vis: Dict[str, Any]) -> None:
        target.append(vis)
        if len(target) > 150:
            del target[0]

    def _has_room_to_target(
        self,
        is_buy: bool,
        entry_px: float,
        sl_dist: float,
        m5_s: Any,
        h1_s: Any,
    ) -> bool:
        min_room_rr = float(self.cfg["min_room_rr"])
        if min_room_rr <= 0 or sl_dist <= 0:
            return True
        targets: List[float] = []
        for st in (m5_s, h1_s):
            lvl = (st.cand_hi if st.cand_hi is not None else st.prot_hi) if is_buy else (
                st.cand_lo if st.cand_lo is not None else st.prot_lo
            )
            if lvl is not None:
                dist = (float(lvl) - entry_px) if is_buy else (entry_px - float(lvl))
                if dist > 0:
                    targets.append(dist)
        if not targets:
            return True
        return max(targets) >= sl_dist * min_room_rr

    def _detect_mss_1m_or_5m(
        self,
        grab: Dict[str, Any],
        m1_pack: Optional[Dict[str, Any]],
        m5_pack: Optional[Dict[str, Any]],
        sig_end_unix: int,
    ) -> Optional[Dict[str, Any]]:
        direction = grab["direction"]
        is_buy = direction == "BUY"
        bar_start = sig_end_unix - 300

        # Priority 1: `MSS 1M` (when M1 bars cover the current window)
        has_m1_cov = (
            m1_pack is not None
            and int(m1_pack["closed_idx"]) >= 4
            and len(m1_pack["unix"]) > 0
            and int(m1_pack["unix"][0]) <= grab["grab_unix"]
            and int(m1_pack["unix"][int(m1_pack["closed_idx"])]) >= sig_end_unix - 900
        )
        if has_m1_cov:
            m1_df = m1_pack["df"]
            m1_u = m1_pack["unix"]
            m1_end = min(int(m1_pack["closed_idx"]), len(m1_df) - 1)
            r_m1 = max(1, int(self.cfg["m1_swing_bars"]))

            grab_pos = int(np.searchsorted(m1_u, grab["grab_unix"], side="left"))
            start_pos = max(r_m1, int(np.searchsorted(m1_u, grab["grab_unix"] - 900, side="left")))
            if m1_end > grab_pos:
                hi = m1_df["high"].to_numpy(dtype=float)
                lo = m1_df["low"].to_numpy(dtype=float)
                cl = m1_df["close"].to_numpy(dtype=float)

                swing_lvl: Optional[float] = None
                swing_t1: int = int(m1_u[grab_pos])
                mss_idx = -1

                for j in range(max(start_pos, 2 * r_m1), m1_end + 1):
                    p = j - r_m1
                    if p >= start_pos:
                        if is_buy:
                            if hi[p] >= float(np.max(hi[p - r_m1 : p + r_m1 + 1])) and hi[p] > float(np.max(hi[p - r_m1 : p])):
                                swing_lvl = float(hi[p])
                                swing_t1 = int(m1_u[p])
                        else:
                            if lo[p] <= float(np.min(lo[p - r_m1 : p + r_m1 + 1])) and lo[p] < float(np.min(lo[p - r_m1 : p])):
                                swing_lvl = float(lo[p])
                                swing_t1 = int(m1_u[p])

                    if j >= grab_pos and swing_lvl is not None:
                        c_time = int(m1_u[j]) + 60
                        broke = (is_buy and cl[j] > swing_lvl) or (not is_buy and cl[j] < swing_lvl)
                        if broke:
                            if c_time <= bar_start:
                                swing_lvl = None
                            elif c_time <= sig_end_unix:
                                mss_idx = j
                                break

                if mss_idx >= 0 and swing_lvl is not None:
                    turn_ext = float(np.min(lo[grab_pos : mss_idx + 1])) if is_buy else float(np.max(hi[grab_pos : mss_idx + 1]))
                    sweep_ext = min(grab["sweep_ext"], turn_ext) if is_buy else max(grab["sweep_ext"], turn_ext)
                    return {
                        "tf_label": "MSS 1M",
                        "tf_tag": "MSS_1M",
                        "direction": direction,
                        "source": grab["source"],
                        "grab_level": grab["level"],
                        "t_level": grab["t_level"],
                        "grab_unix": grab["grab_unix"],
                        "sweep_ext": float(sweep_ext),
                        "mss_lvl": float(swing_lvl),
                        "mss_t1": swing_t1,
                        "mss_confirm": int(m1_u[mss_idx]) + 60,
                    }

        # Priority 2: `MSS 5M` fallback (when explicitly enabled OR when older history lacks M1 bars)
        if (int(self.cfg["allow_mss_5m"]) or not has_m1_cov) and m5_pack is not None and int(m5_pack["closed_idx"]) >= 4:
            m5_df = m5_pack["df"]
            m5_u = m5_pack["unix"]
            m5_end = min(int(m5_pack["closed_idx"]), len(m5_df) - 1)
            r_m5 = max(1, int(self.cfg["ltf_swing_bars"]))
            grab_m5 = int(np.searchsorted(m5_u, grab["grab_unix"], side="left"))
            start_m5 = max(r_m5, grab_m5 - 6)
            if m5_end >= grab_m5 and int(m5_u[m5_end]) + 300 == sig_end_unix:
                hi5 = m5_df["high"].to_numpy(dtype=float)
                lo5 = m5_df["low"].to_numpy(dtype=float)
                cl5 = m5_df["close"].to_numpy(dtype=float)
                sw5: Optional[float] = None
                sw5_t1 = int(m5_u[max(0, grab_m5)])
                for p in range(max(r_m5, start_m5), m5_end - r_m5 + 1):
                    if is_buy and hi5[p] >= float(np.max(hi5[p - r_m5 : p + r_m5 + 1])) and hi5[p] > float(np.max(hi5[p - r_m5 : p])):
                        sw5 = float(hi5[p])
                        sw5_t1 = int(m5_u[p])
                    elif (not is_buy) and lo5[p] <= float(np.min(lo5[p - r_m5 : p + r_m5 + 1])) and lo5[p] < float(np.min(lo5[p - r_m5 : p])):
                        sw5 = float(lo5[p])
                        sw5_t1 = int(m5_u[p])
                if sw5 is not None:
                    broke5 = (is_buy and cl5[m5_end] > sw5) or (not is_buy and cl5[m5_end] < sw5)
                    prev_broke = any(
                        (is_buy and cl5[k] > sw5) or (not is_buy and cl5[k] < sw5)
                        for k in range(max(grab_m5, 0), m5_end)
                    )
                    if broke5 and not prev_broke:
                        turn5 = float(np.min(lo5[max(0, grab_m5) : m5_end + 1])) if is_buy else float(np.max(hi5[max(0, grab_m5) : m5_end + 1]))
                        sweep_ext = min(grab["sweep_ext"], turn5) if is_buy else max(grab["sweep_ext"], turn5)
                        return {
                            "tf_label": "MSS 5M",
                            "tf_tag": "MSS_5M",
                            "direction": direction,
                            "source": grab["source"],
                            "grab_level": grab["level"],
                            "t_level": grab["t_level"],
                            "grab_unix": grab["grab_unix"],
                            "sweep_ext": float(sweep_ext),
                            "mss_lvl": float(sw5),
                            "mss_t1": sw5_t1,
                            "mss_confirm": sig_end_unix,
                        }

        return None

    def evaluate_mtf_bar(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        bid: float,
        ask: float,
    ) -> Dict[str, Any]:
        base_res = super().evaluate_mtf_bar(sig_bar, mtf_ctx, bid, ask)

        meta = mtf_ctx.get("_meta") or {}
        sig_end_unix = int(meta.get("sig_end_unix") or self._last_sig_end_unix)
        m5_pack = self._get_tf_pack("M5", mtf_ctx, sig_end_unix)
        m1_pack = self._get_tf_pack("M1", mtf_ctx, sig_end_unix)

        h1_s = self._structs["H1"]
        m5_s = self._structs["M5"]

        # Note: `super().evaluate_mtf_bar` already ran `_step_liquidity_trackers` once; re-collect new events directly
        # We instead override `_step_liquidity_trackers`? Actually calling `super()` without double-stepping:
        # Store last events from overridden `_step_liquidity_trackers` cleanly!
        win_sec = int(self.cfg["grab_window_minutes"]) * 60
        req_wick = bool(int(self.cfg["require_wick_rejection"]))
        allow_h1 = bool(int(self.cfg["allow_h1_triggers"]))
        for g in getattr(self, "_bar_sweep_events", []):
            if not allow_h1 and g["source"].startswith("H1"):
                continue
            if req_wick and not g.get("wick_rejected"):
                continue
            g["expiry_unix"] = g["grab_unix"] + win_sec
            self._pending_grabs.append(g)

        self._pending_grabs = [g for g in self._pending_grabs[-10:] if sig_end_unix <= g["expiry_unix"]]

        if (m1_pack is not None and int(m1_pack["closed_idx"]) >= 0) or (m5_pack is not None and int(m5_pack["closed_idx"]) >= 0):
            bias_state = mtf_ctx.get("_d1_bias") or {}
            bias = str(bias_state.get("bias") or "NEUTRAL")
            h1_trend = h1_s.trend
            rr_target = float(self.cfg["rr_ratio"])

            for g in list(self._pending_grabs):
                if g.get("confirmed"):
                    continue
                setup = self._detect_mss_1m_or_5m(g, m1_pack, m5_pack, sig_end_unix)
                if setup is None:
                    continue

                is_buy = setup["direction"] == "BUY"
                expected_trend = 1 if is_buy else -1
                src_struct = h1_s if setup["source"].startswith("H1") else m5_s
                if src_struct.trend != expected_trend:
                    g["confirmed"] = True
                    continue

                bias_ok = (is_buy and bias != "BEARISH") or (not is_buy and bias != "BULLISH")
                h1_ok = (not int(self.cfg["require_h1_align"])) or (h1_trend == 0) or (is_buy and h1_trend == 1) or (not is_buy and h1_trend == -1)
                if not (bias_ok and h1_ok):
                    continue

                entry_px = float(ask) if is_buy else float(bid)
                atr_val = float(sig_bar["atr"]) if "atr" in sig_bar.index and pd.notna(sig_bar["atr"]) else 0.0
                if int(self.cfg["require_lq_reclaim"]):
                    if is_buy and entry_px <= setup["grab_level"]:
                        continue
                    if (not is_buy) and entry_px >= setup["grab_level"]:
                        continue
                else:
                    if not is_buy and entry_px > setup["grab_level"] + 0.25 * atr_val:
                        continue
                    if is_buy and entry_px < setup["grab_level"] - 0.50 * atr_val:
                        continue

                cd_sec = int(self.cfg["cooldown_minutes"]) * 60
                if self._last_entry_unix < 0 or (sig_end_unix - self._last_entry_unix) >= cd_sec:
                    spread = max(0.0, float(ask) - float(bid))
                    sl_buf = max(spread * (0.5 if is_buy else 1.25), 0.12 * atr_val)
                    sl_px = (setup["sweep_ext"] - sl_buf) if is_buy else (setup["sweep_ext"] + sl_buf)
                    sl_dist = (entry_px - sl_px) if is_buy else (sl_px - entry_px)
                    min_sl_req = float(self.cfg["min_sl_atr_mult"]) * atr_val
                    max_sl_req = float(self.cfg["max_sl_atr_mult"]) * atr_val

                    if sl_dist > 0 and (atr_val <= 0 or (min_sl_req <= sl_dist <= max_sl_req)):
                        if not self._has_room_to_target(is_buy, entry_px, sl_dist, m5_s, h1_s):
                            continue
                        sp_pct = spread / sl_dist
                        if sp_pct > float(self.cfg["max_spread_to_sl_pct"]):
                            base_res["signal"] = "HOLD"
                            base_res["spread_blocked"] = True
                            base_res["reason"] = f"SPREAD_TOO_HIGH ({sp_pct:.2%})"
                            return base_res

                        g["confirmed"] = True
                        tp_px = (entry_px + sl_dist * rr_target) if is_buy else (entry_px - sl_dist * rr_target)
                        self._add_mss_vis(self._mss_visuals, {
                            "kind": "mss_bull" if is_buy else "mss_bear",
                            "label": setup["tf_label"],
                            "t1": setup["mss_t1"],
                            "confirm_time": setup["mss_confirm"],
                            "end_time": setup["mss_confirm"],
                            "low": round(setup["mss_lvl"], 5),
                            "high": round(setup["mss_lvl"], 5),
                        })
                        if setup["tf_tag"] == "MSS_1M":
                            self._add_mss_vis(self._m1_visuals, {
                                "kind": "mss_bull" if is_buy else "mss_bear",
                                "label": "MSS 1M",
                                "t1": setup["mss_t1"],
                                "confirm_time": setup["mss_confirm"],
                                "end_time": setup["mss_confirm"],
                                "low": round(setup["mss_lvl"], 5),
                                "high": round(setup["mss_lvl"], 5),
                            })

                        self._last_entry_unix = sig_end_unix
                        checks = list(base_res.get("checks") or [])
                        checks.append({"lbl": "IDM", "ok": True, "val": f"{setup['tf_tag']}_{setup['source']}"})
                        return {
                            "signal": setup["direction"],
                            "entry_price": round(entry_px, 5),
                            "sl_price": round(sl_px, 5),
                            "tp_price": round(tp_px, 5),
                            "rr_ratio": round(rr_target, 2),
                            "reason": f"{setup['source']}_SWEPT_{setup['tf_tag']}",
                            "indicators": {
                                **(base_res.get("indicators") or {}),
                                "LQ_SWEPT": round(setup["grab_level"], 5),
                                setup["tf_tag"]: round(setup["mss_lvl"], 5),
                            },
                            "checks": checks,
                        }

        return base_res

    def _step_liquidity_trackers(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        sig_end_unix: int,
    ) -> List[Dict[str, Any]]:
        events = super()._step_liquidity_trackers(sig_bar, mtf_ctx, sig_end_unix)
        self._bar_sweep_events = events
        return events

    def _collect_primitives(self, tf_code: str, view_df: pd.DataFrame) -> List[Dict[str, Any]]:
        prims = super()._collect_primitives(tf_code, view_df)
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0

        if tf_code == "M5":
            for v in self._mss_visuals:
                if v["end_time"] is None or v["end_time"] >= min_t:
                    prims.append(copy.deepcopy(v))
        elif tf_code == "M1":
            for v in self._m1_visuals:
                if v["end_time"] is None or v["end_time"] >= min_t:
                    prims.append(copy.deepcopy(v))
        return prims


MODEL_CLASS = IctCoreIdmStrategy
