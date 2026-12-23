"""
Multi Timeframe ICT Analysis Strategy (D1 Bias + H1 & M5 Market Structure with Multi-Candle Sweep)
---------------------------------------------------------------------------------------------------
Step-by-Step 4-Timeframe ICT Architecture:
  - Step 1 & 2 (D1): Universal D1 Daily Bias (`PDH`/`PDL`, `D1 BSL`/`SSL`, `D1 FVG`,
    Sweep/BOS Bias + Intraday Reclaim).
  - Step 3A (Market Structure on H1 & M5 ONLY — NO M1 BOS clutter):
      * Clean `HH`, `LL`, `BOS`, `CHoCH` (NO `t-HH`/`t-LL`).
      * Multi-Candle Liquidity Sweep Detection (`BOS Sweep`, `HH Sweep`, `LL Sweep`):
          - When price closes beyond a `BOS`, `HH`, or `LL` level, waits up to `sweep_confirm_bars`
            candles. If price lingers near/beyond the level and snaps back inside (`close` reclaims
            back inside), classifies it as `BOS Sweep` / `HH Sweep` / `LL Sweep` instead of a
            false break or false `CHoCH` trend flip!
          - Only if price sustains beyond the level across `sweep_confirm_bars` does it confirm
            a true `BOS` or `CHoCH`.
  - Next Steps: IDM (Inducement) -> Active-Leg FVG & OB POIs -> M1 MSS + FVG Entry & Spread SL/TP.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from quant.daily_bias.ict_d1_daily_bias import IctD1DailyBiasModel

MODEL_ID = "market_structure"
DISPLAY_NAME = "MarketStructure"
DESCRIPTION = (
    "Saved D1 Bias + H1/M5 Market Structure Skeleton (HH, LL, BOS, CHoCH + Multi-Candle Sweeps)."
)

REQUIRED_TIMEFRAMES = ["D1", "H1", "M5", "M1"]
MTF_WARMUP_BARS = {"D1": 90, "H1": 72, "M5": 160, "M1": 240}

DEFAULT_CONFIG: Dict[str, Any] = {
    "d1_swing_bars": 2,
    "h1_swing_bars": 2,
    "ltf_swing_bars": 2,
    "sweep_confirm_bars": 2,
    "atr_period": 14,
    "rr_ratio": 3.0,
    "max_spread_to_sl_pct": 0.20,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "d1_swing_bars", "label": "D1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal days left/right to confirm D1 BSL/SSL liquidity."},
        {"key": "h1_swing_bars", "label": "HTF Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Bars left/right to confirm H1 swings."},
        {"key": "ltf_swing_bars", "label": "M5 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Bars left/right to confirm M5 swings."},
        {"key": "sweep_confirm_bars", "label": "Sweep Confirm Bars", "type": "integer", "step": 1, "min": 1, "max": 6, "default": 2, "help": "Max candles a tight break waits before confirming; snapping back marks BOS/HH/LL Sweep."},
        {"key": "atr_period", "label": "ATR Period", "type": "integer", "step": 1, "min": 5, "default": 14, "help": "Wilder ATR period."},
        {"key": "rr_ratio", "label": "Risk-to-Reward (1:X)", "type": "number", "step": 0.1, "min": 0.5, "default": 3.0, "help": "Target Risk-to-Reward multiplier."},
        {"key": "max_spread_to_sl_pct", "label": "Max Spread / SL Ratio", "type": "number", "step": 0.01, "min": 0.01, "default": 0.20, "help": "Skip entry if spread exceeds this fraction of SL distance."},
    ]
}


TF_SECONDS: Dict[str, int] = {
    "M1": 60,
    "M3": 180,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
    "W1": 604800,
    "MN1": 2592000,
}

MANUAL_TRADE_MODES: Dict[str, Dict[str, str]] = {
    "swing": {"bias_tf": "MN1", "htf_tf": "D1", "main_tf": "H1", "mss_tf": "M15"},
    "intraday": {"bias_tf": "W1", "htf_tf": "H4", "main_tf": "M15", "mss_tf": "M3"},
    "scalp": {"bias_tf": "D1", "htf_tf": "H1", "main_tf": "M5", "mss_tf": "M1"},
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if v is not None and k in cfg:
                cfg[k] = int(v) if isinstance(cfg[k], int) and not isinstance(cfg[k], bool) else float(v)
    return cfg


def _wilder_atr(df: pd.DataFrame, period: int) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / max(1, period), min_periods=max(1, period), adjust=False).mean()


def _to_unix_arr(series: pd.Series) -> np.ndarray:
    return np.array(
        [int((t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).timestamp()) for t in series],
        dtype=np.int64,
    )


def _infer_tf_name(df: pd.DataFrame) -> str:
    if len(df) >= 3:
        med = float(df["time"].diff().dropna().dt.total_seconds().median() or 300.0)
        if med <= 90:
            return "M1"
        if med <= 240:
            return "M3"
        if med <= 600:
            return "M5"
        if med <= 1200:
            return "M15"
        if med <= 2400:
            return "M30"
        if med <= 7200:
            return "H1"
        if med <= 28800:
            return "H4"
        if med <= 172800:
            return "D1"
        if med <= 1209600:
            return "W1"
        return "MN1"
    return "M5"


class CleanMarketStructure:
    """
    Causal Market Structure (HH, LL, BOS, CHoCH) with multi-candle Liquidity Sweep filtering
    (`BOS Sweep`, `HH Sweep`, `LL Sweep`).
    """

    def __init__(
        self,
        break_prefix: str,
        bar_sec: int,
        swing_r: int = 2,
        confirm_bars: int = 3,
        max_visuals: int = 600,
    ) -> None:
        self.break_prefix = str(break_prefix).strip()
        self.bar_sec = int(bar_sec)
        self.swing_r = max(1, int(swing_r))
        self.confirm_bars = max(1, int(confirm_bars))
        self.max_visuals = max(80, int(max_visuals))
        self.reset()

    def reset(self) -> None:
        self.cursor: int = -1
        self._first_bar_unix: Optional[int] = None
        self.trend: int = 0  # 1=BULL, -1=BEAR, 0=INIT

        self.prot_hi: Optional[float] = None
        self.prot_hi_idx: int = -1
        self.prot_hi_time: Optional[int] = None
        self.prot_hi_vis: Optional[Dict[str, Any]] = None

        self.prot_lo: Optional[float] = None
        self.prot_lo_idx: int = -1
        self.prot_lo_time: Optional[int] = None
        self.prot_lo_vis: Optional[Dict[str, Any]] = None

        self.cand_hi: Optional[float] = None
        self.cand_hi_idx: int = -1
        self.cand_hi_pb: bool = False
        self.cand_hi_vis: Optional[Dict[str, Any]] = None

        self.cand_lo: Optional[float] = None
        self.cand_lo_idx: int = -1
        self.cand_lo_pb: bool = False
        self.cand_lo_vis: Optional[Dict[str, Any]] = None

        self.pending: Optional[Dict[str, Any]] = None
        self.visuals: List[Dict[str, Any]] = []

    def _add_visual(self, vis: Dict[str, Any]) -> Dict[str, Any]:
        self.visuals.append(vis)
        if len(self.visuals) > self.max_visuals:
            del self.visuals[0]
        return vis

    def _brk_lbl(self, word: str) -> str:
        return f"{self.break_prefix} {word}" if self.break_prefix else word

    def _retire_cand_vis(self, side: str, end_time: int) -> None:
        vis = self.cand_hi_vis if side == "H" else self.cand_lo_vis
        if vis is not None:
            vis["end_time"] = int(end_time)
            vis["retire_on_end"] = True
        if side == "H":
            self.cand_hi_vis = None
        else:
            self.cand_lo_vis = None

    def _start_cand_vis(self, side: str, price: float, bar_time: int, confirm_time: int) -> None:
        is_hi = side == "H"
        self._retire_cand_vis(side, confirm_time)
        vis = self._add_visual({
            "kind": "struct_hh" if is_hi else "struct_ll",
            "label": "HH" if is_hi else "LL",
            "t1": int(bar_time),
            "confirm_time": int(confirm_time),
            "end_time": None,
            "low": round(float(price), 5),
            "high": round(float(price), 5),
        })
        if is_hi:
            self.cand_hi_vis = vis
        else:
            self.cand_lo_vis = vis

    def _close_prot_line(self, side: str, end_time: int, retire: bool = False) -> None:
        vis = self.prot_hi_vis if side == "H" else self.prot_lo_vis
        if vis is not None:
            vis["end_time"] = int(end_time)
            if retire:
                vis["retire_on_end"] = True
        if side == "H":
            self.prot_hi_vis = None
        else:
            self.prot_lo_vis = None

    def _start_prot_line(self, side: str, price: float, bar_time: int, confirm_time: int, label: Optional[str] = None) -> None:
        is_hi = side == "H"
        self._close_prot_line(side, confirm_time, retire=False)
        vis = self._add_visual({
            "kind": "struct_hh" if is_hi else "struct_ll",
            "label": label or ("HH" if is_hi else "LL"),
            "t1": int(bar_time),
            "confirm_time": int(confirm_time),
            "end_time": None,
            "low": round(float(price), 5),
            "high": round(float(price), 5),
        })
        if is_hi:
            self.prot_hi_vis = vis
        else:
            self.prot_lo_vis = vis

    def _start_pending(
        self,
        kind: str,
        direction: int,
        lvl: float,
        src_idx: int,
        start_idx: int,
        close_px: float,
        ext_px: float,
        atr_val: float,
    ) -> Dict[str, Any]:
        dist = (close_px - lvl) if direction == 1 else (lvl - close_px)
        strong = atr_val > 0 and dist >= 0.45 * atr_val
        return {
            "kind": kind,
            "dir": direction,
            "lvl": float(lvl),
            "src_idx": int(src_idx),
            "start_idx": int(start_idx),
            "ext": float(ext_px),
            "ext_idx": int(start_idx),
            "strong": bool(strong),
        }

    def _mark_break(self, kind: str, word: str, price: float, t_start: int, t_confirm: int) -> None:
        self._add_visual({
            "kind": kind,
            "label": self._brk_lbl(word),
            "t1": int(t_start),
            "confirm_time": int(t_confirm),
            "end_time": int(t_confirm),
            "low": round(float(price), 5),
            "high": round(float(price), 5),
        })

    def advance_until(self, df: pd.DataFrame, unix_arr: np.ndarray, target_closed_idx: int) -> None:
        if df.empty or len(unix_arr) == 0:
            return
        # Rolling-window safety (live MT5 copy_rates_from_pos shifts unix_arr[0] forward on new bars/syncs):
        # if the start timestamp of the backing DataFrame changed, positional indices shifted -> cleanly reset and replay.
        first_u = int(unix_arr[0])
        if self._first_bar_unix is not None and first_u != self._first_bar_unix:
            self.reset()
        self._first_bar_unix = first_u

        if target_closed_idx <= self.cursor:
            return

        r = self.swing_r
        hi = df["high"].to_numpy(dtype=float)
        lo = df["low"].to_numpy(dtype=float)
        cl = df["close"].to_numpy(dtype=float)
        atr_arr = df["atr"].to_numpy(dtype=float) if "atr" in df.columns else np.zeros(len(df), dtype=float)
        max_idx = min(int(target_closed_idx), len(df) - 1)

        for i in range(self.cursor + 1, max_idx + 1):
            t_open = int(unix_arr[i])
            t_close = t_open + self.bar_sec
            p = i - r

            is_sh = (
                p >= r
                and hi[p] >= float(np.max(hi[p - r : p + r + 1]))
                and hi[p] > float(np.max(hi[p - r : p]))
            )
            is_sl = (
                p >= r
                and lo[p] <= float(np.min(lo[p - r : p + r + 1]))
                and lo[p] < float(np.min(lo[p - r : p]))
            )

            if self.trend == 0:
                if is_sh and self.prot_hi is None:
                    self.prot_hi = float(hi[p])
                    self.prot_hi_idx = p
                    self.prot_hi_time = int(unix_arr[p])
                    self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                if is_sl and self.prot_lo is None:
                    self.prot_lo = float(lo[p])
                    self.prot_lo_idx = p
                    self.prot_lo_time = int(unix_arr[p])
                    self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")

                if self.prot_hi is not None and cl[i] > self.prot_hi:
                    self._close_prot_line("H", t_close, retire=True)
                    self._mark_break("mss_bull", "BOS", self.prot_hi, int(self.prot_hi_time or t_open), t_close)
                    s = max(0, self.prot_lo_idx if self.prot_lo_idx >= 0 else 0)
                    lo_rel = int(np.argmin(lo[s : i + 1]))
                    self.prot_lo_idx = s + lo_rel
                    self.prot_lo = float(lo[self.prot_lo_idx])
                    self.prot_lo_time = int(unix_arr[self.prot_lo_idx])
                    self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")
                    self.trend = 1
                elif self.prot_lo is not None and cl[i] < self.prot_lo:
                    self._close_prot_line("L", t_close, retire=True)
                    self._mark_break("mss_bear", "BOS", self.prot_lo, int(self.prot_lo_time or t_open), t_close)
                    s = max(0, self.prot_hi_idx if self.prot_hi_idx >= 0 else 0)
                    hi_rel = int(np.argmax(hi[s : i + 1]))
                    self.prot_hi_idx = s + hi_rel
                    self.prot_hi = float(hi[self.prot_hi_idx])
                    self.prot_hi_time = int(unix_arr[self.prot_hi_idx])
                    self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                    self.trend = -1
                continue

            # Resolve pending BOS / CHoCH break vs Multi-Candle Sweep
            if self.pending is not None:
                pend = self.pending
                wait_bars = 1 if pend.get("strong") else self.confirm_bars
                is_bull_b = pend["dir"] == 1
                if is_bull_b:
                    if hi[i] > pend["ext"]:
                        pend["ext"] = float(hi[i])
                        pend["ext_idx"] = i
                    if cl[i] <= pend["lvl"]:
                        sw_word = "HH Sweep" if pend["kind"] == "CHoCH" else "BOS Sweep"
                        if pend["kind"] == "CHoCH":
                            self._close_prot_line("H", t_close, retire=True)
                        else:
                            self._retire_cand_vis("H", t_close)
                        self._mark_break("liq_bsl", sw_word, pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                        if pend["kind"] == "CHoCH":
                            self.prot_hi = pend["ext"]
                            self.prot_hi_idx = pend["ext_idx"]
                            self.prot_hi_time = int(unix_arr[pend["ext_idx"]])
                            self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                        else:
                            # Tightening Protected LL to the pullback trough leading into this BOS Sweep enables Sweep -> CHoCH
                            s = max(0, pend["src_idx"] + 1)
                            if s <= pend["ext_idx"]:
                                lo_rel = int(np.argmin(lo[s : pend["ext_idx"] + 1]))
                                cand_prot_idx = s + lo_rel
                                cand_prot_lo = float(lo[cand_prot_idx])
                                if self.prot_lo is None or cand_prot_lo > self.prot_lo:
                                    self.prot_lo_idx = cand_prot_idx
                                    self.prot_lo = cand_prot_lo
                                    self.prot_lo_time = int(unix_arr[cand_prot_idx])
                                    self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")
                            self.cand_hi = pend["ext"]
                            self.cand_hi_idx = pend["ext_idx"]
                            self.cand_hi_pb = True
                            self._start_cand_vis("H", self.cand_hi, int(unix_arr[self.cand_hi_idx]), t_close)
                        self.pending = None
                        continue
                    if i - pend["start_idx"] >= wait_bars:
                        if pend["kind"] == "CHoCH":
                            self._close_prot_line("H", t_close, retire=True)
                            self._retire_cand_vis("L", t_close)
                            self._retire_cand_vis("H", t_close)
                            self._mark_break("mss_bull", "CHoCH", pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                            s = max(0, pend["src_idx"])
                            lo_rel = int(np.argmin(lo[s : i + 1]))
                            self.prot_lo_idx = s + lo_rel
                            self.prot_lo = float(lo[self.prot_lo_idx])
                            self.prot_lo_time = int(unix_arr[self.prot_lo_idx])
                            self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")
                            self.trend = 1
                            self.cand_lo = None
                            self.cand_lo_idx = -1
                            self.cand_lo_pb = False
                            self.cand_hi = None
                            self.cand_hi_idx = -1
                            self.cand_hi_pb = False
                        else:
                            self._retire_cand_vis("H", t_close)
                            self._mark_break("mss_bull", "BOS", pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                            s = max(0, pend["src_idx"] + 1)
                            lo_rel = int(np.argmin(lo[s : i + 1]))
                            self.prot_lo_idx = s + lo_rel
                            self.prot_lo = float(lo[self.prot_lo_idx])
                            self.prot_lo_time = int(unix_arr[self.prot_lo_idx])
                            self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")
                            self.cand_hi = None
                            self.cand_hi_idx = -1
                            self.cand_hi_pb = False
                        self.pending = None
                        continue
                else:
                    if lo[i] < pend["ext"]:
                        pend["ext"] = float(lo[i])
                        pend["ext_idx"] = i
                    if cl[i] >= pend["lvl"]:
                        sw_word = "LL Sweep" if pend["kind"] == "CHoCH" else "BOS Sweep"
                        if pend["kind"] == "CHoCH":
                            self._close_prot_line("L", t_close, retire=True)
                        else:
                            self._retire_cand_vis("L", t_close)
                        self._mark_break("liq_ssl", sw_word, pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                        if pend["kind"] == "CHoCH":
                            self.prot_lo = pend["ext"]
                            self.prot_lo_idx = pend["ext_idx"]
                            self.prot_lo_time = int(unix_arr[pend["ext_idx"]])
                            self._start_prot_line("L", self.prot_lo, self.prot_lo_time, t_close, "LL")
                        else:
                            # Tightening Protected HH to the pullback peak leading into this BOS Sweep enables Sweep -> CHoCH
                            s = max(0, pend["src_idx"] + 1)
                            if s <= pend["ext_idx"]:
                                hi_rel = int(np.argmax(hi[s : pend["ext_idx"] + 1]))
                                cand_prot_idx = s + hi_rel
                                cand_prot_hi = float(hi[cand_prot_idx])
                                if self.prot_hi is None or cand_prot_hi < self.prot_hi:
                                    self.prot_hi_idx = cand_prot_idx
                                    self.prot_hi = cand_prot_hi
                                    self.prot_hi_time = int(unix_arr[cand_prot_idx])
                                    self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                            self.cand_lo = pend["ext"]
                            self.cand_lo_idx = pend["ext_idx"]
                            self.cand_lo_pb = True
                            self._start_cand_vis("L", self.cand_lo, int(unix_arr[self.cand_lo_idx]), t_close)
                        self.pending = None
                        continue
                    if i - pend["start_idx"] >= wait_bars:
                        if pend["kind"] == "CHoCH":
                            self._close_prot_line("L", t_close, retire=True)
                            self._retire_cand_vis("H", t_close)
                            self._retire_cand_vis("L", t_close)
                            self._mark_break("mss_bear", "CHoCH", pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                            s = max(0, pend["src_idx"])
                            hi_rel = int(np.argmax(hi[s : i + 1]))
                            self.prot_hi_idx = s + hi_rel
                            self.prot_hi = float(hi[self.prot_hi_idx])
                            self.prot_hi_time = int(unix_arr[self.prot_hi_idx])
                            self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                            self.trend = -1
                            self.cand_hi = None
                            self.cand_hi_idx = -1
                            self.cand_hi_pb = False
                            self.cand_lo = None
                            self.cand_lo_idx = -1
                            self.cand_lo_pb = False
                        else:
                            self._retire_cand_vis("L", t_close)
                            self._mark_break("mss_bear", "BOS", pend["lvl"], int(unix_arr[pend["src_idx"]]), t_close)
                            s = max(0, pend["src_idx"] + 1)
                            hi_rel = int(np.argmax(hi[s : i + 1]))
                            self.prot_hi_idx = s + hi_rel
                            self.prot_hi = float(hi[self.prot_hi_idx])
                            self.prot_hi_time = int(unix_arr[self.prot_hi_idx])
                            self._start_prot_line("H", self.prot_hi, self.prot_hi_time, t_close, "HH")
                            self.cand_lo = None
                            self.cand_lo_idx = -1
                            self.cand_lo_pb = False
                        self.pending = None
                        continue

            if self.trend == 1:
                if self.prot_lo is not None and cl[i] < self.prot_lo and self.pending is None:
                    self.pending = self._start_pending("CHoCH", -1, self.prot_lo, self.prot_lo_idx, i, float(cl[i]), float(lo[i]), float(atr_arr[i]))
                    continue

                if self.cand_hi is not None and not self.cand_hi_pb:
                    if (self.cand_hi_idx + 1 <= i and float(np.min(lo[self.cand_hi_idx + 1 : i + 1])) < float(lo[self.cand_hi_idx])) or (is_sl and p > self.cand_hi_idx):
                        self.cand_hi_pb = True
                        self._start_cand_vis("H", self.cand_hi, int(unix_arr[self.cand_hi_idx]), t_close)

                if self.cand_hi is not None and self.cand_hi_pb and self.pending is None and cl[i] > self.cand_hi:
                    self.pending = self._start_pending("BOS", 1, self.cand_hi, self.cand_hi_idx, i, float(cl[i]), float(hi[i]), float(atr_arr[i]))
                    continue

                if is_sh and self.pending is None and (self.cand_hi is None or (not self.cand_hi_pb and hi[p] > self.cand_hi)):
                    self.cand_hi = float(hi[p])
                    self.cand_hi_idx = p
                    self.cand_hi_pb = (p + 1 <= i) and (float(np.min(lo[p + 1 : i + 1])) < float(lo[p]))
                    if self.cand_hi_pb:
                        self._start_cand_vis("H", self.cand_hi, int(unix_arr[p]), t_close)

            else:  # self.trend == -1 (BEAR)
                if self.prot_hi is not None and cl[i] > self.prot_hi and self.pending is None:
                    self.pending = self._start_pending("CHoCH", 1, self.prot_hi, self.prot_hi_idx, i, float(cl[i]), float(hi[i]), float(atr_arr[i]))
                    continue

                if self.cand_lo is not None and not self.cand_lo_pb:
                    if (self.cand_lo_idx + 1 <= i and float(np.max(hi[self.cand_lo_idx + 1 : i + 1])) > float(hi[self.cand_lo_idx])) or (is_sh and p > self.cand_lo_idx):
                        self.cand_lo_pb = True
                        self._start_cand_vis("L", self.cand_lo, int(unix_arr[self.cand_lo_idx]), t_close)

                if self.cand_lo is not None and self.cand_lo_pb and self.pending is None and cl[i] < self.cand_lo:
                    self.pending = self._start_pending("BOS", -1, self.cand_lo, self.cand_lo_idx, i, float(cl[i]), float(lo[i]), float(atr_arr[i]))
                    continue

                if is_sl and self.pending is None and (self.cand_lo is None or (not self.cand_lo_pb and lo[p] < self.cand_lo)):
                    self.cand_lo = float(lo[p])
                    self.cand_lo_idx = p
                    self.cand_lo_pb = (p + 1 <= i) and (float(np.max(hi[p + 1 : i + 1])) > float(hi[p]))
                    if self.cand_lo_pb:
                        self._start_cand_vis("L", self.cand_lo, int(unix_arr[p]), t_close)

        self.cursor = max_idx


class MultiTimeframeIctAnalysisStrategy:
    """4-Timeframe ICT Analysis: Bias TF + HTF & Main TF Structure (+ optional MSS TF Structure)."""

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS
    bias_tf: str = "D1"
    htf_tf: str = "H1"
    main_tf: str = "M5"
    mss_tf: str = ""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        raw_cfg = config if isinstance(config, dict) else {}
        self.cfg = build_config(raw_cfg)

        mode_name = str(raw_cfg.get("mode") or "").strip().lower()
        mode_preset = MANUAL_TRADE_MODES.get(mode_name, {})
        self.bias_tf: str = str(raw_cfg.get("bias_tf") or mode_preset.get("bias_tf") or "D1").strip().upper()
        self.htf_tf: str = str(raw_cfg.get("htf_tf") or mode_preset.get("htf_tf") or "H1").strip().upper()
        self.main_tf: str = str(raw_cfg.get("main_tf") or mode_preset.get("main_tf") or "M5").strip().upper()
        self.mss_tf: str = str(raw_cfg.get("mss_tf") or mode_preset.get("mss_tf") or "").strip().upper()

        self._tf_cache: Dict[str, Dict[str, Any]] = {}
        self._d1_helper = IctD1DailyBiasModel({"d1_swing_bars": self.cfg["d1_swing_bars"], "bias_tf": self.bias_tf})
        sw_bars = int(self.cfg["sweep_confirm_bars"])
        self._structs: Dict[str, CleanMarketStructure] = {
            self.htf_tf: CleanMarketStructure("", TF_SECONDS.get(self.htf_tf, 3600), self.cfg["h1_swing_bars"], confirm_bars=sw_bars, max_visuals=600),
            self.main_tf: CleanMarketStructure("", TF_SECONDS.get(self.main_tf, 300), self.cfg["ltf_swing_bars"], confirm_bars=sw_bars, max_visuals=3000),
        }
        if self.mss_tf and self.mss_tf not in self._structs:
            self._structs[self.mss_tf] = CleanMarketStructure(
                "", TF_SECONDS.get(self.mss_tf, 60), self.cfg["ltf_swing_bars"], confirm_bars=sw_bars, max_visuals=1200
            )
        self._last_sig_end_unix: int = -1

    def _reset_runtime_state(self) -> None:
        self._last_sig_end_unix = -1
        for st in self._structs.values():
            st.reset()

    def get_required_timeframes(self) -> List[str]:
        tfs: List[str] = []
        for tf_name in (self.bias_tf, self.htf_tf, self.main_tf, self.mss_tf or "M1"):
            if tf_name and tf_name not in tfs:
                tfs.append(tf_name)
        return tfs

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
        return self.compute_mtf_indicators(_infer_tf_name(raw_df), raw_df)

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

    def _ensure_seeded(self, tf_code: str) -> None:
        tracker = self._structs.get(tf_code)
        cached = self._tf_cache.get(tf_code)
        if tracker is not None and cached is not None and not cached["df"].empty:
            target_idx = max(0, len(cached["df"]) - 2) if len(cached["df"]) >= 2 else 0
            # Seed if visuals empty OR if rolling window shifted since last advance
            if not tracker.visuals or (
                len(cached["unix"]) > 0
                and tracker._first_bar_unix is not None
                and int(cached["unix"][0]) != tracker._first_bar_unix
            ):
                tracker.advance_until(cached["df"], cached["unix"], target_idx)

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
            sig_end_unix = sig_bar_u + TF_SECONDS.get(self.main_tf, 300)

        if sig_end_unix < self._last_sig_end_unix:
            self._reset_runtime_state()
        self._last_sig_end_unix = sig_end_unix

        for tf_code in list(self._structs.keys()):
            pack = self._get_tf_pack(tf_code, mtf_ctx, sig_end_unix)
            if pack is not None and int(pack["closed_idx"]) >= 0:
                self._structs[tf_code].advance_until(pack["df"], pack["unix"], int(pack["closed_idx"]))

        bias_state = mtf_ctx.get("_d1_bias") or {}
        bias = str(bias_state.get("bias") or "NEUTRAL")
        pdh = bias_state.get("prev_high", bias_state.get("pdh"))
        pdl = bias_state.get("prev_low", bias_state.get("pdl"))

        htf_s = self._structs[self.htf_tf]
        main_s = self._structs[self.main_tf]
        htf_tr = "BULL" if htf_s.trend == 1 else ("BEAR" if htf_s.trend == -1 else "INIT")
        main_tr = "BULL" if main_s.trend == 1 else ("BEAR" if main_s.trend == -1 else "INIT")

        ind: Dict[str, Any] = {}
        hi_lbl = str(bias_state.get("prev_high_label") or "PDH")
        lo_lbl = str(bias_state.get("prev_low_label") or "PDL")
        if pdh is not None:
            ind[hi_lbl] = round(float(pdh), 5)
        if pdl is not None:
            ind[lo_lbl] = round(float(pdl), 5)
        if htf_s.prot_hi is not None:
            ind[f"{self.htf_tf}_HH"] = round(float(htf_s.prot_hi), 5)
        if htf_s.prot_lo is not None:
            ind[f"{self.htf_tf}_LL"] = round(float(htf_s.prot_lo), 5)

        spread = max(0.0, float(ask) - float(bid))
        atr_val = float(sig_bar["atr"]) if "atr" in sig_bar.index and pd.notna(sig_bar["atr"]) else 0.0
        sp_pct = (spread / max(atr_val, 1e-6)) * 100.0 if atr_val > 0 else 0.0

        checks = [
            {"lbl": f"{self.bias_tf}_Bias", "ok": bias != "NEUTRAL", "val": bias},
            {"lbl": f"{self.htf_tf}_Str", "ok": htf_s.trend != 0, "val": htf_tr},
            {"lbl": f"{self.main_tf}_Str", "ok": main_s.trend != 0, "val": main_tr},
            {"lbl": "Spread", "ok": True, "val": f"{sp_pct:.1f}%"},
        ]

        return {
            "signal": "HOLD",
            "reason": f"{self.htf_tf}_{htf_tr}_{self.main_tf}_{main_tr}_STRUCTURE",
            "indicators": ind,
            "checks": checks,
        }

    def _collect_primitives(self, tf_code: str, view_df: pd.DataFrame) -> List[Dict[str, Any]]:
        tf_up = str(tf_code).upper()
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0
        if tf_up == self.bias_tf:
            return self._d1_helper.get_bias_visual_primitives(view_df, bias_tf=self.bias_tf)
        tracker = self._structs.get(tf_up)
        if tracker is None:
            return []
        self._ensure_seeded(tf_up)
        prims = [
            copy.deepcopy(v)
            for v in tracker.visuals
            if v["end_time"] is None or v["end_time"] >= min_t
        ]
        # On Main TF chart/pane, overlay HTF structure (`HTF HH`, `HTF LL`, `HTF BOS`, `HTF CHoCH`, ...)
        if tf_up == self.main_tf and self.htf_tf in self._structs:
            self._ensure_seeded(self.htf_tf)
            for v in self._structs[self.htf_tf].visuals:
                if v["end_time"] is None or v["end_time"] >= min_t:
                    hv = copy.deepcopy(v)
                    hv["label"] = f"HTF {hv['label']}"
                    prims.append(hv)
        return prims

    def get_mtf_visual_data(self, tf: str, view_df: pd.DataFrame) -> Dict[str, Any]:
        return {"series": [], "primitives": self._collect_primitives(str(tf).upper(), view_df)}

    def get_visual_data(self, view_df: pd.DataFrame, chart_start: int = 0, loop_start: int = 0) -> Dict[str, Any]:
        main_tf = _infer_tf_name(view_df)
        return {"series": [], "primitives": self._collect_primitives(main_tf, view_df)}

    def evaluate_latest(
        self,
        df: pd.DataFrame,
        bid: Optional[float] = None,
        ask: Optional[float] = None,
    ) -> Dict[str, Any]:
        return {"signal": "HOLD", "reason": "REQUIRES_MTF_D1_H1_M5_M1"}


MODEL_CLASS = MultiTimeframeIctAnalysisStrategy
