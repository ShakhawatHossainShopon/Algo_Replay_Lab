"""
Historical Replay Algo Client Engine (`quant/engine/replay_algo_engine.py`)
---------------------------------------------------------------------------
100% VPS `LiveAlgoEngine` parity driven by a zero-lookahead Historical Replay Clock:
  - Uses real MT5 historical OHLCV bars (STRICTLY READ-ONLY — NEVER sends live orders!)
  - Supports Single-Asset & Multi-Asset (up to 5 symbols) with shared 4-step dynamic risk
  - Runs the exact 4-pillar pipeline: Strategy + 4-Step Risk + Daily Safeguard + Universal Sizer
  - Simulates virtual fills, broker spread, SL/TP exits, floating PnL, cycle rollovers,
    Alerts (`live_algo_events`), Missed Trades (`live_algo_missed_trades`), & Live Tracking
  - Replay controls: PLAY / PAUSE / STEP / SPEED / JUMP NEXT EVENT / SEEK / RESET
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from core.database import get_connection
from core.logger import get_logger
from quant.daily_drawdown import create_daily_drawdown_model
from quant.daily_drawdown.daily_trade_safeguard import BDT_TZ, DailyTradeSafeguard
from quant.engine.backtest_engine import TIMEFRAME_MAP, _parse_utc_date
from quant.engine.live_mtf_helper import LiveMtfEvaluator
from quant.engine.mtf_utils import _to_unix_sec, resolve_mtf_timeframes
from quant.position_sizing import create_position_sizer
from quant.risk_management_model import create_risk_model
from quant.risk_management_model.four_step_dynamic_risk_model import FourStepDynamicRiskModel
from quant.strategies import create_strategy
from services.mt5_service import mt5_service

logger = get_logger("quant.engine.replay_algo_engine")

MAGIC_BASE = 810000
VIRTUAL_MAIN_BALANCE_DEFAULT = 10000.0

WARMUP_BARS_BY_TF: Dict[str, int] = {
    "M1": 480,
    "M3": 360,
    "M5": 280,
    "M15": 220,
    "M30": 200,
    "H1": 180,
    "H4": 140,
    "D1": 120,
    "W1": 60,
    "MN1": 36,
}

# Mode-to-timeframes helper for 3-mode strategies
MODE_TF_MAP: Dict[str, Dict[str, str]] = {
    "scalp": {"bias_tf": "D1", "htf_tf": "H1", "main_tf": "M5", "mss_tf": "M1"},
    "intraday": {"bias_tf": "W1", "htf_tf": "H4", "main_tf": "M15", "mss_tf": "M3"},
    "swing": {"bias_tf": "MN1", "htf_tf": "D1", "main_tf": "H1", "mss_tf": "M15"},
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _unix_to_iso(u: int) -> str:
    return datetime.fromtimestamp(int(u), tz=timezone.utc).isoformat()


def _safe_json_loads(raw: Optional[str], fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


class ReplayAlgoEngine:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._mtf_evaluator = LiveMtfEvaluator()
        # In-memory cached historical datasets per client_id:
        # { client_id: { "symbols": { sym: { "spec": ..., "mtf_store": ... } }, "timeline": np.ndarray, "step_tf": str, "step_tf_sec": int } }
        self._datasets: Dict[int, Dict[str, Any]] = {}
        self._last_play_ts: Dict[int, float] = {}
        self._init_tables()

    # ---------- SQLite Schema (100% parity with VPS LiveAlgoEngine + Replay columns) ----------
    def _init_tables(self) -> None:
        with get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_algo_clients (
                    client_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    magic_number INTEGER NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'RUNNING',
                    asset_mode TEXT NOT NULL DEFAULT 'single',
                    symbols_json TEXT,
                    started_at TEXT,
                    active_seconds INTEGER NOT NULL DEFAULT 0,
                    config_json TEXT NOT NULL,
                    risk_state_json TEXT NOT NULL,
                    dd_state_json TEXT NOT NULL,
                    last_processed_bar_time TEXT,
                    last_bar_times_json TEXT,
                    last_market_json TEXT,
                    last_sizing_json TEXT,
                    last_decision_json TEXT,
                    last_supervision_json TEXT,
                    last_assets_supervision_json TEXT,
                    replay_date_from TEXT NOT NULL,
                    replay_date_to TEXT NOT NULL,
                    replay_step_tf TEXT NOT NULL DEFAULT 'M1',
                    replay_status TEXT NOT NULL DEFAULT 'PAUSED',
                    replay_speed REAL NOT NULL DEFAULT 2.0,
                    replay_bar_idx INTEGER NOT NULL DEFAULT 0,
                    replay_total_bars INTEGER NOT NULL DEFAULT 0,
                    replay_sim_unix INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS replay_open_positions (
                    ticket INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    magic_number INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    lot REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    sl_price REAL NOT NULL,
                    tp_price REAL NOT NULL,
                    risk_tier TEXT,
                    risk_amount REAL NOT NULL,
                    open_time_unix INTEGER NOT NULL,
                    opened_at TEXT NOT NULL,
                    comment TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_algo_trades (
                    deal_ticket INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    position_ticket INTEGER,
                    symbol TEXT,
                    direction TEXT NOT NULL,
                    lot REAL NOT NULL,
                    entry_price REAL,
                    exit_price REAL,
                    sl_price REAL,
                    tp_price REAL,
                    pnl REAL NOT NULL,
                    risk_tier TEXT,
                    risk_amount REAL,
                    balance_after REAL,
                    opened_at TEXT,
                    closed_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_replay_trades_client ON live_algo_trades(client_id, deal_ticket)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_algo_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'info',
                    message TEXT NOT NULL,
                    payload_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_replay_events_client ON live_algo_events(client_id, id)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_algo_missed_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    symbol TEXT,
                    candle_time TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    signal_price REAL,
                    sl_price REAL,
                    tp_price REAL,
                    cause_code TEXT NOT NULL,
                    reason_detail TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(client_id, symbol, candle_time)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_replay_missed_client ON live_algo_missed_trades(client_id, id)")
        logger.info("ReplayAlgoEngine SQLite tables initialized in replay_lab.db")

    # ---------- Background Replay Thread ----------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._replay_loop, name="ReplayAlgoLoop", daemon=True)
        self._thread.start()
        logger.info("ReplayAlgoEngine background loop started")

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _replay_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                now_ts = time.time()
                playing_rows: List[Tuple[int, str, float]] = []
                with get_connection() as conn:
                    rows = conn.execute(
                        "SELECT client_id, replay_status, replay_speed FROM live_algo_clients WHERE replay_status IN ('PLAYING', 'FAST_RUNNING') AND status NOT IN ('STOPPED', 'TARGET_HALTED', 'FLOOR_HALTED')"
                    ).fetchall()
                    playing_rows = [(int(r["client_id"]), str(r["replay_status"]), float(r["replay_speed"] or 2.0)) for r in rows]

                for cid, r_status, speed in playing_rows:
                    if r_status == "FAST_RUNNING":
                        try:
                            self.step_client(cid, steps=1500, stop_on_event=False)
                        except Exception as exc:
                            logger.exception("Fast backtest step error for client #%s: %s", cid, exc)
                            with get_connection() as conn:
                                conn.execute(
                                    "UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?",
                                    (_now_iso(), cid),
                                )
                        continue
                    spd = max(0.5, min(50.0, speed))
                    interval = 1.0 / min(spd, 5.0)
                    bars_per_tick = max(1, int(round(spd / 5.0))) if spd > 5.0 else 1
                    last_t = self._last_play_ts.get(cid, 0.0)
                    if (now_ts - last_t) >= interval:
                        self._last_play_ts[cid] = now_ts
                        try:
                            self.step_client(cid, steps=bars_per_tick)
                        except Exception as exc:
                            logger.exception("Replay step error for client #%s: %s", cid, exc)
                            with get_connection() as conn:
                                conn.execute(
                                    "UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?",
                                    (_now_iso(), cid),
                                )
            except Exception as exc:
                logger.exception("Replay loop tick error: %s", exc)
            self._stop_event.wait(0.15)

    # ---------- Helpers ----------
    @staticmethod
    def _normalize_symbols_list(raw_symbols: Any, fallback_symbol: str = "") -> List[str]:
        out: List[str] = []
        seen: set = set()
        items = raw_symbols if isinstance(raw_symbols, list) else []
        for s in items:
            sv = str(s or "").strip()
            if sv and sv.upper() not in seen:
                seen.add(sv.upper())
                out.append(sv)
        if not out and fallback_symbol:
            fb = str(fallback_symbol).strip()
            if fb:
                out.append(fb)
        return out[:5]

    @classmethod
    def _extract_client_symbols(cls, row: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[str, List[str]]:
        syms_from_col = _safe_json_loads(row.get("symbols_json"), None)
        syms_from_cfg = cfg.get("symbols") if isinstance(cfg, dict) else None
        symbols = cls._normalize_symbols_list(
            syms_from_col if isinstance(syms_from_col, list) and syms_from_col else syms_from_cfg,
            fallback_symbol=str(row.get("symbol") or (cfg.get("symbol") if isinstance(cfg, dict) else "") or ""),
        )
        raw_mode = str(row.get("asset_mode") or (cfg.get("asset_mode") if isinstance(cfg, dict) else "") or "").strip().lower()
        asset_mode = "multi" if (raw_mode == "multi" or len(symbols) > 1) else "single"
        return asset_mode, symbols

    @staticmethod
    def _compute_trade_list_stats(trades: List[Dict[str, Any]], base_capital: float) -> Dict[str, Any]:
        total = len(trades)
        wins = sum(1 for t in trades if float(t.get("pnl") or 0.0) > 0)
        losses = total - wins
        gross_profit = sum(float(t.get("pnl") or 0.0) for t in trades if float(t.get("pnl") or 0.0) > 0)
        gross_loss = abs(sum(float(t.get("pnl") or 0.0) for t in trades if float(t.get("pnl") or 0.0) <= 0))
        realized = round(gross_profit - gross_loss, 2)
        wr = round((100.0 * wins / total), 2) if total > 0 else 0.0
        pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (round(gross_profit, 2) if gross_profit > 0 else 0.0)
        peak = float(base_capital)
        cur = float(base_capital)
        max_dd = 0.0
        for t in trades:
            cur += float(t.get("pnl") or 0.0)
            if cur > peak:
                peak = cur
            dd = peak - cur
            if dd > max_dd:
                max_dd = dd
        return {
            "trades": total,
            "wins": wins,
            "losses": losses,
            "win_rate": wr,
            "realized_pnl": realized,
            "profit_factor": pf,
            "max_drawdown": round(max_dd, 2),
        }

    def _log_event(self, conn: Any, client_id: int, event_type: str, severity: str, message: str, sim_iso: str, payload: Optional[Dict[str, Any]] = None) -> None:
        conn.execute(
            """
            INSERT INTO live_algo_events (client_id, event_type, severity, message, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (int(client_id), event_type, severity, message, json.dumps(payload, default=str) if payload else None, sim_iso),
        )
        conn.execute(
            """
            DELETE FROM live_algo_events
            WHERE client_id = ? AND id NOT IN (
                SELECT id FROM live_algo_events WHERE client_id = ? ORDER BY id DESC LIMIT 200
            )
            """,
            (int(client_id), int(client_id)),
        )

    def _record_missed_trade(
        self,
        conn: Any,
        client_id: int,
        symbol: str,
        candle_time: str,
        direction: str,
        signal_price: Optional[float],
        sl_price: Optional[float],
        tp_price: Optional[float],
        cause_code: str,
        reason_detail: str,
        sim_iso: str,
    ) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO live_algo_missed_trades (
                client_id, symbol, candle_time, direction, signal_price, sl_price, tp_price,
                cause_code, reason_detail, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (int(client_id), symbol, candle_time, direction, signal_price, sl_price, tp_price, cause_code, reason_detail, sim_iso),
        )

    def _load_risk_model(self, config: Dict[str, Any], risk_state: Dict[str, Any]) -> Any:
        if risk_state and isinstance(risk_state, dict) and risk_state.get("config"):
            return FourStepDynamicRiskModel.from_dict(risk_state)
        return create_risk_model(config.get("risk_model_id") or "four_step_dynamic_risk_model", config.get("risk_config"))

    def _load_dd_model(self, config: Dict[str, Any], dd_state: Dict[str, Any]) -> Any:
        if dd_state and isinstance(dd_state, dict) and dd_state.get("config"):
            return DailyTradeSafeguard.from_dict(dd_state)
        return create_daily_drawdown_model(config.get("daily_drawdown_id") or "daily_trade_safeguard", config.get("daily_drawdown_config"))

    def _build_risk_overview(self, rm: Any, open_pos: List[Dict[str, Any]], open_risk: float, floating_pnl: float, main_bal: float) -> Dict[str, Any]:
        alloc = float(rm.allocated_capital)
        bal = float(rm.current_balance)
        locked = float(rm.locked_profit_total)
        realized = round(locked + float(rm.realized_pnl), 2)
        eff_bal = round(max(0.0, bal - open_risk), 2)
        tier = rm.get_tier(eff_bal)
        nxt = rm.get_next_risk(open_trades_count=len(open_pos), open_risk_amount=open_risk)
        floor_cap = float(getattr(rm, "terminal_floor", rm.cfg.get("terminal_floor", 0.0)))
        target_cap = float(getattr(rm, "profit_target", rm.cfg.get("profit_target", alloc * 2.0)))
        pct_to_target = round(max(0.0, min(100.0, (100.0 * (bal - floor_cap) / max(1.0, target_cap - floor_cap)))), 1)
        return {
            "allocated_capital": round(alloc, 2),
            "cycle_balance": round(bal, 2),
            "effective_balance": eff_bal,
            "locked_profit_total": round(locked, 2),
            "realized_pnl": realized,
            "floating_pnl": round(floating_pnl, 2),
            "valuation_equity": round(alloc + realized + floating_pnl, 2),
            "open_risk_amount": round(open_risk, 2),
            "open_trades_count": len(open_pos),
            "max_open_trades": int(getattr(rm, "max_open_trades", rm.cfg.get("max_open_trades", 4))),
            "cycle_number": int(rm.cycle_number),
            "current_tier": str(tier["step_name"]),
            "next_trade_risk": round(float(nxt.get("risk_amount", 0.0)), 2),
            "risk_allowed": bool(nxt.get("allowed", False)),
            "risk_reason": str(nxt.get("reason") or "OK"),
            "min_balance_floor": round(floor_cap, 2),
            "profit_lock_target": round(target_cap, 2),
            "progress_to_target_pct": pct_to_target,
            "halted": bool(rm.halted),
            "halt_reason": rm.halt_reason,
            "main_balance_usd": round(main_bal, 2),
            "growth_steps": list(getattr(rm, "profit_tiers", rm.cfg.get("profit_tiers") or [])),
            "protection_steps": list(getattr(rm, "dd_tiers", rm.cfg.get("dd_tiers") or [])),
        }

    # ---------- Historical MT5 Data Loader (READ-ONLY) ----------
    def _ensure_dataset_loaded(self, row: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
        cid = int(row["client_id"])
        cached = self._datasets.get(cid)
        if cached is not None:
            return cached

        ok, err = mt5_service.ensure_initialized()
        if not ok:
            raise RuntimeError(f"MT5 unavailable for historical replay: {err}")

        asset_mode, symbols = self._extract_client_symbols(row, cfg)
        primary_tf = str(row["timeframe"]).upper()
        step_tf = str(row.get("replay_step_tf") or "M1").upper()
        if step_tf not in TIMEFRAME_MAP:
            step_tf = primary_tf

        start_utc = _parse_utc_date(str(row["replay_date_from"]), end_of_day=False)
        end_utc = _parse_utc_date(str(row["replay_date_to"]), end_of_day=True)
        if end_utc <= start_utc:
            raise ValueError("Replay date_to must be after date_from")

        strat_tmp = create_strategy(str(cfg.get("strategy_id") or "custom_alpha_v1"), cfg.get("strategy_config"))
        req_tfs = set(resolve_mtf_timeframes(primary_tf, None, strat_tmp) or [])
        req_tfs.add(primary_tf)
        req_tfs.add(step_tf)
        # Ensure D1 bias is available when D1 bias model is enabled
        if str(cfg.get("daily_bias_id") or "ict_d1_daily_bias").lower() != "none":
            req_tfs.add("D1")
        # Include mode preset timeframes if strategy has mode
        st_mode = str((cfg.get("strategy_config") or {}).get("mode") or "").lower()
        if st_mode in MODE_TF_MAP:
            req_tfs.update(MODE_TF_MAP[st_mode].values())
        elif primary_tf == "M5":
            req_tfs.update({"D1", "H1", "M5", "M1"})
        elif primary_tf == "M15":
            req_tfs.update({"W1", "H4", "M15", "M3"})
        elif primary_tf == "H1":
            req_tfs.update({"MN1", "D1", "H1", "M15"})

        sym_packs: Dict[str, Dict[str, Any]] = {}
        timeline_set: set = set()
        step_tf_sec = TIMEFRAME_MAP[step_tf][1]
        start_u = int(start_utc.timestamp())
        end_u = int(end_utc.timestamp())

        for sym_raw in symbols:
            resolved_sym, info = mt5_service.resolve_symbol(sym_raw)
            if not info:
                raise ValueError(f"Symbol '{sym_raw}' not found in MetaTrader 5")
            mt5.symbol_select(resolved_sym, True)
            point = float(info.point)
            digits = int(info.digits)
            spec = {
                "symbol": resolved_sym,
                "tick_size": float(info.trade_tick_size) or point,
                "tick_value": float(info.trade_tick_value) or 1.0,
                "volume_min": float(info.volume_min) or 0.01,
                "volume_max": float(info.volume_max) or 100.0,
                "volume_step": float(info.volume_step) or 0.01,
                "point": point,
                "digits": digits,
            }

            mtf_store: Dict[str, Dict[str, Any]] = {}
            for tf_name in sorted(req_tfs):
                tf_pair = TIMEFRAME_MAP.get(tf_name)
                if not tf_pair:
                    continue
                tf_const, tf_sec = tf_pair
                warm_bars = WARMUP_BARS_BY_TF.get(tf_name, 160)
                warm_sec = max(warm_bars * tf_sec * 2, 5 * 86400)
                if tf_name in ("D1", "W1", "MN1"):
                    warm_sec = max(warm_sec, 120 * 86400 if tf_name == "D1" else (450 * 86400 if tf_name == "W1" else 900 * 86400))
                fetch_from = start_utc - timedelta(seconds=warm_sec)
                rates = mt5.copy_rates_range(resolved_sym, tf_const, fetch_from, end_utc)
                if (rates is None or len(rates) < 10) and (end_utc - fetch_from).days > 14:
                    # MT5 returns None when single-call M1/M5 range exceeds bar cap; fetch in 14-day chunks.
                    chunk_list = []
                    cur_end = end_utc
                    while cur_end > fetch_from:
                        cur_start = max(fetch_from, cur_end - timedelta(days=14))
                        cr = mt5.copy_rates_range(resolved_sym, tf_const, cur_start, cur_end)
                        if cr is not None and len(cr) > 0:
                            chunk_list.append(cr)
                        if cur_start <= fetch_from:
                            break
                        cur_end = cur_start
                    if chunk_list:
                        rates = np.concatenate(chunk_list[::-1])
                if rates is None or len(rates) < 10:
                    continue
                df_tf = pd.DataFrame(rates).drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
                df_tf["time"] = pd.to_datetime(df_tf["time"], unit="s", utc=True)
                df_tf["spread_price"] = df_tf["spread"].astype(float) * point
                u_arr = np.array([_to_unix_sec(t) for t in df_tf["time"]], dtype=np.int64)
                mtf_store[tf_name] = {
                    "tf": tf_name,
                    "tf_sec": tf_sec,
                    "df": df_tf,
                    "unix": u_arr,
                }

            if primary_tf not in mtf_store:
                raise RuntimeError(f"Insufficient MT5 historical bars for {resolved_sym} ({primary_tf}) in {row['replay_date_from']}..{row['replay_date_to']}")
            if step_tf not in mtf_store:
                step_tf = primary_tf
                step_tf_sec = TIMEFRAME_MAP[step_tf][1]

            # Collect bar close timestamps inside [start_u, end_u] for stepping
            st_u_arr = mtf_store[step_tf]["unix"]
            for u_open in st_u_arr:
                u_close = int(u_open) + step_tf_sec
                if start_u <= u_close <= end_u + step_tf_sec:
                    timeline_set.add(u_close)

            sym_packs[sym_raw] = {
                "resolved_symbol": resolved_sym,
                "spec": spec,
                "mtf_store": mtf_store,
            }

        timeline = np.array(sorted(timeline_set), dtype=np.int64)
        if len(timeline) < 2:
            raise RuntimeError(f"No historical {step_tf} bars found between {row['replay_date_from']} and {row['replay_date_to']}. Pick a wider/active market date range.")

        ds = {
            "symbols": sym_packs,
            "timeline": timeline,
            "step_tf": step_tf,
            "step_tf_sec": step_tf_sec,
        }
        self._datasets[cid] = ds
        return ds

    # ---------- Virtual Broker Simulation ----------
    @staticmethod
    def _get_step_bar_at(sym_pack: Dict[str, Any], step_tf: str, step_tf_sec: int, sim_unix: int) -> Optional[Dict[str, Any]]:
        pack = sym_pack["mtf_store"].get(step_tf)
        if not pack:
            return None
        u_arr = pack["unix"]
        idx = int(np.searchsorted(u_arr + step_tf_sec, sim_unix, side="right")) - 1
        if idx < 0 or idx >= len(u_arr):
            return None
        r = pack["df"].iloc[idx]
        sp = float(r.get("spread_price", 0.0) or 0.0)
        return {
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "spread": sp,
            "time_unix": int(u_arr[idx]),
        }

    def _compute_open_positions(
        self,
        conn: Any,
        client_id: int,
        ds: Dict[str, Any],
        sim_unix: int,
    ) -> Tuple[List[Dict[str, Any]], float, float]:
        rows = conn.execute(
            "SELECT * FROM replay_open_positions WHERE client_id = ? ORDER BY ticket ASC",
            (int(client_id),),
        ).fetchall()
        step_tf = ds["step_tf"]
        step_tf_sec = ds["step_tf_sec"]
        out: List[Dict[str, Any]] = []
        open_risk = 0.0
        floating = 0.0
        for r in rows:
            sym = str(r["symbol"])
            sym_pack = ds["symbols"].get(sym) or next(
                (v for v in ds["symbols"].values() if v["resolved_symbol"].upper() == sym.upper()),
                None,
            )
            bar = self._get_step_bar_at(sym_pack, step_tf, step_tf_sec, sim_unix) if sym_pack else None
            spec = sym_pack["spec"] if sym_pack else {"tick_size": 0.01, "tick_value": 0.01, "digits": 2}
            digits = int(spec["digits"])
            entry = float(r["entry_price"])
            sl = float(r["sl_price"])
            tp = float(r["tp_price"])
            lot = float(r["lot"])
            direction = str(r["direction"]).upper()
            cur_bid = bar["close"] if bar else entry
            cur_ask = (bar["close"] + bar["spread"]) if bar else entry
            cur_px = cur_bid if direction == "BUY" else cur_ask
            ts = float(spec["tick_size"]) or 1e-5
            tv = float(spec["tick_value"]) or 1.0
            diff = (cur_px - entry) if direction == "BUY" else (entry - cur_px)
            pnl = round((diff / ts) * tv * lot, 2)
            rk = float(r["risk_amount"] or 0.0)
            open_risk += rk
            floating += pnl
            out.append({
                "ticket": int(r["ticket"]),
                "symbol": sym,
                "direction": direction,
                "lot": lot,
                "entry_price": round(entry, digits),
                "current_price": round(cur_px, digits),
                "sl": round(sl, digits),
                "tp": round(tp, digits),
                "floating_pnl": pnl,
                "open_risk_usd": round(rk, 2),
                "risk_tier": r["risk_tier"] or "",
                "open_time_unix": int(r["open_time_unix"]),
                "opened_at": r["opened_at"],
                "comment": r["comment"] or "",
            })
        return out, round(open_risk, 2), round(floating, 2)

    def _check_and_close_hit_positions(
        self,
        conn: Any,
        client_id: int,
        ds: Dict[str, Any],
        sim_unix: int,
        rm: Any,
        dd: Any,
    ) -> int:
        rows = conn.execute(
            "SELECT * FROM replay_open_positions WHERE client_id = ? ORDER BY ticket ASC",
            (int(client_id),),
        ).fetchall()
        if not rows:
            return 0

        step_tf = ds["step_tf"]
        step_tf_sec = ds["step_tf_sec"]
        sim_iso = _unix_to_iso(sim_unix)
        sim_dt = datetime.fromtimestamp(int(sim_unix), tz=timezone.utc)
        closed_cnt = 0

        for r in rows:
            sym = str(r["symbol"])
            sym_pack = ds["symbols"].get(sym) or next(
                (v for v in ds["symbols"].values() if v["resolved_symbol"].upper() == sym.upper()),
                None,
            )
            if not sym_pack:
                continue
            bar = self._get_step_bar_at(sym_pack, step_tf, step_tf_sec, sim_unix)
            if not bar:
                continue
            # Do not close on the exact same open bar timestamp if opened at sim_unix
            if int(r["open_time_unix"]) >= sim_unix:
                continue

            spec = sym_pack["spec"]
            digits = int(spec["digits"])
            ts = float(spec["tick_size"]) or 1e-5
            tv = float(spec["tick_value"]) or 1.0
            direction = str(r["direction"]).upper()
            entry = float(r["entry_price"])
            sl = float(r["sl_price"])
            tp = float(r["tp_price"])
            lot = float(r["lot"])
            sp = float(bar["spread"])

            exit_px: Optional[float] = None
            outcome: Optional[str] = None
            if direction == "BUY":
                if bar["low"] <= sl:
                    exit_px, outcome = sl, "SL"
                elif bar["high"] >= tp:
                    exit_px, outcome = tp, "TP"
            else:
                if (bar["high"] + sp) >= sl:
                    exit_px, outcome = sl, "SL"
                elif (bar["low"] + sp) <= tp:
                    exit_px, outcome = tp, "TP"

            if exit_px is None or outcome is None:
                continue

            diff = (exit_px - entry) if direction == "BUY" else (entry - exit_px)
            pnl = round((diff / ts) * tv * lot, 2)
            rm.on_trade_closed(pnl)
            dd.on_trade_closed(is_win=(pnl > 0), pnl=pnl, dt=sim_dt)
            bal_after = round(float(rm.current_balance), 2)

            conn.execute("DELETE FROM replay_open_positions WHERE ticket = ?", (int(r["ticket"]),))
            conn.execute(
                """
                INSERT INTO live_algo_trades (
                    client_id, position_ticket, symbol, direction, lot, entry_price, exit_price,
                    sl_price, tp_price, pnl, risk_tier, risk_amount, balance_after, opened_at, closed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(client_id), int(r["ticket"]), sym, direction, lot,
                    round(entry, digits), round(exit_px, digits), round(sl, digits), round(tp, digits),
                    pnl, r["risk_tier"], float(r["risk_amount"] or 0.0), bal_after, r["opened_at"], sim_iso,
                ),
            )
            sev = "success" if pnl > 0 else "warning"
            self._log_event(
                conn, client_id, "TRADE_CLOSED", sev,
                f"[{sym}] {direction} closed by {outcome} @ {round(exit_px, digits)} | PnL {'+' if pnl >= 0 else ''}${pnl:.2f} | Bal ${bal_after:.2f}",
                sim_iso, {"ticket": int(r["ticket"]), "symbol": sym, "outcome": outcome, "pnl": pnl},
            )
            closed_cnt += 1
        return closed_cnt

    # ---------- Core Replay Bar Step (Exact VPS Single- & Multi-Asset Pipeline) ----------
    def step_client(self, client_id: int, steps: int = 1, stop_on_event: bool = False) -> Dict[str, Any]:
        with self._lock:
            with get_connection() as conn:
                row_obj = conn.execute("SELECT * FROM live_algo_clients WHERE client_id = ?", (int(client_id),)).fetchone()
                if not row_obj:
                    raise ValueError(f"Client #{client_id} not found")
                r = dict(row_obj)

            cfg = _safe_json_loads(r["config_json"], {})
            ds = self._ensure_dataset_loaded(r, cfg)
            timeline: np.ndarray = ds["timeline"]
            total_bars = len(timeline)
            cur_idx = int(r["replay_bar_idx"])

            if cur_idx >= total_bars - 1:
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE live_algo_clients SET replay_status = 'COMPLETED', updated_at = ? WHERE client_id = ?",
                        (_now_iso(), int(client_id)),
                    )
                return {"stopped_reason": "COMPLETED", "bar_idx": cur_idx, "total_bars": total_bars}

            asset_mode, symbols = self._extract_client_symbols(r, cfg)
            primary_tf = str(r["timeframe"]).upper()
            tf_sec = TIMEFRAME_MAP[primary_tf][1]
            step_tf = ds["step_tf"]
            step_tf_sec = ds["step_tf_sec"]

            rm = self._load_risk_model(cfg, _safe_json_loads(r["risk_state_json"], {}))
            dd = self._load_dd_model(cfg, _safe_json_loads(r["dd_state_json"], {}))
            sizer = create_position_sizer(cfg.get("position_sizer_id") or "universal_position_sizer", cfg.get("position_sizer_config"))

            target_steps = max(1, int(steps))
            stopped_reason = "STEP_DONE"
            steps_executed = 0

            with get_connection() as conn:
                while steps_executed < target_steps and cur_idx < total_bars - 1:
                    cur_idx += 1
                    steps_executed += 1
                    sim_unix = int(timeline[cur_idx])
                    sim_iso = _unix_to_iso(sim_unix)
                    sim_dt = datetime.fromtimestamp(sim_unix, tz=timezone.utc)
                    is_final_bar = (steps_executed >= target_steps) or (cur_idx >= total_bars - 1)

                    # 1. Check virtual SL/TP closures on this bar
                    closed_now = self._check_and_close_hit_positions(conn, client_id, ds, sim_unix, rm, dd)
                    open_pos, open_risk, floating_pnl = self._compute_open_positions(conn, client_id, ds, sim_unix)

                    interesting_hit = closed_now > 0
                    last_sup_primary: Optional[Dict[str, Any]] = None
                    last_assets_sup: Dict[str, Any] = {}
                    last_market_primary: Dict[str, Any] = {}
                    last_decision_primary: Dict[str, Any] = {}
                    last_sizing_primary: Optional[Dict[str, Any]] = None

                    # 2. Evaluate each symbol cleanly
                    for s_idx, sym in enumerate(symbols):
                        sym_pack = ds["symbols"][sym]
                        resolved_sym = sym_pack["resolved_symbol"]
                        spec = sym_pack["spec"]
                        digits = int(spec["digits"])
                        bar = self._get_step_bar_at(sym_pack, step_tf, step_tf_sec, sim_unix)
                        if not bar:
                            continue
                        bid = float(bar["close"])
                        spread = float(bar["spread"])
                        ask = bid + spread

                        sym_open = [p for p in open_pos if str(p["symbol"]).upper() == sym.upper()]
                        build_vis_now = is_final_bar or stop_on_event
                        sig, bias_state, bias_model, strat_sup, price_chart, live_tracking = self._mtf_evaluator.evaluate_replay_step(
                            client_id=client_id,
                            cfg=cfg,
                            resolved_sym=resolved_sym,
                            tf=primary_tf,
                            tf_sec=tf_sec,
                            step_tf=step_tf,
                            step_tf_sec=step_tf_sec,
                            sim_unix=sim_unix,
                            full_mtf_store=sym_pack["mtf_store"],
                            bid=bid,
                            ask=ask,
                            digits=digits,
                            open_pos=sym_open,
                            build_visuals=False,  # Build visuals once right after decision on final bar!
                        )

                        # Detect entry_module milestone events for Smart Event Jumper & Alerts!
                        em_st = sig.get("entry_mod_state") if isinstance(sig, dict) else None
                        em_ev = em_st.get("last_event") if isinstance(em_st, dict) else None
                        if em_ev in ("POI_TOUCHED", "MSS_CONFIRMED", "FIBO_INVALIDATED"):
                            interesting_hit = True
                            if em_ev == "POI_TOUCHED":
                                self._log_event(
                                    conn, client_id, "ENTRY_MOD_POI", "info",
                                    f"[{sym}] {em_st.get('poi_label') or 'POI'} Touched ({em_st.get('direction')}) @ {em_st.get('poi_price')} — watching {em_st.get('mss_tf')} MSS",
                                    sim_iso, em_st,
                                )
                            elif em_ev == "MSS_CONFIRMED":
                                self._log_event(
                                    conn, client_id, "ENTRY_MOD_MSS", "info",
                                    f"[{sym}] {em_st.get('mss_tf')} {em_st.get('direction')} MSS @ {em_st.get('mss_level')} · Wait 50% Fibo @ {em_st.get('fibo_50')} ({em_st.get('sl_source')} SL={em_st.get('sl_price')})",
                                    sim_iso, em_st,
                                )
                            elif em_ev == "FIBO_INVALIDATED":
                                self._log_event(
                                    conn, client_id, "ENTRY_MOD_INVALID", "warning",
                                    f"[{sym}] 50% Fibo setup invalidated (SL hit before retrace)",
                                    sim_iso, em_st,
                                )

                        sig_dir = str(sig.get("signal") or "HOLD").upper()
                        reason_str = str(sig.get("reason") or "MONITORING")
                        decision_obj: Dict[str, Any] = {
                            "signal": sig_dir,
                            "reason": reason_str,
                            "time": sim_iso,
                            "symbol": sym,
                        }

                        # 3. 4-Pillar Execution Pipeline when Strategy emits BUY/SELL
                        client_status = str(r["status"]).upper()
                        if sig_dir in ("BUY", "SELL") and client_status == "RUNNING":
                            interesting_hit = True
                            entry_px = float(sig["entry_price"])
                            sl_px = float(sig["sl_price"])
                            tp_px = float(sig["tp_price"])
                            candle_ts = str(sig.get("indicators", {}).get("candle_time") or sim_iso)

                            # Gate 1: D1 Daily Bias
                            bias_chk = bias_model.is_direction_allowed(sig_dir, bias_state) if (bias_model is not None and bias_state is not None) else {"allowed": True}
                            # Gate 2: Daily Drawdown Safeguard (universal across all assets)
                            dd_chk = dd.can_trade(dt=sim_dt)
                            # Gate 3: 4-Step Dynamic Risk Model (universal max_open_trades & shared balance)
                            rm_chk = rm.get_next_risk(open_trades_count=len(open_pos), open_risk_amount=open_risk)
                            # Gate 4: Per-asset max 1 open trade guard (multi-asset fairness)
                            per_asset_max = int(cfg.get("max_open_per_asset", 1)) if asset_mode == "multi" else int(rm.cfg.get("max_open_trades", 4))

                            if not bias_chk.get("allowed", True):
                                cause = "BIAS_BLOCKED"
                                detail = str(bias_chk.get("reason") or "D1 Bias disagreed")
                                self._record_missed_trade(conn, client_id, sym, candle_ts, sig_dir, entry_px, sl_px, tp_px, cause, detail, sim_iso)
                                self._log_event(conn, client_id, "MISSED_TRADE", "warning", f"[{sym}] {sig_dir} blocked by D1 Bias: {detail}", sim_iso)
                                decision_obj["blocked"] = cause
                            elif not dd_chk.get("allowed", True):
                                cause = "DAILY_SAFEGUARD"
                                detail = str(dd_chk.get("reason") or "Daily safeguard reached")
                                self._record_missed_trade(conn, client_id, sym, candle_ts, sig_dir, entry_px, sl_px, tp_px, cause, detail, sim_iso)
                                self._log_event(conn, client_id, "MISSED_TRADE", "warning", f"[{sym}] {sig_dir} blocked by Daily Safeguard: {detail}", sim_iso)
                                decision_obj["blocked"] = cause
                            elif len(sym_open) >= per_asset_max:
                                cause = "MAX_OPEN_ASSET"
                                detail = f"Already {len(sym_open)} open position(s) on {sym}"
                                self._record_missed_trade(conn, client_id, sym, candle_ts, sig_dir, entry_px, sl_px, tp_px, cause, detail, sim_iso)
                                decision_obj["blocked"] = cause
                            elif not rm_chk.get("allowed", False):
                                cause = "RISK_BLOCKED"
                                detail = str(rm_chk.get("reason") or "Risk model halted/max trades")
                                self._record_missed_trade(conn, client_id, sym, candle_ts, sig_dir, entry_px, sl_px, tp_px, cause, detail, sim_iso)
                                self._log_event(conn, client_id, "MISSED_TRADE", "warning", f"[{sym}] {sig_dir} blocked by Risk Model: {detail}", sim_iso)
                                decision_obj["blocked"] = cause
                            else:
                                sizing = sizer.calculate(
                                    target_risk=float(rm_chk["risk_amount"]),
                                    entry_price=entry_px,
                                    sl_price=sl_px,
                                    symbol_spec=spec,
                                )
                                if s_idx == 0:
                                    last_sizing_primary = sizing
                                if not sizing.get("matched"):
                                    cause = "RISK_MISMATCH"
                                    detail = f"Min lot risk exceeds target (${rm_chk['risk_amount']:.2f})"
                                    self._record_missed_trade(conn, client_id, sym, candle_ts, sig_dir, entry_px, sl_px, tp_px, cause, detail, sim_iso)
                                    self._log_event(conn, client_id, "MISSED_TRADE", "warning", f"[{sym}] {sig_dir} blocked by Position Sizer: {detail}", sim_iso)
                                    decision_obj["blocked"] = cause
                                else:
                                    lot = float(sizing["lot_size"])
                                    act_risk = float(sizing["actual_risk"])
                                    tier_lbl = str(rm_chk.get("tier") or "")
                                    conn.execute(
                                        """
                                        INSERT INTO replay_open_positions (
                                            client_id, magic_number, symbol, direction, lot,
                                            entry_price, sl_price, tp_price, risk_tier, risk_amount,
                                            open_time_unix, opened_at, comment
                                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            int(client_id), int(r["magic_number"]), sym, sig_dir, lot,
                                            round(entry_px, digits), round(sl_px, digits), round(tp_px, digits),
                                            tier_lbl, round(act_risk, 2), sim_unix, sim_iso, reason_str[:31],
                                        ),
                                    )
                                    self._log_event(
                                        conn, client_id, "ORDER_FILLED", "success",
                                        f"[{sym}] FILLED {sig_dir} {lot}L @ {round(entry_px, digits)} | SL {round(sl_px, digits)} | TP {round(tp_px, digits)} | Risk ${act_risk:.2f} ({reason_str})",
                                        sim_iso, {"symbol": sym, "direction": sig_dir, "entry": entry_px, "sl": sl_px, "tp": tp_px, "lot": lot, "risk": act_risk},
                                    )
                                    decision_obj["filled"] = True
                                    open_pos, open_risk, floating_pnl = self._compute_open_positions(conn, client_id, ds, sim_unix)
                        elif sig.get("spread_blocked"):
                            interesting_hit = True
                            self._record_missed_trade(conn, client_id, sym, sim_iso, "HOLD", bid, None, None, "SPREAD_TOO_HIGH", reason_str, sim_iso)

                        mkt_obj = {
                            "symbol": resolved_sym,
                            "bid": round(bid, digits),
                            "ask": round(ask, digits),
                            "spread": round(spread, digits),
                            "digits": digits,
                            "sim_unix": sim_unix,
                            "sim_iso": sim_iso,
                        }
                        if s_idx == 0:
                            last_market_primary = mkt_obj
                            last_decision_primary = decision_obj

                        # Stop early if Smart Event Jumper hit an event!
                        if stop_on_event and interesting_hit:
                            is_final_bar = True
                            stopped_reason = "EVENT_HIT"

                        if is_final_bar:
                            sym_open_now = [p for p in open_pos if str(p["symbol"]).upper() == sym.upper()]
                            _, _, _, strat_sup, price_chart, live_tracking = self._mtf_evaluator.evaluate_replay_step(
                                client_id=client_id,
                                cfg=cfg,
                                resolved_sym=resolved_sym,
                                tf=primary_tf,
                                tf_sec=tf_sec,
                                step_tf=step_tf,
                                step_tf_sec=step_tf_sec,
                                sim_unix=sim_unix,
                                full_mtf_store=sym_pack["mtf_store"],
                                bid=bid,
                                ask=ask,
                                digits=digits,
                                open_pos=sym_open_now,
                                build_visuals=True,
                            )
                            dd_now = dd.can_trade(dt=sim_dt)
                            rm_now = rm.get_next_risk(open_trades_count=len(open_pos), open_risk_amount=open_risk)
                            gates = [
                                {"gate": "Replay Engine", "passed": True, "detail": f"Sim {sim_iso[:19].replace('T', ' ')} UTC"},
                                {"gate": "Risk Tier", "passed": bool(rm_now.get("allowed")), "detail": f"{rm_now.get('tier')} (${rm_now.get('risk_amount', 0):.2f})"},
                                {"gate": "Daily Safeguard", "passed": bool(dd_now.get("allowed")), "detail": f"{dd_now.get('trades_today', 0)}/{dd.cfg['max_trades_daily']} trades"},
                                {"gate": "Spread Guard", "passed": bool((strat_sup or {}).get("spread_check", {}).get("passed", True)), "detail": str((strat_sup or {}).get("spread_check", {}).get("detail") or "OK")},
                            ]
                            sup_pack = {
                                "symbol_spec": spec,
                                "market": mkt_obj,
                                "strategy_supervision": strat_sup,
                                "readiness_gates": gates,
                                "price_chart": price_chart,
                                "live_tracking": live_tracking,
                                "last_decision": decision_obj,
                            }
                            last_assets_sup[sym] = sup_pack
                            if s_idx == 0:
                                last_sup_primary = sup_pack

                    if stop_on_event and interesting_hit:
                        break

                # Persist updated client state cleanly
                final_sim_u = int(timeline[cur_idx])
                new_replay_status = "COMPLETED" if cur_idx >= total_bars - 1 else (
                    "PAUSED" if (stop_on_event and stopped_reason == "EVENT_HIT") else r["replay_status"]
                )
                new_status = r["status"]
                if rm.halted:
                    new_status = "TARGET_HALTED" if "TARGET" in str(rm.halt_reason or "").upper() else "FLOOR_HALTED"
                    new_replay_status = "PAUSED"

                conn.execute(
                    """
                    UPDATE live_algo_clients
                    SET status = ?,
                        risk_state_json = ?,
                        dd_state_json = ?,
                        active_seconds = active_seconds + ?,
                        last_processed_bar_time = ?,
                        last_market_json = COALESCE(?, last_market_json),
                        last_sizing_json = COALESCE(?, last_sizing_json),
                        last_decision_json = COALESCE(?, last_decision_json),
                        last_supervision_json = COALESCE(?, last_supervision_json),
                        last_assets_supervision_json = COALESCE(?, last_assets_supervision_json),
                        replay_status = ?,
                        replay_bar_idx = ?,
                        replay_total_bars = ?,
                        replay_sim_unix = ?,
                        updated_at = ?
                    WHERE client_id = ?
                    """,
                    (
                        new_status,
                        json.dumps(rm.to_dict()),
                        json.dumps(dd.to_dict()),
                        steps_executed * step_tf_sec,
                        _unix_to_iso(final_sim_u),
                        json.dumps(last_market_primary, default=str) if last_market_primary else None,
                        json.dumps(last_sizing_primary, default=str) if last_sizing_primary else None,
                        json.dumps(last_decision_primary, default=str) if last_decision_primary else None,
                        json.dumps(last_sup_primary, default=str) if last_sup_primary else None,
                        json.dumps(last_assets_sup, default=str) if last_assets_sup else None,
                        new_replay_status,
                        cur_idx,
                        total_bars,
                        final_sim_u,
                        _now_iso(),
                        int(client_id),
                    ),
                )

            return {
                "stopped_reason": stopped_reason,
                "steps_executed": steps_executed,
                "bar_idx": cur_idx,
                "total_bars": total_bars,
                "sim_unix": int(timeline[cur_idx]),
                "replay_status": new_replay_status,
            }

    # ---------- Client CRUD & Replay Commands ----------
    def create_client(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            asset_mode_in = str(payload.get("asset_mode") or "single").strip().lower()
            raw_syms = payload.get("symbols")
            fallback_sym = str(payload.get("symbol") or "BTCUSDm").strip()
            symbols = self._normalize_symbols_list(raw_syms, fallback_symbol=fallback_sym)
            if not symbols:
                raise ValueError("At least one symbol is required")
            asset_mode = "multi" if (asset_mode_in == "multi" or len(symbols) > 1) else "single"
            primary_sym = symbols[0]

            timeframe = str(payload.get("timeframe") or "M5").strip().upper()
            if timeframe not in TIMEFRAME_MAP:
                raise ValueError(f"Unsupported timeframe: {timeframe}")

            strategy_id = str(payload.get("strategy_id") or "custom_alpha_v1").strip()
            strategy_cfg = dict(payload.get("strategy_config") or {})

            # Determine best step_tf for live sub-bar replay (e.g. M1 for M5, M3 for M15, M15 for H1)
            default_step_tf = "M1" if timeframe == "M5" else ("M3" if timeframe == "M15" else ("M15" if timeframe == "H1" else timeframe))
            step_tf = str(payload.get("replay_step_tf") or default_step_tf).strip().upper()
            if step_tf not in TIMEFRAME_MAP or TIMEFRAME_MAP[step_tf][1] > TIMEFRAME_MAP[timeframe][1]:
                step_tf = timeframe

            # Default 5-day historical window ending today if omitted
            today_utc = datetime.now(timezone.utc).date()
            date_to = str(payload.get("date_to") or payload.get("replay_date_to") or today_utc.isoformat()).strip()
            date_from = str(payload.get("date_from") or payload.get("replay_date_from") or (today_utc - timedelta(days=4)).isoformat()).strip()

            allocated = float(payload.get("allocated_capital") or 200.0)
            risk_cfg = dict(payload.get("risk_config") or {})
            risk_cfg.setdefault("allocated_capital", allocated)

            rm = create_risk_model(payload.get("risk_model_id") or "four_step_dynamic_risk_model", risk_cfg)
            dd = create_daily_drawdown_model(payload.get("daily_drawdown_id") or "daily_trade_safeguard", payload.get("daily_drawdown_config"))

            cfg: Dict[str, Any] = {
                "symbol": primary_sym,
                "symbols": symbols,
                "asset_mode": asset_mode,
                "timeframe": timeframe,
                "allocated_capital": allocated,
                "strategy_id": strategy_id,
                "strategy_config": strategy_cfg,
                "risk_model_id": payload.get("risk_model_id") or "four_step_dynamic_risk_model",
                "risk_config": rm.cfg,
                "daily_drawdown_id": payload.get("daily_drawdown_id") or "daily_trade_safeguard",
                "daily_drawdown_config": dd.cfg,
                "daily_bias_id": payload.get("daily_bias_id") or "none",
                "daily_bias_config": payload.get("daily_bias_config") or {},
                "position_sizer_id": payload.get("position_sizer_id") or "universal_position_sizer",
                "position_sizer_config": payload.get("position_sizer_config") or {"risk_tolerance": 2.0},
                "market_analysis_id": payload.get("market_analysis_id") or "market_structure_liquidity_marking",
                "market_analysis_config": payload.get("market_analysis_config") or {},
                "date_from": date_from,
                "date_to": date_to,
                "replay_step_tf": step_tf,
            }

            name = str(payload.get("name") or f"{primary_sym} {timeframe} Replay").strip()
            now_iso = _now_iso()

            with get_connection() as conn:
                mx = conn.execute("SELECT COALESCE(MAX(client_id), 0) AS m FROM live_algo_clients").fetchone()
                next_id = int(mx["m"]) + 1
                magic = MAGIC_BASE + next_id
                cur = conn.execute(
                    """
                    INSERT INTO live_algo_clients (
                        name, symbol, timeframe, magic_number, status, asset_mode, symbols_json,
                        started_at, active_seconds, config_json, risk_state_json, dd_state_json,
                        replay_date_from, replay_date_to, replay_step_tf, replay_status, replay_speed,
                        replay_bar_idx, replay_total_bars, replay_sim_unix, updated_at
                    ) VALUES (?, ?, ?, ?, 'RUNNING', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, 'PAUSED', 2.0, 0, 0, 0, ?)
                    """,
                    (
                        name, primary_sym, timeframe, magic, asset_mode, json.dumps(symbols),
                        now_iso, json.dumps(cfg), json.dumps(rm.to_dict()), json.dumps(dd.to_dict()),
                        date_from, date_to, step_tf, now_iso,
                    ),
                )
                cid = int(cur.lastrowid)
                self._log_event(
                    conn, cid, "CLIENT_CREATED", "info",
                    f"Replay Client '{name}' created ({', '.join(symbols)} | {timeframe} stepped by {step_tf} | {date_from} -> {date_to})",
                    now_iso,
                )

            # Immediately load MT5 historical dataset & evaluate Bar #0 so Live Tracking renders right away!
            try:
                self.step_client(cid, steps=1)
            except Exception as exc:
                # Roll back failed client creation cleanly if symbol/date has no MT5 bars
                self.delete_client(cid)
                raise exc

            snap = self.build_client_snapshot(cid)
            return snap or {"id": cid, "client_id": cid}

    def reset_client_replay(self, client_id: int) -> Dict[str, Any]:
        with self._lock:
            with get_connection() as conn:
                row_obj = conn.execute("SELECT * FROM live_algo_clients WHERE client_id = ?", (int(client_id),)).fetchone()
                if not row_obj:
                    raise ValueError(f"Client #{client_id} not found")
                r = dict(row_obj)
                cfg = _safe_json_loads(r["config_json"], {})
                rm = create_risk_model(cfg.get("risk_model_id") or "four_step_dynamic_risk_model", cfg.get("risk_config"))
                dd = create_daily_drawdown_model(cfg.get("daily_drawdown_id") or "daily_trade_safeguard", cfg.get("daily_drawdown_config"))
                conn.execute("DELETE FROM replay_open_positions WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_trades WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_events WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_missed_trades WHERE client_id = ?", (int(client_id),))
                now_iso = _now_iso()
                conn.execute(
                    """
                    UPDATE live_algo_clients
                    SET status = 'RUNNING',
                        risk_state_json = ?,
                        dd_state_json = ?,
                        active_seconds = 0,
                        replay_status = 'PAUSED',
                        replay_bar_idx = 0,
                        replay_sim_unix = 0,
                        updated_at = ?
                    WHERE client_id = ?
                    """,
                    (json.dumps(rm.to_dict()), json.dumps(dd.to_dict()), now_iso, int(client_id)),
                )
                self._log_event(conn, client_id, "REPLAY_RESET", "info", "Replay reset to start date with fresh capital", now_iso)
            self._mtf_evaluator.invalidate(client_id)
            self.step_client(client_id, steps=1)
            return self.build_client_snapshot(client_id) or {}

    def handle_action(self, client_id: int, action: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        act = str(action or "").strip().upper()
        if act == "FORCE_CLOSE":
            act = "FORCE_CLOSE_OPEN"
        elif act == "ROLLOVER":
            act = "ROLLOVER_CYCLE"
        pl = payload or {}
        with self._lock:
            with get_connection() as conn:
                row_obj = conn.execute("SELECT * FROM live_algo_clients WHERE client_id = ?", (int(client_id),)).fetchone()
                if not row_obj:
                    return False, f"Client #{client_id} not found", None
                r = dict(row_obj)

            if act == "REPLAY_PLAY":
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_status = 'PLAYING', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                return True, "Replay playing", self.build_client_snapshot(client_id)

            if act == "REPLAY_PAUSE":
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                return True, "Replay paused", self.build_client_snapshot(client_id)

            if act == "REPLAY_SPEED":
                spd = max(0.5, min(50.0, float(pl.get("speed") or 2.0)))
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_speed = ?, updated_at = ? WHERE client_id = ?", (spd, _now_iso(), int(client_id)))
                return True, f"Replay speed set to {spd}x", self.build_client_snapshot(client_id)

            if act == "REPLAY_STEP":
                raw_steps = int(pl.get("steps") or 1)
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                if raw_steps < 0:
                    cur_idx = int(r["replay_bar_idx"] or 0)
                    target_idx = max(1, cur_idx + raw_steps)
                    self.reset_client_replay(client_id)
                    if target_idx > 1:
                        self.step_client(client_id, steps=target_idx - 1)
                    return True, f"Stepped back to bar {target_idx}", self.build_client_snapshot(client_id)
                steps = max(1, min(500, raw_steps))
                res = self.step_client(client_id, steps=steps)
                return True, f"Stepped {res['steps_executed']} bar(s)", self.build_client_snapshot(client_id)

            if act == "REPLAY_JUMP_EVENT":
                max_scan = max(20, min(2000, int(pl.get("max_bars") or 600)))
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                res = self.step_client(client_id, steps=max_scan, stop_on_event=True)
                msg = "Jumped to next event" if res["stopped_reason"] == "EVENT_HIT" else f"Scanned {res['steps_executed']} bars"
                return True, msg, self.build_client_snapshot(client_id)

            if act == "REPLAY_RUN_ALL":
                cfg = _safe_json_loads(r["config_json"], {})
                ds = self._ensure_dataset_loaded(r, cfg)
                total_bars = len(ds["timeline"])
                from_start = bool(pl.get("from_start", True))
                cur_idx = int(r["replay_bar_idx"] or 0)
                if from_start or cur_idx >= total_bars - 1:
                    self.reset_client_replay(client_id)
                    cur_idx = 1
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE live_algo_clients SET replay_status = 'FAST_RUNNING', replay_total_bars = ?, updated_at = ? WHERE client_id = ?",
                        (total_bars, _now_iso(), int(client_id)),
                    )
                return True, f"Full backtest started ({total_bars} bars) — running live in background", self.build_client_snapshot(client_id)

            if act == "REPLAY_SEEK_TIME":
                cfg = _safe_json_loads(r["config_json"], {})
                ds = self._ensure_dataset_loaded(r, cfg)
                timeline: np.ndarray = ds["timeline"]
                raw_iso = str(pl.get("iso") or "").strip()
                lead_bars = max(0, min(50, int(pl.get("lead_bars", 5))))
                ts_unix = int(pl.get("unix") or 0)
                if ts_unix <= 0 and raw_iso:
                    try:
                        dt_obj = datetime.fromisoformat(raw_iso.replace("Z", "+00:00"))
                        if dt_obj.tzinfo is None:
                            dt_obj = dt_obj.replace(tzinfo=timezone.utc)
                        ts_unix = int(dt_obj.timestamp())
                    except Exception:
                        ts_unix = 0
                if ts_unix <= 0 or len(timeline) == 0:
                    return False, "Invalid timestamp for seek", None
                pos = int(np.searchsorted(timeline, ts_unix, side="left"))
                target_idx = max(1, min(len(timeline) - 1, pos - lead_bars))
                cur_idx = int(r["replay_bar_idx"] or 0)
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                if target_idx < cur_idx:
                    self.reset_client_replay(client_id)
                    if target_idx > 1:
                        self.step_client(client_id, steps=target_idx - 1)
                elif target_idx > cur_idx:
                    self.step_client(client_id, steps=target_idx - cur_idx)
                return True, f"Jumped to bar {target_idx} ({_unix_to_iso(int(timeline[target_idx]))})", self.build_client_snapshot(client_id)

            if act == "REPLAY_RESET":
                snap = self.reset_client_replay(client_id)
                return True, "Replay reset to start", snap

            if act == "REPLAY_SEEK":
                target_idx = int(pl.get("bar_idx") or 0)
                cur_idx = int(r["replay_bar_idx"])
                if target_idx < cur_idx:
                    self.reset_client_replay(client_id)
                    if target_idx > 1:
                        self.step_client(client_id, steps=target_idx - 1)
                elif target_idx > cur_idx:
                    self.step_client(client_id, steps=target_idx - cur_idx)
                return True, f"Seeked to bar {target_idx}", self.build_client_snapshot(client_id)

            if act == "PAUSE":
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET status = 'PAUSED', replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                    self._log_event(conn, client_id, "CLIENT_PAUSED", "warning", "Algo client paused", _now_iso())
                return True, "Client paused", self.build_client_snapshot(client_id)

            if act == "RESUME":
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET status = 'RUNNING', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                    self._log_event(conn, client_id, "CLIENT_RESUMED", "info", "Algo client resumed", _now_iso())
                return True, "Client resumed", self.build_client_snapshot(client_id)

            if act == "STOP":
                with get_connection() as conn:
                    conn.execute("UPDATE live_algo_clients SET status = 'STOPPED', replay_status = 'PAUSED', updated_at = ? WHERE client_id = ?", (_now_iso(), int(client_id)))
                    self._log_event(conn, client_id, "CLIENT_STOPPED", "warning", "Algo client stopped", _now_iso())
                return True, "Client stopped", self.build_client_snapshot(client_id)

            if act == "FORCE_CLOSE_OPEN":
                cfg = _safe_json_loads(r["config_json"], {})
                ds = self._ensure_dataset_loaded(r, cfg)
                rm = self._load_risk_model(cfg, _safe_json_loads(r["risk_state_json"], {}))
                dd = self._load_dd_model(cfg, _safe_json_loads(r["dd_state_json"], {}))
                sim_unix = int(r["replay_sim_unix"] or ds["timeline"][0])
                sim_iso = _unix_to_iso(sim_unix)
                sim_dt = datetime.fromtimestamp(sim_unix, tz=timezone.utc)
                with get_connection() as conn:
                    open_pos, _, _ = self._compute_open_positions(conn, client_id, ds, sim_unix)
                    for p in open_pos:
                        pnl = float(p["floating_pnl"])
                        rm.on_trade_closed(pnl)
                        dd.on_trade_closed(is_win=(pnl > 0), pnl=pnl, dt=sim_dt)
                        conn.execute("DELETE FROM replay_open_positions WHERE ticket = ?", (int(p["ticket"]),))
                        conn.execute(
                            """
                            INSERT INTO live_algo_trades (
                                client_id, position_ticket, symbol, direction, lot, entry_price, exit_price,
                                sl_price, tp_price, pnl, risk_tier, risk_amount, balance_after, opened_at, closed_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                int(client_id), int(p["ticket"]), p["symbol"], p["direction"], p["lot"],
                                p["entry_price"], p["current_price"], p["sl"], p["tp"],
                                pnl, p["risk_tier"], p["open_risk_usd"], round(float(rm.current_balance), 2),
                                p["opened_at"], sim_iso,
                            ),
                        )
                    conn.execute(
                        "UPDATE live_algo_clients SET risk_state_json = ?, dd_state_json = ?, updated_at = ? WHERE client_id = ?",
                        (json.dumps(rm.to_dict()), json.dumps(dd.to_dict()), _now_iso(), int(client_id)),
                    )
                    self._log_event(conn, client_id, "FORCE_CLOSE", "warning", f"Force closed {len(open_pos)} open virtual position(s)", sim_iso)
                return True, f"Force closed {len(open_pos)} position(s)", self.build_client_snapshot(client_id)

            if act == "ROLLOVER_CYCLE":
                cfg = _safe_json_loads(r["config_json"], {})
                rm = self._load_risk_model(cfg, _safe_json_loads(r["risk_state_json"], {}))
                rm.rollover()
                with get_connection() as conn:
                    conn.execute(
                        "UPDATE live_algo_clients SET status = 'RUNNING', risk_state_json = ?, updated_at = ? WHERE client_id = ?",
                        (json.dumps(rm.to_dict()), _now_iso(), int(client_id)),
                    )
                    self._log_event(conn, client_id, "CYCLE_ROLLOVER", "success", f"Rolled over to Cycle #{rm.cycle_number}", _now_iso())
                return True, f"Rolled over to Cycle #{rm.cycle_number}", self.build_client_snapshot(client_id)

            return False, f"Unknown action '{act}'", None

    def update_config(self, client_id: int, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            with get_connection() as conn:
                row_obj = conn.execute("SELECT * FROM live_algo_clients WHERE client_id = ?", (int(client_id),)).fetchone()
                if not row_obj:
                    raise ValueError(f"Client #{client_id} not found")
                r = dict(row_obj)
                cfg = _safe_json_loads(r["config_json"], {})
                for k in ("strategy_config", "risk_config", "daily_drawdown_config", "position_sizer_config", "market_analysis_id", "market_analysis_config", "daily_bias_id"):
                    if k in updates and updates[k] is not None:
                        cfg[k] = updates[k]
                date_from = str(updates.get("date_from") or r["replay_date_from"])
                date_to = str(updates.get("date_to") or r["replay_date_to"])
                step_tf = str(updates.get("replay_step_tf") or r["replay_step_tf"]).upper()
                cfg["date_from"] = date_from
                cfg["date_to"] = date_to
                cfg["replay_step_tf"] = step_tf
                conn.execute(
                    """
                    UPDATE live_algo_clients
                    SET config_json = ?, replay_date_from = ?, replay_date_to = ?, replay_step_tf = ?, updated_at = ?
                    WHERE client_id = ?
                    """,
                    (json.dumps(cfg), date_from, date_to, step_tf, _now_iso(), int(client_id)),
                )
            self._datasets.pop(int(client_id), None)
            self._mtf_evaluator.invalidate(int(client_id))
            return self.reset_client_replay(client_id)

    def delete_client(self, client_id: int) -> bool:
        with self._lock:
            self._datasets.pop(int(client_id), None)
            self._mtf_evaluator.invalidate(int(client_id))
            with get_connection() as conn:
                conn.execute("DELETE FROM replay_open_positions WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_trades WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_events WHERE client_id = ?", (int(client_id),))
                conn.execute("DELETE FROM live_algo_missed_trades WHERE client_id = ?", (int(client_id),))
                cur = conn.execute("DELETE FROM live_algo_clients WHERE client_id = ?", (int(client_id),))
                return cur.rowcount > 0

    # ---------- Snapshot Builder (100% Parity with Quant_Algo_Client `algo_clients.js`) ----------
    def build_client_snapshot(self, client_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            with get_connection() as conn:
                row = conn.execute("SELECT * FROM live_algo_clients WHERE client_id = ?", (int(client_id),)).fetchone()
                if not row:
                    return None
                r = dict(row)
                trades = [
                    dict(t)
                    for t in conn.execute(
                        "SELECT * FROM live_algo_trades WHERE client_id = ? ORDER BY deal_ticket ASC",
                        (int(client_id),),
                    ).fetchall()
                ]
                events = [
                    dict(e)
                    for e in conn.execute(
                        "SELECT id, event_type, severity, message, created_at FROM live_algo_events WHERE client_id = ? ORDER BY id DESC LIMIT 80",
                        (int(client_id),),
                    ).fetchall()
                ]
                missed_rows = [
                    dict(m)
                    for m in conn.execute(
                        """
                        SELECT id, symbol, candle_time, direction, signal_price, sl_price, tp_price,
                               cause_code, reason_detail, created_at
                        FROM live_algo_missed_trades
                        WHERE client_id = ?
                        ORDER BY id DESC LIMIT 60
                        """,
                        (int(client_id),),
                    ).fetchall()
                ]
                missed_counts = conn.execute(
                    "SELECT cause_code, COUNT(*) AS cnt FROM live_algo_missed_trades WHERE client_id = ? GROUP BY cause_code",
                    (int(client_id),),
                ).fetchall()
                missed_by_cause = {str(mc["cause_code"]): int(mc["cnt"]) for mc in missed_counts}
                missed_total = sum(missed_by_cause.values())

                cfg = _safe_json_loads(r["config_json"], {})
                asset_mode, symbols = self._extract_client_symbols(r, cfg)
                rm = self._load_risk_model(cfg, _safe_json_loads(r["risk_state_json"], {}))
                dd = self._load_dd_model(cfg, _safe_json_loads(r["dd_state_json"], {}))

                open_pos: List[Dict[str, Any]] = []
                open_risk = 0.0
                floating_pnl = 0.0
                ds = self._datasets.get(int(client_id))
                sim_unix = int(r["replay_sim_unix"] or 0)
                if ds is not None and sim_unix > 0:
                    open_pos, open_risk, floating_pnl = self._compute_open_positions(conn, int(client_id), ds, sim_unix)

            for tr in trades:
                if not tr.get("symbol"):
                    tr["symbol"] = r["symbol"]

            sizer_cfg = cfg.get("position_sizer_config") or {"risk_tolerance": 2.0}
            tol = float(sizer_cfg.get("risk_tolerance", 2.0))
            allocated = float(rm.allocated_capital)
            realized_total = round(float(rm.locked_profit_total) + float(rm.realized_pnl), 2)
            valuation_equity = round(allocated + realized_total + floating_pnl, 2)
            next_risk_info = rm.get_next_risk(open_trades_count=len(open_pos), open_risk_amount=open_risk)
            sim_dt = datetime.fromtimestamp(sim_unix, tz=timezone.utc) if sim_unix > 0 else datetime.now(timezone.utc)
            dd_status = dd.can_trade(dt=sim_dt)

            combined_stats = self._compute_trade_list_stats(trades, allocated)
            total_trades = combined_stats["trades"]
            wins = combined_stats["wins"]
            losses = combined_stats["losses"]
            wr_pct = combined_stats["win_rate"]

            eq_curve: List[Dict[str, Any]] = [{
                "trade_no": 0,
                "time": r.get("started_at") or r.get("updated_at"),
                "equity": round(allocated, 2),
                "pnl": 0.0,
                "outcome": "START",
                "direction": None,
                "tier": f"Base ({allocated:,.0f})",
                "risk": 0.0,
                "lot": 0.0,
            }]
            cum_pnl = 0.0
            for idx, tr in enumerate(trades, start=1):
                p = float(tr["pnl"])
                cum_pnl = round(cum_pnl + p, 2)
                eq_curve.append({
                    "trade_no": idx,
                    "time": tr["closed_at"],
                    "equity": round(allocated + cum_pnl, 2),
                    "pnl": round(p, 2),
                    "outcome": "WIN" if p > 0 else "LOSS",
                    "direction": tr["direction"],
                    "tier": tr.get("risk_tier") or "",
                    "risk": float(tr.get("risk_amount") or 0.0),
                    "lot": float(tr["lot"]),
                })

            nxt_risk_val = float(next_risk_info.get("risk_amount", 0.0))
            risk_overview = self._build_risk_overview(rm, open_pos, open_risk, floating_pnl, VIRTUAL_MAIN_BALANCE_DEFAULT)
            sup_blob = _safe_json_loads(r.get("last_supervision_json"), {})

            def _enrich_price_chart(pc_raw: Any, pc_open: List[Dict[str, Any]], pc_trades: List[Dict[str, Any]]) -> Any:
                if not isinstance(pc_raw, dict) or not pc_raw.get("times"):
                    return pc_raw
                t_min = int(pc_raw["times"][0])
                t_max = int(pc_raw["times"][-1]) + int(pc_raw.get("timeframe_seconds") or 300)
                mk_list: List[Dict[str, Any]] = []
                for tr in pc_trades[-60:]:
                    try:
                        ts_iso = tr.get("opened_at") or tr.get("closed_at")
                        t_unix = int(datetime.fromisoformat(str(ts_iso).replace("Z", "+00:00")).timestamp())
                    except Exception:
                        continue
                    if t_min <= t_unix <= t_max:
                        mk_list.append({
                            "time_unix": t_unix,
                            "price": float(tr.get("entry_price") or tr.get("exit_price") or 0.0),
                            "direction": tr["direction"],
                            "outcome": "WIN" if float(tr["pnl"]) > 0 else "LOSS",
                            "pnl": round(float(tr["pnl"]), 2),
                            "lot": float(tr["lot"]),
                            "deal_ticket": int(tr["deal_ticket"]),
                        })
                return {
                    **pc_raw,
                    "open_levels": [
                        {"ticket": p["ticket"], "direction": p["direction"], "entry": p["entry_price"], "sl": p["sl"], "tp": p["tp"], "lot": p["lot"]}
                        for p in pc_open
                    ],
                    "trade_markers": mk_list,
                }

            primary_sym_open = [p for p in open_pos if str(p.get("symbol") or "").upper() == str(r["symbol"]).upper()] if asset_mode == "multi" else open_pos
            primary_sym_trades = [tr for tr in trades if str(tr.get("symbol") or "").upper() == str(r["symbol"]).upper()] if asset_mode == "multi" else trades
            price_chart = _enrich_price_chart(sup_blob.get("price_chart"), primary_sym_open, primary_sym_trades)

            central_summary: Optional[Dict[str, Any]] = None
            assets_data: Optional[Dict[str, Any]] = None
            if asset_mode == "multi":
                assets_sup_blob = _safe_json_loads(r.get("last_assets_supervision_json"), {}) or {}
                per_asset_stats: List[Dict[str, Any]] = []
                assets_data = {}
                for sym in symbols:
                    sym_up = sym.upper()
                    sym_open = [p for p in open_pos if str(p.get("symbol") or "").upper() == sym_up]
                    sym_trades = [tr for tr in trades if str(tr.get("symbol") or "").upper() == sym_up]
                    sym_float = round(sum(float(p.get("floating_pnl") or 0.0) for p in sym_open), 2)
                    sym_open_risk = round(sum(float(p.get("open_risk_usd") or 0.0) for p in sym_open), 2)
                    st_s = self._compute_trade_list_stats(sym_trades, allocated)
                    stat_row = {
                        "symbol": sym,
                        "trades": st_s["trades"],
                        "wins": st_s["wins"],
                        "losses": st_s["losses"],
                        "win_rate": st_s["win_rate"],
                        "realized_pnl": st_s["realized_pnl"],
                        "floating_pnl": sym_float,
                        "net_pnl": round(st_s["realized_pnl"] + sym_float, 2),
                        "profit_factor": st_s["profit_factor"],
                        "max_drawdown": st_s["max_drawdown"],
                        "open_positions_count": len(sym_open),
                        "open_risk_usd": sym_open_risk,
                    }
                    per_asset_stats.append(stat_row)
                    asup = assets_sup_blob.get(sym) if isinstance(assets_sup_blob.get(sym), dict) else {}
                    sym_pc = _enrich_price_chart(asup.get("price_chart"), sym_open, sym_trades)
                    sym_lt = asup.get("live_tracking")
                    assets_data[sym] = {
                        "symbol": sym,
                        "symbol_spec": asup.get("symbol_spec") or {},
                        "market": asup.get("market") or {},
                        "indicators": (sym_lt.get("ind") if isinstance(sym_lt, dict) else {}) or {},
                        "checks": (sym_lt.get("checks") if isinstance(sym_lt, dict) else []) or [],
                        "mtf_panes": (sym_lt.get("mtf_panes") if isinstance(sym_lt, dict) else []) or [],
                        "strategy_supervision": asup.get("strategy_supervision"),
                        "readiness_gates": asup.get("readiness_gates"),
                        "price_chart": sym_pc,
                        "live_tracking": sym_lt,
                        "last_decision": asup.get("last_decision") or {},
                        "open_positions": sym_open,
                        "trade_history": list(reversed(sym_trades[-60:])),
                        "equity_curve": eq_curve[-150:],
                        "stats": stat_row,
                    }
                central_summary = {
                    "equity": valuation_equity,
                    "balance": round(float(rm.current_balance), 2),
                    "allocated_capital": round(allocated, 2),
                    "open_risk_amount": open_risk,
                    "effective_balance": round(max(0.0, float(rm.current_balance) - open_risk), 2),
                    "realized_pnl": realized_total,
                    "floating_pnl": floating_pnl,
                    "net_pnl": round(realized_total + floating_pnl, 2),
                    "total_trades": total_trades,
                    "wins": wins,
                    "losses": losses,
                    "win_rate": wr_pct,
                    "profit_factor": combined_stats["profit_factor"],
                    "max_drawdown": combined_stats["max_drawdown"],
                    "daily_trades": int(dd_status.get("trades_today", 0)),
                    "daily_losses": int(dd_status.get("losses_today", 0)),
                    "equity_curve": eq_curve[-200:],
                    "per_asset_stats": per_asset_stats,
                }

            bar_idx = int(r["replay_bar_idx"] or 0)
            tot_bars = int(r["replay_total_bars"] or 0)
            pct = round((100.0 * bar_idx / max(1, tot_bars - 1)), 1) if tot_bars > 1 else 0.0

            telemetry: Dict[str, Any] = {
                "client_id": int(r["client_id"]),
                "name": r["name"],
                "symbol": r["symbol"],
                "asset_mode": asset_mode,
                "symbols": symbols,
                "timeframe": r["timeframe"],
                "magic_number": int(r["magic_number"]),
                "status": r["status"],
                "started_at": r["started_at"],
                "active_seconds": int(r["active_seconds"] or 0),
                "allocated_capital": round(allocated, 2),
                "allocated_pct_of_main": round((100.0 * allocated / VIRTUAL_MAIN_BALANCE_DEFAULT), 2),
                "live_balance_usd": VIRTUAL_MAIN_BALANCE_DEFAULT,
                "cycle_balance": round(float(rm.current_balance), 2),
                "locked_profit_total": round(float(rm.locked_profit_total), 2),
                "cycle_number": int(rm.cycle_number),
                "realized_pnl": realized_total,
                "floating_pnl": floating_pnl,
                "valuation_equity": valuation_equity,
                "net_pnl": round(realized_total + floating_pnl, 2),
                "return_pct": round((100.0 * (realized_total + floating_pnl) / allocated), 2) if allocated > 0 else 0.0,
                "current_tier": str(next_risk_info.get("tier") or rm.get_tier(rm.current_balance)["step_name"]),
                "next_trade_risk": round(nxt_risk_val, 2),
                "next_risk_band": [round(max(0.0, nxt_risk_val - tol), 2), round(nxt_risk_val, 2)],
                "risk_tolerance": tol,
                "risk_halted": bool(rm.halted),
                "halt_reason": rm.halt_reason,
                "open_trades_count": len(open_pos),
                "open_risk_amount": open_risk,
                "open_positions": open_pos,
                "daily_safeguard": {
                    **dd_status,
                    "max_trades_daily": int(dd.cfg["max_trades_daily"]),
                    "max_daily_losses": int(dd.cfg["max_daily_losses"]),
                    "min_trades_for_win_rate": int(dd.cfg["min_trades_for_win_rate"]),
                    "min_win_rate_pct": float(dd.cfg["min_win_rate_pct"]),
                    "reset_hour_bdt": int(dd.cfg["reset_hour_bdt"]),
                },
                "stats": {
                    "total_trades": total_trades,
                    "wins": wins,
                    "losses": losses,
                    "win_rate_pct": wr_pct,
                    "profit_factor": combined_stats["profit_factor"],
                    "max_drawdown": combined_stats["max_drawdown"],
                },
                "market": _safe_json_loads(r.get("last_market_json"), {}),
                "last_sizing": _safe_json_loads(r.get("last_sizing_json"), None),
                "last_decision": _safe_json_loads(r.get("last_decision_json"), {}),
                "strategy_supervision": sup_blob.get("strategy_supervision"),
                "readiness_gates": sup_blob.get("readiness_gates"),
                "risk_overview": risk_overview,
                "price_chart": price_chart,
                "live_tracking": sup_blob.get("live_tracking"),
                "equity_curve": eq_curve,
                "trades": list(reversed(trades)),
                "events": events,
                "missed_trades_summary": {"total": missed_total, "by_cause": missed_by_cause},
                "missed_trades": missed_rows,
                "replay": {
                    "status": r["replay_status"],
                    "speed": float(r["replay_speed"] or 2.0),
                    "bar_idx": bar_idx,
                    "total_bars": tot_bars,
                    "pct": pct,
                    "sim_unix": sim_unix,
                    "sim_iso": _unix_to_iso(sim_unix) if sim_unix > 0 else "",
                    "date_from": r["replay_date_from"],
                    "date_to": r["replay_date_to"],
                    "step_tf": r["replay_step_tf"],
                },
                "updated_at": r["updated_at"],
            }
            if central_summary is not None:
                telemetry["central_summary"] = central_summary
            if assets_data is not None:
                telemetry["assets_data"] = assets_data

            # Return BOTH PHP-wrapper fields AND telemetry dict so `algo_clients.js` works 100% natively!
            return {
                "id": int(r["client_id"]),
                "client_id": int(r["client_id"]),
                "name": r["name"],
                "symbol": r["symbol"],
                "asset_mode": asset_mode,
                "symbols": symbols,
                "timeframe": r["timeframe"],
                "magic_number": int(r["magic_number"]),
                "status": r["status"],
                "allocated_capital": round(allocated, 2),
                "strategy_id": cfg.get("strategy_id") or "custom_alpha_v1",
                "strategy_config": cfg.get("strategy_config") or {},
                "risk_model_id": cfg.get("risk_model_id") or "four_step_dynamic_risk_model",
                "risk_config": cfg.get("risk_config") or {},
                "daily_drawdown_id": cfg.get("daily_drawdown_id") or "daily_trade_safeguard",
                "daily_drawdown_config": cfg.get("daily_drawdown_config") or {},
                "position_sizer_id": cfg.get("position_sizer_id") or "universal_position_sizer",
                "position_sizer_config": cfg.get("position_sizer_config") or {},
                "market_analysis_id": cfg.get("market_analysis_id") or "market_structure_liquidity_marking",
                "daily_bias_id": cfg.get("daily_bias_id") or "none",
                "config": cfg,
                "replay": telemetry["replay"],
                "telemetry": telemetry,
                "created_at": r["started_at"],
                "updated_at": r["updated_at"],
            }

    def list_clients(self) -> Dict[str, Any]:
        with get_connection() as conn:
            ids = [int(r["client_id"]) for r in conn.execute("SELECT client_id FROM live_algo_clients ORDER BY client_id DESC").fetchall()]
        clients = [c for cid in ids if (c := self.build_client_snapshot(cid)) is not None]
        active_syms: List[str] = []
        tot_alloc = 0.0
        tot_val = 0.0
        for c in clients:
            if str(c["status"]).upper() != "STOPPED":
                active_syms.extend(c.get("symbols") or [c["symbol"]])
                tot_alloc += float(c["allocated_capital"])
                tot_val += float((c.get("telemetry") or {}).get("valuation_equity", c["allocated_capital"]))
        return {
            "clients": clients,
            "active_symbols": sorted(set(active_syms)),
            "algo_budget": VIRTUAL_MAIN_BALANCE_DEFAULT,
            "algo_budget_used": round(tot_alloc, 2),
            "algo_used_valuation": round(tot_val, 2),
            "algo_budget_remaining": round(max(0.0, VIRTUAL_MAIN_BALANCE_DEFAULT - tot_alloc), 2),
            "total_allocated_valuation": round(tot_val, 2),
            "total_starting_allocated": round(tot_alloc, 2),
            "total_allocated": round(tot_val, 2),
            "live_balance_usd": VIRTUAL_MAIN_BALANCE_DEFAULT,
            "remaining_unallocated": round(max(0.0, VIRTUAL_MAIN_BALANCE_DEFAULT - tot_val), 2),
            "unallocated_balance_usd": round(max(0.0, VIRTUAL_MAIN_BALANCE_DEFAULT - tot_val), 2),
            "mt5_account_mode": "REPLAY",
        }

    def get_analytics(self) -> Dict[str, Any]:
        lst = self.list_clients()
        clients = lst["clients"]
        running = sum(1 for c in clients if c["status"] == "RUNNING")
        paused = sum(1 for c in clients if c["status"] == "PAUSED")
        stopped = sum(1 for c in clients if c["status"] == "STOPPED")
        tot_alloc = sum(float(c["allocated_capital"]) for c in clients)
        tot_real = sum(float((c.get("telemetry") or {}).get("realized_pnl", 0.0)) for c in clients)
        tot_float = sum(float((c.get("telemetry") or {}).get("floating_pnl", 0.0)) for c in clients)
        tot_trades = sum(int(((c.get("telemetry") or {}).get("stats") or {}).get("total_trades", 0)) for c in clients)
        tot_wins = sum(int(((c.get("telemetry") or {}).get("stats") or {}).get("wins", 0)) for c in clients)
        return {
            "summary": {
                "total_clients": len(clients),
                "running": running,
                "paused": paused,
                "stopped": stopped,
                "total_allocated": round(tot_alloc, 2),
                "total_realized_pnl": round(tot_real, 2),
                "total_floating_pnl": round(tot_float, 2),
                "total_net_pnl": round(tot_real + tot_float, 2),
                "total_trades": tot_trades,
                "total_wins": tot_wins,
                "win_rate_pct": round((100.0 * tot_wins / tot_trades), 2) if tot_trades > 0 else 0.0,
            },
            "clients": clients,
        }


replay_algo_engine = ReplayAlgoEngine()
