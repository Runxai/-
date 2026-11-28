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
    return [dedup[k] for k in sorted(dedup) if k + 60_000 <= now]


def _level_hit(p: Position, high: float, low: float, open_: float, buffer: float = 0.0):
    """(exit_price, reason) if stop/target touched during the bar; stop checked first."""
    if p.side == 1:
        if low <= p.sl * (1 - buffer):
            return min(p.sl, open_), "stop"
        if high >= p.tp * (1 + buffer):
            return p.tp, "target"
    else:
        if high >= p.sl * (1 + buffer):
            return max(p.sl, open_), "stop"
        if low <= p.tp * (1 - buffer):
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


class BinanceBroker:
    """Real orders on Binance USDT-M futures. mode='testnet' uses Binance demo trading.
    Stop-loss and take-profit are placed ON THE EXCHANGE (Algo Order API via ccxt), so the position
    stays protected even if this program, the VPS or the internet goes down."""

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
        try:
            self.ex.set_position_mode(False)  # one-way mode (account-wide)
        except Exception as e:
            log.debug("position mode: %s", e)
        self._positions_cache: tuple[float, dict] = (0.0, {})

    def min_notional(self, symbol: str) -> float:
        m = self.ex.market(symbol)
        return float((m.get("limits", {}).get("cost", {}) or {}).get("min") or 5.0)

    # --- account -----------------------------------------------------------------------------
    def equity(self, prices: dict | None = None) -> float:
        b = self.ex.fetch_balance()
        info = b.get("info", {})
        # totalMarginBalance = wallet balance + unrealised PnL
        try:
            return float(info.get("totalMarginBalance"))
        except (TypeError, ValueError):
            return float(b.get("USDT", {}).get("total") or 0.0)

    def _exchange_positions(self) -> dict[str, tuple[int, float, float]]:
        t, cache = self._positions_cache
        if time.time() - t < 2:
            return cache
        out = {}
        for p in self.ex.fetch_positions():
            amt = float(p.get("contracts") or 0)
            if amt:
                out[p["symbol"]] = (1 if p.get("side") == "long" else -1, amt, float(p.get("entryPrice") or 0))
        self._positions_cache = (time.time(), out)
        return out

    def position(self, symbol: str) -> Position | None:
        ex = self._exchange_positions().get(symbol)
        if not ex:
            return None
        if symbol not in self.pos:   # opened outside the bot / state lost -> adopt, do not manage
            side, qty, entry = ex
            self.pos[symbol] = Position(side, qty, entry, 0, 0, "", "external", 10**9, 0, 0, symbol)
        return self.pos[symbol]

    def closed_on_exchange(self, symbol: str) -> bool:
        """True if we think we hold a position but the exchange says flat (SL/TP filled)."""
        return symbol in self.pos and symbol not in self._exchange_positions()

    def realized_pnl(self, p: Position) -> float:
        """Sum of realised PnL minus commissions of fills since the position opened."""
        try:
            trades = self.ex.fetch_my_trades(p.symbol, since=p.opened_ms or None)
            pnl = sum(float(t["info"].get("realizedPnl", 0)) for t in trades)
            fees = sum(float((t.get("fee") or {}).get("cost") or 0) for t in trades)
            return pnl - fees
        except Exception as e:
            log.warning("realized pnl %s: %s", p.symbol, e)
            return 0.0

    # --- trading -----------------------------------------------------------------------------
    def open(self, p: Position, price: float) -> Position:
        s = p.symbol
        try:
            self.ex.set_margin_mode(self.cfg["risk"]["margin_mode"], s)
        except Exception as e:
            log.debug("margin mode: %s", e)
        self.ex.set_leverage(p.leverage, s)
        qty = float(self.ex.amount_to_precision(s, p.qty))
        side, exit_side = ("buy", "sell") if p.side == 1 else ("sell", "buy")
        p.opened_ms = self.ex.milliseconds() - 1000
        order = self.ex.create_order(s, "market", side, qty)
        p.qty, p.entry = qty, float(order.get("average") or price)
        common = {"reduceOnly": True, "workingType": "MARK_PRICE"}
        for kind, px in (("stopLossPrice", p.sl), ("takeProfitPrice", p.tp)):
            px = float(self.ex.price_to_precision(s, px))
            for attempt in range(3):
                try:
                    self.ex.create_order(s, "market", exit_side, qty, None, {**common, kind: px})
                    break
                except Exception as e:
                    log.error("%s: failed to place %s (attempt %d): %s", s, kind, attempt + 1, e)
                    time.sleep(1)
            else:
                log.critical("%s: %s NOT placed on exchange - enforced in software", s, kind)
        self.pos[s] = p
        self._positions_cache = (0.0, {})
        return p

    def close(self, symbol: str, price: float, reason: str) -> float:
        p = self.pos.get(symbol)
        ex = self._exchange_positions().get(symbol)
        if ex:
            side, qty, _ = ex
            self.ex.create_order(symbol, "market", "sell" if side == 1 else "buy", qty, None, {"reduceOnly": True})
        self.cancel_all(symbol)
        self._positions_cache = (0.0, {})
        time.sleep(1)
        pnl = self.realized_pnl(p) if p else 0.0
        self.pos.pop(symbol, None)
        return pnl

    def forget(self, symbol: str) -> float:
        """Position was closed by exchange-side SL/TP: clean up orders, return realised PnL."""
        p = self.pos.pop(symbol)
        self.cancel_all(symbol)
        return self.realized_pnl(p)

    def cancel_all(self, symbol: str):
        for params in ({}, {"trigger": True}):
            try:
                self.ex.cancel_all_orders(symbol, params)
            except Exception as e:
                log.debug("cancel %s: %s", symbol, e)

    def check_levels(self, symbol: str, high: float, low: float, open_: float):
        """Software fallback, only if price went clearly past a level the exchange should have hit."""
        p = self.pos.get(symbol)
        if not p or not p.sl:
            return None
        hit = _level_hit(p, high, low, open_, buffer=0.0015)
        return (hit[0], hit[1] + "(software)") if hit else None
