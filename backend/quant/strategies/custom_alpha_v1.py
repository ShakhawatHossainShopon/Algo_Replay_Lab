"""
Strategy #1: Opening Range Breakout (ORB) + Exact VPS Entry Module
------------------------------------------------------------------
Non-ICT, 100% objective rule-based strategy:
  1. Builds London (03:00-03:30 NY) & NY (08:30-09:00 NY) Opening Range boxes on `M5`.
  2. Inside the active session trade window (London 03:30-06:30 NY / NY 09:00-12:30 NY):
     - Closed M5 candle body-close ABOVE OR High -> Arms BUY on `EntryModuleStateMachine`
     - Closed M5 candle body-close BELOW OR Low  -> Arms SELL on `EntryModuleStateMachine`
  3. 100% Exact VPS Entry Module (`_entry_module.py`):
     - Watches `M1` causal MSS -> Dynamic SL (FVG -> OB -> SWING) -> Exact 50% Fibo Retracement Fill.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from quant.indicators.market_structure import (
    TF_SECONDS,
    _to_unix_arr,
    _wilder_atr,
)
from quant.strategies._entry_module import EntryModuleStateMachine

NY_TZ = ZoneInfo("America/New_York")

MODEL_ID = "custom_alpha_v1"
STRATEGY_FAMILY = "ORB (London/NY) + Entry Module"
STRATEGY_VERSION = "v1"
DISPLAY_NAME = "Strategy #1: ORB (London/NY) + Entry Module (v1)"
DESCRIPTION = (
    "Opening Range Breakout (London 03:00-03:30 NY & NY 08:30-09:00 NY) on M5 -> "
    "100% exact VPS M1 Entry Module (Auto MSS -> Dynamic SL -> 50% Fibo Retracement)."
)

REQUIRED_TIMEFRAMES = ["M5", "M1"]
MTF_WARMUP_BARS = {"D1": 60, "H4": 60, "H1": 72, "M15": 120, "M5": 200, "M1": 300}

DEFAULT_CONFIG: Dict[str, Any] = {
    "or_minutes": 30,
    "rr_ratio": 2.0,
    "max_trades_per_session": 1,
    "max_trades_per_day": 2,
    "min_or_atr_mult": 0.3,
    "max_wait_mss_bars": 35,
    "max_wait_fibo_bars": 40,
    "atr_period": 14,
    "max_spread_to_sl_pct": 0.20,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "or_minutes", "label": "Opening Range (Min)", "type": "integer", "step": 5, "min": 10, "default": 30, "help": "Opening range duration in minutes (default 30m: LDN 03:00-03:30, NY 08:30-09:00 NY)."},
        {"key": "rr_ratio", "label": "Risk-to-Reward (1:X)", "type": "number", "step": 0.1, "min": 1.0, "default": 2.0, "help": "Take-Profit multiplier per 1R of Stop-Loss."},
        {"key": "max_trades_per_session", "label": "Max Trades / Session", "type": "integer", "step": 1, "min": 1, "default": 1, "help": "Maximum trades per London or NY session."},
        {"key": "max_trades_per_day", "label": "Max Trades / Day", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Maximum trades per NY trading day."},
        {"key": "min_or_atr_mult", "label": "Min OR Size (x ATR)", "type": "number", "step": 0.1, "min": 0.1, "default": 0.3, "help": "Skip tiny opening ranges smaller than this multiple of M5 ATR."},
        {"key": "max_wait_mss_bars", "label": "EntryMod Max Wait MSS (M1)", "type": "integer", "step": 5, "min": 10, "default": 35, "help": "Max M1 bars to wait for MSS after ORB breakout."},
        {"key": "max_wait_fibo_bars", "label": "EntryMod Max Wait Fibo (M1)", "type": "integer", "step": 5, "min": 10, "default": 40, "help": "Max M1 bars to wait for 50% Fibo fill after MSS."},
        {"key": "atr_period", "label": "ATR Period", "type": "integer", "step": 1, "min": 5, "default": 14, "help": "Wilder ATR period."},
        {"key": "max_spread_to_sl_pct", "label": "Max Spread / SL Ratio", "type": "number", "step": 0.01, "min": 0.01, "default": 0.20, "help": "Skip fill if spread exceeds this fraction of SL distance."},
    ]
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if overrides:
        for k, v in overrides.items():
            if v is not None and k in cfg:
                if isinstance(cfg[k], int) and not isinstance(cfg[k], bool):
                    cfg[k] = int(v)
                else:
                    cfg[k] = float(v)
    return cfg


def _get_orb_phase(unix_sec: int, or_minutes: int) -> Dict[str, Any]:
    """
    Classify bar timestamp in America/New_York time:
      - London OR: 03:00 .. 03:00+or_minutes | London Trade: end of OR .. 06:30
      - NY OR:     08:30 .. 08:30+or_minutes | NY Trade:     end of OR .. 12:30
    """
    dt_ny = datetime.fromtimestamp(int(unix_sec), tz=timezone.utc).astimezone(NY_TZ)
    mins = dt_ny.hour * 60 + dt_ny.minute
    day_key = dt_ny.strftime("%Y-%m-%d")
    or_m = max(10, min(90, int(or_minutes)))

    ldn_start = 3 * 60
    ldn_or_end = ldn_start + or_m
    ldn_trade_end = 6 * 60 + 30

    ny_start = 8 * 60 + 30
    ny_or_end = ny_start + or_m
    ny_trade_end = 12 * 60 + 30

    if ldn_start <= mins < ldn_or_end:
        return {"day": day_key, "session": "LONDON", "key": f"LONDON|{day_key}", "phase": "BUILD_OR"}
    if ldn_or_end <= mins < ldn_trade_end:
        return {"day": day_key, "session": "LONDON", "key": f"LONDON|{day_key}", "phase": "TRADE"}
    if ny_start <= mins < ny_or_end:
        return {"day": day_key, "session": "NY", "key": f"NY|{day_key}", "phase": "BUILD_OR"}
    if ny_or_end <= mins < ny_trade_end:
        return {"day": day_key, "session": "NY", "key": f"NY|{day_key}", "phase": "TRADE"}
    return {"day": day_key, "session": "OFF", "key": "", "phase": "OFF"}


class CustomAlphaV1Strategy:
    MODEL_ID = MODEL_ID
    DISPLAY_NAME = DISPLAY_NAME
    DESCRIPTION = DESCRIPTION
    model_id = MODEL_ID
    display_name = DISPLAY_NAME
    description = DESCRIPTION

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = build_config(config)
        self.main_tf = "M5"
        self.mss_tf = "M1"
        self.REQUIRED_TIMEFRAMES = ["M5", "M1"]
        self._tf_cache: Dict[str, Dict[str, Any]] = {}
        self._em = EntryModuleStateMachine(
            mss_tf=self.mss_tf,
            mss_tf_sec=60,
            max_wait_mss_bars=int(self.cfg["max_wait_mss_bars"]),
            max_wait_fibo_bars=int(self.cfg["max_wait_fibo_bars"]),
        )
        self._reset_runtime_state()

    def _reset_runtime_state(self) -> None:
        self._last_sig_end_unix: int = -1
        self._em.reset()
        self._orb_boxes: Dict[str, Dict[str, Any]] = {}
        self._orb_order: List[str] = []
        self._trades_by_session: Dict[str, int] = {}
        self._trades_by_day: Dict[str, int] = {}
        self._armed_session_dir: Dict[str, str] = {}
        self._last_digits: int = 5

    def get_required_timeframes(self) -> List[str]:
        return list(self.REQUIRED_TIMEFRAMES)

    def get_entry_module_state(self) -> Dict[str, Any]:
        return self._em.get_live_state(rr_ratio=float(self.cfg["rr_ratio"]), digits=self._last_digits)

    def compute_mtf_indicators(self, tf: str, raw_df: pd.DataFrame) -> pd.DataFrame:
        out = raw_df.copy().reset_index(drop=True)
        out["atr"] = _wilder_atr(out, int(self.cfg["atr_period"]))
        tf_up = str(tf).upper()
        self._tf_cache[tf_up] = {
            "df": out,
            "unix": _to_unix_arr(out["time"]),
            "tf_sec": TF_SECONDS.get(tf_up, 300),
        }
        return out

    def compute_indicators(self, raw_df: pd.DataFrame) -> pd.DataFrame:
        return self.compute_mtf_indicators(self.main_tf, raw_df)

    def _get_tf_pack(self, tf_code: str, mtf_ctx: Dict[str, Any], sig_end_unix: int) -> Optional[Dict[str, Any]]:
        if tf_code in mtf_ctx:
            return mtf_ctx[tf_code]
        cached = self._tf_cache.get(tf_code)
        if cached is None:
            return None
        u = cached["unix"]
        t_sec = cached["tf_sec"]
        c_idx = int(np.searchsorted(u + t_sec, sig_end_unix, side="right")) - 1
        return {"df": cached["df"], "unix": u, "closed_idx": c_idx}

    def evaluate_mtf_bar(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        bid: float,
        ask: float,
    ) -> Dict[str, Any]:
        meta = mtf_ctx.get("_meta") or {}
        sig_end_unix = int(meta.get("sig_end_unix") or 0)
        sig_t = sig_bar["time"]
        sig_bar_u = int((sig_t.tz_localize("UTC") if sig_t.tzinfo is None else sig_t.tz_convert("UTC")).timestamp())
        if sig_end_unix <= 0:
            sig_end_unix = sig_bar_u + 300

        digits = int(meta.get("digits") or 5)
        point = float(meta.get("point") or (10.0 ** (-digits)))
        self._last_digits = digits

        if sig_end_unix < self._last_sig_end_unix:
            self._reset_runtime_state()
        self._last_sig_end_unix = sig_end_unix

        hi_bar = float(sig_bar["high"])
        lo_bar = float(sig_bar["low"])
        cl_bar = float(sig_bar["close"])
        atr_val = float(sig_bar["atr"]) if "atr" in sig_bar.index and pd.notna(sig_bar["atr"]) else 0.0
        spread = max(0.0, float(ask) - float(bid))

        orb = _get_orb_phase(sig_bar_u, int(self.cfg["or_minutes"]))
        s_key = orb["key"]
        phase = orb["phase"]
        day_key = orb["day"]

        if phase == "BUILD_OR" and s_key:
            box = self._orb_boxes.get(s_key)
            if box is None:
                box = {
                    "session": orb["session"],
                    "t1": sig_bar_u,
                    "end_time": sig_bar_u + 300,
                    "high": hi_bar,
                    "low": lo_bar,
                    "bars": 1,
                }
                self._orb_boxes[s_key] = box
                self._orb_order.append(s_key)
                if len(self._orb_order) > 40:
                    old_k = self._orb_order.pop(0)
                    self._orb_boxes.pop(old_k, None)
            else:
                box["end_time"] = max(box["end_time"], sig_bar_u + 300)
                if hi_bar > box["high"]:
                    box["high"] = hi_bar
                if lo_bar < box["low"]:
                    box["low"] = lo_bar
                box["bars"] += 1
            if self._em.status != "IDLE":
                self._em.cancel(sig_end_unix, "NEW_OR_WINDOW")

        if phase == "OFF" and self._em.status != "IDLE":
            self._em.cancel(sig_end_unix, "SESSION_CLOSED")

        box = self._orb_boxes.get(s_key) if s_key else None
        sess_trades = self._trades_by_session.get(s_key, 0) if s_key else 0
        day_trades = self._trades_by_day.get(day_key, 0)
        can_trade = (
            phase == "TRADE"
            and box is not None
            and box["bars"] >= 2
            and sess_trades < int(self.cfg["max_trades_per_session"])
            and day_trades < int(self.cfg["max_trades_per_day"])
        )

        or_high = round(float(box["high"]), digits) if box else None
        or_low = round(float(box["low"]), digits) if box else None
        or_range = (float(box["high"]) - float(box["low"])) if box else 0.0
        min_or = float(self.cfg["min_or_atr_mult"]) * atr_val if atr_val > 0 else 0.0
        or_valid = box is not None and or_range >= min_or and or_range > 0

        breakout_status = "WAIT"
        if can_trade and or_valid:
            if cl_bar > float(box["high"]):
                breakout_status = "BUY_BREAK"
                if self._armed_session_dir.get(s_key) != "BUY":
                    self._em.arm_touch(
                        direction="BUY",
                        touched_bar_unix=sig_bar_u,
                        poi_price=float(box["high"]),
                        poi_label=f"{orb['session']}_ORB_HIGH",
                    )
                    self._armed_session_dir[s_key] = "BUY"
            elif cl_bar < float(box["low"]):
                breakout_status = "SELL_BREAK"
                if self._armed_session_dir.get(s_key) != "SELL":
                    self._em.arm_touch(
                        direction="SELL",
                        touched_bar_unix=sig_bar_u,
                        poi_price=float(box["low"]),
                        poi_label=f"{orb['session']}_ORB_LOW",
                    )
                    self._armed_session_dir[s_key] = "SELL"

        fill: Optional[Dict[str, Any]] = None
        if self._em.status != "IDLE" and can_trade:
            m1_pack = self._get_tf_pack(self.mss_tf, mtf_ctx, sig_end_unix)
            if m1_pack is not None and int(m1_pack["closed_idx"]) >= 6:
                m1_df = m1_pack["df"]
                fill = self._em.step(
                    op_all=m1_df["open"].to_numpy(dtype=float),
                    hi_all=m1_df["high"].to_numpy(dtype=float),
                    lo_all=m1_df["low"].to_numpy(dtype=float),
                    cl_all=m1_df["close"].to_numpy(dtype=float),
                    mss_unix=m1_pack["unix"],
                    max_closed_idx=int(m1_pack["closed_idx"]),
                    cur_time_unix=sig_end_unix,
                    bid=bid,
                    ask=ask,
                    spread=spread,
                    point=point,
                    digits=digits,
                )

        em_live = self.get_entry_module_state()
        checks = [
            {"lbl": "Session", "ok": phase in ("BUILD_OR", "TRADE"), "val": f"{orb['session']} ({phase})"},
            {"lbl": "OR Box", "ok": or_valid, "val": f"{or_low}-{or_high}" if box else "—"},
            {"lbl": "ORB Break", "ok": breakout_status != "WAIT" or self._em.status != "IDLE", "val": breakout_status},
            {"lbl": "EntryMod", "ok": em_live["status"] != "IDLE", "val": f"{em_live['status']} {em_live['direction'] or ''}".strip()},
            {"lbl": "Daily Limit", "ok": day_trades < int(self.cfg["max_trades_per_day"]), "val": f"{day_trades}/{int(self.cfg['max_trades_per_day'])}"},
        ]

        indicators = {
            "session": orb["session"],
            "phase": phase,
            "or_high": or_high,
            "or_low": or_low,
            "breakout": breakout_status,
            "entry_mod": em_live["status"],
            "watch_mss": em_live.get("watch_mss_level"),
            "fibo_50": em_live.get("fibo_50"),
            "sl_est": em_live.get("sl_price"),
            "day_trades": day_trades,
        }

        if fill is not None:
            direction = str(fill["direction"]).upper()
            entry_px = round(float(fill["entry_price"]), digits)
            sl_px = round(float(fill["sl_price"]), digits)
            sl_dist = float(fill["sl_dist"])
            max_sp_pct = float(self.cfg["max_spread_to_sl_pct"])
            if sl_dist > 0 and (spread / sl_dist) <= max_sp_pct:
                rr = float(self.cfg["rr_ratio"])
                tp_px = round(entry_px + rr * sl_dist if direction == "BUY" else entry_px - rr * sl_dist, digits)
                self._trades_by_session[s_key] = sess_trades + 1
                self._trades_by_day[day_key] = day_trades + 1
                return {
                    "signal": direction,
                    "entry_price": entry_px,
                    "sl_price": sl_px,
                    "tp_price": tp_px,
                    "sl_distance": round(sl_dist, digits),
                    "reason": f"ORB_{orb['session']}_{direction}_FIBO50_SL_{fill['sl_source']}",
                    "indicators": indicators,
                    "checks": checks,
                    "entry_mod": em_live,
                }

        return {
            "signal": "HOLD",
            "reason": f"ORB_{orb['session']}_{phase}_{em_live['status']}",
            "indicators": indicators,
            "checks": checks,
            "entry_mod": em_live,
        }

    def get_mtf_visual_data(self, tf: str, view_df: pd.DataFrame) -> Dict[str, Any]:
        tf_up = str(tf).upper()
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0
        prims: List[Dict[str, Any]] = []

        if tf_up == self.main_tf:
            for k in self._orb_order:
                b = self._orb_boxes.get(k)
                if not b or int(b["end_time"]) < min_t:
                    continue
                is_ldn = b["session"] == "LONDON"
                prims.append(
                    {
                        "kind": "kill_zone",
                        "label": f"{b['session']} ORB ({int(self.cfg['or_minutes'])}m)",
                        "t1": int(b["t1"]),
                        "end_time": int(b["end_time"]),
                        "low": round(float(b["low"]), self._last_digits),
                        "high": round(float(b["high"]), self._last_digits),
                        "kzBg": "rgba(14, 165, 233, 0.12)" if is_ldn else "rgba(16, 185, 129, 0.12)",
                        "kzBorder": "rgba(14, 165, 233, 0.65)" if is_ldn else "rgba(16, 185, 129, 0.65)",
                        "kzFg": "#0369a1" if is_ldn else "#047857",
                    }
                )
            for v in self._em.visuals:
                if v.get("end_time") is None or int(v["end_time"]) >= min_t:
                    prims.append(copy.deepcopy(v))
        elif tf_up == self.mss_tf:
            for v in self._em.visuals:
                if v.get("end_time") is None or int(v["end_time"]) >= min_t:
                    prims.append(copy.deepcopy(v))

        return {"series": [], "primitives": prims}

    def get_visual_data(self, view_df: pd.DataFrame, chart_start: int = 0, loop_start: int = 0) -> Dict[str, Any]:
        return self.get_mtf_visual_data(self.main_tf, view_df)


MODEL_CLASS = CustomAlphaV1Strategy
