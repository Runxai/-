"""Brokers: PaperBroker (simulated, real prices) and BinanceBroker (testnet/demo or live) via ccxt."""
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
    closed = [dedup[k] for k in sorted(dedup) if k + 60_000 <= now]
    return closed


class PaperBroker:
    """Simulated account. Uses real market prices, same fee/slippage model as the backtest."""

    def __init__(self, equity: float, rp: dict):
        self.cash = equity
        self.rp = rp
        self.pos: Position | None = None

    def equity(self, price: float | None = None) -> float:
        if self.pos and price:
            return self.cash + self.pos.side * (price - self.pos.entry) * self.pos.qty
        return self.cash

    def position(self) -> Position | None:
        return self.pos

    def open(self, p: Position, price: float) -> Position:
        p.entry = price * (1 + self.rp["slippage"] * p.side)
        self._entry_fee = self.rp["taker_fee"] * p.qty * p.entry
        self.cash -= self._entry_fee
        self.pos = p
        return p

    def close(self, price: float, reason: str) -> float:
        p = self.pos
        px = price * (1 - self.rp["slippage"] * p.side)
        net_exit = p.side * (px - p.entry) * p.qty - self.rp["taker_fee"] * p.qty * px
        self.cash += net_exit
        self.pos = None
        pnl = net_exit - self._entry_fee          # full round-trip result
        log.info("PAPER close %s @ %.2f pnl=%.2f", reason, px, pnl)
        return pnl

    def check_levels(self, high: float, low: float, open_: float):
        """Returns (exit_price, reason) if SL/TP touched during the last bar (stop first)."""
        p = self.pos
        if not p:
            return None
        if p.side == 1:
            if low <= p.sl:
                return min(p.sl, open_), "stop"
            if high >= p.tp:
                return p.tp, "target"
        else:
            if high >= p.sl:
                return max(p.sl, open_), "stop"
            if low <= p.tp:
                return p.tp, "target"
        return None


class BinanceBroker:
    """Real orders on Binance USDT-M futures. mode='testnet' uses Binance demo trading."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.symbol = cfg["symbol"]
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
        self.market = self.ex.market(self.symbol)
        self.pos_meta: Position | None = None
        try:
            self.ex.set_position_mode(False, self.symbol)  # one-way mode
        except Exception as e:
            log.debug("position mode: %s", e)

    # --- account -----------------------------------------------------------------------------
    def equity(self, price: float | None = None) -> float:
        b = self.ex.fetch_balance()
        return float(b.get("USDT", {}).get("total") or 0.0)

    def free(self) -> float:
        b = self.ex.fetch_balance()
        return float(b.get("USDT", {}).get("free") or 0.0)

    def exchange_position(self) -> tuple[int, float, float]:
        for p in self.ex.fetch_positions([self.symbol]):
            amt = float(p.get("contracts") or 0)
            if amt:
                side = 1 if p.get("side") == "long" else -1
                return side, amt, float(p.get("entryPrice") or 0)
        return 0, 0.0, 0.0

    def position(self) -> Position | None:
        side, qty, entry = self.exchange_position()
        if side == 0:
            return None
        if self.pos_meta is None:   # position opened outside the bot or after restart without state
            self.pos_meta = Position(side, qty, entry, 0, 0, "", "external", 10**9, 0, 0)
        return self.pos_meta

    # --- trading -----------------------------------------------------------------------------
    def open(self, p: Position, price: float) -> Position:
        s = self.symbol
        try:
            self.ex.set_margin_mode(self.cfg["risk"]["margin_mode"], s)
        except Exception as e:
            log.debug("margin mode: %s", e)
        self.ex.set_leverage(p.leverage, s)
        qty = float(self.ex.amount_to_precision(s, p.qty))
        side = "buy" if p.side == 1 else "sell"
        exit_side = "sell" if p.side == 1 else "buy"
        order = self.ex.create_order(s, "market", side, qty)
        fill = float(order.get("average") or price)
        p.qty, p.entry = qty, fill
        sl = float(self.ex.price_to_precision(s, p.sl))
        tp = float(self.ex.price_to_precision(s, p.tp))
        common = {"reduceOnly": True, "workingType": "MARK_PRICE"}
        for kind, px in (("stopLossPrice", sl), ("takeProfitPrice", tp)):
            for attempt in range(3):
                try:
                    self.ex.create_order(s, "market", exit_side, qty, None, {**common, kind: px})
                    break
                except Exception as e:
                    log.error("failed to place %s (attempt %d): %s", kind, attempt + 1, e)
                    time.sleep(1)
            else:
                log.critical("%s NOT placed on exchange - bot will enforce it in software", kind)
        self.pos_meta = p
        return p

    def close(self, price: float, reason: str) -> float:
        s = self.symbol
        side, qty, _ = self.exchange_position()
        before = self.equity()
        if side:
            self.ex.create_order(s, "market", "sell" if side == 1 else "buy", qty, None, {"reduceOnly": True})
        self.cancel_all()
        self.pos_meta = None
        time.sleep(1)
        return self.equity() - before

    def cancel_all(self):
        for fn in (lambda: self.ex.cancel_all_orders(self.symbol),
                   lambda: self.ex.cancel_all_orders(self.symbol, {"trigger": True})):
            try:
                fn()
            except Exception as e:
                log.debug("cancel: %s", e)

    def check_levels(self, high: float, low: float, open_: float):
        """Software fallback: if exchange-side stop failed, enforce levels ourselves."""
        p = self.pos_meta
        if not p or not p.sl:
            return None
        b = 0.0015  # exchange orders should fire first; software acts only if price went clearly past
        if (p.side == 1 and low <= p.sl * (1 - b)) or (p.side == -1 and high >= p.sl * (1 + b)):
            return p.sl, "stop(software)"
        if (p.side == 1 and high >= p.tp * (1 + b)) or (p.side == -1 and low <= p.tp * (1 - b)):
            return p.tp, "target(software)"
        return None
