"""
Universal Causal Entry Module (`entry_module`)
----------------------------------------------
100% exact zero-lookahead port of VPS `ManualTradeDeskEngine` POI_MSS entry logic:
  IDLE -> TOUCHED (watching mss_tf 5-bar/3-bar swing MSS)
       -> WAIT_FIBO (MSS confirmed -> FVG(k-2)/OB/Swing SL -> Dynamic 50% Fibo Retrace)
       -> FILLED @ exact 50% Fibo / INVALIDATED (SL hit before 50% Fibo)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np


def compute_mss_fibo_sl(
    op: np.ndarray,
    hi: np.ndarray,
    lo: np.ndarray,
    cl: np.ndarray,
    unix_arr: np.ndarray,
    is_buy: bool,
    src_idx: int,
    break_idx: int,
    mss_lvl: float,
    spread: float,
    point: float,
    min_stop_dist: float,
    digits: int,
) -> Dict[str, Any]:
    """Exact copy of ManualTradeDeskEngine._compute_mss_fibo_sl."""
    buf = max(float(spread) * 0.5, float(point) * 5.0, float(min_stop_dist) * 0.25)
    min_clear = max(float(min_stop_dist), float(point) * 2.0)
    bar_u = int(unix_arr[break_idx])
    mss_px = round(float(mss_lvl), digits)
    sl_price: Optional[float] = None
    sl_source: Optional[str] = None
    ob_cand: Optional[float] = None
    fvg_cand: Optional[float] = None
    ob_box: Optional[Dict[str, Any]] = None
    fvg_box: Optional[Dict[str, Any]] = None

    if is_buy:
        low_idx = src_idx + int(np.argmin(lo[src_idx : break_idx + 1]))
        has_fvg = any(k >= 2 and lo[k] > hi[k - 2] for k in range(max(2, src_idx), break_idx + 1))
        if has_fvg:
            ob_idx_b: Optional[int] = None
            for k in range(min(break_idx - 1, low_idx + 2), max(-1, low_idx - 4), -1):
                if k >= 0 and cl[k] < op[k]:
                    ob_idx_b = k
                    break
            if ob_idx_b is None:
                for k in range(break_idx - 1, max(-1, src_idx - 1), -1):
                    if k >= 0 and cl[k] < op[k]:
                        ob_idx_b = k
                        break
            if ob_idx_b is not None:
                c_ob = round(float(lo[ob_idx_b]) - buf, digits)
                if c_ob > 0:
                    ob_cand = c_ob
                    ob_box = {
                        "kind": "bull_ob",
                        "label": "OB+",
                        "t1": int(unix_arr[ob_idx_b]),
                        "low": round(float(lo[ob_idx_b]), digits),
                        "high": round(float(hi[ob_idx_b]), digits),
                    }
        fibo_extreme = max(mss_px, round(float(hi[break_idx]), digits))
        fibo_low = round(float(lo[low_idx]), digits)
        fibo_high = fibo_extreme
        fibo_50 = round((fibo_low + fibo_high) * 0.5, digits)
        fibo_t1 = int(unix_arr[low_idx])
        for k in range(break_idx, max(1, src_idx), -1):
            if k >= 2 and lo[k] > hi[k - 2]:
                c_fvg = round(float(lo[k - 2]) - buf, digits)
                fvg_box = {
                    "kind": "bull_fvg",
                    "label": "MSS FVG",
                    "t1": int(unix_arr[k - 2]),
                    "low": round(float(hi[k - 2]), digits),
                    "high": round(float(lo[k]), digits),
                }
                if 0 < c_fvg < (fibo_50 - min_clear):
                    fvg_cand = c_fvg
                    break
        if ob_cand is not None and ob_cand >= (fibo_50 - min_clear):
            ob_cand = None
        if fvg_cand is not None:
            sl_price, sl_source = fvg_cand, "FVG"
        elif ob_cand is not None:
            sl_price, sl_source = ob_cand, "OB"
        if sl_price is None:
            cand = round(float(lo[low_idx]) - buf, digits)
            if 0 < cand < (fibo_50 - min_clear):
                sl_price, sl_source = cand, "SWING"
        if sl_price is not None and 0 < sl_price < fibo_extreme:
            fibo_low = round(float(sl_price), digits)
            fibo_high = fibo_extreme
            fibo_50 = round((fibo_low + fibo_high) * 0.5, digits)
    else:
        high_idx = src_idx + int(np.argmax(hi[src_idx : break_idx + 1]))
        has_fvg = any(k >= 2 and hi[k] < lo[k - 2] for k in range(max(2, src_idx), break_idx + 1))
        if has_fvg:
            ob_idx_s: Optional[int] = None
            for k in range(min(break_idx - 1, high_idx + 2), max(-1, high_idx - 4), -1):
                if k >= 0 and cl[k] > op[k]:
                    ob_idx_s = k
                    break
            if ob_idx_s is None:
                for k in range(break_idx - 1, max(-1, src_idx - 1), -1):
                    if k >= 0 and cl[k] > op[k]:
                        ob_idx_s = k
                        break
            if ob_idx_s is not None:
                c_ob = round(float(hi[ob_idx_s]) + buf, digits)
                ob_cand = c_ob
                ob_box = {
                    "kind": "bear_ob",
                    "label": "OB-",
                    "t1": int(unix_arr[ob_idx_s]),
                    "low": round(float(lo[ob_idx_s]), digits),
                    "high": round(float(hi[ob_idx_s]), digits),
                }
        fibo_extreme = min(mss_px, round(float(lo[break_idx]), digits))
        fibo_high = round(float(hi[high_idx]), digits)
        fibo_low = fibo_extreme
        fibo_50 = round((fibo_low + fibo_high) * 0.5, digits)
        fibo_t1 = int(unix_arr[high_idx])
        for k in range(break_idx, max(1, src_idx), -1):
            if k >= 2 and hi[k] < lo[k - 2]:
                c_fvg = round(float(hi[k - 2]) + buf, digits)
                fvg_box = {
                    "kind": "bear_fvg",
                    "label": "MSS FVG",
                    "t1": int(unix_arr[k - 2]),
                    "low": round(float(hi[k]), digits),
                    "high": round(float(lo[k - 2]), digits),
                }
                if c_fvg > (fibo_50 + min_clear):
                    fvg_cand = c_fvg
                    break
        if ob_cand is not None and ob_cand <= (fibo_50 + min_clear):
            ob_cand = None
        if fvg_cand is not None:
            sl_price, sl_source = fvg_cand, "FVG"
        elif ob_cand is not None:
            sl_price, sl_source = ob_cand, "OB"
        if sl_price is None:
            cand = round(float(hi[high_idx]) + buf, digits)
            if cand > (fibo_50 + min_clear):
                sl_price, sl_source = cand, "SWING"
        if sl_price is not None and sl_price > fibo_extreme:
            fibo_high = round(float(sl_price), digits)
            fibo_low = fibo_extreme
            fibo_50 = round((fibo_low + fibo_high) * 0.5, digits)

    return {
        "mss_level": mss_px,
        "mss_src_unix": int(unix_arr[src_idx]),
        "mss_confirmed_unix": bar_u,
        "sl_price": sl_price,
        "sl_source": sl_source,
        "has_fvg": has_fvg,
        "fibo_low": fibo_low,
        "fibo_high": fibo_high,
        "fibo_50": fibo_50,
        "fibo_t1": fibo_t1,
        "fibo_t2": bar_u,
        "ob_box": ob_box,
        "fvg_box": fvg_box,
    }


def scan_mss_after_poi(
    op_all: np.ndarray,
    hi_all: np.ndarray,
    lo_all: np.ndarray,
    cl_all: np.ndarray,
    unix_all: np.ndarray,
    max_closed_idx: int,
    direction: str,
    touched_bar_unix: int,
    spread: float,
    point: float,
    min_stop_dist: float,
    digits: int,
    window_bars: int = 80,
    poi_price: Optional[float] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[float, int]]]:
    """
    True ICT MSS detector on `mss_tf`:
      - For SELL (pullback UP into EMA POI): finds the causal Higher High (`HH`) of the
        push into/around the POI, and watches the **last confirmed Higher Low (`HL`)
        strictly before that `HH`**. Body-close below that `HL` = True ICT Bearish MSS.
      - For BUY (pullback DOWN into EMA POI): finds the causal Lower Low (`LL`) of the
        drop into/around the POI, and watches the **last confirmed Lower High (`LH`)
        strictly before that `LL`**. Body-close above that `LH` = True ICT Bullish MSS.
    """
    if max_closed_idx < 6 or len(unix_all) <= max_closed_idx:
        return None, None

    win_start = max(0, max_closed_idx - max(30, int(window_bars)))
    win_end = max_closed_idx + 1
    op = op_all[win_start:win_end]
    hi = hi_all[win_start:win_end]
    lo = lo_all[win_start:win_end]
    cl = cl_all[win_start:win_end]
    unix_arr = unix_all[win_start:win_end]
    n = len(unix_arr)
    if n < 7:
        return None, None

    touch_pos = int(np.searchsorted(unix_arr, int(touched_bar_unix), side="left"))
    if touch_pos >= n:
        return None, None

    tr = np.maximum(
        hi[1:] - lo[1:],
        np.maximum(np.abs(hi[1:] - cl[:-1]), np.abs(lo[1:] - cl[:-1])),
    )
    atr_arr = np.empty(n, dtype=float)
    atr_arr[0] = float(hi[0] - lo[0])
    for k in range(1, n):
        s_k = max(0, k - 14)
        atr_arr[k] = float(np.mean(tr[s_k:k])) if k > s_k else float(hi[k] - lo[k])

    is_buy = str(direction).upper() == "BUY"
    sh3_all: List[Tuple[float, int]] = []
    sl3_all: List[Tuple[float, int]] = []
    sh2_all: List[Tuple[float, int]] = []
    sl2_all: List[Tuple[float, int]] = []

    for k in range(2, min(6, n)):
        p2 = k - 2
        if p2 >= 2:
            if hi[p2] >= float(np.max(hi[p2 - 2 : p2])) and hi[p2] > float(np.max(hi[p2 + 1 : p2 + 3])):
                sh2_all.append((float(hi[p2]), p2))
            if lo[p2] <= float(np.min(lo[p2 - 2 : p2])) and lo[p2] < float(np.min(lo[p2 + 1 : p2 + 3])):
                sl2_all.append((float(lo[p2]), p2))

    ext_start = max(0, touch_pos - 6)

    def _get_protected_mss(cur_i: int) -> Optional[Tuple[float, int]]:
        atr_i = float(atr_arr[cur_i])
        min_leg = 0.8 * atr_i if atr_i > 0 else 0.0
        if is_buy:
            ll_idx = ext_start + int(np.argmin(lo[ext_start : cur_i + 1]))
            ll_px = float(lo[ll_idx])
            for px, idx in reversed(sh3_all):
                if idx < ll_idx and (px - ll_px) >= min_leg:
                    return (px, idx)
            for px, idx in reversed(sh2_all):
                if idx < ll_idx and (px - ll_px) >= min_leg:
                    return (px, idx)
            return None
        else:
            hh_idx = ext_start + int(np.argmax(hi[ext_start : cur_i + 1]))
            hh_px = float(hi[hh_idx])
            for px, idx in reversed(sl3_all):
                if idx < hh_idx and (hh_px - px) >= min_leg:
                    return (px, idx)
            for px, idx in reversed(sl2_all):
                if idx < hh_idx and (hh_px - px) >= min_leg:
                    return (px, idx)
            return None

    for i in range(6, n):
        p3 = i - 3
        if hi[p3] >= float(np.max(hi[p3 - 3 : p3])) and hi[p3] > float(np.max(hi[p3 + 1 : p3 + 4])):
            sh3_all.append((float(hi[p3]), p3))
        if lo[p3] <= float(np.min(lo[p3 - 3 : p3])) and lo[p3] < float(np.min(lo[p3 + 1 : p3 + 4])):
            sl3_all.append((float(lo[p3]), p3))

        p2 = i - 2
        if p2 >= 2:
            if hi[p2] >= float(np.max(hi[p2 - 2 : p2])) and hi[p2] > float(np.max(hi[p2 + 1 : p2 + 3])):
                sh2_all.append((float(hi[p2]), p2))
            if lo[p2] <= float(np.min(lo[p2 - 2 : p2])) and lo[p2] < float(np.min(lo[p2 + 1 : p2 + 3])):
                sl2_all.append((float(lo[p2]), p2))

        if i < touch_pos:
            continue

        c_px = float(cl[i])
        prot = _get_protected_mss(i)
        if prot is not None:
            if is_buy and c_px > prot[0]:
                res = compute_mss_fibo_sl(
                    op=op, hi=hi, lo=lo, cl=cl, unix_arr=unix_arr,
                    is_buy=True, src_idx=prot[1], break_idx=i,
                    mss_lvl=float(prot[0]), spread=spread, point=point,
                    min_stop_dist=min_stop_dist, digits=digits,
                )
                res["mss_confirmed_idx"] = win_start + i
                return res, (round(float(prot[0]), digits), int(unix_arr[prot[1]]))
            if (not is_buy) and c_px < prot[0]:
                res = compute_mss_fibo_sl(
                    op=op, hi=hi, lo=lo, cl=cl, unix_arr=unix_arr,
                    is_buy=False, src_idx=prot[1], break_idx=i,
                    mss_lvl=float(prot[0]), spread=spread, point=point,
                    min_stop_dist=min_stop_dist, digits=digits,
                )
                res["mss_confirmed_idx"] = win_start + i
                return res, (round(float(prot[0]), digits), int(unix_arr[prot[1]]))

    watch = _get_protected_mss(n - 1)
    if watch is not None:
        return None, (round(float(watch[0]), digits), int(unix_arr[watch[1]]))
    return None, None


class EntryModuleStateMachine:
    """
    Stateful causal 1:1 VPS POI_MSS entry engine:
      IDLE -> TOUCHED (watching mss_tf MSS) -> WAIT_FIBO (dynamic 50% Fibo retrace) -> FILLED / INVALIDATED
    """

    def __init__(self, mss_tf: str = "M1", mss_tf_sec: int = 60, max_wait_mss_bars: int = 30, max_wait_fibo_bars: int = 35) -> None:
        self.mss_tf = str(mss_tf).upper()
        self.mss_tf_sec = max(60, int(mss_tf_sec))
        self.max_wait_mss_bars = max(3, int(max_wait_mss_bars))
        self.max_wait_fibo_bars = max(3, int(max_wait_fibo_bars))
        self.reset()

    def reset(self) -> None:
        self.status: str = "IDLE"
        self.direction: str = ""
        self.poi_label: str = "POI"
        self.poi_price: Optional[float] = None
        self.touched_bar_unix: int = 0
        self.watch_mss_level: Optional[float] = None
        self.watch_mss_src_unix: Optional[int] = None
        self.mss_state: Optional[Dict[str, Any]] = None
        self._last_fibo_checked_idx: int = -1
        self._active_fibo_vis: Optional[Dict[str, Any]] = None
        self._active_zone_vis: Optional[Dict[str, Any]] = None
        self._active_sl_vis: Optional[Dict[str, Any]] = None
        self._active_box_vis: List[Dict[str, Any]] = []
        self.last_event: Optional[str] = None
        self.visuals: List[Dict[str, Any]] = []

    def _cap_active_visuals(self, end_u: int) -> None:
        eu = int(end_u)
        for v in (self._active_fibo_vis, self._active_zone_vis, self._active_sl_vis):
            if v is not None:
                v["end_time"] = max(eu, int(v.get("t1") or eu) + self.mss_tf_sec)
        self._active_fibo_vis = None
        self._active_zone_vis = None
        self._active_sl_vis = None
        for b in self._active_box_vis:
            b["end_time"] = max(eu, int(b.get("t1") or eu) + self.mss_tf_sec)
        self._active_box_vis = []

    def cancel(self, cur_time_unix: int, reason: str = "TREND_FLIP") -> None:
        if self.status != "IDLE":
            self._cap_active_visuals(cur_time_unix)
            self.status = "IDLE"
            self.direction = ""
            self.poi_label = "POI"
            self.poi_price = None
            self.watch_mss_level = None
            self.watch_mss_src_unix = None
            self.mss_state = None
            self._last_fibo_checked_idx = -1
            self.last_event = reason

    def arm_touch(
        self,
        direction: str,
        touched_bar_unix: int,
        poi_price: Optional[float] = None,
        poi_label: str = "POI",
        force_rearm: bool = False,
    ) -> bool:
        """Arm POI touch. Preserves active TOUCHED / WAIT_FIBO in same direction unless `force_rearm=True`."""
        new_dir = str(direction).upper()
        if (not force_rearm) and self.status in ("TOUCHED", "WAIT_FIBO") and self.direction == new_dir:
            if self.status == "TOUCHED" and poi_price is not None:
                self.poi_price = float(poi_price)
            return False
        if self.status != "IDLE":
            self._cap_active_visuals(touched_bar_unix)
        self.status = "TOUCHED"
        self.direction = new_dir
        self.poi_label = str(poi_label or "POI")
        self.poi_price = float(poi_price) if poi_price is not None else None
        self.touched_bar_unix = int(touched_bar_unix)
        self.watch_mss_level = None
        self.watch_mss_src_unix = None
        self.mss_state = None
        self._last_fibo_checked_idx = -1
        self.last_event = "POI_TOUCHED"
        return True

    def get_live_state(self, rr_ratio: float = 2.0, digits: int = 5) -> Dict[str, Any]:
        """VPS-style live trigger state for Live Tracking price lines & Strategy tab."""
        st = self.mss_state or {}
        fibo_50 = st.get("fibo_50")
        sl_px = st.get("sl_price")
        est_tp = None
        if fibo_50 is not None and sl_px is not None:
            is_buy = self.direction == "BUY"
            dist = (float(fibo_50) - float(sl_px)) if is_buy else (float(sl_px) - float(fibo_50))
            if dist > 0 and rr_ratio > 0:
                est_tp = round(float(fibo_50) + dist * rr_ratio if is_buy else float(fibo_50) - dist * rr_ratio, digits)
        return {
            "status": self.status,
            "direction": self.direction,
            "poi_label": self.poi_label,
            "mss_tf": self.mss_tf,
            "poi_price": round(float(self.poi_price), digits) if self.poi_price is not None else None,
            "touched_bar_unix": self.touched_bar_unix or None,
            "watch_mss_level": round(float(self.watch_mss_level), digits) if self.watch_mss_level is not None else None,
            "watch_mss_src_unix": self.watch_mss_src_unix,
            "mss_level": st.get("mss_level"),
            "mss_confirmed_unix": st.get("mss_confirmed_unix"),
            "fibo_low": st.get("fibo_low"),
            "fibo_high": st.get("fibo_high"),
            "fibo_50": fibo_50,
            "sl_price": sl_px,
            "sl_source": st.get("sl_source"),
            "est_tp": est_tp,
            "rr_ratio": rr_ratio,
            "last_event": self.last_event,
        }

    def step(
        self,
        op_all: np.ndarray,
        hi_all: np.ndarray,
        lo_all: np.ndarray,
        cl_all: np.ndarray,
        mss_unix: np.ndarray,
        max_closed_idx: int,
        cur_time_unix: int,
        bid: float,
        ask: float,
        spread: float,
        point: float = 0.01,
        digits: int = 5,
    ) -> Optional[Dict[str, Any]]:
        """Advance causal entry_module state; returns entry dict when 50% Fibo retraces."""
        self.last_event = None
        if self.status == "IDLE" or max_closed_idx < 6 or len(mss_unix) <= max_closed_idx:
            return None

        is_buy = self.direction == "BUY"
        min_stop = max(point * 10.0, spread * 1.2)

        if self.status == "TOUCHED":
            if (cur_time_unix - self.touched_bar_unix) > self.max_wait_mss_bars * self.mss_tf_sec:
                self.status = "IDLE"
                self.watch_mss_level = None
                self.watch_mss_src_unix = None
                self.last_event = "MSS_EXPIRED"
                return None

            det, watch = scan_mss_after_poi(
                op_all=op_all,
                hi_all=hi_all,
                lo_all=lo_all,
                cl_all=cl_all,
                unix_all=mss_unix,
                max_closed_idx=max_closed_idx,
                direction=self.direction,
                touched_bar_unix=self.touched_bar_unix,
                spread=spread,
                point=point,
                min_stop_dist=min_stop,
                digits=digits,
                poi_price=self.poi_price,
            )
            if watch is not None:
                self.watch_mss_level, self.watch_mss_src_unix = watch

            if det is not None and det.get("sl_price") is not None and det.get("fibo_50") is not None:
                self.status = "WAIT_FIBO"
                self.mss_state = det
                self.last_event = "MSS_CONFIRMED"
                self._last_fibo_checked_idx = int(det.get("mss_confirmed_idx", max_closed_idx))
                conf_t = int(det["mss_confirmed_unix"]) + self.mss_tf_sec

                self.visuals.append({
                    "kind": "mss_bull" if is_buy else "mss_bear",
                    "label": f"MSS {self.direction}",
                    "t1": int(det["mss_src_unix"]),
                    "confirm_time": conf_t,
                    "end_time": conf_t,
                    "low": float(det["mss_level"]),
                    "high": float(det["mss_level"]),
                })
                zone_vis = {
                    "kind": "fibo_zone",
                    "label": "Fibo 0-100%",
                    "t1": int(det["fibo_t1"]),
                    "confirm_time": conf_t,
                    "end_time": None,
                    "low": float(det["fibo_low"]),
                    "high": float(det["fibo_high"]),
                }
                fibo_vis = {
                    "kind": "fibo_50",
                    "label": f"50% Fibo ({det['sl_source']})",
                    "t1": int(det["mss_confirmed_unix"]),
                    "confirm_time": conf_t,
                    "end_time": None,
                    "low": float(det["fibo_50"]),
                    "high": float(det["fibo_50"]),
                }
                sl_vis = {
                    "kind": "fibo_sl",
                    "label": f"SL ({det['sl_source']})",
                    "t1": int(det["mss_confirmed_unix"]),
                    "confirm_time": conf_t,
                    "end_time": None,
                    "low": float(det["sl_price"]),
                    "high": float(det["sl_price"]),
                }
                self.visuals.extend([zone_vis, fibo_vis, sl_vis])
                self._active_zone_vis = zone_vis
                self._active_fibo_vis = fibo_vis
                self._active_sl_vis = sl_vis
                self._active_box_vis = []

                if det.get("fvg_box"):
                    fb = dict(det["fvg_box"])
                    fb["confirm_time"] = conf_t
                    fb["end_time"] = None
                    self.visuals.append(fb)
                    self._active_box_vis.append(fb)
                if det.get("ob_box"):
                    ob = dict(det["ob_box"])
                    ob["confirm_time"] = conf_t
                    ob["end_time"] = None
                    self.visuals.append(ob)
                    self._active_box_vis.append(ob)
                if len(self.visuals) > 350:
                    del self.visuals[:-350]
                # Exact VPS parity (manual_trade_engine.py:3358): wait subsequent bars for 50% retrace
                return None

        if self.status == "WAIT_FIBO" and self.mss_state is not None:
            st = self.mss_state
            conf_u = int(st["mss_confirmed_unix"])
            if (cur_time_unix - conf_u) > self.max_wait_fibo_bars * self.mss_tf_sec:
                self._cap_active_visuals(cur_time_unix)
                self.status = "IDLE"
                self.mss_state = None
                self.last_event = "FIBO_EXPIRED"
                return None

            sl_px = float(st["sl_price"])
            fibo_50 = float(st["fibo_50"])
            ext_px = float(st["fibo_high"] if is_buy else st["fibo_low"])
            buf_w = max(float(spread) * 0.5, float(point) * 5.0, float(min_stop) * 0.25)
            min_clr_w = max(float(min_stop), float(point) * 2.0)

            start_k = max(self._last_fibo_checked_idx + 1, 2)
            for k in range(start_k, max_closed_idx + 1):
                bar_u = int(mss_unix[k])
                if bar_u <= conf_u:
                    continue

                # 1. Dynamic Fibo Shift on post-MSS HH/LL & newer FVG (k-2) SL
                if is_buy and float(hi_all[k]) > ext_px:
                    ext_px = round(float(hi_all[k]), digits)
                elif (not is_buy) and float(lo_all[k]) < ext_px:
                    ext_px = round(float(lo_all[k]), digits)

                prov_50 = round((sl_px + ext_px) * 0.5, digits)
                if k >= 2:
                    if is_buy and float(lo_all[k]) > float(hi_all[k - 2]):
                        cand = round(float(lo_all[k - 2]) - buf_w, digits)
                        if 0 < cand < (prov_50 - min_clr_w):
                            sl_px = cand
                            st["sl_source"] = "FVG"
                    elif (not is_buy) and float(hi_all[k]) < float(lo_all[k - 2]):
                        cand = round(float(hi_all[k - 2]) + buf_w, digits)
                        if cand > (prov_50 + min_clr_w):
                            sl_px = cand
                            st["sl_source"] = "FVG"

                if (is_buy and sl_px < ext_px) or ((not is_buy) and sl_px > ext_px):
                    st["sl_price"] = sl_px
                    st["fibo_low"] = round(sl_px if is_buy else ext_px, digits)
                    st["fibo_high"] = round(ext_px if is_buy else sl_px, digits)
                    fibo_50 = round((st["fibo_low"] + st["fibo_high"]) * 0.5, digits)
                    st["fibo_50"] = fibo_50
                    if self._active_zone_vis is not None:
                        self._active_zone_vis["low"] = st["fibo_low"]
                        self._active_zone_vis["high"] = st["fibo_high"]
                    if self._active_fibo_vis is not None:
                        self._active_fibo_vis["low"] = fibo_50
                        self._active_fibo_vis["high"] = fibo_50
                        self._active_fibo_vis["label"] = f"50% Fibo ({st['sl_source']})"
                    if self._active_sl_vis is not None:
                        self._active_sl_vis["low"] = sl_px
                        self._active_sl_vis["high"] = sl_px
                        self._active_sl_vis["label"] = f"SL ({st['sl_source']})"

                # 2. Invalidation: SL hit before 50% Fibo retrace
                if (is_buy and float(lo_all[k]) <= sl_px) or ((not is_buy) and (float(hi_all[k]) + spread) >= sl_px):
                    self._cap_active_visuals(bar_u + self.mss_tf_sec)
                    self.status = "IDLE"
                    self.mss_state = None
                    self.last_event = "FIBO_INVALIDATED"
                    return None

                # 3. 50% Fibo Retrace Fill right AT exact `fibo_50` price!
                hit_on_bar = (
                    (is_buy and (float(lo_all[k]) + spread) <= fibo_50)
                    or ((not is_buy) and float(hi_all[k]) >= fibo_50)
                )
                if hit_on_bar:
                    if is_buy:
                        open_ask = float(op_all[k]) + spread
                        fill_px = round(min(fibo_50, open_ask) if open_ask < fibo_50 else fibo_50, digits)
                    else:
                        open_bid = float(op_all[k])
                        fill_px = round(max(fibo_50, open_bid) if open_bid > fibo_50 else fibo_50, digits)
                    sl_dist = abs(fill_px - sl_px)
                    if sl_dist <= 0 or (is_buy and fill_px <= sl_px) or ((not is_buy) and fill_px >= sl_px):
                        self._cap_active_visuals(bar_u + self.mss_tf_sec)
                        self.status = "IDLE"
                        self.mss_state = None
                        self.last_event = "FIBO_INVALIDATED"
                        return None
                    self._cap_active_visuals(bar_u + self.mss_tf_sec)
                    res = {
                        "direction": self.direction,
                        "entry_price": fill_px,
                        "sl_price": round(sl_px, digits),
                        "sl_dist": round(sl_dist, digits),
                        "sl_source": st.get("sl_source") or "FVG",
                        "fibo_50": fibo_50,
                        "mss_level": st.get("mss_level"),
                        "fill_bar_unix": bar_u,
                    }
                    self.status = "IDLE"
                    self.mss_state = None
                    self.last_event = "FIBO_FILLED"
                    return res

            self._last_fibo_checked_idx = max_closed_idx

            # Check live tick right at cur_time_unix
            if (is_buy and bid > 0 and bid <= sl_px) or ((not is_buy) and ask > 0 and ask >= sl_px):
                self._cap_active_visuals(cur_time_unix)
                self.status = "IDLE"
                self.mss_state = None
                self.last_event = "FIBO_INVALIDATED"
                return None

            if (is_buy and ask > 0 and ask <= fibo_50) or ((not is_buy) and bid > 0 and bid >= fibo_50):
                fill_px = round(float(ask) if is_buy else float(bid), digits)
                sl_dist = abs(fill_px - sl_px)
                if sl_dist <= 0:
                    self._cap_active_visuals(cur_time_unix)
                    self.status = "IDLE"
                    self.mss_state = None
                    return None
                self._cap_active_visuals(cur_time_unix)
                res = {
                    "direction": self.direction,
                    "entry_price": fill_px,
                    "sl_price": round(sl_px, digits),
                    "sl_dist": round(sl_dist, digits),
                    "sl_source": st.get("sl_source") or "FVG",
                    "fibo_50": fibo_50,
                    "mss_level": st.get("mss_level"),
                    "fill_bar_unix": cur_time_unix,
                }
                self.status = "IDLE"
                self.mss_state = None
                self.last_event = "FIBO_FILLED"
                return res

        return None
