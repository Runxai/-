"""Brokers (multi-symbol): PaperBroker (simulated, real prices) and BinanceBroker (demo/testnet or
live) via ccxt. One position per symbol, one shared USDT account."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import ccxt

log = logging.getLogger("bot.exchange")


@dataclass
class Position:
    side: int          # 1 long, -1 short
    qty: float
    entry: float
    sl: float
    tp: float
    opened_at: str
    strategy: str
    max_bars: int
    leverage: int
    risk_usd: float
    symbol: str = ""
    opened_ms: int = 0
    entry_fee: float = 0.0
    bars: int = 0
    use_tp: bool = True      # False for strategies that exit on signal (no exchange take-profit)
    sl_ok: bool = True       # False -> exchange stop missing; the loop keeps trying to fix it
    sleeve_frac: float = 0.0 # share of this position (and its PnL) that belongs to the aggressive sleeve


def make_public_exchange() -> ccxt.Exchange:
    return ccxt.binanceusdm({"enableRateLimit": True})


def fetch_history(ex: ccxt.Exchange, symbol: str, minutes: int) -> list:
    """Paginated 1m history; returns only CLOSED candles."""
    now = ex.milliseconds()
    since = now - minutes * 60_000
    rows: list = []
    while since < now - 60_000:
        batch = ex.fetch_ohlcv(symbol, "1m", since=since, limit=1500)
        if not batch:
            break
        rows.extend(batch)
        since = batch[-1][0] + 60_000
        if len(batch) < 2:
            break
    dedup = {r[0]: r for r in rows}
    return [dedup[k] for k in sorted(dedup) if k + 63_000 <= now]   # +3s: candle finalisation lag


def _level_hit(p: Position, high: float, low: float, open_: float, buffer: float = 0.0):
    """(exit_price, reason) if stop/target touched during the bar(s); stop checked first."""
    if p.side == 1:
        if low <= p.sl * (1 - buffer):
            return min(p.sl, open_), "stop"
        if p.use_tp and high >= p.tp * (1 + buffer):
            return p.tp, "target"
    else:
        if high >= p.sl * (1 + buffer):
            return max(p.sl, open_), "stop"
        if p.use_tp and low <= p.tp * (1 - buffer):
            return p.tp, "target"
    return None


class PaperBroker:
    """Simulated account with real market prices and the backtest's fee/slippage model."""

    def __init__(self, equity: float, rp: dict):
        self.cash = equity
        self.rp = rp
        self.pos: dict[str, Position] = {}
        self.last_px: dict[str, float] = {}

    def equity(self, prices: dict[str, float] | None = None) -> float:
        prices = {**self.last_px, **(prices or {})}
        upnl = sum(p.side * (prices.get(s, p.entry) - p.entry) * p.qty for s, p in self.pos.items())
        return self.cash + upnl

    def position(self, symbol: str) -> Position | None:
        return self.pos.get(symbol)

    def round_qty(self, symbol: str, qty: float) -> float:
        return qty

    def open(self, p: Position, price: float) -> Position:
        p.entry = price * (1 + self.rp["slippage"] * p.side)
        p.entry_fee = self.rp["taker_fee"] * p.qty * p.entry
        self.cash -= p.entry_fee
        self.pos[p.symbol] = p
        return p

    def close(self, symbol: str, price: float, reason: str) -> float:
        p = self.pos.pop(symbol)
        px = price * (1 - self.rp["slippage"] * p.side)
        net_exit = p.side * (px - p.entry) * p.qty - self.rp["taker_fee"] * p.qty * px
        self.cash += net_exit
        pnl = net_exit - p.entry_fee          # full round trip
        log.info("PAPER close %s %s @ %.4f pnl=%.2f", symbol, reason, px, pnl)
        return pnl

    def check_levels(self, symbol: str, high: float, low: float, open_: float):
        p = self.pos.get(symbol)
        return _level_hit(p, high, low, open_) if p else None

    def closed_on_exchange(self, symbol: str) -> bool:
        return False

    def forget(self, symbol: str, price: float) -> float:
        return self.close(symbol, price, "forget")

    def ensure_protection(self, symbol: str, price: float):
        return None

    def is_clean(self, symbol: str) -> bool:
        return True


