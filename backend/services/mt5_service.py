import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import MetaTrader5 as mt5
from core.config import settings
from core.logger import get_logger

logger = get_logger("services.mt5_service")

POPULAR_BASES = [
    "XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF",
    "NZDUSD", "EURJPY", "GBPJPY", "EURGBP", "BTCUSD", "ETHUSD", "USOIL",
    "US30", "USTEC", "US500", "XAGUSD",
]


class MT5Service:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._initialized = False

    def ensure_initialized(self) -> Tuple[bool, str]:
        with self._lock:
            if self._initialized and mt5.terminal_info() is not None:
                return True, "Connected"

            ok = mt5.initialize(path=settings.MT5_PATH)
            if not ok:
                err = mt5.last_error()
                self._initialized = False
                logger.error("MT5 initialize failed: %s", err)
                return False, f"MT5 initialize failed: {err}"

            self._initialized = True
            return True, "Initialized"

    def shutdown(self) -> None:
        with self._lock:
            if self._initialized:
                mt5.shutdown()
                self._initialized = False

    def _detect_suffix_and_cent(self, account_info: Any, symbols: Optional[Tuple[Any, ...]]) -> Tuple[bool, str]:
        """
        Dynamically detect Exness Standard (m), Standard Cent (c), or plain symbols
        without hardcoding any suffix.
        """
        currency = (getattr(account_info, "currency", "") or "").upper()
        cent_currencies = {"USC", "CENT", "EUC", "GBC", "USX"}

        c_hits = 0
        m_hits = 0
        plain_hits = 0

        if symbols:
            names = {s.name for s in symbols if getattr(s, "trade_mode", 0) != 0}
            if not names:
                names = {s.name for s in symbols}

            probe_bases = ("EURUSD", "XAUUSD", "GBPUSD", "USDJPY", "BTCUSD")
            for base in probe_bases:
                if f"{base}c" in names:
                    c_hits += 1
                if f"{base}m" in names:
                    m_hits += 1
                if base in names:
                    plain_hits += 1

            # Fallback suffix vote across all tradable symbols if standard pairs absent
            if c_hits == 0 and m_hits == 0 and plain_hits == 0:
                for n in list(names)[:100]:
                    if len(n) >= 7 and n.endswith("c") and n[:-1].isupper():
                        c_hits += 1
                    elif len(n) >= 7 and n.endswith("m") and n[:-1].isupper():
                        m_hits += 1

        if currency in cent_currencies or (c_hits > 0 and c_hits >= m_hits):
            return True, "c"
        if m_hits > 0 and m_hits >= plain_hits:
            return False, "m"
        return (currency in cent_currencies), ""

    def get_account_info(self) -> Dict[str, Any]:
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            term = mt5.terminal_info()
            acc = mt5.account_info()
            if acc is None:
                raise RuntimeError(f"MT5 account_info() returned None: {mt5.last_error()}")

            symbols = mt5.symbols_get()
            is_cent, symbol_suffix = self._detect_suffix_and_cent(acc, symbols)

            balance = round(float(acc.balance), 2)
            equity = round(float(acc.equity), 2)
            balance_usd = round(balance / 100.0, 2) if is_cent else balance
            equity_usd = round(equity / 100.0, 2) if is_cent else equity
            margin = round(float(acc.margin), 2)
            margin_usd = round(margin / 100.0, 2) if is_cent else margin
            margin_free = round(float(acc.margin_free), 2)
            profit = round(float(acc.profit), 2)
            profit_usd = round(profit / 100.0, 2) if is_cent else profit

            login_str = str(acc.login)
            masked_login = ("*" * max(0, len(login_str) - 3)) + login_str[-3:] if len(login_str) > 3 else "***"

            return {
                "login_masked": masked_login,
                "name": getattr(acc, "name", ""),
                "server": acc.server,
                "company": acc.company,
                "currency": acc.currency,
                "leverage": int(acc.leverage),
                "trade_mode": int(acc.trade_mode),
                "is_demo": int(acc.trade_mode) == 0,
                "connected": bool(term.connected) if term else False,
                "trade_allowed": bool(term.trade_allowed) if term else False,
                "account_category": "cent" if is_cent else "standard",
                "is_cent": bool(is_cent),
                "account_unit": "Cent (USC)" if is_cent else "Dollar (USD)",
                "symbol_suffix": symbol_suffix,
                "balance": balance,
                "equity": equity,
                "balance_usd": balance_usd,
                "equity_usd": equity_usd,
                "margin": margin,
                "margin_usd": margin_usd,
                "margin_free": margin_free,
                "profit": profit,
                "profit_usd": profit_usd,
                "positions_total": int(mt5.positions_total() or 0),
            }

    def resolve_symbol(self, name: str) -> Tuple[str, Any]:
        """
        Resolves EURUSD / EURUSDm / EURUSDc / XAUUSD / XAUUSDm / XAUUSDc
        to the active account's exact tradable broker symbol.
        """
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            raw = (name or "").strip()
            if not raw:
                raise ValueError("Symbol name cannot be empty")

            acc = mt5.account_info()
            symbols = mt5.symbols_get() or ()
            _, active_suffix = self._detect_suffix_and_cent(acc, symbols)

            # Strip trailing broker suffix ('m' or 'c') to get canonical base
            base = raw
            if len(raw) >= 4 and raw[-1] in ("m", "c") and raw[:-1].isupper():
                base = raw[:-1]
            elif len(raw) >= 4 and raw[-1].lower() in ("m", "c") and raw[:-1].isalpha():
                base = raw[:-1].upper()
            else:
                base = raw.upper()

            candidates = []
            if active_suffix:
                candidates.append(f"{base}{active_suffix}")
            candidates.extend([raw, base, f"{base}m", f"{base}c"])

            seen = set()
            for cand in candidates:
                if cand in seen:
                    continue
                seen.add(cand)
                info = mt5.symbol_info(cand)
                if info is not None and getattr(info, "trade_mode", 0) != 0:
                    mt5.symbol_select(cand, True)
                    return cand, info

            # Case-insensitive fallback across broker catalog
            lower_map = {s.name.lower(): s for s in symbols if getattr(s, "trade_mode", 0) != 0}
            for cand in candidates:
                hit = lower_map.get(cand.lower())
                if hit is not None:
                    mt5.symbol_select(hit.name, True)
                    return hit.name, mt5.symbol_info(hit.name)

            raise ValueError(f"Symbol '{name}' not tradable on active broker account (suffix='{active_suffix}')")

    def get_symbols(self, limit: int = 120) -> List[Dict[str, Any]]:
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            acc = mt5.account_info()
            all_syms = mt5.symbols_get() or ()
            _, active_suffix = self._detect_suffix_and_cent(acc, all_syms)

            tradable = [s for s in all_syms if getattr(s, "trade_mode", 0) != 0]
            if active_suffix:
                suffix_filtered = [s for s in tradable if s.name.endswith(active_suffix)]
                if suffix_filtered:
                    tradable = suffix_filtered

            popular_ordered = [f"{b}{active_suffix}" for b in POPULAR_BASES]
            pop_rank = {sym: idx for idx, sym in enumerate(popular_ordered)}

            tradable.sort(key=lambda s: (pop_rank.get(s.name, 9999), not s.visible, s.name))
            selected = tradable[:limit]

            result: List[Dict[str, Any]] = []
            for s in selected:
                tk = mt5.symbol_info_tick(s.name) if s.visible else None
                result.append(
                    {
                        "name": s.name,
                        "description": s.description,
                        "digits": int(s.digits),
                        "volume_min": float(s.volume_min),
                        "volume_max": float(s.volume_max),
                        "volume_step": float(s.volume_step),
                        "bid": float(tk.bid) if tk else float(s.bid),
                        "ask": float(tk.ask) if tk else float(s.ask),
                    }
                )
            return result

    def get_tradable_symbol_catalog(self, limit: int = 150) -> List[Dict[str, Any]]:
        """Lightweight tradable symbol catalog for web backtest picker (no per-symbol tick calls)."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            acc = mt5.account_info()
            all_syms = mt5.symbols_get() or ()
            _, active_suffix = self._detect_suffix_and_cent(acc, all_syms)

            tradable = [s for s in all_syms if getattr(s, "trade_mode", 0) != 0]
            if active_suffix:
                suffix_filtered = [s for s in tradable if s.name.endswith(active_suffix)]
                if suffix_filtered:
                    tradable = suffix_filtered

            def _cat_rank(path_str: str) -> Tuple[int, str]:
                pl = (path_str or "").lower()
                if "crypto" in pl:
                    return (0, "Crypto")
                if "forex" in pl:
                    return (1, "Forex")
                if "metal" in pl:
                    return (2, "Metals")
                if "indic" in pl or "index" in pl:
                    return (3, "Indices")
                if "energ" in pl or "oil" in pl:
                    return (4, "Energies")
                return (5, "Other")

            popular_ordered = [f"{b}{active_suffix}" for b in ["BTCUSD", "ETHUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "XAUUSD", "US30", "USTEC", "US500", "USOIL"]]
            pop_rank = {sym: idx for idx, sym in enumerate(popular_ordered)}

            tradable.sort(key=lambda s: (pop_rank.get(s.name, 9999), _cat_rank(getattr(s, "path", ""))[0], not s.visible, s.name))
            selected = tradable[:limit]

            return [
                {
                    "name": s.name,
                    "description": getattr(s, "description", "") or "",
                    "path": getattr(s, "path", "") or "",
                    "category": _cat_rank(getattr(s, "path", ""))[1],
                }
                for s in selected
            ]

    def get_symbol_spec(self, symbol: str) -> Dict[str, Any]:
        """Return live Exness-exact symbol contract & tick specification for lot/SL/TP calculations."""
        with self._lock:
            resolved_sym, info = self.resolve_symbol(symbol)
            mt5.symbol_select(resolved_sym, True)
            tick = mt5.symbol_info_tick(resolved_sym)
            acc = mt5.account_info()
            curr = (getattr(acc, "currency", "") or "").upper() if acc else ""
            is_cent = curr in ("USC", "CENT", "EUC", "GBC", "USX")
            digits = int(info.digits)
            bid = round(float(tick.bid), digits) if tick and tick.bid > 0 else round(float(info.bid), digits)
            ask = round(float(tick.ask), digits) if tick and tick.ask > 0 else round(float(info.ask), digits)
            spread = round(max(0.0, ask - bid), digits)
            raw_tick_val = float(info.trade_tick_value)
            tick_val_usd = round(raw_tick_val / 100.0, 8) if is_cent else raw_tick_val
            stops_level = int(getattr(info, "trade_stops_level", 0) or 0)
            min_stop_dist = round(stops_level * float(info.point), digits)
            return {
                "symbol": resolved_sym,
                "bid": bid,
                "ask": ask,
                "spread": spread,
                "digits": digits,
                "point": float(info.point),
                "stops_level": stops_level,
                "min_stop_dist": min_stop_dist,
                "contract_size": float(getattr(info, "trade_contract_size", 0.0) or 0.0),
                "volume_min": float(info.volume_min),
                "volume_max": float(info.volume_max),
                "volume_step": float(info.volume_step),
                "tick_value": tick_val_usd,
                "tick_value_raw": raw_tick_val,
                "tick_size": float(info.trade_tick_size),
                "is_cent": is_cent,
            }

    def get_positions(self, magic: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            acc = mt5.account_info()
            symbols = mt5.symbols_get() or ()
            is_cent, _ = self._detect_suffix_and_cent(acc, symbols)

            positions = mt5.positions_get()
            if positions is None:
                return []

            rows: List[Dict[str, Any]] = []
            for p in positions:
                if magic is not None and int(getattr(p, "magic", 0)) != int(magic):
                    continue
                profit = round(float(p.profit), 2)
                rows.append(
                    {
                        "ticket": int(p.ticket),
                        "symbol": p.symbol,
                        "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                        "volume": float(p.volume),
                        "price_open": float(p.price_open),
                        "price_current": float(p.price_current),
                        "sl": float(p.sl),
                        "tp": float(p.tp),
                        "profit": profit,
                        "profit_usd": round(profit / 100.0, 2) if is_cent else profit,
                        "swap": round(float(p.swap), 2),
                        "time": int(p.time),
                        "magic": int(p.magic),
                        "comment": p.comment,
                    }
                )
            return rows

    def get_pending_orders(self, magic: Optional[int] = None) -> List[Dict[str, Any]]:
        """Fetch active MT5 pending orders, optionally filtered by magic number."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            orders = mt5.orders_get()
            if orders is None:
                return []

            type_names = {
                mt5.ORDER_TYPE_BUY_LIMIT: ("BUY_LIMIT", "BUY"),
                mt5.ORDER_TYPE_SELL_LIMIT: ("SELL_LIMIT", "SELL"),
                mt5.ORDER_TYPE_BUY_STOP: ("BUY_STOP", "BUY"),
                mt5.ORDER_TYPE_SELL_STOP: ("SELL_STOP", "SELL"),
                mt5.ORDER_TYPE_BUY_STOP_LIMIT: ("BUY_STOP_LIMIT", "BUY"),
                mt5.ORDER_TYPE_SELL_STOP_LIMIT: ("SELL_STOP_LIMIT", "SELL"),
            }
            rows: List[Dict[str, Any]] = []
            for o in orders:
                if magic is not None and int(getattr(o, "magic", 0)) != int(magic):
                    continue
                o_type_str, side_str = type_names.get(int(o.type), (str(o.type), "BUY"))
                rows.append(
                    {
                        "ticket": int(o.ticket),
                        "symbol": o.symbol,
                        "order_type": o_type_str,
                        "direction": side_str,
                        "lot": float(o.volume_current),
                        "volume": float(o.volume_current),
                        "entry_price": float(o.price_open),
                        "price_open": float(o.price_open),
                        "current_price": float(o.price_current),
                        "sl": float(o.sl),
                        "tp": float(o.tp),
                        "time_setup": int(o.time_setup),
                        "magic": int(o.magic),
                        "comment": str(o.comment or ""),
                    }
                )
            return rows

    def _candidate_filling_modes(self, symbol_info: Any) -> List[int]:
        fm = int(getattr(symbol_info, "filling_mode", 0))
        modes: List[int] = []
        if fm & 1:
            modes.append(mt5.ORDER_FILLING_FOK)
        if fm & 2:
            modes.append(mt5.ORDER_FILLING_IOC)
        if mt5.ORDER_FILLING_IOC not in modes:
            modes.append(mt5.ORDER_FILLING_IOC)
        if mt5.ORDER_FILLING_FOK not in modes:
            modes.append(mt5.ORDER_FILLING_FOK)
        modes.append(mt5.ORDER_FILLING_RETURN)
        return modes

    def _send_with_auto_filling(self, request: Dict[str, Any], symbol_info: Any, prefer_return: bool = False) -> Any:
        modes = self._candidate_filling_modes(symbol_info)
        if prefer_return:
            modes = [mt5.ORDER_FILLING_RETURN] + [m for m in modes if m != mt5.ORDER_FILLING_RETURN]
        last_res = None
        for mode in modes:
            req = dict(request)
            req["type_filling"] = mode
            res = mt5.order_send(req)
            last_res = res
            if res is not None and res.retcode == mt5.TRADE_RETCODE_DONE:
                return res
            # 10030 = TRADE_RETCODE_INVALID_FILL -> try next filling mode
            if res is not None and res.retcode != mt5.TRADE_RETCODE_INVALID_FILL:
                return res
        return last_res

    def open_position(
        self,
        symbol: str,
        side: str,
        volume: float,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
        comment: str = "MT5-VPS",
        magic: int = 202604,
    ) -> Dict[str, Any]:
        with self._lock:
            resolved_sym, sym_info = self.resolve_symbol(symbol)
            side_up = (side or "").strip().upper()
            if side_up not in ("BUY", "SELL"):
                raise ValueError("side must be 'BUY' or 'SELL'")

            tick = mt5.symbol_info_tick(resolved_sym)
            if tick is None or (tick.ask == 0 and tick.bid == 0):
                time.sleep(0.5)
                tick = mt5.symbol_info_tick(resolved_sym)
            if tick is None or (tick.ask == 0 and tick.bid == 0):
                raise RuntimeError(f"No live market tick available for {resolved_sym}")

            digits = int(sym_info.digits)
            order_type = mt5.ORDER_TYPE_BUY if side_up == "BUY" else mt5.ORDER_TYPE_SELL
            price = round(float(tick.ask if side_up == "BUY" else tick.bid), digits)

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": resolved_sym,
                "volume": float(volume),
                "type": order_type,
                "price": price,
                "deviation": 30,
                "magic": int(magic),
                "comment": (comment or "MT5-VPS")[:31],
                "type_time": mt5.ORDER_TIME_GTC,
            }
            if sl is not None and float(sl) > 0:
                req["sl"] = round(float(sl), digits)
            if tp is not None and float(tp) > 0:
                req["tp"] = round(float(tp), digits)

            res = self._send_with_auto_filling(req, sym_info)
            if res is None:
                raise RuntimeError(f"mt5.order_send returned None: {mt5.last_error()}")
            if res.retcode != mt5.TRADE_RETCODE_DONE:
                raise RuntimeError(f"Order rejected (retcode={res.retcode}): {res.comment}")

            return {
                "order": int(res.order),
                "deal": int(res.deal),
                "symbol": resolved_sym,
                "side": side_up,
                "order_type": side_up,
                "volume": float(res.volume),
                "price": float(res.price),
                "sl": req.get("sl"),
                "tp": req.get("tp"),
                "magic": int(magic),
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def place_pending_order(
        self,
        symbol: str,
        order_type: str,
        volume: float,
        price: float,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
        magic: int = 202604,
        comment: str = "MT5-VPS",
    ) -> Dict[str, Any]:
        """Place a BUY_LIMIT / SELL_LIMIT / BUY_STOP / SELL_STOP pending order via mt5.TRADE_ACTION_PENDING."""
        with self._lock:
            resolved_sym, sym_info = self.resolve_symbol(symbol)
            otype_up = (order_type or "").strip().upper()
            pending_map = {
                "BUY_LIMIT": (mt5.ORDER_TYPE_BUY_LIMIT, "BUY"),
                "SELL_LIMIT": (mt5.ORDER_TYPE_SELL_LIMIT, "SELL"),
                "BUY_STOP": (mt5.ORDER_TYPE_BUY_STOP, "BUY"),
                "SELL_STOP": (mt5.ORDER_TYPE_SELL_STOP, "SELL"),
            }
            if otype_up not in pending_map:
                raise ValueError(f"Unsupported pending order_type '{order_type}'. Expected BUY_LIMIT/SELL_LIMIT/BUY_STOP/SELL_STOP")

            mt5_otype, side_up = pending_map[otype_up]
            digits = int(sym_info.digits)
            px = round(float(price), digits)
            if px <= 0:
                raise ValueError("Pending order entry price must be > 0")

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_PENDING,
                "symbol": resolved_sym,
                "volume": float(volume),
                "type": mt5_otype,
                "price": px,
                "deviation": 30,
                "magic": int(magic),
                "comment": (comment or "MT5-VPS")[:31],
                "type_time": mt5.ORDER_TIME_GTC,
            }
            if sl is not None and float(sl) > 0:
                req["sl"] = round(float(sl), digits)
            if tp is not None and float(tp) > 0:
                req["tp"] = round(float(tp), digits)

            res = self._send_with_auto_filling(req, sym_info, prefer_return=True)
            if res is None:
                raise RuntimeError(f"Pending order_send returned None: {mt5.last_error()}")
            if res.retcode != mt5.TRADE_RETCODE_DONE:
                raise RuntimeError(f"Pending order rejected (retcode={res.retcode}): {res.comment}")

            return {
                "order": int(res.order),
                "symbol": resolved_sym,
                "side": side_up,
                "order_type": otype_up,
                "volume": float(volume),
                "price": px,
                "sl": req.get("sl"),
                "tp": req.get("tp"),
                "magic": int(magic),
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def modify_position_sl_tp(
        self,
        ticket: int,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Modify SL and/or TP of an open MT5 position via mt5.TRADE_ACTION_SLTP."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            pos_list = mt5.positions_get(ticket=int(ticket))
            if not pos_list:
                raise ValueError(f"Open position #{ticket} not found")
            pos = pos_list[0]
            sym_info = mt5.symbol_info(pos.symbol)
            digits = int(sym_info.digits) if sym_info else 5

            new_sl = round(float(sl), digits) if sl is not None else float(pos.sl)
            new_tp = round(float(tp), digits) if tp is not None else float(pos.tp)

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_SLTP,
                "position": int(pos.ticket),
                "symbol": pos.symbol,
                "sl": new_sl,
                "tp": new_tp,
                "magic": int(pos.magic),
            }
            res = mt5.order_send(req)
            if res is None:
                raise RuntimeError(f"Modify SL/TP returned None: {mt5.last_error()}")
            if res.retcode not in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_NO_CHANGES):
                raise RuntimeError(f"Modify SL/TP rejected (retcode={res.retcode}): {res.comment}")

            return {
                "ticket": int(pos.ticket),
                "target": "position",
                "symbol": pos.symbol,
                "sl": new_sl,
                "tp": new_tp,
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def modify_pending_order(
        self,
        ticket: int,
        price: Optional[float] = None,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Modify price, SL, and/or TP of an active MT5 pending order via mt5.TRADE_ACTION_MODIFY."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            ord_list = mt5.orders_get(ticket=int(ticket))
            if not ord_list:
                raise ValueError(f"Pending order #{ticket} not found")
            ord_obj = ord_list[0]
            sym_info = mt5.symbol_info(ord_obj.symbol)
            digits = int(sym_info.digits) if sym_info else 5

            new_price = round(float(price), digits) if price is not None else float(ord_obj.price_open)
            new_sl = round(float(sl), digits) if sl is not None else float(ord_obj.sl)
            new_tp = round(float(tp), digits) if tp is not None else float(ord_obj.tp)

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_MODIFY,
                "order": int(ord_obj.ticket),
                "symbol": ord_obj.symbol,
                "price": new_price,
                "sl": new_sl,
                "tp": new_tp,
                "type_time": int(getattr(ord_obj, "type_time", mt5.ORDER_TIME_GTC)),
                "expiration": int(getattr(ord_obj, "time_expiration", 0)),
            }
            res = mt5.order_send(req)
            if res is None:
                raise RuntimeError(f"Modify pending order returned None: {mt5.last_error()}")
            if res.retcode not in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_NO_CHANGES):
                raise RuntimeError(f"Modify pending order rejected (retcode={res.retcode}): {res.comment}")

            return {
                "ticket": int(ord_obj.ticket),
                "target": "pending_order",
                "symbol": ord_obj.symbol,
                "price": new_price,
                "sl": new_sl,
                "tp": new_tp,
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def modify_sl_tp(
        self,
        ticket: int,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
        price: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Modify SL/TP (and entry price for pending orders) by ticket for either open position or pending order."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)
            if mt5.positions_get(ticket=int(ticket)):
                return self.modify_position_sl_tp(ticket=int(ticket), sl=sl, tp=tp)
            if mt5.orders_get(ticket=int(ticket)):
                return self.modify_pending_order(ticket=int(ticket), price=price, sl=sl, tp=tp)
            raise ValueError(f"Ticket #{ticket} not found in open positions or pending orders")

    def cancel_pending_order(self, ticket: int) -> Dict[str, Any]:
        """Cancel an active MT5 pending order via mt5.TRADE_ACTION_REMOVE."""
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            ord_list = mt5.orders_get(ticket=int(ticket))
            if not ord_list:
                raise ValueError(f"Pending order #{ticket} not found")
            ord_obj = ord_list[0]

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_REMOVE,
                "order": int(ord_obj.ticket),
                "symbol": ord_obj.symbol,
            }
            res = mt5.order_send(req)
            if res is None:
                raise RuntimeError(f"Cancel order returned None: {mt5.last_error()}")
            if res.retcode != mt5.TRADE_RETCODE_DONE:
                raise RuntimeError(f"Cancel order rejected (retcode={res.retcode}): {res.comment}")

            return {
                "ticket": int(ord_obj.ticket),
                "symbol": ord_obj.symbol,
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def close_position(
        self,
        ticket: int,
        magic: Optional[int] = None,
        comment: str = "MT5-VPS-CLOSE",
    ) -> Dict[str, Any]:
        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                raise RuntimeError(msg)

            pos_list = mt5.positions_get(ticket=int(ticket))
            if not pos_list:
                raise ValueError(f"Open position #{ticket} not found")

            pos = pos_list[0]
            sym_info = mt5.symbol_info(pos.symbol)
            mt5.symbol_select(pos.symbol, True)
            tick = mt5.symbol_info_tick(pos.symbol)
            if tick is None:
                raise RuntimeError(f"No live tick available for {pos.symbol}")

            is_buy = pos.type == mt5.POSITION_TYPE_BUY
            close_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
            close_price = tick.bid if is_buy else tick.ask

            req: Dict[str, Any] = {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": int(pos.ticket),
                "symbol": pos.symbol,
                "volume": float(pos.volume),
                "type": close_type,
                "price": float(close_price),
                "deviation": 30,
                "magic": int(magic) if magic is not None else int(getattr(pos, "magic", 202604) or 202604),
                "comment": (comment or "MT5-VPS-CLOSE")[:31],
                "type_time": mt5.ORDER_TIME_GTC,
            }

            res = self._send_with_auto_filling(req, sym_info)
            if res is None:
                raise RuntimeError(f"Close order_send returned None: {mt5.last_error()}")
            if res.retcode != mt5.TRADE_RETCODE_DONE:
                raise RuntimeError(f"Close rejected (retcode={res.retcode}): {res.comment}")

            return {
                "ticket": int(pos.ticket),
                "deal": int(res.deal),
                "symbol": pos.symbol,
                "volume": float(pos.volume),
                "close_price": float(res.price),
                "retcode": int(res.retcode),
                "comment": res.comment,
            }

    def check_margin_budget(self, symbol: str, side: str, lot: float, price: Optional[float] = None) -> Dict[str, Any]:
        """Central live MT5 Margin Budget hard-gate (USD, Cent-aware). Disabled when margin_budget <= 0."""
        from models import vps_model

        margin_budget = float(vps_model.get_margin_budget() or 0.0)
        if margin_budget <= 0.0:
            return {
                "allowed": True,
                "margin_budget": 0.0,
                "used_margin": 0.0,
                "order_margin": 0.0,
            }

        with self._lock:
            ok, msg = self.ensure_initialized()
            if not ok:
                return {"allowed": False, "code": "MT5_NOT_READY", "reason": msg, "margin_budget": round(margin_budget, 2)}

            acc = mt5.account_info()
            if acc is None:
                return {"allowed": False, "code": "MT5_NO_ACCOUNT", "reason": "MT5 account_info() unavailable", "margin_budget": round(margin_budget, 2)}

            symbols = mt5.symbols_get()
            is_cent, _ = self._detect_suffix_and_cent(acc, symbols)
            scale = 100.0 if is_cent else 1.0
            used_margin_usd = round(float(acc.margin) / scale, 2)

            resolved_sym, _ = self.resolve_symbol(symbol)
            side_up = (side or "BUY").strip().upper()
            order_type = mt5.ORDER_TYPE_BUY if side_up.startswith("B") else mt5.ORDER_TYPE_SELL

            px = float(price) if (price is not None and float(price) > 0) else 0.0
            if px <= 0.0:
                tick = mt5.symbol_info_tick(resolved_sym)
                if tick is not None:
                    px = float(tick.ask if order_type == mt5.ORDER_TYPE_BUY else tick.bid)

            order_margin_usd = 0.0
            if px > 0.0 and float(lot) > 0.0:
                raw_m = mt5.order_calc_margin(order_type, resolved_sym, float(lot), float(px))
                if raw_m is not None:
                    order_margin_usd = round(float(raw_m) / scale, 2)

            if (used_margin_usd + order_margin_usd) > (margin_budget + 1e-6):
                return {
                    "allowed": False,
                    "code": "MARGIN_BUDGET_FULL",
                    "used_margin": used_margin_usd,
                    "order_margin": order_margin_usd,
                    "margin_budget": round(margin_budget, 2),
                    "reason": (
                        f"MARGIN_BUDGET_FULL: Live Used Margin (${used_margin_usd:.2f}) + "
                        f"Order Margin (${order_margin_usd:.2f}) exceeds Margin Budget (${margin_budget:.2f})"
                    ),
                }

            return {
                "allowed": True,
                "used_margin": used_margin_usd,
                "order_margin": order_margin_usd,
                "margin_budget": round(margin_budget, 2),
            }


mt5_service = MT5Service()
