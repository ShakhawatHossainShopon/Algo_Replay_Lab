"""
ICT D1 Daily Bias Engine (Universal Across All Instruments & Strategies)
------------------------------------------------------------------------
Strictly causal, zero-lookahead Daily (`D1`) Bias & Liquidity engine:
  1. Tracks Previous Completed Day High / Low (`PDH` / `PDL`) and causal
     multi-day `D1 BSL` / `D1 SSL` fractal swing liquidity pools.
  2. Determines Daily Bias (`BULLISH` / `BEARISH` / `NEUTRAL`) + Draw-on-Liquidity:
       a) Yesterday's D1 Liquidity Sweep + Reclaim / Rejection (`D1_SSL_SWEEP`, `D1_BSL_SWEEP`)
       b) Yesterday's D1 Structure Expansion / BOS (`D1_BOS_UP`, `D1_BOS_DOWN`)
       c) Live Intraday `PDL`/`PDH` Sweep & Reclaim on closed intraday candles
          (zero lookahead: reacts strictly after intraday bar closes back inside/beyond)
       d) Causal D1 Candle & Equilibrium alignment fallback
  3. Provides causal `D1` chart markings (`PDH`, `PDL`, `D1 BSL`, `D1 SSL`, `D1 FVG`)
     and universal `is_direction_allowed(direction, bias_state)` guard.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

MODEL_ID = "ict_d1_daily_bias"
DISPLAY_NAME = "ICT D1 Daily Bias (Universal)"
DESCRIPTION = (
    "Causal D1 Daily Bias & Liquidity model across all instruments: computes PDH/PDL, "
    "D1 BSL/SSL, D1 FVG, and live intraday PDH/PDL sweep shifts with zero lookahead."
)

DEFAULT_CONFIG: Dict[str, Any] = {
    "d1_swing_bars": 2,
    "use_intraday_sweep_shift": 1,
    "enforce_filter": 1,
    "allow_neutral_trades": 1,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "d1_swing_bars", "label": "D1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal left/right days to confirm D1 BSL/SSL liquidity."},
        {"key": "use_intraday_sweep_shift", "label": "Intraday PDH/PDL Shift (1/0)", "type": "integer", "step": 1, "min": 0, "default": 1, "help": "Shift today's bias when a closed bar sweeps and reclaims PDH or PDL."},
        {"key": "enforce_filter", "label": "Filter Counter-Bias (1/0)", "type": "integer", "step": 1, "min": 0, "default": 1, "help": "1 = Block trades against D1 Bias; 0 = Display D1 Bias only without blocking."},
        {"key": "allow_neutral_trades", "label": "Allow Neutral Days (1/0)", "type": "integer", "step": 1, "min": 0, "default": 1, "help": "Allow trades if D1 Bias is NEUTRAL."},
    ]
}


BIAS_TF_META: Dict[str, Dict[str, Any]] = {
    "D1": {"bar_sec": 86400, "prev_hi": "PDH", "prev_lo": "PDL", "prefix": "D1"},
    "W1": {"bar_sec": 604800, "prev_hi": "PWH", "prev_lo": "PWL", "prefix": "W1"},
    "MN1": {"bar_sec": 2592000, "prev_hi": "PMH", "prev_lo": "PML", "prefix": "MN1"},
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if v is not None and k in cfg:
                cfg[k] = int(v)
    return cfg


def _to_unix_arr(series: pd.Series) -> np.ndarray:
    return np.array(
        [int((t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).timestamp()) for t in series],
        dtype=np.int64,
    )


class IctD1DailyBiasModel:
    """Universal zero-lookahead HTF Bias & Liquidity Pillar (supports D1 default, W1, and MN1)."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = build_config(config)
        raw_tf = str((config or {}).get("bias_tf") or "D1").strip().upper() if isinstance(config, dict) else "D1"
        self.bias_tf: str = raw_tf if raw_tf in BIAS_TF_META else "D1"
        meta = BIAS_TF_META[self.bias_tf]
        self._bar_sec: int = int(meta["bar_sec"])
        self._prev_hi_label: str = str(meta["prev_hi"])
        self._prev_lo_label: str = str(meta["prev_lo"])
        self._tf_prefix: str = str(meta["prefix"])
        self._d1_df: Optional[pd.DataFrame] = None
        self._d1_unix: np.ndarray = np.array([], dtype=np.int64)
        self._d1_close_unix: np.ndarray = np.array([], dtype=np.int64)
        self._reset_state()

    def _set_bias_tf(self, bias_tf: Optional[str]) -> None:
        if not bias_tf:
            return
        tf_up = str(bias_tf).strip().upper()
        if tf_up in BIAS_TF_META:
            self.bias_tf = tf_up
            meta = BIAS_TF_META[tf_up]
            self._bar_sec = int(meta["bar_sec"])
            self._prev_hi_label = str(meta["prev_hi"])
            self._prev_lo_label = str(meta["prev_lo"])
            self._tf_prefix = str(meta["prefix"])

    def _reset_state(self) -> None:
        self._d1_cursor: int = -1
        self._d1_bsl: List[Dict[str, Any]] = []
        self._d1_ssl: List[Dict[str, Any]] = []
        self._d1_fvgs: List[Dict[str, Any]] = []
        self._day_open_unix: int = -1
        self._base_bias: str = "NEUTRAL"
        self._base_reason: str = "WARMUP"
        self._base_dol: Optional[float] = None
        self._today_hi: Optional[float] = None
        self._today_lo: Optional[float] = None
        self._intraday_bias: Optional[str] = None
        self._intraday_reason: Optional[str] = None
        self._intraday_dol: Optional[float] = None

    @property
    def enforce_enabled(self) -> bool:
        return bool(int(self.cfg.get("enforce_filter", 1)))

    def prepare_bias_tf(
        self,
        bias_df: Optional[pd.DataFrame],
        bias_unix: Optional[np.ndarray] = None,
        bias_tf: Optional[str] = None,
    ) -> None:
        if bias_tf:
            self._set_bias_tf(bias_tf)
        if bias_df is None or len(bias_df) == 0:
            self._d1_df = None
            self._d1_unix = np.array([], dtype=np.int64)
            self._d1_close_unix = np.array([], dtype=np.int64)
            return
        self._d1_df = bias_df.reset_index(drop=True)
        self._d1_unix = (
            bias_unix
            if (bias_unix is not None and len(bias_unix) == len(self._d1_df))
            else _to_unix_arr(self._d1_df["time"])
        )
        # Exact bar close time: next bar open time when available (handles 28/30/31-day MN1 & weekend W1/D1 gaps cleanly)
        close_arr = self._d1_unix + self._bar_sec
        if len(self._d1_unix) >= 2:
            close_arr[:-1] = np.minimum(close_arr[:-1], self._d1_unix[1:])
            if self.bias_tf == "MN1":
                close_arr[:-1] = self._d1_unix[1:]
        self._d1_close_unix = close_arr
        self._reset_state()

    def prepare_d1(self, d1_df: Optional[pd.DataFrame], d1_unix: Optional[np.ndarray] = None) -> None:
        self.prepare_bias_tf(d1_df, d1_unix, bias_tf=self.bias_tf)

    def _advance_d1_until(self, target_closed_idx: int) -> None:
        if self._d1_df is None or target_closed_idx <= self._d1_cursor:
            return
        df = self._d1_df
        r = max(1, int(self.cfg["d1_swing_bars"]))
        op = df["open"].to_numpy(dtype=float)
        hi = df["high"].to_numpy(dtype=float)
        lo = df["low"].to_numpy(dtype=float)
        cl = df["close"].to_numpy(dtype=float)
        u = self._d1_unix

        for i in range(self._d1_cursor + 1, target_closed_idx + 1):
            p = i - r
            if p >= r:
                if hi[p] >= float(np.max(hi[p - r : p + r + 1])):
                    self._d1_bsl.append({"price": float(hi[p]), "idx": p, "time": int(u[p]), "swept": False})
                    if len(self._d1_bsl) > 25:
                        del self._d1_bsl[0]
                if lo[p] <= float(np.min(lo[p - r : p + r + 1])):
                    self._d1_ssl.append({"price": float(lo[p]), "idx": p, "time": int(u[p]), "swept": False})
                    if len(self._d1_ssl) > 25:
                        del self._d1_ssl[0]

            swept_bsl_today = False
            swept_ssl_today = False
            for pool in self._d1_bsl:
                if not pool["swept"] and hi[i] > pool["price"]:
                    pool["swept"] = True
                    swept_bsl_today = True
            for pool in self._d1_ssl:
                if not pool["swept"] and lo[i] < pool["price"]:
                    pool["swept"] = True
                    swept_ssl_today = True

            if i >= 2:
                if hi[i - 2] < lo[i]:
                    self._d1_fvgs.append({"kind": "bull_fvg", "low": float(hi[i - 2]), "high": float(lo[i]), "idx": i})
                elif lo[i - 2] > hi[i]:
                    self._d1_fvgs.append({"kind": "bear_fvg", "low": float(hi[i]), "high": float(lo[i - 2]), "idx": i})
                if len(self._d1_fvgs) > 20:
                    del self._d1_fvgs[0]

            # Compute day-open baseline bias for the new day (strictly from completed day `i`)
            if i >= 1:
                prev_pdh = float(hi[i - 1])
                prev_pdl = float(lo[i - 1])
                prev_mid = (prev_pdh + prev_pdl) * 0.5
                y_hi = float(hi[i])
                y_lo = float(lo[i])
                y_op = float(op[i])
                y_cl = float(cl[i])

                next_bsl = next((float(x["price"]) for x in reversed(self._d1_bsl) if not x["swept"]), float(hi[i]))
                next_ssl = next((float(x["price"]) for x in reversed(self._d1_ssl) if not x["swept"]), float(lo[i]))

                px = self._tf_prefix
                if (y_lo < prev_pdl and y_cl > prev_pdl) or (swept_ssl_today and y_cl >= y_op):
                    self._base_bias = "BULLISH"
                    self._base_reason = f"{px}_SSL_SWEEP_RECLAIM"
                    self._base_dol = y_hi if y_hi > y_cl else next_bsl
                elif (y_hi > prev_pdh and y_cl < prev_pdh) or (swept_bsl_today and y_cl <= y_op):
                    self._base_bias = "BEARISH"
                    self._base_reason = f"{px}_BSL_SWEEP_REJECT"
                    self._base_dol = y_lo if y_lo < y_cl else next_ssl
                elif y_cl > prev_pdh:
                    self._base_bias = "BULLISH"
                    self._base_reason = f"{px}_BOS_UP"
                    self._base_dol = next_bsl
                elif y_cl < prev_pdl:
                    self._base_bias = "BEARISH"
                    self._base_reason = f"{px}_BOS_DOWN"
                    self._base_dol = next_ssl
                elif y_cl > y_op and y_cl >= prev_mid:
                    self._base_bias = "BULLISH"
                    self._base_reason = f"{px}_BULL_EXPANSION"
                    self._base_dol = y_hi
                elif y_cl < y_op and y_cl <= prev_mid:
                    self._base_bias = "BEARISH"
                    self._base_reason = f"{px}_BEAR_EXPANSION"
                    self._base_dol = y_lo
                elif y_cl > y_op:
                    self._base_bias = "BULLISH"
                    self._base_reason = f"{px}_BULL_CLOSE"
                    self._base_dol = y_hi
                elif y_cl < y_op:
                    self._base_bias = "BEARISH"
                    self._base_reason = f"{px}_BEAR_CLOSE"
                    self._base_dol = y_lo
                else:
                    self._base_bias = "NEUTRAL"
                    self._base_reason = f"{px}_DOJI"
                    self._base_dol = None

        self._d1_cursor = target_closed_idx

    def evaluate_at(
        self,
        sig_end_unix: int,
        cur_high: float,
        cur_low: float,
        cur_close: float,
    ) -> Dict[str, Any]:
        """Return causal Bias state (D1 / W1 / MN1) at closed lower-TF bar ending at `sig_end_unix`."""
        px = self._tf_prefix
        hi_lbl = self._prev_hi_label
        lo_lbl = self._prev_lo_label
        if self._d1_df is None or len(self._d1_unix) == 0:
            return {
                "bias": "NEUTRAL",
                "reason": f"NO_{px}_DATA",
                "bias_tf": self.bias_tf,
                "pdh": None,
                "pdl": None,
                "prev_high": None,
                "prev_low": None,
                "prev_high_label": hi_lbl,
                "prev_low_label": lo_lbl,
                "d1_bsl": None,
                "d1_ssl": None,
                "bsl": None,
                "ssl": None,
                "dol": None,
            }

        close_arr = self._d1_close_unix if len(self._d1_close_unix) == len(self._d1_unix) else (self._d1_unix + self._bar_sec)
        closed_idx = int(np.searchsorted(close_arr, sig_end_unix, side="right")) - 1
        if closed_idx < 0:
            return {
                "bias": "NEUTRAL",
                "reason": f"{px}_WARMUP",
                "bias_tf": self.bias_tf,
                "pdh": None,
                "pdl": None,
                "prev_high": None,
                "prev_low": None,
                "prev_high_label": hi_lbl,
                "prev_low_label": lo_lbl,
                "d1_bsl": None,
                "d1_ssl": None,
                "bsl": None,
                "ssl": None,
                "dol": None,
            }

        if closed_idx < self._d1_cursor:
            self._reset_state()
        self._advance_d1_until(closed_idx)

        pdh = float(self._d1_df["high"].iloc[closed_idx])
        pdl = float(self._d1_df["low"].iloc[closed_idx])
        day_start_u = int(close_arr[closed_idx])

        if day_start_u != self._day_open_unix:
            self._day_open_unix = day_start_u
            self._today_hi = cur_high
            self._today_lo = cur_low
            self._intraday_bias = None
            self._intraday_reason = None
            self._intraday_dol = None
        else:
            self._today_hi = cur_high if self._today_hi is None else max(self._today_hi, cur_high)
            self._today_lo = cur_low if self._today_lo is None else min(self._today_lo, cur_low)

        if bool(int(self.cfg.get("use_intraday_sweep_shift", 1))):
            period_tag = "TODAY" if self.bias_tf == "D1" else f"CUR_{px}"
            if self._today_lo is not None and self._today_lo < pdl and cur_close > pdl:
                self._intraday_bias = "BULLISH"
                self._intraday_reason = f"{period_tag}_{lo_lbl}_SWEEP_RECLAIM"
                self._intraday_dol = pdh
            elif self._today_hi is not None and self._today_hi > pdh and cur_close < pdh:
                self._intraday_bias = "BEARISH"
                self._intraday_reason = f"{period_tag}_{hi_lbl}_SWEEP_REJECT"
                self._intraday_dol = pdl
            elif cur_close > pdh:
                self._intraday_bias = "BULLISH"
                self._intraday_reason = f"{period_tag}_{hi_lbl}_BOS"
                self._intraday_dol = next((float(x["price"]) for x in reversed(self._d1_bsl) if not x["swept"]), pdh)
            elif cur_close < pdl:
                self._intraday_bias = "BEARISH"
                self._intraday_reason = f"{period_tag}_{lo_lbl}_BOS"
                self._intraday_dol = next((float(x["price"]) for x in reversed(self._d1_ssl) if not x["swept"]), pdl)

        bias = self._intraday_bias or self._base_bias
        reason = self._intraday_reason or self._base_reason
        dol = self._intraday_dol if self._intraday_dol is not None else self._base_dol

        next_bsl = next((float(x["price"]) for x in reversed(self._d1_bsl) if not x["swept"]), None)
        next_ssl = next((float(x["price"]) for x in reversed(self._d1_ssl) if not x["swept"]), None)

        return {
            "bias": bias,
            "reason": reason,
            "bias_tf": self.bias_tf,
            "pdh": pdh,
            "pdl": pdl,
            "prev_high": pdh,
            "prev_low": pdl,
            "prev_high_label": hi_lbl,
            "prev_low_label": lo_lbl,
            "d1_bsl": next_bsl,
            "d1_ssl": next_ssl,
            "bsl": next_bsl,
            "ssl": next_ssl,
            "dol": dol,
        }

    def is_direction_allowed(self, direction: str, bias_state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Check whether trade direction (`BUY`/`SELL`) aligns with active Bias."""
        if not self.enforce_enabled or not bias_state:
            return {"allowed": True, "reason": "BIAS_MONITOR_ONLY"}
        bias = str(bias_state.get("bias") or "NEUTRAL").upper()
        reason = str(bias_state.get("reason") or "")
        px = self._tf_prefix
        if bias == "NEUTRAL":
            if bool(int(self.cfg.get("allow_neutral_trades", 1))):
                return {"allowed": True, "reason": "BIAS_NEUTRAL_ALLOWED"}
            return {"allowed": False, "reason": f"{px}_BIAS_NEUTRAL ({reason})"}
        if direction == "BUY" and bias == "BEARISH":
            return {"allowed": False, "reason": f"{px}_BIAS_BEARISH ({reason})"}
        if direction == "SELL" and bias == "BULLISH":
            return {"allowed": False, "reason": f"{px}_BIAS_BULLISH ({reason})"}
        return {"allowed": True, "reason": f"ALIGNED_{bias}"}

    def get_bias_visual_primitives(
        self,
        bias_df: Optional[pd.DataFrame],
        bias_tf: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Build causal Prev-High/Low (PDH/PDL, PWH/PWL, PMH/PML), BSL/SSL, and FVG visual markings."""
        if bias_df is None or len(bias_df) < 3:
            return []
        tf_up = str(bias_tf or self.bias_tf).strip().upper()
        meta = BIAS_TF_META.get(tf_up, BIAS_TF_META["D1"])
        bar_sec = int(meta["bar_sec"])
        hi_lbl = str(meta["prev_hi"])
        lo_lbl = str(meta["prev_lo"])
        px = str(meta["prefix"])

        r = max(1, int(self.cfg["d1_swing_bars"]))
        hi = bias_df["high"].to_numpy(dtype=float)
        lo = bias_df["low"].to_numpy(dtype=float)
        u = _to_unix_arr(bias_df["time"])
        n = len(bias_df)
        prims: List[Dict[str, Any]] = []

        bsls: List[Dict[str, Any]] = []
        ssls: List[Dict[str, Any]] = []
        fvgs: List[Dict[str, Any]] = []

        for i in range(n):
            t_open = int(u[i])
            t_close = int(u[i + 1]) if (i + 1 < n and tf_up == "MN1") else (t_open + bar_sec)

            # 1. Previous completed period High / Low (PDH/PDL, PWH/PWL, PMH/PML)
            if i >= 1:
                prims.append({
                    "kind": "liq_bsl",
                    "label": hi_lbl,
                    "t1": t_open,
                    "confirm_time": t_open,
                    "end_time": t_close,
                    "low": float(hi[i - 1]),
                    "high": float(hi[i - 1]),
                })
                prims.append({
                    "kind": "liq_ssl",
                    "label": lo_lbl,
                    "t1": t_open,
                    "confirm_time": t_open,
                    "end_time": t_close,
                    "low": float(lo[i - 1]),
                    "high": float(lo[i - 1]),
                })

            # 2. Causal Swing High/Low Pools (BSL/SSL)
            p = i - r
            if p >= r:
                if hi[p] >= float(np.max(hi[p - r : p + r + 1])):
                    obj = {
                        "kind": "liq_bsl",
                        "label": f"{px} BSL",
                        "t1": int(u[p]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": float(hi[p]),
                        "high": float(hi[p]),
                        "swept": False,
                    }
                    bsls.append(obj)
                    prims.append(obj)
                if lo[p] <= float(np.min(lo[p - r : p + r + 1])):
                    obj = {
                        "kind": "liq_ssl",
                        "label": f"{px} SSL",
                        "t1": int(u[p]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": float(lo[p]),
                        "high": float(lo[p]),
                        "swept": False,
                    }
                    ssls.append(obj)
                    prims.append(obj)

            for pool in bsls:
                if not pool["swept"] and hi[i] > pool["high"]:
                    pool["swept"] = True
                    pool["end_time"] = t_open
            for pool in ssls:
                if not pool["swept"] and lo[i] < pool["low"]:
                    pool["swept"] = True
                    pool["end_time"] = t_open

            # 3. Causal FVG boxes
            if i >= 2:
                for z in fvgs:
                    if z["end_time"] is None:
                        if z["kind"] == "bull_fvg" and lo[i] <= z["low"]:
                            z["end_time"] = t_open
                        elif z["kind"] == "bear_fvg" and hi[i] >= z["high"]:
                            z["end_time"] = t_open
                if hi[i - 2] < lo[i]:
                    f_obj = {
                        "kind": "bull_fvg",
                        "label": f"{px} +FVG",
                        "t1": int(u[i - 2]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": float(hi[i - 2]),
                        "high": float(lo[i]),
                    }
                    fvgs.append(f_obj)
                    prims.append(f_obj)
                elif lo[i - 2] > hi[i]:
                    f_obj = {
                        "kind": "bear_fvg",
                        "label": f"{px} -FVG",
                        "t1": int(u[i - 2]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": float(hi[i]),
                        "high": float(lo[i - 2]),
                    }
                    fvgs.append(f_obj)
                    prims.append(f_obj)

        return prims

    def get_d1_visual_primitives(self, d1_df: Optional[pd.DataFrame]) -> List[Dict[str, Any]]:
        """Backwards-compatible alias for D1 visual primitives."""
        return self.get_bias_visual_primitives(d1_df, bias_tf=self.bias_tf)


MODEL_CLASS = IctD1DailyBiasModel