class BinanceBroker:
    """Real orders on Binance USDT-M futures. mode='testnet' uses Binance demo trading.
    Stop-loss (and take-profit) are placed ON THE EXCHANGE (Algo Order API via ccxt), so the position
    stays protected even if this program, the VPS or the internet goes down. A position whose stop
    could not be placed is flagged (sl_ok=False) and the loop retries / closes it every step."""

    def __init__(self, cfg: dict, symbols: list[str]):
        self.cfg = cfg
        self.ex = ccxt.binanceusdm({
            "apiKey": cfg["api_key"], "secret": cfg["api_secret"], "enableRateLimit": True,
            "options": {"defaultType": "future", "adjustForTimeDifference": True},
        })
        if cfg["mode"] == "testnet":
            try:
                self.ex.enable_demo_trading(True)
            except Exception:  # older ccxt
                self.ex.set_sandbox_mode(True)
        self.ex.load_markets()
        self.pos: dict[str, Position] = {}
        self.failed_open: dict[str, tuple[Position, float]] = {}   # intended position of a failed entry
        self.dirty: set[str] = set()                               # symbols with leftover orders
        try:
            self.ex.set_position_mode(False)  # one-way mode (account-wide)
        except Exception as e:
            if "No need to change" not in str(e) and "-4059" not in str(e):
                log.warning("position mode (one-way) not set: %s - entries may fail in hedge mode", e)
        self._positions_cache: tuple[float, dict] = (0.0, {})

    def min_notional(self, symbol: str) -> float:
        m = self.ex.market(symbol)
        return float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0)

    # --- account -----------------------------------------------------------------------------
    def equity(self, prices: dict | None = None) -> float:
        b = self.ex.fetch_balance()
        info = b.get("info", {})
        try:   # totalMarginBalance = wallet balance + unrealised PnL
            return float(info.get("totalMarginBalance"))
        except (TypeError, ValueError):
            return float(b.get("USDT", {}).get("total") or 0.0)

    def _exchange_positions(self, fresh: bool = False) -> dict[str, tuple[int, float, float]]:
        t, cache = self._positions_cache
        if not fresh and time.time() - t < 2:
            return cache
        out = {}
        for p in self.ex.fetch_positions():
            amt = float(p.get("contracts") or 0)
            if amt and p.get("side") in ("long", "short"):
                out[p["symbol"]] = (1 if p["side"] == "long" else -1, amt, float(p.get("entryPrice") or 0))
        self._positions_cache = (time.time(), out)
        return out

    def position(self, symbol: str) -> Position | None:
        ex = self._exchange_positions().get(symbol)
        if not ex:
            return None
        if symbol not in self.pos:
            side, qty, entry = ex
            intended = self.failed_open.pop(symbol, None)
            if intended and time.time() - intended[1] < 3600 and intended[0].side == side:
                p = intended[0]          # our own entry that "failed" but filled -> adopt WITH its stop plan
                p.qty, p.entry, p.sl_ok = qty, entry or p.entry, False
                self.pos[symbol] = p
                log.error("%s: adopted bot entry that reported failure; placing its stop", symbol)
            else:                        # opened outside the bot -> not managed (alert in the loop)
                self.pos[symbol] = Position(side, qty, entry, 0, 0, "", "external", 10**9, 0, 0, symbol)
        return self.pos[symbol]

    def round_qty(self, symbol: str, qty: float) -> float:
        try:
            return float(self.ex.amount_to_precision(symbol, qty))
        except Exception:          # amount truncates to zero -> ccxt raises
            return 0.0

    def closed_on_exchange(self, symbol: str) -> bool:
        """True if we think we hold a position but the exchange says flat (SL/TP filled).
        Double-checked with a fresh snapshot so a glitchy response never strips live stops."""
        if symbol not in self.pos or symbol in self._exchange_positions():
            return False
        time.sleep(1)
        return symbol not in self._exchange_positions(fresh=True)

    def realized_pnl(self, p: Position, need_order: str | None = None) -> float | None:
        """Realised PnL minus commissions of all fills since the position opened, fetched in 7-day
        windows (Binance limit). need_order: id of the closing order that must be among the fills
        (exchange history can lag). None if it cannot be determined -> caller estimates."""
        try:
            now = self.ex.milliseconds()
            since = p.opened_ms or now - 7 * 86_400_000
            pnl = fees = 0.0
            seen = set()
            while since < now:
                end = min(since + 7 * 86_400_000 - 1, now)
                for t in self.ex.fetch_my_trades(p.symbol, since=since, params={"endTime": end}):
                    seen.add(str(t.get("order")))
                    pnl += float(t["info"].get("realizedPnl", 0) or 0)
                    fee = t.get("fee") or {}
                    if fee.get("currency") in ("USDT", "USDC", None):   # BNB-paid fees: not in USD
                        fees += float(fee.get("cost") or 0)
                since = end + 1
            if need_order and str(need_order) not in seen:
                return None
            return pnl - fees
        except Exception as e:
            log.warning("realized pnl %s: %s", p.symbol, e)
            return None

    @staticmethod
    def _estimate_pnl(p: Position, px: float, fee: float = 0.0005) -> float:
        return p.side * (px - p.entry) * p.qty - fee * p.qty * (p.entry + px)

    # --- trading -----------------------------------------------------------------------------
    def _place_exit_orders(self, p: Position, price: float) -> bool:
        """Place stop (and take-profit). Returns True if the STOP is on the exchange."""
        s = p.symbol
        exit_side = "sell" if p.side == 1 else "buy"
        common = {"reduceOnly": True, "workingType": "MARK_PRICE"}
        legs = [("stopLossPrice", p.sl)] + ([("takeProfitPrice", p.tp)] if p.use_tp else [])
        stop_ok = False
        for kind, px in legs:
            px = float(self.ex.price_to_precision(s, px))
            for attempt in range(3):
                try:
                    self.ex.create_order(s, "market", exit_side, p.qty, None, {**common, kind: px})
                    stop_ok = stop_ok or kind == "stopLossPrice"
                    break
                except Exception as e:
                    log.error("%s: failed to place %s (attempt %d): %s", s, kind, attempt + 1, e)
                    time.sleep(1)
            else:
                if kind == "takeProfitPrice":
                    log.error("%s: take-profit not placed - enforced in software", s)
        return stop_ok

    def open(self, p: Position, price: float) -> Position:
        """Market entry + mandatory exchange stop (+ take-profit if use_tp).
        No stop possible -> close at once; if even that fails, the position stays flagged
        sl_ok=False and an error is raised (the loop keeps retrying every step)."""
        s = p.symbol
        try:
            self.ex.set_margin_mode(self.cfg["risk"]["margin_mode"], s)
        except Exception as e:
            if "No need to change" not in str(e) and "-4046" not in str(e):
                log.warning("%s: margin mode %s not set: %s", s, self.cfg["risk"]["margin_mode"], e)
        self.ex.set_leverage(p.leverage, s)
        p.qty = float(self.ex.amount_to_precision(s, p.qty))
        side = "buy" if p.side == 1 else "sell"
        p.opened_ms = self.ex.milliseconds() - 10_000
        cid = f"bot{int(time.time() * 1000)}"
        try:
            order = self.ex.create_order(s, "market", side, p.qty, None, {"newClientOrderId": cid})
            p.entry = float(order.get("average") or price)
        except Exception as e:
            # the request may have failed AFTER the order filled (timeout) -> look for it
            log.error("%s: entry order error %s - checking whether it filled", s, e)
            found = None
            for _ in range(5):
                time.sleep(2)
                try:
                    o = self.ex.fetch_order(None, s, {"origClientOrderId": cid})
                    if float(o.get("filled") or 0) > 0:
                        found = (float(o.get("filled")), float(o.get("average") or price))
                        break
                except Exception:
                    pass
                ex = self._exchange_positions(fresh=True).get(s)
                if ex and ex[0] == p.side:
                    found = (ex[1], ex[2] or price)
                    break
            if not found:
                self.failed_open[s] = (p, time.time())   # if it shows up later: adopt with this stop plan
                raise
            p.qty, p.entry = found
        self.pos[s] = p
        self._positions_cache = (0.0, {})
        if not self._place_exit_orders(p, price):
            p.sl_ok = False
            log.critical("%s: STOP NOT PLACED - closing the position immediately", s)
            try:
                self.close(s, price, "no stop")
            except Exception as e:
                raise RuntimeError(f"{s}: POSITION OPEN WITHOUT STOP (stop and close both failed: {e}). "
                                   f"The bot retries every step - check Binance NOW") from e
            raise RuntimeError(f"{s}: stop-loss could not be placed; position closed at market")
        return p

    def ensure_protection(self, symbol: str, price: float) -> str | None:
        """For a position flagged sl_ok=False: place the stop, or close if price is already past it."""
        p = self.pos.get(symbol)
        if not p or p.sl_ok or not p.sl:
            return None
        past = (p.side == 1 and price <= p.sl) or (p.side == -1 and price >= p.sl)
        if not past:
            self.cancel_all(symbol)
            if self._place_exit_orders(p, price):
                p.sl_ok = True
                return f"{symbol}: stop placed (was missing)"
        self.close(symbol, price, "no stop")
        return f"{symbol}: position closed - stop could not be placed"

    def close(self, symbol: str, price: float, reason: str) -> float:
        p = self.pos.get(symbol)
        ex = self._exchange_positions(fresh=True).get(symbol)
        oid = None
        if ex:
            side, qty, _ = ex
            o = self.ex.create_order(symbol, "market", "sell" if side == 1 else "buy", qty, None, {"reduceOnly": True})
            oid = o.get("id")
            price = float(o.get("average") or price)
        if not self.cancel_all(symbol):
            self.dirty.add(symbol)
        self._positions_cache = (0.0, {})
        pnl = None
        if p:
            for _ in range(3):           # exchange trade history can lag a few seconds
                time.sleep(1.5)
                pnl = self.realized_pnl(p, need_order=oid)
                if pnl is not None:
                    break
            if pnl is None:
                pnl = self._estimate_pnl(p, price)
        self.pos.pop(symbol, None)
        return pnl or 0.0

    def forget(self, symbol: str, price: float) -> float:
        """Position was closed by exchange-side SL/TP: clean up orders, return realised PnL."""
        p = self.pos.pop(symbol)
        if not self.cancel_all(symbol):
            self.dirty.add(symbol)
        pnl = self.realized_pnl(p)
        if pnl is None:   # estimate from the level that most likely filled
            stopped = (p.side == 1 and price <= p.entry) or (p.side == -1 and price >= p.entry)
            px = p.sl if stopped else (p.tp if p.use_tp else price)
            pnl = self._estimate_pnl(p, px)
        return pnl

    def is_clean(self, symbol: str) -> bool:
        """No leftover orders on a symbol before a new entry (a stale reduce-only stop could close it)."""
        if symbol in self.dirty and self.cancel_all(symbol):
            self.dirty.discard(symbol)
        return symbol not in self.dirty

    def cancel_all(self, symbol: str) -> bool:
        """Cancel regular + conditional (algo) orders and verify nothing is left."""
        for params in ({}, {"trigger": True}):
            try:
                self.ex.cancel_all_orders(symbol, params)
            except Exception as e:
                log.warning("cancel %s %s: %s", symbol, params, e)
        try:
            left = self.ex.fetch_open_orders(symbol) + self.ex.fetch_open_orders(symbol, None, None, {"trigger": True})
            if left:
                log.error("%s: %d orders still open after cancel", symbol, len(left))
                return False
        except Exception as e:
            log.warning("verify cancel %s: %s", symbol, e)
            return False
        return True

    def check_levels(self, symbol: str, high: float, low: float, open_: float):
        """Software fallback, only if price went clearly past a level the exchange should have hit."""
        p = self.pos.get(symbol)
        if not p or not p.sl:
            return None
        hit = _level_hit(p, high, low, open_, buffer=0.0015)
        return (hit[0], hit[1] + "(software)") if hit else None
