"""
Market Structure and Liquidity Marking
--------------------------------------
Saved approved baseline combining `MarketStructure` (`D1 Bias` + `H1`/`M5` BOS/CHoCH/HH/LL)
with trend-aligned Valid Swing + Strong-Displacement FVG liquidity marking (`M5 LQ` / `M5 LQ Swept`
on M5, `H1 LQ` / `H1 LQ Swept` on H1) across the latest 2 `LL`–`HH` legs.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from quant.indicators.market_structure import (
    CONFIG_SCHEMA as _BASE_CONFIG_SCHEMA,
    DEFAULT_CONFIG as _BASE_DEFAULT_CONFIG,
    MTF_WARMUP_BARS,
    REQUIRED_TIMEFRAMES,
    TF_SECONDS,
    CleanMarketStructure,
    MultiTimeframeIctAnalysisStrategy,
    _to_unix_arr,
)

MODEL_ID = "market_structure_liquidity_marking"
DISPLAY_NAME = "Market Structure and Liquidity Marking"
DESCRIPTION = (
    "Approved baseline: MarketStructure (without Sweep clutter) + Trend-Aligned "
    "H1 & M5 Pure Liquidity and LQ Swept marking across latest 2 HH–LL legs."
)

DEFAULT_CONFIG: Dict[str, Any] = {
    **_BASE_DEFAULT_CONFIG,
    "rr_ratio": 2.0,
    "h1_lq_swing_bars": 1,
    "m5_lq_swing_bars": 2,
    "fvg_min_atr_mult": 0.2,
    "swing_min_atr_mult": 0.75,
}

CONFIG_SCHEMA: Dict[str, Any] = {
    "fields": [
        *[f for f in _BASE_CONFIG_SCHEMA["fields"] if f["key"] != "rr_ratio"],
        {
            "key": "rr_ratio",
            "label": "Risk-to-Reward (1:R)",
            "type": "number",
            "step": 0.25,
            "min": 1.0,
            "max": 5.0,
            "default": 2.0,
            "help": "Risk-to-Reward target multiplier (2.0 = 1:2 R:R).",
        },
        {
            "key": "h1_lq_swing_bars",
            "label": "H1 Liquidity Swing Bars",
            "type": "integer",
            "step": 1,
            "min": 1,
            "max": 3,
            "default": 1,
            "help": "Left/right H1 bars for causal H1 swing liquidities.",
        },
        {
            "key": "m5_lq_swing_bars",
            "label": "M5 Liquidity Swing Bars",
            "type": "integer",
            "step": 1,
            "min": 1,
            "max": 4,
            "default": 2,
            "help": "Left/right M5 bars for causal M5 swing liquidities.",
        },
        {
            "key": "fvg_min_atr_mult",
            "label": "Min FVG Size (x Bar Range)",
            "type": "number",
            "step": 0.05,
            "min": 0.1,
            "max": 2.0,
            "default": 0.2,
            "help": "Minimum displacement FVG gap relative to recent bar range.",
        },
        {
            "key": "swing_min_atr_mult",
            "label": "Valid Swing Prominence (x Range)",
            "type": "number",
            "step": 0.1,
            "min": 0.0,
            "max": 2.5,
            "default": 0.75,
            "help": "Minimum bounce distance away from pivot so micro-chop pivots are skipped.",
        },
    ]
}


def build_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if v is not None and k in cfg:
                cfg[k] = int(v) if isinstance(cfg[k], int) and not isinstance(cfg[k], bool) else float(v)
    return cfg


class _CurrentLegLiquidityTracker:
    """
    Marks trend-aligned pure liquidities inside the latest 2 `LL`–`HH` legs:
      - Uptrend (`+1`): Valid Swing Lows + Strong Bullish FVG edges (`liq_ssl`).
      - Downtrend (`-1`): Valid Swing Highs + Strong Bearish FVG edges (`liq_bsl`).
    """

    def __init__(
        self,
        prefix: str,
        bar_sec: int,
        swing_r: int = 2,
        fvg_min_atr: float = 0.2,
        swing_min_prom: float = 0.75,
        merge_mult: float = 0.0,
        skip_border_dups: bool = False,
    ) -> None:
        self.prefix = str(prefix)
        self.bar_sec = int(bar_sec)
        self.swing_r = max(1, int(swing_r))
        self.fvg_min_atr = max(0.0, float(fvg_min_atr))
        self.swing_min_prom = max(0.0, float(swing_min_prom))
        self.merge_mult = max(0.0, float(merge_mult))
        self.skip_border_dups = bool(skip_border_dups)
        self.reset()

    def reset(self) -> None:
        self.cursor: int = -1
        self._first_bar_unix: Optional[int] = None
        self.leg_key: Optional[Tuple[int, Optional[int], Optional[int]]] = None
        self.recent_leg_starts: List[int] = []
        self.seen_tags: set[Tuple[str, int, int]] = set()
        self.active_pools: List[Dict[str, Any]] = []
        self.visuals: List[Dict[str, Any]] = []

    def _push_vis(self, vis: Dict[str, Any]) -> Dict[str, Any]:
        self.visuals.append(vis)
        if len(self.visuals) > 2500:
            del self.visuals[0]
        return vis

    def _current_leg_bounds(
        self,
        struct: CleanMarketStructure,
        hi: np.ndarray,
        lo: np.ndarray,
        unix_arr: np.ndarray,
        max_idx: int,
    ) -> Optional[Tuple[float, float, int]]:
        if struct.trend == 1:
            t_start = struct.prot_lo_time
            lo_b = struct.prot_lo
            hi_b = struct.cand_hi if struct.cand_hi is not None else struct.prot_hi
            if t_start is not None:
                s_idx = int(np.searchsorted(unix_arr, int(t_start), side="left"))
                if s_idx <= max_idx:
                    run_hi = float(np.max(hi[s_idx : max_idx + 1]))
                    hi_b = max(float(hi_b), run_hi) if hi_b is not None else run_hi
        elif struct.trend == -1:
            t_start = struct.prot_hi_time
            hi_b = struct.prot_hi
            lo_b = struct.cand_lo if struct.cand_lo is not None else struct.prot_lo
            if t_start is not None:
                s_idx = int(np.searchsorted(unix_arr, int(t_start), side="left"))
                if s_idx <= max_idx:
                    run_lo = float(np.min(lo[s_idx : max_idx + 1]))
                    lo_b = min(float(lo_b), run_lo) if lo_b is not None else run_lo
        else:
            return None
        if lo_b is None or hi_b is None or t_start is None or hi_b <= lo_b:
            return None
        return float(lo_b), float(hi_b), int(t_start)

    def _mark_swept(self, pool: Dict[str, Any], sweep_time: int) -> None:
        pool["swept"] = True
        vis = pool["vis"]
        vis["end_time"] = int(sweep_time)
        vis["label"] = f"{self.prefix} LQ Swept"

    def mark_live_sweeps(
        self,
        bar_hi: float,
        bar_lo: float,
        bar_cl: float,
        sig_end_unix: int,
    ) -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        for pool in self.active_pools:
            if pool["swept"]:
                continue
            hit = (pool["side"] == "BSL" and bar_hi > pool["price"]) or (
                pool["side"] == "SSL" and bar_lo < pool["price"]
            )
            if hit:
                self._mark_swept(pool, sig_end_unix)
                is_rej = (pool["side"] == "SSL" and bar_cl >= pool["price"]) or (
                    pool["side"] == "BSL" and bar_cl <= pool["price"]
                )
                events.append({
                    "direction": "BUY" if pool["side"] == "SSL" else "SELL",
                    "source": f"{self.prefix}_LQ",
                    "level": float(pool["price"]),
                    "t_level": int(pool["t1"]),
                    "sweep_ext": float(bar_lo if pool["side"] == "SSL" else bar_hi),
                    "grab_unix": int(sig_end_unix) - 300,
                    "confirm_unix": int(sig_end_unix),
                    "wick_rejected": is_rej,
                })
        self.active_pools = [p for p in self.active_pools if not p["swept"]]
        return events

    def _add_pool(
        self,
        side: str,
        price: float,
        t1: int,
        confirm_time: int,
        kind_tag: str,
        local_rng: float,
        border_levels: Tuple[Optional[float], ...],
    ) -> None:
        px = round(float(price), 5)
        tag = (kind_tag, int(t1), round(px * 100))
        if tag in self.seen_tags:
            return
        if self.skip_border_dups and local_rng > 0:
            tol_border = local_rng * 0.15
            for bl in border_levels:
                if bl is not None and abs(px - float(bl)) <= tol_border:
                    self.seen_tags.add(tag)
                    return
        dup_tol = max(1e-5, px * 1e-5, local_rng * self.merge_mult)
        for p in self.active_pools:
            if p["side"] == side and abs(p["price"] - px) <= dup_tol:
                self.seen_tags.add(tag)
                return
        self.seen_tags.add(tag)
        vis = self._push_vis({
            "kind": "liq_ssl" if side == "SSL" else "liq_bsl",
            "label": f"{self.prefix} LQ",
            "t1": int(t1),
            "confirm_time": int(confirm_time),
            "end_time": None,
            "low": px,
            "high": px,
        })
        self.active_pools.append({
            "side": side,
            "price": float(px),
            "t1": int(t1),
            "confirm_time": int(confirm_time),
            "swept": False,
            "vis": vis,
        })

    def _process_bar(
        self,
        i: int,
        op: np.ndarray,
        hi: np.ndarray,
        lo: np.ndarray,
        cl: np.ndarray,
        unix_arr: np.ndarray,
        leg_lo: float,
        leg_hi: float,
        leg_start_t: int,
        is_uptrend: bool,
        border_levels: Tuple[Optional[float], ...],
        emit_events: bool = True,
    ) -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        t_open = int(unix_arr[i])
        t_close = t_open + self.bar_sec

        for pool in self.active_pools:
            if pool["swept"]:
                continue
            if t_open <= pool["t1"] or t_close <= pool["confirm_time"]:
                continue
            hit = (pool["side"] == "BSL" and hi[i] > pool["price"]) or (
                pool["side"] == "SSL" and lo[i] < pool["price"]
            )
            if hit:
                self._mark_swept(pool, t_close)
                if emit_events:
                    is_rej = (pool["side"] == "SSL" and cl[i] >= pool["price"]) or (
                        pool["side"] == "BSL" and cl[i] <= pool["price"]
                    )
                    events.append({
                        "direction": "BUY" if pool["side"] == "SSL" else "SELL",
                        "source": f"{self.prefix}_LQ",
                        "level": float(pool["price"]),
                        "t_level": int(pool["t1"]),
                        "sweep_ext": float(lo[i] if pool["side"] == "SSL" else hi[i]),
                        "grab_unix": t_open,
                        "confirm_unix": t_close,
                        "wick_rejected": is_rej,
                    })
        self.active_pools = [p for p in self.active_pools if not p["swept"]]

        w_lo = max(0, i - 14)
        local_rng = float(np.median(hi[w_lo : i + 1] - lo[w_lo : i + 1])) if i >= w_lo else 0.0
        min_prom = local_rng * self.swing_min_prom
        min_gap = local_rng * max(0.20, self.fvg_min_atr)

        r = self.swing_r
        p = i - r
        if p >= r:
            t_piv = int(unix_arr[p])
            if t_piv > leg_start_t:
                is_sl = lo[p] <= float(np.min(lo[p - r : p + r + 1])) and lo[p] < float(np.min(lo[p - r : p]))
                prom_ok_sl = (min(float(np.max(hi[p - r : p + 1])), float(np.max(hi[p : i + 1]))) - lo[p]) >= min_prom
                if is_sl and prom_ok_sl and (leg_lo < lo[p] < leg_hi):
                    self._add_pool("SSL", float(lo[p]), t_piv, t_close, "SW_SSL", local_rng, border_levels)
                is_sh = hi[p] >= float(np.max(hi[p - r : p + r + 1])) and hi[p] > float(np.max(hi[p - r : p]))
                prom_ok_sh = (hi[p] - max(float(np.min(lo[p - r : p + 1])), float(np.min(lo[p : i + 1])))) >= min_prom
                if is_sh and prom_ok_sh and (leg_lo < hi[p] < leg_hi):
                    self._add_pool("BSL", float(hi[p]), t_piv, t_close, "SW_BSL", local_rng, border_levels)

        if i >= 2 and int(unix_arr[i - 2]) >= leg_start_t:
            mid_body = abs(float(cl[i - 1] - op[i - 1]))
            if mid_body >= local_rng * 0.95:
                if cl[i - 1] > op[i - 1]:
                    gap = float(lo[i] - hi[i - 2])
                    if gap >= min_gap:
                        for px_cand, t_cand, tag in ((float(lo[i]), int(unix_arr[i]), "FVG_TOP"), (float(hi[i - 2]), int(unix_arr[i - 2]), "FVG_BOT")):
                            if leg_lo < px_cand < leg_hi:
                                self._add_pool("SSL", px_cand, t_cand, t_close, tag, local_rng, border_levels)
                elif cl[i - 1] < op[i - 1]:
                    gap = float(lo[i - 2] - hi[i])
                    if gap >= min_gap:
                        for px_cand, t_cand, tag in ((float(hi[i]), int(unix_arr[i]), "FVG_BOT"), (float(lo[i - 2]), int(unix_arr[i - 2]), "FVG_TOP")):
                            if leg_lo < px_cand < leg_hi:
                                self._add_pool("BSL", px_cand, t_cand, t_close, tag, local_rng, border_levels)
        return events

    def advance_until(
        self,
        df: pd.DataFrame,
        unix_arr: np.ndarray,
        target_closed_idx: int,
        struct: CleanMarketStructure,
    ) -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        if target_closed_idx < 0 or df.empty or len(unix_arr) == 0:
            return events

        # Rolling-window safety for live MT5 sliding bar arrays
        first_u = int(unix_arr[0])
        if self._first_bar_unix is not None and first_u != self._first_bar_unix:
            self.reset()
        self._first_bar_unix = first_u

        op = df["open"].to_numpy(dtype=float)
        hi = df["high"].to_numpy(dtype=float)
        lo = df["low"].to_numpy(dtype=float)
        cl = df["close"].to_numpy(dtype=float)
        max_idx = min(int(target_closed_idx), len(df) - 1)
        if max_idx <= self.cursor:
            return events

        key = (int(struct.trend), struct.prot_lo_time, struct.prot_hi_time)
        bounds = self._current_leg_bounds(struct, hi, lo, unix_arr, max_idx)
        is_up = struct.trend == 1
        want_side = "SSL" if is_up else "BSL"
        borders = (struct.prot_lo, struct.prot_hi, struct.cand_hi, struct.cand_lo)

        if self.leg_key != key:
            prev_trend = self.leg_key[0] if self.leg_key is not None else 0
            if bounds is not None:
                if prev_trend != int(struct.trend):
                    self.recent_leg_starts = [bounds[2]]
                elif not self.recent_leg_starts or self.recent_leg_starts[-1] != bounds[2]:
                    self.recent_leg_starts = (self.recent_leg_starts + [bounds[2]])[-2:]
            else:
                self.recent_leg_starts = []

            oldest_kept_t = self.recent_leg_starts[0] if self.recent_leg_starts else None
            close_t = int(unix_arr[max_idx]) + self.bar_sec
            kept_pools: List[Dict[str, Any]] = []
            for pool in self.active_pools:
                if pool["swept"]:
                    continue
                if (
                    oldest_kept_t is not None
                    and prev_trend == int(struct.trend)
                    and pool["side"] in ("BSL", "SSL")
                    and pool["t1"] >= oldest_kept_t
                ):
                    kept_pools.append(pool)
                elif pool["vis"].get("end_time") is None:
                    pool["vis"]["end_time"] = close_t
            self.active_pools = kept_pools
            self.leg_key = key

            if bounds is not None:
                leg_lo, leg_hi, leg_start_t = bounds
                start_bar = max(2, int(np.searchsorted(unix_arr, leg_start_t, side="left")) + 1)
                for j in range(start_bar, max_idx + 1):
                    events.extend(
                        self._process_bar(j, op, hi, lo, cl, unix_arr, leg_lo, leg_hi, leg_start_t, is_up, borders, emit_events=(j > self.cursor))
                    )
            self.cursor = max_idx
            return events

        if bounds is not None:
            leg_lo, leg_hi, leg_start_t = bounds
            for i in range(max(2, self.cursor + 1), max_idx + 1):
                events.extend(self._process_bar(i, op, hi, lo, cl, unix_arr, leg_lo, leg_hi, leg_start_t, is_up, borders))

        self.cursor = max_idx
        return events


class MarketStructureLiquidityMarkingStrategy(MultiTimeframeIctAnalysisStrategy):
    """
    Saved baseline: `Market Structure and Liquidity Marking` (`H1 LQ` on H1, `M5 LQ` on M5 by default;
    parameterized for Swing `MN1/D1/H1/M15`, Intraday `W1/H4/M15/M3`, and Scalp `D1/H1/M5/M1`).
    """

    REQUIRED_TIMEFRAMES = REQUIRED_TIMEFRAMES
    MTF_WARMUP_BARS = MTF_WARMUP_BARS
    MERGE_LQ_MULT = 0.0
    SKIP_BORDER_DUPS = False

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        raw_cfg = config if isinstance(config, dict) else {}
        self._idm_cfg = build_config(raw_cfg)
        super().__init__(raw_cfg)
        self.cfg = self._idm_cfg
        fvg_mult = float(self.cfg["fvg_min_atr_mult"])
        sw_prom = float(self.cfg["swing_min_atr_mult"])

        htf_prefix = str(raw_cfg.get("htf_liq_prefix") or self.htf_tf)
        main_prefix = str(raw_cfg.get("main_liq_prefix") or self.main_tf)
        htf_sec = TF_SECONDS.get(self.htf_tf, 3600)
        main_sec = TF_SECONDS.get(self.main_tf, 300)

        self._htf_liq = _CurrentLegLiquidityTracker(
            htf_prefix, htf_sec, int(self.cfg["h1_lq_swing_bars"]), fvg_mult, sw_prom, self.MERGE_LQ_MULT, self.SKIP_BORDER_DUPS
        )
        self._main_liq = _CurrentLegLiquidityTracker(
            main_prefix, main_sec, int(self.cfg["m5_lq_swing_bars"]), fvg_mult, sw_prom, self.MERGE_LQ_MULT, self.SKIP_BORDER_DUPS
        )
        # Backwards-compatible aliases used by ICT Core IDM & existing callers
        self._h1_liq = self._htf_liq
        self._m5_liq = self._main_liq

    def _reset_runtime_state(self) -> None:
        super()._reset_runtime_state()
        if hasattr(self, "_htf_liq"):
            self._htf_liq.reset()
        if hasattr(self, "_main_liq"):
            self._main_liq.reset()

    def _step_liquidity_trackers(
        self,
        sig_bar: Any,
        mtf_ctx: Dict[str, Any],
        sig_end_unix: int,
    ) -> List[Dict[str, Any]]:
        htf_pack = self._get_tf_pack(self.htf_tf, mtf_ctx, sig_end_unix)
        main_pack = self._get_tf_pack(self.main_tf, mtf_ctx, sig_end_unix)

        bar_hi = float(sig_bar["high"])
        bar_lo = float(sig_bar["low"])
        bar_cl = float(sig_bar["close"])

        sweep_events: List[Dict[str, Any]] = []
        sweep_events.extend(self._htf_liq.mark_live_sweeps(bar_hi, bar_lo, bar_cl, sig_end_unix))
        sweep_events.extend(self._main_liq.mark_live_sweeps(bar_hi, bar_lo, bar_cl, sig_end_unix))

        if htf_pack is not None and int(htf_pack["closed_idx"]) >= 0 and self.htf_tf in self._structs:
            sweep_events.extend(
                self._htf_liq.advance_until(htf_pack["df"], htf_pack["unix"], int(htf_pack["closed_idx"]), self._structs[self.htf_tf])
            )
        if main_pack is not None and int(main_pack["closed_idx"]) >= 0 and self.main_tf in self._structs:
            sweep_events.extend(
                self._main_liq.advance_until(main_pack["df"], main_pack["unix"], int(main_pack["closed_idx"]), self._structs[self.main_tf])
            )

        sweep_events.extend(self._htf_liq.mark_live_sweeps(bar_hi, bar_lo, bar_cl, sig_end_unix))
        sweep_events.extend(self._main_liq.mark_live_sweeps(bar_hi, bar_lo, bar_cl, sig_end_unix))
        return sweep_events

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
        self._step_liquidity_trackers(sig_bar, mtf_ctx, sig_end_unix)

        checks = list(base_res.get("checks") or [])
        checks.append({
            "lbl": "LQ",
            "ok": bool(self._htf_liq.active_pools or self._main_liq.active_pools),
            "val": f"{self.htf_tf}:{len(self._htf_liq.active_pools)} {self.main_tf}:{len(self._main_liq.active_pools)}",
        })
        base_res["checks"] = checks
        return base_res

    def _collect_primitives(self, tf_code: str, view_df: pd.DataFrame) -> List[Dict[str, Any]]:
        tf_up = str(tf_code).upper()
        prims = [
            p for p in super()._collect_primitives(tf_up, view_df)
            if "Sweep" not in str(p.get("label") or "")
        ]
        view_times = _to_unix_arr(view_df["time"])
        min_t = int(view_times[0]) if len(view_times) else 0

        if tf_up == self.htf_tf:
            for v in self._htf_liq.visuals:
                if v["end_time"] is None or v["end_time"] >= min_t:
                    prims.append(copy.deepcopy(v))
        elif tf_up == self.main_tf:
            for v in self._main_liq.visuals:
                if v["end_time"] is None or v["end_time"] >= min_t:
                    prims.append(copy.deepcopy(v))
        return prims


MODEL_CLASS = MarketStructureLiquidityMarkingStrategy
