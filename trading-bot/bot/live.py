"""24/7 trading loop. Same signal code and risk rules as the backtest.

Every `loop_seconds`:
  1. fetch new closed 1m candles, append to buffer;
  2. if a new candle closed: rebuild signals on the buffer;
  3. manage the open position (exchange stop/target, software fallback, time stop);
  4. if flat and guards allow: size position from equity & stop, open with exchange-side SL/TP;
  5. persist state, write a heartbeat with the current regime, notify Telegram on events."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import requests

from .data import ohlcv_from_ccxt
from .exchange import BinanceBroker, PaperBroker, Position, fetch_history, make_public_exchange
from .risk import RiskState, size_position
from .strategies.engine import build_signals
from .strategies.regime import describe

log = logging.getLogger("bot.live")


class Notifier:
    def __init__(self, tg: dict):
        self.ok = bool(tg.get("enabled") and tg.get("token") and tg.get("chat_id"))
        self.tg = tg

    def send(self, text: str):
        log.info(text)
        if not self.ok:
            return
        try:
            requests.post(f"https://api.telegram.org/bot{self.tg['token']}/sendMessage",
                          json={"chat_id": self.tg["chat_id"], "text": text}, timeout=10)
        except Exception as e:
            log.warning("telegram: %s", e)


def load_events(path: str) -> list[pd.Timestamp]:
    """Scheduled macro events (CPI, FOMC, NFP...) in UTC, one per line in a YAML list."""
    import yaml
    f = Path(path)
    if not f.exists():
        return []
    return [pd.Timestamp(x, tz="UTC") for x in (yaml.safe_load(f.read_text()) or [])]


class StrategyHealth:
    """Compares live results with expectations. A strategy whose last `window` trades average below
    `min_exp_r` is switched off automatically (and reported) - the market regime it relied on is gone."""

    def __init__(self, window=20, min_exp_r=-0.25):
        self.window, self.min_exp_r = window, min_exp_r
        self.r: dict[str, list[float]] = {}
        self.disabled: set[str] = set()

    def add(self, strategy: str, r: float) -> str | None:
        lst = self.r.setdefault(strategy, [])
        lst.append(r)
        del lst[:-self.window]
        if len(lst) >= self.window and sum(lst) / len(lst) < self.min_exp_r and strategy not in self.disabled:
            self.disabled.add(strategy)
            return f"strategy {strategy} DISABLED: last {self.window} trades avg {sum(lst)/len(lst):+.2f}R"
        return None


class Trader:
    def __init__(self, cfg: dict, paper_equity: float = 300.0):
        self.cfg = cfg
        self.rp = cfg["risk"]
        self.symbol = cfg["symbol"]
        self.state_file = Path(cfg["state_dir"]) / f"state_{cfg['mode']}.json"
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.notify = Notifier(cfg["telegram"])
        self.public = make_public_exchange()
        if cfg["mode"] == "paper":
            self.broker = PaperBroker(paper_equity, self.rp)
        else:
            if not cfg["api_key"]:
                raise SystemExit("BINANCE_API_KEY / BINANCE_API_SECRET are not set")
            self.broker = BinanceBroker(cfg)
        self.risk = RiskState(self.rp)
        self.health = StrategyHealth()
        self.events = load_events(cfg.get("events_file", "events.yaml"))
        self.bars_in_trade = 0
        self.last_bar = None
        self._eq_at_open = 0.0
        self._load_state()
        self.buf = ohlcv_from_ccxt(fetch_history(self.public, self.symbol, cfg["history_minutes"]))
        log.info("loaded %d bars of history, last %s", len(self.buf), self.buf.index[-1])

    # --- persistence -----------------------------------------------------------------------
    def _load_state(self):
        if not self.state_file.exists():
            return
        st = json.loads(self.state_file.read_text())
        self.risk = RiskState.from_dict(self.rp, st.get("risk"))
        self.bars_in_trade = st.get("bars_in_trade", 0)
        self._eq_at_open = st.get("eq_at_open", 0.0)
        self.health.r = st.get("health_r", {})
        self.health.disabled = set(st.get("health_disabled", []))
        if st.get("position"):
            pos = Position(**st["position"])
            if isinstance(self.broker, PaperBroker):
                self.broker.cash = st.get("paper_cash", self.broker.cash)
                self.broker.pos = pos
                self.broker._entry_fee = st.get("paper_entry_fee", 0.0)
            else:
                self.broker.pos_meta = pos
        elif isinstance(self.broker, PaperBroker):
            self.broker.cash = st.get("paper_cash", self.broker.cash)

    def _save_state(self):
        pos = self.broker.pos if isinstance(self.broker, PaperBroker) else self.broker.pos_meta
        st = {"risk": self.risk.to_dict(), "bars_in_trade": self.bars_in_trade,
              "position": asdict(pos) if pos else None, "eq_at_open": self._eq_at_open,
              "health_r": self.health.r, "health_disabled": sorted(self.health.disabled)}
        if isinstance(self.broker, PaperBroker):
            st["paper_cash"] = self.broker.cash
            st["paper_entry_fee"] = getattr(self.broker, "_entry_fee", 0.0)
        self.state_file.write_text(json.dumps(st, indent=2, default=str))

    def _journal(self, row: dict):
        f = Path(self.cfg["log_dir"]) / f"trades_{self.cfg['mode']}.csv"
        f.parent.mkdir(parents=True, exist_ok=True)
        df = pd.DataFrame([row])
        df.to_csv(f, mode="a", header=not f.exists(), index=False)

    # --- main loop -------------------------------------------------------------------------
    def _update_bars(self) -> bool:
        since = int(self.buf.index[-1].timestamp() * 1000) + 60_000
        rows = self.public.fetch_ohlcv(self.symbol, "1m", since=since, limit=1500)
        now = self.public.milliseconds()
        rows = [r for r in rows if r[0] + 60_000 <= now]
        if not rows:
            return False
        new = ohlcv_from_ccxt(rows)
        self.buf = pd.concat([self.buf, new])
        self.buf = self.buf[~self.buf.index.duplicated(keep="last")].iloc[-self.cfg["history_minutes"]:]
        return True

    def step(self):
        if not self._update_bars():
            return
        bar = self.buf.iloc[-1]
        now = self.buf.index[-1]
        price = float(bar["close"])
        equity = self.broker.equity(price)
        self.risk.new_bar(now, equity)
        _, sig = build_signals(self.buf, self.cfg)
        last = sig.iloc[-1]

        pos = self.broker.position()
        # 1) exchange closed our position (stop/target filled on exchange)
        if isinstance(self.broker, BinanceBroker) and self.broker.pos_meta and pos is None:
            meta = self.broker.pos_meta
            self.broker.cancel_all()
            self.broker.pos_meta = None
            new_eq = self.broker.equity()
            pnl = new_eq - self._eq_at_open
            self._on_closed(meta, price, pnl, "exchange SL/TP", now)
            pos = None
        # 2) manage open position
        if pos is not None:
            self.bars_in_trade += 1
            hit = self.broker.check_levels(float(bar["high"]), float(bar["low"]), float(bar["open"]))
            reason = None
            if hit:
                exit_px, reason = hit
            elif self.bars_in_trade >= pos.max_bars:
                exit_px, reason = price, "time stop"
            elif self.risk.killed:
                exit_px, reason = price, "kill switch"
            if reason:
                pnl = self.broker.close(exit_px, reason)
                self._on_closed(pos, exit_px, pnl, reason, now)
        # 3) look for an entry
        elif int(last["side"]) != 0:
            ok, why = self.risk.can_trade(now, equity)
            if ok and last["strategy"] in self.health.disabled:
                ok, why = False, "strategy disabled by health monitor"
            if ok and self._near_event(now):
                ok, why = False, "macro event blackout"
            if not ok:
                log.info("signal %s %s ignored: %s", last["strategy"], int(last["side"]), why)
            else:
                self._try_open(last, price, equity, now)
        if self.last_bar is None or now.minute % 15 == 0:
            log.info("heartbeat %s price=%.2f equity=%.2f regime=%s (%.2f) pos=%s", now, price, equity,
                     describe(last["score"]), last["score"], "yes" if self.broker.position() else "flat")
        self.last_bar = now
        self._save_state()
        (Path(self.cfg["state_dir"]) / "heartbeat").write_text(str(pd.Timestamp.now(tz="UTC")))

    def _near_event(self, now) -> bool:
        b, a = self.cfg.get("event_blackout_min", [30, 60])
        return any(-pd.Timedelta(minutes=b) <= now - e <= pd.Timedelta(minutes=a) for e in self.events)

    def _try_open(self, sig: pd.Series, price: float, equity: float, now):
        side = int(sig["side"])
        sz = size_position(equity, price, float(sig["sl"]), float(sig["tp"]), self.rp)
        if not sz.ok:
            log.info("signal %s rejected: %s", sig["strategy"], sz.reason)
            return
        p = Position(side, sz.qty, price, float(sig["sl"]), float(sig["tp"]), str(now), sig["strategy"],
                     int(sig["max_bars"]), sz.leverage, sz.risk_usd)
        self._eq_at_open = equity
        p = self.broker.open(p, price)
        self.risk.on_open()
        self.bars_in_trade = 0
        self.notify.send(f"OPEN {['', 'LONG', 'SHORT'][side]} {self.symbol} {p.qty} @ {p.entry:.2f} "
                         f"SL {p.sl:.2f} TP {p.tp:.2f} x{p.leverage} risk ${p.risk_usd:.2f} [{p.strategy}]")

    def _on_closed(self, pos: Position, px: float, pnl: float, reason: str, now):
        self.risk.on_close(pnl, now)
        if pos.risk_usd:
            msg = self.health.add(pos.strategy, pnl / pos.risk_usd)
            if msg:
                self.notify.send(msg)
        eq = self.broker.equity(px)
        self.notify.send(f"CLOSE {self.symbol} {reason} @ {px:.2f} PnL ${pnl:.2f} equity ${eq:.2f}")
        self._journal({"time": str(now), "strategy": pos.strategy, "side": pos.side, "entry": pos.entry,
                       "exit": px, "qty": pos.qty, "leverage": pos.leverage, "pnl": pnl, "reason": reason,
                       "equity": eq})
        if self.risk.killed:
            self.notify.send("KILL SWITCH: max drawdown hit. Trading stopped. Review before resetting state.")

    def run(self):
        if not self._eq_at_open:
            self._eq_at_open = self.broker.equity()
        self.notify.send(f"bot started mode={self.cfg['mode']} symbol={self.symbol} "
                         f"equity=${self._eq_at_open:.2f} strategies={self.cfg['strategies']}")
        while True:
            try:
                self.step()
            except KeyboardInterrupt:
                raise
            except Exception as e:  # network hiccups etc. - never crash the 24/7 loop
                log.exception("step failed: %s", e)
                time.sleep(10)
            time.sleep(self.cfg["loop_seconds"])
