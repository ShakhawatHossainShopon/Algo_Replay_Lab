"""
ICT Multi-Timeframe Order Block + Liquidity Strategy (H1 -> M5 -> M1)
--------------------------------------------------------------------
Strictly causal, zero-lookahead 3-timeframe institutional execution model:
  1. H1 Context (`H1`):
     - Causally defines un-swept H1 Liquidity Pools (BSL / SSL fractal swings confirmed after R bars)
       and unmitigated H1 Order Blocks (last opposing candle before H1 BOS / displacement).
     - Waits until closed M5/M1 price hits an active H1 Order Block OR sweeps an H1 Liquidity level.
  2. M5 Core & M1 Confirmation (`M5` + `M1`):
     - Shifts focus cleanly once H1 POI is hit/swept.
     - On M1: detects 1st Market Structure Shift (MSS1) -> waits for a short retracement ->
       triggers on 2nd minor MSS (MSS2) confirming FVG or Order Block creation.
  3. Exact Stop-Loss & H1 Liquidity Target:
     - SL: placed cleanly below/above the created FVG/OB low/high and M5 reversal wick (`M5` lower/upper wick).
     - TP: targets the next active un-swept H1 Liquidity pool (BSL for BUY, SSL for SELL) meeting minimum R:R.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

MODEL_ID = "ict_mtf_ob_liquidity"
DISPLAY_NAME = "Dynamic Take Profit by Liquidity"
DESCRIPTION = (
    "3-Timeframe ICT model (H1/M5/M1): defines H1 Order Blocks & Liquidity (BSL/SSL), waits for H1 POI hit/sweep, "
    "observes M5 core, confirms M1 MSS -> Retrace -> 2nd MSS with FVG/OB, places SL at M5 wick/OB-FVG, "
    "and sets Dynamic Take Profit at next un-swept H1 Liquidity."
)

REQUIRED_TIMEFRAMES = ["H1", "M5", "M1"]
MTF_WARMUP_BARS = {"H1": 240, "M5": 160, "M1": 240}

DEFAULT_CONFIG: Dict[str, Any] = {
    "h1_swing_bars": 2,
    "h1_disp_atr_mult": 0.9,
    "m1_swing_bars": 2,
    "poi_expiry_minutes": 180,
    "m5_sl_lookback_bars": 4,
    "atr_period": 14,
    "min_rr_ratio": 1.5,
    "max_spread_to_sl_pct": 0.20,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        {"key": "h1_swing_bars", "label": "H1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal left/right bars to confirm H1 BSL/SSL liquidity."},
        {"key": "h1_disp_atr_mult", "label": "H1 Displacement ATRx", "type": "number", "step": 0.1, "min": 0.3, "default": 0.9, "help": "Minimum H1 candle body/ATR multiple to form an H1 Order Block."},
        {"key": "m1_swing_bars", "label": "M1 Swing Fractals", "type": "integer", "step": 1, "min": 1, "default": 2, "help": "Causal left/right bars on M1 to detect MSS 1."},
        {"key": "poi_expiry_minutes", "label": "POI Window (Min)", "type": "integer", "step": 15, "min": 30, "default": 180, "help": "Max minutes after hitting H1 OB/Liquidity to complete M1 MSS sequence."},
        {"key": "m5_sl_lookback_bars", "label": "M5 SL Wick Lookback", "type": "integer", "step": 1, "min": 2, "default": 4, "help": "Recent closed M5 bars inspected for OB/FVG and lower/upper wick SL."},
        {"key": "atr_period", "label": "ATR Period", "type": "integer", "step": 1, "min": 5, "default": 14, "help": "Wilder ATR period."},
        {"key": "min_rr_ratio", "label": "Min R:R (Next H1 Liq)", "type": "number", "step": 0.1, "min": 1.0, "default": 1.5, "help": "Minimum Risk-to-Reward when picking next dynamic H1 Liquidity target."},
        {"key": "max_spread_to_sl_pct", "label": "Max Spread / SL Ratio", "type": "number", "step": 0.01, "min": 0.01, "default": 0.20, "help": "Skip entry if live spread exceeds this ratio of SL distance."},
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


def _wilder_atr(df: pd.DataFrame, period: int) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / max(1, period), min_periods=max(1, period), adjust=False).mean()


def _infer_tf_name(df: pd.DataFrame) -> str:
    if len(df) < 3:
        return "M5"
    diffs = df["time"].diff().dropna().dt.total_seconds()
    med = float(diffs.median()) if len(diffs) else 300.0
    if med <= 90:
        return "M1"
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
    return "D1"


def _to_unix_arr(series: pd.Series) -> np.ndarray:
    return np.array([int((t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).timestamp()) for t in series], dtype=np.int64)


class IctMtfObLiquidityStrategy:
    """Causal 3-Timeframe (H1 -> M5 -> M1) ICT Order Block & Liquidity Engine."""

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = build_config(config)
        self._tf_cache: Dict[str, Dict[str, Any]] = {}
        self._reset_runtime_state()

    def _reset_runtime_state(self) -> None:
        self._last_sig_end_unix: int = -1
        self._h1_cursor: int = -1
        self._m1_cursor: int = -1

        self._h1_bsl: List[Dict[str, Any]] = []
        self._h1_ssl: List[Dict[str, Any]] = []
        self._h1_bull_obs: List[Dict[str, Any]] = []
        self._h1_bear_obs: List[Dict[str, Any]] = []
        self._h1_ob_visuals: List[Dict[str, Any]] = []
        self._h1_liq_visuals: List[Dict[str, Any]] = []

        self._m1_swing_hi: Optional[float] = None
        self._m1_swing_hi_time: Optional[int] = None
        self._m1_swing_lo: Optional[float] = None
        self._m1_swing_lo_time: Optional[int] = None
        self._m1_bull_fvgs: List[Dict[str, Any]] = []
        self._m1_bear_fvgs: List[Dict[str, Any]] = []
        self._m1_bull_obs: List[Dict[str, Any]] = []
        self._m1_bear_obs: List[Dict[str, Any]] = []
        self._m1_mss_visuals: List[Dict[str, Any]] = []
        self._m1_fvg_visuals: List[Dict[str, Any]] = []

        self._active_poi: Optional[Dict[str, Any]] = None
        self._last_entry_m1_idx: int = -1

    def get_required_timeframes(self) -> List[str]:
        return list(REQUIRED_TIMEFRAMES)

    def compute_mtf_indicators(self, tf: str, raw_df: pd.DataFrame) -> pd.DataFrame:
        out = raw_df.copy().reset_index(drop=True)
        out["atr"] = _wilder_atr(out, int(self.cfg["atr_period"]))
        tf_up = str(tf).upper()
        self._tf_cache[tf_up] = {
            "df": out,
            "unix": _to_unix_arr(out["time"]),
            "tf_sec": {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}.get(tf_up, 300),
        }
        return out

    def compute_indicators(self, raw_df: pd.DataFrame) -> pd.DataFrame:
        tf_name = _infer_tf_name(raw_df)
        return self.compute_mtf_indicators(tf_name, raw_df)

    def _advance_h1_until(self, h1_df: pd.DataFrame, target_closed_idx: int) -> None:
        if target_closed_idx <= self._h1_cursor:
            return
        r = max(1, int(self.cfg["h1_swing_bars"]))
        disp_mult = float(self.cfg["h1_disp_atr_mult"])

        hi = h1_df["high"].to_numpy(dtype=float)
        lo = h1_df["low"].to_numpy(dtype=float)
        op = h1_df["open"].to_numpy(dtype=float)
        cl = h1_df["close"].to_numpy(dtype=float)
        atr = h1_df["atr"].to_numpy(dtype=float)
        h1_u = self._tf_cache.get("H1", {}).get("unix")
        if h1_u is None or len(h1_u) != len(h1_df):
            h1_u = _to_unix_arr(h1_df["time"])

        start = self._h1_cursor + 1
        for i in range(start, target_closed_idx + 1):
            t_close = int(h1_u[i]) + 3600
            # 1. Confirm causal H1 fractal swings (BSL/SSL) once R right bars have closed
            p = i - r
            if p >= r:
                if hi[p] >= float(np.max(hi[p - r : p + r + 1])):
                    l_vis = {
                        "kind": "liq_bsl",
                        "label": "BSL",
                        "t1": int(h1_u[p]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": round(float(hi[p]), 5),
                        "high": round(float(hi[p]), 5),
                    }
                    self._h1_bsl.append({"price": float(hi[p]), "idx": p, "swept": False, "vis": l_vis})
                    self._h1_liq_visuals.append(l_vis)
                    if len(self._h1_bsl) > 30:
                        del self._h1_bsl[0]
                    if len(self._h1_liq_visuals) > 40:
                        del self._h1_liq_visuals[0]
                if lo[p] <= float(np.min(lo[p - r : p + r + 1])):
                    l_vis = {
                        "kind": "liq_ssl",
                        "label": "SSL",
                        "t1": int(h1_u[p]),
                        "confirm_time": t_close,
                        "end_time": None,
                        "low": round(float(lo[p]), 5),
                        "high": round(float(lo[p]), 5),
                    }
                    self._h1_ssl.append({"price": float(lo[p]), "idx": p, "swept": False, "vis": l_vis})
                    self._h1_liq_visuals.append(l_vis)
                    if len(self._h1_ssl) > 30:
                        del self._h1_ssl[0]
                    if len(self._h1_liq_visuals) > 40:
                        del self._h1_liq_visuals[0]

            # 2. Mark sweeps / mitigations on closed H1 bar i
            for pool in self._h1_bsl:
                if not pool["swept"] and hi[i] > pool["price"]:
                    pool["swept"] = True
                    if pool.get("vis") is not None:
                        pool["vis"]["end_time"] = int(h1_u[i])
            for pool in self._h1_ssl:
                if not pool["swept"] and lo[i] < pool["price"]:
                    pool["swept"] = True
                    if pool.get("vis") is not None:
                        pool["vis"]["end_time"] = int(h1_u[i])

            for ob in self._h1_bull_obs:
                if not ob["mitigated"] and cl[i] < ob["low"]:
                    ob["mitigated"] = True
                    if ob.get("vis") is not None:
                        ob["vis"]["end_time"] = int(h1_u[i])
            for ob in self._h1_bear_obs:
                if not ob["mitigated"] and cl[i] > ob["high"]:
                    ob["mitigated"] = True
                    if ob.get("vis") is not None:
                        ob["vis"]["end_time"] = int(h1_u[i])

            # 3. Detect fresh H1 Order Blocks from H1 BOS or displacement
            a_val = float(atr[i]) if not np.isnan(atr[i]) and atr[i] > 0 else 0.0
            body = abs(cl[i] - op[i])
            prev_hi = next((x["price"] for x in reversed(self._h1_bsl) if not x["swept"]), None)
            prev_lo = next((x["price"] for x in reversed(self._h1_ssl) if not x["swept"]), None)

            bull_bos = prev_hi is not None and cl[i] > prev_hi
            bear_bos = prev_lo is not None and cl[i] < prev_lo
            bull_disp = cl[i] > op[i] and ((a_val > 0 and body >= disp_mult * a_val) or bull_bos)
            bear_disp = cl[i] < op[i] and ((a_val > 0 and body >= disp_mult * a_val) or bear_bos)

            if bull_disp:
                for k in range(i - 1, max(-1, i - 6), -1):
                    if cl[k] < op[k]:
                        if not any(x["idx"] == k for x in self._h1_bull_obs):
                            vis = {
                                "kind": "bull_ob",
                                "label": "H1 +OB",
                                "t1": int(h1_u[k]),
                                "confirm_time": t_close,
                                "end_time": None,
                                "low": round(float(lo[k]), 5),
                                "high": round(float(hi[k]), 5),
                            }
                            self._h1_bull_obs.append({"low": float(lo[k]), "high": float(hi[k]), "idx": k, "mitigated": False, "vis": vis})
                            self._h1_ob_visuals.append(vis)
                            if len(self._h1_bull_obs) > 15:
                                del self._h1_bull_obs[0]
                            if len(self._h1_ob_visuals) > 45:
                                del self._h1_ob_visuals[0]
                        break
            if bear_disp:
                for k in range(i - 1, max(-1, i - 6), -1):
                    if cl[k] > op[k]:
                        if not any(x["idx"] == k for x in self._h1_bear_obs):
                            vis = {
                                "kind": "bear_ob",
                                "label": "H1 -OB",
                                "t1": int(h1_u[k]),
                                "confirm_time": t_close,
                                "end_time": None,
                                "low": round(float(lo[k]), 5),
                                "high": round(float(hi[k]), 5),
                            }
                            self._h1_bear_obs.append({"low": float(lo[k]), "high": float(hi[k]), "idx": k, "mitigated": False, "vis": vis})
                            self._h1_ob_visuals.append(vis)
                            if len(self._h1_bear_obs) > 15:
                                del self._h1_bear_obs[0]
                            if len(self._h1_ob_visuals) > 45:
                                del self._h1_ob_visuals[0]
                        break

        self._h1_cursor = target_closed_idx

    def _find_m5_sl_zone(
        self,
        direction: str,
        m5_df: Optional[pd.DataFrame],
        m5_closed_idx: int,
        poi: Dict[str, Any],
    ) -> Optional[float]:
        """Compute SL level below/above M5 OB/FVG and M5 reversal wick."""
        lookback = max(2, int(self.cfg["m5_sl_lookback_bars"]))
        if direction == "BUY":
            candidates: List[float] = []
            # M1 OB/FVG zone low formed during MSS sequence
            for z in poi.get("bull_zones", []):
                candidates.append(float(z["low"]))
            if m5_df is not None and m5_closed_idx >= 2:
                s0 = max(0, m5_closed_idx - lookback + 1)
                win_lo = m5_df["low"].iloc[s0 : m5_closed_idx + 1]
                if len(win_lo):
                    candidates.append(float(win_lo.min()))
                # Check M5 bullish FVG / M5 bullish OB inside reversal window
                for j in range(max(2, s0), m5_closed_idx + 1):
                    if float(m5_df["high"].iloc[j - 2]) < float(m5_df["low"].iloc[j]):
                        candidates.append(float(m5_df["high"].iloc[j - 2]))
                    if float(m5_df["close"].iloc[j]) > float(m5_df["open"].iloc[j]) and float(m5_df["close"].iloc[j - 1]) < float(m5_df["open"].iloc[j - 1]):
                        candidates.append(float(m5_df["low"].iloc[j - 1]))
            return min(candidates) if candidates else None
        else:
            candidates = []
            for z in poi.get("bear_zones", []):
                candidates.append(float(z["high"]))
            if m5_df is not None and m5_closed_idx >= 2:
                s0 = max(0, m5_closed_idx - lookback + 1)
                win_hi = m5_df["high"].iloc[s0 : m5_closed_idx + 1]
                if len(win_hi):
                    candidates.append(float(win_hi.max()))
                for j in range(max(2, s0), m5_closed_idx + 1):
                    if float(m5_df["low"].iloc[j - 2]) > float(m5_df["high"].iloc[j]):
                        candidates.append(float(m5_df["low"].iloc[j - 2]))
                    if float(m5_df["close"].iloc[j]) < float(m5_df["open"].iloc[j]) and float(m5_df["close"].iloc[j - 1]) > float(m5_df["open"].iloc[j - 1]):
                        candidates.append(float(m5_df["high"].iloc[j - 1]))
            return max(candidates) if candidates else None

    def _compute_tp(self, direction: str, entry: float, sl_dist: float) -> Optional[float]:
        """Dynamic Take-Profit: targets next un-swept H1 Liquidity pool."""
        return self._find_next_h1_tp(direction, entry, sl_dist)

    def _find_next_h1_tp(self, direction: str, entry: float, sl_dist: float) -> Optional[float]:
        """Target nearest next un-swept H1 Liquidity (BSL for BUY, SSL for SELL) meeting minimum R:R."""
        min_rr = float(self.cfg["min_rr_ratio"])
        if direction == "BUY":
            min_tp = entry + min_rr * sl_dist
            valid = [float(p["price"]) for p in self._h1_bsl if not p["swept"] and float(p["price"]) >= min_tp]
            if not valid:
                valid = [float(p["price"]) for p in self._h1_bsl if float(p["price"]) >= min_tp]
            return min(valid) if valid else round(min_tp, 6)
        else:
            max_tp = entry - min_rr * sl_dist
            valid = [float(p["price"]) for p in self._h1_ssl if not p["swept"] and float(p["price"]) <= max_tp]
            if not valid:
                valid = [float(p["price"]) for p in self._h1_ssl if float(p["price"]) <= max_tp]
            return max(valid) if valid else round(max_tp, 6)

    def _step_m1_bar(
        self,
        m1_df: pd.DataFrame,
        m1_unix: np.ndarray,
        idx: int,
    ) -> Optional[Dict[str, Any]]:
        """Process one closed M1 bar causally through the H1 -> M1 MSS1 -> Retrace -> MSS2 pipeline."""
        r = max(1, int(self.cfg["m1_swing_bars"]))
        expiry_sec = int(self.cfg["poi_expiry_minutes"]) * 60

        op = float(m1_df["open"].iloc[idx])
        hi = float(m1_df["high"].iloc[idx])
        lo = float(m1_df["low"].iloc[idx])
        cl = float(m1_df["close"].iloc[idx])
        t_unix = int(m1_unix[idx])

        # 1. Update causal M1 fractal swings
        p = idx - r
        if p >= r:
            w_hi = m1_df["high"].iloc[p - r : p + r + 1].to_numpy(dtype=float)
            w_lo = m1_df["low"].iloc[p - r : p + r + 1].to_numpy(dtype=float)
            if float(m1_df["high"].iloc[p]) >= float(np.max(w_hi)):
                self._m1_swing_hi = float(m1_df["high"].iloc[p])
                self._m1_swing_hi_time = int(m1_unix[p])
            if float(m1_df["low"].iloc[p]) <= float(np.min(w_lo)):
                self._m1_swing_lo = float(m1_df["low"].iloc[p])
                self._m1_swing_lo_time = int(m1_unix[p])

        # 2. Record causal M1 FVG / OB on bar idx
        bull_fvg = None
        bear_fvg = None
        bull_ob = None
        bear_ob = None
        if idx >= 2:
            h2 = float(m1_df["high"].iloc[idx - 2])
            l2 = float(m1_df["low"].iloc[idx - 2])
            if h2 < lo:
                bull_fvg = {"low": h2, "high": lo, "idx": idx, "t1": int(m1_unix[idx - 2]), "t3": t_unix}
                self._m1_bull_fvgs.append(bull_fvg)
                if len(self._m1_bull_fvgs) > 20:
                    del self._m1_bull_fvgs[0]
            if l2 > hi:
                bear_fvg = {"low": hi, "high": l2, "idx": idx, "t1": int(m1_unix[idx - 2]), "t3": t_unix}
                self._m1_bear_fvgs.append(bear_fvg)
                if len(self._m1_bear_fvgs) > 20:
                    del self._m1_bear_fvgs[0]

            prev_op = float(m1_df["open"].iloc[idx - 1])
            prev_cl = float(m1_df["close"].iloc[idx - 1])
            prev_lo = float(m1_df["low"].iloc[idx - 1])
            prev_hi = float(m1_df["high"].iloc[idx - 1])
            if cl > op and prev_cl < prev_op:
                bull_ob = {"low": prev_lo, "high": prev_hi, "idx": idx - 1}
                self._m1_bull_obs.append(bull_ob)
                if len(self._m1_bull_obs) > 20:
                    del self._m1_bull_obs[0]
            if cl < op and prev_cl > prev_op:
                bear_ob = {"low": prev_lo, "high": prev_hi, "idx": idx - 1}
                self._m1_bear_obs.append(bear_ob)
                if len(self._m1_bear_obs) > 20:
                    del self._m1_bear_obs[0]

        # 3. Check live H1 POI triggers (Liquidity Sweep OR Order Block Tap)
        buy_poi_reason = None
        buy_invalid = None
        for pool in reversed(self._h1_ssl):
            if not pool["swept"] and lo < pool["price"]:
                pool["swept"] = True
                buy_poi_reason = "H1_SSL_SWEEP"
                buy_invalid = lo
                break
        if buy_poi_reason is None:
            for ob in reversed(self._h1_bull_obs):
                if not ob["mitigated"] and lo <= ob["high"] and hi >= ob["low"]:
                    buy_poi_reason = "H1_BULL_OB_HIT"
                    buy_invalid = ob["low"]
                    break

        sell_poi_reason = None
        sell_invalid = None
        for pool in reversed(self._h1_bsl):
            if not pool["swept"] and hi > pool["price"]:
                pool["swept"] = True
                sell_poi_reason = "H1_BSL_SWEEP"
                sell_invalid = hi
                break
        if sell_poi_reason is None:
            for ob in reversed(self._h1_bear_obs):
                if not ob["mitigated"] and hi >= ob["low"] and lo <= ob["high"]:
                    sell_poi_reason = "H1_BEAR_OB_HIT"
                    sell_invalid = ob["high"]
                    break

        # Activate POI if idle or expired (or override if opposite H1 sweep hits cleanly)
        if self._active_poi is not None and t_unix > self._active_poi["expiry_unix"]:
            self._active_poi = None

        if buy_poi_reason and (self._active_poi is None or self._active_poi["direction"] != "BUY"):
            self._active_poi = {
                "direction": "BUY",
                "poi_reason": buy_poi_reason,
                "hit_idx": idx,
                "hit_unix": t_unix,
                "expiry_unix": t_unix + expiry_sec,
                "invalid_px": buy_invalid,
                "stage": "WAIT_MSS1",
                "mss1_hi": hi,
                "retrace_seen": False,
                "retrace_trigger": None,
                "bull_zones": [],
                "bear_zones": [],
                "has_fvg_or_ob": False,
            }
        elif sell_poi_reason and (self._active_poi is None or self._active_poi["direction"] != "SELL"):
            self._active_poi = {
                "direction": "SELL",
                "poi_reason": sell_poi_reason,
                "hit_idx": idx,
                "hit_unix": t_unix,
                "expiry_unix": t_unix + expiry_sec,
                "invalid_px": sell_invalid,
                "stage": "WAIT_MSS1",
                "mss1_lo": lo,
                "retrace_seen": False,
                "retrace_trigger": None,
                "bull_zones": [],
                "bear_zones": [],
                "has_fvg_or_ob": False,
            }

        poi = self._active_poi
        if poi is None:
            return None

        if bull_fvg is not None:
            poi["bull_zones"].append(bull_fvg)
            if poi["direction"] == "BUY":
                poi["has_fvg_or_ob"] = True
                self._m1_fvg_visuals.append({
                    "kind": "bull_fvg",
                    "label": "M1 +FVG",
                    "t1": int(bull_fvg["t1"]),
                    "confirm_time": int(bull_fvg["t3"]) + 60,
                    "end_time": int(bull_fvg["t3"]) + 2400,
                    "low": round(float(bull_fvg["low"]), 5),
                    "high": round(float(bull_fvg["high"]), 5),
                })
        if bull_ob is not None:
            poi["bull_zones"].append(bull_ob)
            if poi["direction"] == "BUY":
                poi["has_fvg_or_ob"] = True
        if bear_fvg is not None:
            poi["bear_zones"].append(bear_fvg)
            if poi["direction"] == "SELL":
                poi["has_fvg_or_ob"] = True
                self._m1_fvg_visuals.append({
                    "kind": "bear_fvg",
                    "label": "M1 -FVG",
                    "t1": int(bear_fvg["t1"]),
                    "confirm_time": int(bear_fvg["t3"]) + 60,
                    "end_time": int(bear_fvg["t3"]) + 2400,
                    "low": round(float(bear_fvg["low"]), 5),
                    "high": round(float(bear_fvg["high"]), 5),
                })
        if bear_ob is not None:
            poi["bear_zones"].append(bear_ob)
            if poi["direction"] == "SELL":
                poi["has_fvg_or_ob"] = True

        # 4. Progress M1 MSS1 -> Retrace -> 2nd MSS state machine
        if poi["direction"] == "BUY":
            if poi["stage"] == "WAIT_MSS1":
                if self._m1_swing_hi is not None and cl > self._m1_swing_hi:
                    self._m1_mss_visuals.append({
                        "kind": "mss_bull",
                        "label": "M1 MSS1",
                        "t1": int(self._m1_swing_hi_time or (t_unix - 180)),
                        "confirm_time": t_unix + 60,
                        "end_time": t_unix + 300,
                        "low": round(float(self._m1_swing_hi), 5),
                        "high": round(float(self._m1_swing_hi), 5),
                    })
                    poi["stage"] = "WAIT_RETRACE"
                    poi["mss1_hi"] = hi
                    poi["retrace_seen"] = False
                    poi["retrace_trigger"] = hi
                    poi["retrace_trig_time"] = t_unix
            elif poi["stage"] == "WAIT_RETRACE":
                prev_lo = float(m1_df["low"].iloc[idx - 1]) if idx >= 1 else lo
                if not poi["retrace_seen"]:
                    if hi > poi["mss1_hi"]:
                        poi["mss1_hi"] = hi
                    if cl < op or lo < prev_lo:
                        poi["retrace_seen"] = True
                        poi["retrace_trigger"] = hi
                        poi["retrace_trig_time"] = t_unix
                else:
                    # Wait for MSS2 close above last pullback high, confirming FVG or OB was created
                    trig = float(poi["retrace_trigger"] or hi)
                    if cl > op and cl > trig and poi["has_fvg_or_ob"]:
                        self._m1_mss_visuals.append({
                            "kind": "mss_bull",
                            "label": "M1 MSS2",
                            "t1": int(poi.get("retrace_trig_time") or (t_unix - 120)),
                            "confirm_time": t_unix + 60,
                            "end_time": t_unix + 300,
                            "low": round(trig, 5),
                            "high": round(trig, 5),
                        })
                        if idx > self._last_entry_m1_idx:
                            self._last_entry_m1_idx = idx
                            return {"direction": "BUY", "poi": dict(poi), "m1_idx": idx}
                    elif cl < op or hi < trig:
                        poi["retrace_trigger"] = hi
                        poi["retrace_trig_time"] = t_unix
        else:
            if poi["stage"] == "WAIT_MSS1":
                if self._m1_swing_lo is not None and cl < self._m1_swing_lo:
                    self._m1_mss_visuals.append({
                        "kind": "mss_bear",
                        "label": "M1 MSS1",
                        "t1": int(self._m1_swing_lo_time or (t_unix - 180)),
                        "confirm_time": t_unix + 60,
                        "end_time": t_unix + 300,
                        "low": round(float(self._m1_swing_lo), 5),
                        "high": round(float(self._m1_swing_lo), 5),
                    })
                    poi["stage"] = "WAIT_RETRACE"
                    poi["mss1_lo"] = lo
                    poi["retrace_seen"] = False
                    poi["retrace_trigger"] = lo
                    poi["retrace_trig_time"] = t_unix
            elif poi["stage"] == "WAIT_RETRACE":
                prev_hi = float(m1_df["high"].iloc[idx - 1]) if idx >= 1 else hi
                if not poi["retrace_seen"]:
                    if lo < poi["mss1_lo"]:
                        poi["mss1_lo"] = lo
                    if cl > op or hi > prev_hi:
                        poi["retrace_seen"] = True
                        poi["retrace_trigger"] = lo
                        poi["retrace_trig_time"] = t_unix
                else:
                    trig = float(poi["retrace_trigger"] or lo)
                    if cl < op and cl < trig and poi["has_fvg_or_ob"]:
                        self._m1_mss_visuals.append({
                            "kind": "mss_bear",
                            "label": "M1 MSS2",
                            "t1": int(poi.get("retrace_trig_time") or (t_unix - 120)),
                            "confirm_time": t_unix + 60,
                            "end_time": t_unix + 300,
                            "low": round(trig, 5),
                            "high": round(trig, 5),
                        })
                        if idx > self._last_entry_m1_idx:
                            self._last_entry_m1_idx = idx
                            return {"direction": "SELL", "poi": dict(poi), "m1_idx": idx}
                    elif cl > op or lo > trig:
                        poi["retrace_trigger"] = lo
                        poi["retrace_trig_time"] = t_unix

        return None

    def evaluate_mtf_bar(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        bid: float,
        ask: float,
    ) -> Dict[str, Any]:
        """Evaluate strictly closed H1 -> M5 -> M1 state up to `sig_bar` close."""
        meta = mtf_ctx.get("_meta") or {}
        sig_end_unix = int(meta.get("sig_end_unix") or 0)
        if sig_end_unix <= 0:
            sig_t = sig_bar["time"]
            sig_bar_u = int((sig_t.tz_localize("UTC") if sig_t.tzinfo is None else sig_t.tz_convert("UTC")).timestamp())
            sig_end_unix = sig_bar_u + 300

        if sig_end_unix < self._last_sig_end_unix:
            self._reset_runtime_state()
        self._last_sig_end_unix = sig_end_unix

        def _get_tf_pack(tf_code: str) -> Optional[Dict[str, Any]]:
            if tf_code in mtf_ctx:
                return mtf_ctx[tf_code]
            cached = self._tf_cache.get(tf_code)
            if cached is None:
                return None
            u = cached["unix"]
            t_sec = cached["tf_sec"]
            c_idx = int(np.searchsorted(u + t_sec, sig_end_unix, side="right")) - 1
            return {"df": cached["df"], "unix": u, "closed_idx": c_idx}

        h1_pack = _get_tf_pack("H1")
        m5_pack = _get_tf_pack("M5")
        m1_pack = _get_tf_pack("M1")

        if h1_pack is None or m1_pack is None:
            return {
                "signal": "HOLD",
                "reason": "MTF_DATA_REQUIRED",
                "checks": [{"lbl": "MTF", "ok": False, "val": "MISSING"}],
            }

        h1_closed = int(h1_pack["closed_idx"])
        if h1_closed >= 0:
            self._advance_h1_until(h1_pack["df"], h1_closed)

        m1_df = m1_pack["df"]
        m1_unix = m1_pack["unix"]
        m1_closed = int(m1_pack["closed_idx"])
        m5_df = m5_pack["df"] if m5_pack else None
        m5_closed = int(m5_pack["closed_idx"]) if m5_pack else -1

        entry_event: Optional[Dict[str, Any]] = None
        if m1_closed > self._m1_cursor:
            for idx in range(self._m1_cursor + 1, m1_closed + 1):
                ev = self._step_m1_bar(m1_df, m1_unix, idx)
                if ev is not None:
                    entry_event = ev
            self._m1_cursor = m1_closed

        next_bsl = next((float(p["price"]) for p in reversed(self._h1_bsl) if not p["swept"]), None)
        next_ssl = next((float(p["price"]) for p in reversed(self._h1_ssl) if not p["swept"]), None)
        atr_val = float(sig_bar["atr"]) if "atr" in sig_bar.index and pd.notna(sig_bar["atr"]) else 0.0
        m5_atr = float(m5_df["atr"].iloc[m5_closed]) if (m5_df is not None and m5_closed >= 0 and pd.notna(m5_df["atr"].iloc[m5_closed])) else atr_val

        poi = self._active_poi
        poi_hit = poi is not None
        mss1_ok = poi_hit and poi["stage"] == "WAIT_RETRACE"
        retrace_ok = mss1_ok and bool(poi.get("retrace_seen"))
        fvg_ob_ok = poi_hit and bool(poi.get("has_fvg_or_ob"))

        spread = max(0.0, float(ask) - float(bid))
        ref_sl = max(m5_atr, atr_val, 1e-6)
        sp_pct = (spread / ref_sl) * 100.0 if ref_sl > 0 else 0.0

        ind: Dict[str, Any] = {}
        if atr_val > 0:
            ind["atr"] = round(atr_val, 5)
        if next_bsl is not None:
            ind["H1_BSL"] = round(next_bsl, 5)
        if next_ssl is not None:
            ind["H1_SSL"] = round(next_ssl, 5)
        if poi_hit:
            ind["POI"] = poi["poi_reason"]

        checks = [
            {"lbl": "H1_POI", "ok": poi_hit, "val": poi["direction"] if poi_hit else "WAIT"},
            {"lbl": "M1_MSS1", "ok": mss1_ok, "val": "OK" if mss1_ok else "WAIT"},
            {"lbl": "Retrace", "ok": retrace_ok, "val": "OK" if retrace_ok else "WAIT"},
            {"lbl": "FVG/OB", "ok": fvg_ob_ok, "val": "OK" if fvg_ob_ok else "WAIT"},
        ]

        if entry_event is None:
            if not poi_hit:
                reason = "SCAN_H1_OB_LIQ"
            elif not mss1_ok:
                reason = f"{poi['poi_reason']}_WAIT_MSS1"
            elif not retrace_ok:
                reason = f"{poi['direction']}_WAIT_RETRACE"
            else:
                reason = f"{poi['direction']}_WAIT_MSS2"
            return {
                "signal": "HOLD",
                "reason": reason,
                "indicators": ind,
                "checks": checks + [{"lbl": "Spread", "ok": True, "val": f"{sp_pct:.1f}%"}],
            }

        direction = entry_event["direction"]
        ev_poi = entry_event["poi"]
        entry = float(ask) if direction == "BUY" else float(bid)

        sl_anchor = self._find_m5_sl_zone(direction, m5_df, m5_closed, ev_poi)
        if sl_anchor is None:
            return {
                "signal": "HOLD",
                "reason": "NO_M5_SL_ANCHOR",
                "indicators": ind,
                "checks": checks,
            }

        buf = max(spread * 1.2, (m5_atr or atr_val) * 0.08)
        sl = (sl_anchor - buf) if direction == "BUY" else (sl_anchor + buf)
        sl_dist = (entry - sl) if direction == "BUY" else (sl - entry)
        min_sl_dist = max(spread * 2.0, (m5_atr or atr_val) * 0.35)
        max_sl_dist = (m5_atr or atr_val or entry * 0.01) * 5.0

        if sl_dist <= min_sl_dist or sl_dist > max_sl_dist:
            return {
                "signal": "HOLD",
                "reason": "SL_OUT_OF_BOUNDS",
                "indicators": ind,
                "checks": checks,
            }

        max_sp = float(self.cfg["max_spread_to_sl_pct"])
        actual_sp_pct = (spread / sl_dist) * 100.0 if sl_dist > 0 else 999.9
        if (spread / sl_dist) > max_sp:
            return {
                "signal": "HOLD",
                "reason": f"SPREAD_TOO_HIGH ({actual_sp_pct:.1f}% > {max_sp * 100:.0f}%)",
                "spread_blocked": True,
                "indicators": ind,
                "checks": checks + [{"lbl": "Spread", "ok": False, "val": f"{actual_sp_pct:.1f}%"}],
            }

        tp = self._compute_tp(direction, entry, sl_dist)
        if tp is None or (direction == "BUY" and tp <= entry) or (direction == "SELL" and tp >= entry):
            fallback_rr = float(self.cfg.get("rr_ratio") or self.cfg.get("min_rr_ratio") or 1.5)
            tp = entry + fallback_rr * sl_dist if direction == "BUY" else entry - fallback_rr * sl_dist

        rr = abs(tp - entry) / sl_dist
        # Consume POI once a trade is executed cleanly
        self._active_poi = None

        ind["M5_WickSL"] = round(sl, 5)
        ind["H1_TP"] = round(tp, 5)
        checks.append({"lbl": "Spread", "ok": True, "val": f"{actual_sp_pct:.1f}%"})

        return {
            "signal": direction,
            "entry_price": round(entry, 6),
            "sl_price": round(sl, 6),
            "tp_price": round(tp, 6),
            "sl_dist": round(sl_dist, 6),
            "rr_ratio": round(rr, 2),
            "reason": f"{ev_poi['poi_reason']}_M1_MSS2_{direction}",
            "indicators": ind,
            "checks": checks,
        }

    def _extract_m5_fvgs(self, m5_df: Optional[pd.DataFrame], min_t: int) -> List[Dict[str, Any]]:
        """Extract causal M5 FVG rectangles (with mitigation stop time) for visual chart overlay."""
        if m5_df is None or len(m5_df) < 3:
            return []
        hi = m5_df["high"].to_numpy(dtype=float)
        lo = m5_df["low"].to_numpy(dtype=float)
        u = _to_unix_arr(m5_df["time"])
        fvgs: List[Dict[str, Any]] = []
        active: List[Dict[str, Any]] = []
        for i in range(2, len(m5_df)):
            t_cur = int(u[i])
            for z in active:
                if z["end_time"] is None:
                    if z["kind"] == "bull_fvg" and lo[i] <= z["low"]:
                        z["end_time"] = t_cur
                    elif z["kind"] == "bear_fvg" and hi[i] >= z["high"]:
                        z["end_time"] = t_cur
            if hi[i - 2] < lo[i]:
                gap = float(lo[i] - hi[i - 2])
                if gap > 0:
                    obj = {
                        "kind": "bull_fvg",
                        "label": "M5 +FVG",
                        "t1": int(u[i - 2]),
                        "confirm_time": t_cur + 300,
                        "end_time": None,
                        "low": round(float(hi[i - 2]), 5),
                        "high": round(float(lo[i]), 5),
                    }
                    fvgs.append(obj)
                    active.append(obj)
            elif lo[i - 2] > hi[i]:
                gap = float(lo[i - 2] - hi[i])
                if gap > 0:
                    obj = {
                        "kind": "bear_fvg",
                        "label": "M5 -FVG",
                        "t1": int(u[i - 2]),
                        "confirm_time": t_cur + 300,
                        "end_time": None,
                        "low": round(float(hi[i]), 5),
                        "high": round(float(lo[i - 2]), 5),
                    }
                    fvgs.append(obj)
                    active.append(obj)
        for z in fvgs:
            if z["end_time"] is None:
                z["end_time"] = z["confirm_time"] + 7200
        return [z for z in fvgs if z["end_time"] >= min_t][-90:]

    def get_mtf_visual_data(self, tf: str, view_df: pd.DataFrame) -> Dict[str, Any]:
        """Return crisp Order Block & Liquidity rectangles/rays for H1, M5 FVG, and M1 MSS/FVG."""
        tf_up = str(tf).upper()
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0

        if tf_up == "H1":
            h1_cached = self._tf_cache.get("H1")
            if not self._h1_ob_visuals and h1_cached is not None:
                self._advance_h1_until(h1_cached["df"], len(h1_cached["df"]) - 1)
            obs = [copy.deepcopy(v) for v in self._h1_ob_visuals if v["end_time"] is None or v["end_time"] >= min_t]
            liqs = [copy.deepcopy(v) for v in self._h1_liq_visuals if v["end_time"] is None or v["end_time"] >= min_t]
            return {"series": [], "primitives": obs + liqs}

        if tf_up == "M5":
            m5_fvgs = self._extract_m5_fvgs(view_df, min_t)
            mss = [copy.deepcopy(v) for v in self._m1_mss_visuals if (v["end_time"] or v["t1"]) >= min_t]
            m1_fvgs = [copy.deepcopy(v) for v in self._m1_fvg_visuals if (v["end_time"] or v["t1"]) >= min_t]
            return {"series": [], "primitives": m5_fvgs + m1_fvgs + mss}

        if tf_up == "M1":
            mss = [copy.deepcopy(v) for v in self._m1_mss_visuals if (v["end_time"] or v["t1"]) >= min_t]
            m1_fvgs = [copy.deepcopy(v) for v in self._m1_fvg_visuals if (v["end_time"] or v["t1"]) >= min_t]
            return {"series": [], "primitives": m1_fvgs + mss}

        return {"series": [], "primitives": []}

    def get_visual_data(self, view_df: pd.DataFrame, chart_start: int = 0, loop_start: int = 0) -> Dict[str, Any]:
        """Project H1 OB boxes + M5 FVG + M1 FVG + M1 MSS lines onto the Default (Big) chart."""
        h1_cached = self._tf_cache.get("H1")
        if not self._h1_ob_visuals and h1_cached is not None:
            self._advance_h1_until(h1_cached["df"], len(h1_cached["df"]) - 1)
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0
        h1_obs = [copy.deepcopy(v) for v in self._h1_ob_visuals if v["end_time"] is None or v["end_time"] >= min_t]
        m5_cached = self._tf_cache.get("M5")
        m5_fvgs = self._extract_m5_fvgs(m5_cached["df"] if m5_cached else view_df, min_t)
        m1_fvgs = [copy.deepcopy(v) for v in self._m1_fvg_visuals if (v["end_time"] or v["t1"]) >= min_t]
        mss = [copy.deepcopy(v) for v in self._m1_mss_visuals if (v["end_time"] or v["t1"]) >= min_t]
        return {"series": [], "primitives": h1_obs + m5_fvgs + m1_fvgs + mss}

    def evaluate_latest(
        self,
        df: pd.DataFrame,
        bid: Optional[float] = None,
        ask: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Fallback signal when called outside MTF loop (prompting user to run via MTF engine)."""
        return {"signal": "HOLD", "reason": "REQUIRES_MTF_H1_M5_M1"}


MODEL_CLASS = IctMtfObLiquidityStrategy
