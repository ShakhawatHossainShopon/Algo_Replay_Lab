"""
Zero-Lookahead Multi-Timeframe (MTF) Helpers
--------------------------------------------
Shared by `backtest_engine` and `visual_backtest_engine` to support:
  1. Multi-timeframe chart visualization (Big Default TF + Small Synced MTF Panes).
  2. Future MTF strategies (e.g., ICT HTF Bias / FVG / OB + LTF Entry) via optional:
       - `REQUIRED_TIMEFRAMES = [...]` or `strategy.get_required_timeframes()`
       - `strategy.compute_mtf_indicators(tf, raw_df)`
       - `strategy.evaluate_mtf_bar(sig_bar, mtf_context, bid=..., ask=...)`
       - `strategy.get_mtf_visual_data(tf, df_tf)`
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

MTF_TIMEFRAME_MAP: Dict[str, Tuple[int, int]] = {
    "M1": (mt5.TIMEFRAME_M1, 60),
    "M3": (mt5.TIMEFRAME_M3, 180),
    "M5": (mt5.TIMEFRAME_M5, 300),
    "M15": (mt5.TIMEFRAME_M15, 900),
    "M30": (mt5.TIMEFRAME_M30, 1800),
    "H1": (mt5.TIMEFRAME_H1, 3600),
    "H4": (mt5.TIMEFRAME_H4, 14400),
    "D1": (mt5.TIMEFRAME_D1, 86400),
    "W1": (mt5.TIMEFRAME_W1, 604800),
    "MN1": (mt5.TIMEFRAME_MN1, 2592000),
}

MAX_MTF_PANES = 6
MAX_MTF_BARS = 25000


def _to_unix_sec(ts: Any) -> int:
    if isinstance(ts, pd.Timestamp):
        t = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        return int(t.timestamp())
    return int(pd.Timestamp(ts, tz="UTC").timestamp())


def _safe_float(val: Any, digits: int = 5) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if pd.isna(f):
            return None
        return round(f, digits)
    except Exception:
        return None


def _format_iso_utc(ts: Any) -> str:
    if isinstance(ts, pd.Timestamp):
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        return ts.tz_convert("UTC").isoformat()
    return str(ts)


def resolve_mtf_timeframes(
    primary_tf: str,
    requested_tfs: Optional[Iterable[str]],
    strategy: Any = None,
) -> List[str]:
    """Merge user-selected & strategy-required timeframes, keeping primary_tf excluded."""
    primary = str(primary_tf or "M5").strip().upper()
    candidates: List[str] = []

    if requested_tfs:
        candidates.extend(str(t).strip().upper() for t in requested_tfs if t)

    if strategy is not None:
        if hasattr(strategy, "get_required_timeframes") and callable(getattr(strategy, "get_required_timeframes")):
            candidates.extend(str(t).strip().upper() for t in (strategy.get_required_timeframes() or []) if t)
        elif hasattr(strategy, "REQUIRED_TIMEFRAMES"):
            candidates.extend(str(t).strip().upper() for t in (getattr(strategy, "REQUIRED_TIMEFRAMES") or []) if t)
        cfg = getattr(strategy, "cfg", None) or {}
        if isinstance(cfg.get("mtf_timeframes"), (list, tuple)):
            candidates.extend(str(t).strip().upper() for t in cfg["mtf_timeframes"] if t)

    seen = set()
    resolved: List[str] = []
    for tf in candidates:
        if tf in MTF_TIMEFRAME_MAP and tf != primary and tf not in seen:
            seen.add(tf)
            resolved.append(tf)
            if len(resolved) >= MAX_MTF_PANES:
                break
    return resolved


def fetch_mtf_dataframes(
    resolved_sym: str,
    mtf_list: List[str],
    start_utc: datetime,
    end_utc: datetime,
    strategy: Any,
    point: float,
) -> Dict[str, Dict[str, Any]]:
    """Fetch real MT5 OHLCV bars + indicators for each secondary timeframe."""
    result: Dict[str, Dict[str, Any]] = {}
    if not mtf_list:
        return result

    cfg = getattr(strategy, "cfg", None) or {}
    custom_warmup = getattr(strategy, "MTF_WARMUP_BARS", None) or {}
    default_warmup = max(int(cfg.get("slow_ema", 50)), int(cfg.get("atr_period", 14)), 50) + 30
    has_mtf_ind = strategy is not None and hasattr(strategy, "compute_mtf_indicators") and callable(getattr(strategy, "compute_mtf_indicators"))
    has_ind = strategy is not None and hasattr(strategy, "compute_indicators") and callable(getattr(strategy, "compute_indicators"))

    for tf in mtf_list:
        tf_const, tf_sec = MTF_TIMEFRAME_MAP[tf]
        min_warmup = int(custom_warmup.get(tf, default_warmup))
        warmup_calendar_sec = max(min_warmup * tf_sec * 2, 4 * 86400)
        fetch_start = start_utc - timedelta(seconds=warmup_calendar_sec)

        est_bars = max(0.0, (end_utc - fetch_start).total_seconds() / max(1, tf_sec))
        if est_bars <= 40000:
            rates = mt5.copy_rates_range(resolved_sym, tf_const, fetch_start, end_utc)
        else:
            # Chunk large ranges (especially M1 >= 90d) so MT5 doesn't reject with Invalid params
            chunk_sec = 30000 * tf_sec
            chunks = []
            cur_dt = fetch_start
            while cur_dt < end_utc:
                nxt_dt = min(end_utc, cur_dt + timedelta(seconds=chunk_sec))
                part = mt5.copy_rates_range(resolved_sym, tf_const, cur_dt, nxt_dt)
                if part is not None and len(part) > 0:
                    chunks.append(part)
                cur_dt = nxt_dt
            rates = np.concatenate(chunks) if chunks else None

        if rates is None or len(rates) == 0:
            continue

        raw_df = pd.DataFrame(rates)
        raw_df = raw_df.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
        raw_df["time"] = pd.to_datetime(raw_df["time"], unit="s", utc=True)
        raw_df["spread_price"] = raw_df["spread"].astype(float) * point

        if has_mtf_ind:
            df_tf = strategy.compute_mtf_indicators(tf, raw_df)
        elif has_ind:
            try:
                df_tf = strategy.compute_indicators(raw_df)
            except Exception:
                df_tf = raw_df.copy().reset_index(drop=True)
        else:
            df_tf = raw_df.copy().reset_index(drop=True)

        unix_arr = np.array([_to_unix_sec(t) for t in df_tf["time"]], dtype=np.int64)
        result[tf] = {
            "tf": tf,
            "tf_sec": tf_sec,
            "df": df_tf,
            "unix": unix_arr,
        }

    return result


def build_mtf_context_at(
    mtf_store: Dict[str, Dict[str, Any]],
    sig_bar_unix: int,
    primary_tf_sec: int,
    primary_bar: Any,
) -> Dict[str, Dict[str, Any]]:
    """
    Build strict zero-lookahead MTF snapshot at closed signal bar `sig_bar_unix`:
    only bars with `(bar_open + tf_sec) <= (sig_bar_unix + primary_tf_sec)` are included as closed.
    """
    sig_end_unix = sig_bar_unix + primary_tf_sec
    ctx: Dict[str, Any] = {
        "_meta": {
            "sig_bar_unix": sig_bar_unix,
            "sig_end_unix": sig_end_unix,
            "primary_tf_sec": primary_tf_sec,
        }
    }
    for tf, item in mtf_store.items():
        tf_sec = item["tf_sec"]
        unix_arr = item["unix"]
        df_tf = item["df"]
        if len(unix_arr) == 0:
            continue

        # Latest closed bar on `tf` whose close time <= primary signal bar close time
        closed_end_arr = unix_arr + tf_sec
        closed_pos = int(np.searchsorted(closed_end_arr, sig_end_unix, side="right")) - 1
        closed_bar = df_tf.iloc[closed_pos] if closed_pos >= 0 else None

        owner_pos = int(np.searchsorted(unix_arr, sig_bar_unix, side="right")) - 1
        ctx[tf] = {
            "tf": tf,
            "tf_sec": tf_sec,
            "closed_idx": closed_pos,
            "closed_bar": closed_bar,
            "df": df_tf,
            "unix": unix_arr,
            "owner_idx": owner_pos,
            "primary_close": float(primary_bar["close"]),
        }
    return ctx


def build_mtf_visual_pane(
    tf: str,
    item: Dict[str, Any],
    primary_df: pd.DataFrame,
    primary_unix: np.ndarray,
    chart_start_unix: int,
    digits: int,
    strategy: Any,
) -> Optional[Dict[str, Any]]:
    """Build lightweight visual payload (candles, overlays, boundary pre_seed) for a small MTF pane."""
    df_tf = item["df"]
    unix_arr = item["unix"]
    tf_sec = item["tf_sec"]
    if len(df_tf) == 0:
        return None

    first_pos = int(np.searchsorted(unix_arr, chart_start_unix, side="left"))
    # Include the HTF bar that spans `chart_start_unix` plus up to 35 context bars before it
    span_idx = max(0, int(np.searchsorted(unix_arr, chart_start_unix, side="right")) - 1)
    view_start = max(0, min(first_pos, span_idx) - 35)
    view_df = df_tf.iloc[view_start:].reset_index(drop=True)
    if len(view_df) > MAX_MTF_BARS:
        view_df = view_df.iloc[-MAX_MTF_BARS:].reset_index(drop=True)

    candles: List[Dict[str, Any]] = []
    for k in range(len(view_df)):
        row = view_df.iloc[k]
        t_u = _to_unix_sec(row["time"])
        candles.append({
            "time": t_u,
            "iso": _format_iso_utc(row["time"]),
            "open": round(float(row["open"]), digits),
            "high": round(float(row["high"]), digits),
            "low": round(float(row["low"]), digits),
            "close": round(float(row["close"]), digits),
            "spread": round(float(row["spread_price"]), digits),
        })

    # If the HTF bar covering `chart_start_unix` opened before `chart_start_unix`, compute its partial high/low
    # up to `chart_start_unix` from primary_df so bar-0 partial candle formation has zero lookahead too.
    pre_seed: Optional[Dict[str, Any]] = None
    if span_idx < len(unix_arr):
        span_open_unix = int(unix_arr[span_idx])
        if span_open_unix < chart_start_unix:
            mask = (primary_unix >= span_open_unix) & (primary_unix < chart_start_unix)
            if bool(mask.any()):
                sub_p = primary_df.loc[mask]
                pre_seed = {
                    "time": span_open_unix,
                    "high": round(float(sub_p["high"].max()), digits),
                    "low": round(float(sub_p["low"].min()), digits),
                }

    # Overlay series for this timeframe pane
    series: List[Dict[str, Any]] = []
    primitives: List[Dict[str, Any]] = []
    if strategy is not None and hasattr(strategy, "get_mtf_visual_data") and callable(getattr(strategy, "get_mtf_visual_data")):
        custom = strategy.get_mtf_visual_data(tf, view_df)
        if isinstance(custom, dict):
            series = list(custom.get("series") or [])
            primitives = list(custom.get("primitives") or [])

    if not series:
        cfg = getattr(strategy, "cfg", None) or {}
        view_times = [c["time"] for c in candles]
        auto_lines = [
            ("ema_fast", f"EMA {cfg.get('fast_ema', 'F')}", "rgba(37, 99, 235, 0.55)", 1, 0),
            ("ema_slow", f"EMA {cfg.get('slow_ema', 'S')}", "rgba(217, 119, 6, 0.55)", 1, 0),
            ("vwap", "VWAP", "rgba(124, 58, 237, 0.48)", 1, 2),
            ("orb_high", "ORB H", "rgba(5, 150, 105, 0.45)", 1, 1),
            ("orb_low", "ORB L", "rgba(225, 29, 72, 0.45)", 1, 1),
            ("bsl_h1", "H1 BSL", "rgba(5, 150, 105, 0.48)", 1, 2),
            ("ssl_h1", "H1 SSL", "rgba(225, 29, 72, 0.48)", 1, 2),
            ("h1_ob_mid", "H1 OB", "rgba(79, 70, 229, 0.45)", 1, 1),
        ]
        for col, label, color, width, style in auto_lines:
            if col in view_df.columns:
                pts = []
                for idx_r, val in enumerate(view_df[col].tolist()):
                    f = _safe_float(val, digits)
                    if f is not None:
                        pts.append({"time": view_times[idx_r], "value": f})
                if pts:
                    series.append({
                        "id": col,
                        "label": label,
                        "color": color,
                        "lineWidth": width,
                        "lineStyle": style,
                        "data": pts,
                    })

    return {
        "timeframe": tf,
        "tf_sec": tf_sec,
        "digits": digits,
        "candles": candles,
        "overlays": {"series": series, "primitives": primitives},
        "pre_seed": pre_seed,
    }


def ensure_d1_bias_data(
    resolved_sym: str,
    mtf_store: Dict[str, Dict[str, Any]],
    start_utc: datetime,
    end_utc: datetime,
    point: float,
    primary_tf: str,
    primary_df: pd.DataFrame,
    primary_unix: Optional[np.ndarray] = None,
) -> Tuple[Optional[pd.DataFrame], Optional[np.ndarray]]:
    """Reuse D1 DataFrame if already loaded, otherwise fetch causal D1 history once for any instrument."""
    if str(primary_tf).upper() == "D1":
        u = primary_unix if primary_unix is not None else np.array([_to_unix_sec(t) for t in primary_df["time"]], dtype=np.int64)
        return primary_df, u
    if "D1" in mtf_store:
        item = mtf_store["D1"]
        return item["df"], item["unix"]

    tf_const, tf_sec = MTF_TIMEFRAME_MAP["D1"]
    fetch_start = start_utc - timedelta(days=90)
    rates = mt5.copy_rates_range(resolved_sym, tf_const, fetch_start, end_utc)
    if rates is None or len(rates) == 0:
        return None, None
    raw_df = pd.DataFrame(rates)
    raw_df["time"] = pd.to_datetime(raw_df["time"], unit="s", utc=True)
    raw_df["spread_price"] = raw_df["spread"].astype(float) * point
    u = np.array([_to_unix_sec(t) for t in raw_df["time"]], dtype=np.int64)
    return raw_df, u
