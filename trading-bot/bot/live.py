"""24/7 multi-symbol trading loop. Same signal code and risk rules as the backtest.

Every `loop_seconds`, for every symbol:
  1. fetch new CLOSED 1m candles, append to that symbol's buffer;
  2. rebuild signals when a new candle closed;
  3. manage the open position (exchange SL/TP fill, software fallback, time stop, kill switch);
  4. if flat and ALL guards allow (account + portfolio + health + news blackout): size from equity
     and stop distance, open with exchange-side SL/TP;
  5. persist state, heartbeat, Telegram notifications."""
from __future__ import annotations

import json
import logging
import time
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import requests

from .data import ohlcv_from_ccxt
from .exchange import BinanceBroker, PaperBroker, Position, fetch_history, make_public_exchange
from .risk import RiskState, portfolio_allows, size_position
from .strategies.engine import build_signals
from .strategies.regime import describe

log = logging.getLogger("bot.live")

PAPER_MIN_NOTIONAL = {"BTC/USDT:USDT": 100.0, "ETH/USDT:USDT": 20.0}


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
    """Compares live results with expectations. A strategy/symbol pair whose last `window` trades
    average below `min_exp_r` is switched off automatically and reported."""

    def __init__(self, window=20, min_exp_r=-0.25):
        self.window, self.min_exp_r = window, min_exp_r
        self.r: dict[str, list[float]] = {}
        self.disabled: set[str] = set()

    def add(self, key: str, r: float) -> str | None:
        lst = self.r.setdefault(key, [])
        lst.append(r)
        del lst[:-self.window]
        if len(lst) >= self.window and sum(lst) / len(lst) < self.min_exp_r and key not in self.disabled:
            self.disabled.add(key)
            return f"{key} DISABLED: last {self.window} trades avg {sum(lst)/len(lst):+.2f}R"
        return None


def symbol_cfg(cfg: dict, symbol: str) -> dict:
    """Global config + optional per-symbol overrides (cfg['symbol_overrides'][symbol])."""
    over = (cfg.get("symbol_overrides") or {}).get(symbol)
    if not over:
        return cfg
    c = deepcopy(cfg)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k].update(v)
        else:
            c[k] = v
    return c


class Trader:
    def __init__(self, cfg: dict, paper_equity: float = 300.0):
        self.cfg = cfg
        self.rp = cfg["risk"]
        self.symbols: list[str] = cfg.get("symbols") or [cfg["symbol"]]
        self.state_file = Path(cfg["state_dir"]) / f"state_{cfg['mode']}.json"
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.notify = Notifier(cfg["telegram"])
        self.public = make_public_exchange()
        if cfg["mode"] == "paper":
            self.broker = PaperBroker(paper_equity, self.rp)
        else:
            if not cfg["api_key"]:
                raise SystemExit("BINANCE_API_KEY / BINANCE_API_SECRET are not set")
            self.broker = BinanceBroker(cfg, self.symbols)
        self.risk = RiskState(self.rp)
        self.health = StrategyHealth()
        self.events = load_events(cfg.get("events_file", "events.yaml"))
        self.last_bar: dict[str, pd.Timestamp] = {}
        self._last_sig: dict[str, pd.Series] = {}
        # strategies on 4h bars only produce signals when a 4h bar closes -> skip the (CPU-heavy)
        # signal rebuild on other minutes; positions are still managed every minute.
        names = set(cfg["strategies"])
        for o in (cfg.get("symbol_overrides") or {}).values():
            names |= set(o.get("strategies", []))
        tfs = [pd.Timedelta(cfg.get(n, {}).get("tf", "1min")) for n in names]
        self.signal_every = max(1, int(min(tfs).total_seconds() // 60)) if tfs else 1
        self._load_state()
        self.buf: dict[str, pd.DataFrame] = {}
        for s in self.symbols:
            self.buf[s] = ohlcv_from_ccxt(fetch_history(self.public, s, cfg["history_minutes"]))
            log.info("%s: loaded %d bars, last %s", s, len(self.buf[s]), self.buf[s].index[-1])

    # --- persistence -----------------------------------------------------------------------
    def _load_state(self):
        if not self.state_file.exists():
            return
        st = json.loads(self.state_file.read_text())
        self.risk = RiskState.from_dict(self.rp, st.get("risk"))
        self.health.r = st.get("health_r", {})
        self.health.disabled = set(st.get("health_disabled", []))
        self.broker.pos = {s: Position(**p) for s, p in (st.get("positions") or {}).items()}
        if isinstance(self.broker, PaperBroker):
            self.broker.cash = st.get("paper_cash", self.broker.cash)

    def _save_state(self):
        st = {"risk": self.risk.to_dict(), "positions": {s: asdict(p) for s, p in self.broker.pos.items()},
              "health_r": self.health.r, "health_disabled": sorted(self.health.disabled)}
        if isinstance(self.broker, PaperBroker):
            st["paper_cash"] = self.broker.cash
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2, default=str))
        tmp.replace(self.state_file)         # atomic: never a half-written state file

    def _journal(self, row: dict):
        f = Path(self.cfg["log_dir"]) / f"trades_{self.cfg['mode']}.csv"
        f.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([row]).to_csv(f, mode="a", header=not f.exists(), index=False)

    # --- main loop -------------------------------------------------------------------------
    def _update_bars(self, s: str) -> bool:
        b = self.buf[s]
        since = int(b.index[-1].timestamp() * 1000) + 60_000
        rows = self.public.fetch_ohlcv(s, "1m", since=since, limit=1500)
        now = self.public.milliseconds()
        rows = [r for r in rows if r[0] + 60_000 <= now]
        if not rows:
            return False
        b = pd.concat([b, ohlcv_from_ccxt(rows)])
        self.buf[s] = b[~b.index.duplicated(keep="last")].iloc[-self.cfg["history_minutes"]:]
        return True

    def step(self):
        for s in self.symbols:
            try:
                self._step_symbol(s)
            except Exception as e:   # one symbol failing must not stop the others
                log.exception("%s: step failed: %s", s, e)
        self._daily_report()
        self._save_state()
        (Path(self.cfg["state_dir"]) / "heartbeat").write_text(str(pd.Timestamp.now(tz="UTC")))

    def _daily_report(self):
        """Once per UTC day: equity, day/month result, open positions -> log + Telegram."""
        days = [b for b in self.last_bar.values()]
        if not days:
            return
        today = max(days).strftime("%Y-%m-%d")
        rep = getattr(self, "_report", None) or {"day": today, "day_eq": None, "month": today[:7], "month_eq": None}
        eq = self.broker.equity()
        if rep["day_eq"] is None:
            rep.update(day_eq=eq, month_eq=eq)
        if today != rep["day"]:
            d = (eq / rep["day_eq"] - 1) * 100 if rep["day_eq"] else 0.0
            m = (eq / rep["month_eq"] - 1) * 100 if rep["month_eq"] else 0.0
            pos = ", ".join(f"{s} {'L' if p.side == 1 else 'S'} @{p.entry:.2f}" for s, p in self.broker.pos.items()) or "none"
            self.notify.send(f"DAILY {rep['day']}: equity ${eq:.2f} | day {d:+.2f}% | month {m:+.2f}% | "
                             f"open: {pos} | trades today {self.risk.trades_today}"
                             + (" | KILL SWITCH ON" if self.risk.killed else ""))
            rep["day"], rep["day_eq"] = today, eq
            if today[:7] != rep["month"]:
                rep["month"], rep["month_eq"] = today[:7], eq
        self._report = rep

    def _step_symbol(self, s: str):
        if not self._update_bars(s):
            return
        cfg = symbol_cfg(self.cfg, s)
        buf = self.buf[s]
        bar, now = buf.iloc[-1], buf.index[-1]
        price = float(bar["close"])
        if isinstance(self.broker, PaperBroker):
            self.broker.last_px[s] = price
        equity = self.broker.equity()
        self.risk.new_bar(now, equity)
        minute_idx = int((now + pd.Timedelta("1min")).timestamp() // 60)
        if s not in self._last_sig or minute_idx % self.signal_every == 0:
            _, sig = build_signals(buf, cfg)
            last = sig.iloc[-1]
            self._last_sig[s] = last.copy()
        else:
            last = self._last_sig[s].copy()
            last["side"] = 0          # a signal is only valid on the bar where it was generated

        # 1) position closed on the exchange by its own SL/TP
        if self.broker.closed_on_exchange(s):
            meta = self.broker.pos[s]
            pnl = self.broker.forget(s)
            self._on_closed(s, meta, price, pnl, "exchange SL/TP", now)

        pos = self.broker.position(s)
        if pos is not None:   # 2) manage
            pos.bars += 1
            hit = self.broker.check_levels(s, float(bar["high"]), float(bar["low"]), float(bar["open"]))
            reason, exit_px = None, price
            if hit:
                exit_px, reason = hit
            elif pos.bars >= pos.max_bars:
                reason = "time stop"
            elif self.risk.killed:
                reason = "kill switch"
            if reason:
                pnl = self.broker.close(s, exit_px, reason)
                self._on_closed(s, pos, exit_px, pnl, reason, now)
        elif int(last["side"]) != 0:   # 3) entry
            key = f"{s}:{last['strategy']}"
            ok, why = self.risk.can_trade(now, equity)
            if ok and key in self.health.disabled:
                ok, why = False, "disabled by health monitor"
            if ok and self._near_event(now):
                ok, why = False, "macro event blackout"
            if ok:
                ok, why = portfolio_allows(list(self.broker.pos.values()), int(last["side"]), equity, self.rp)
            if ok:
                self._try_open(s, last, price, equity, now, cfg["risk"])
            else:
                log.info("%s signal %s %+d ignored: %s", s, last["strategy"], int(last["side"]), why)
        if s not in self.last_bar or now.minute % 15 == 0:
            log.info("heartbeat %s %s price=%.4f equity=%.2f regime=%s (%+.2f) pos=%s", s, now, price, equity,
                     describe(last["score"]), last["score"], "yes" if self.broker.position(s) else "flat")
        self.last_bar[s] = now

    def _near_event(self, now) -> bool:
        b, a = self.cfg.get("event_blackout_min", [30, 60])
        return any(-pd.Timedelta(minutes=b) <= now - e <= pd.Timedelta(minutes=a) for e in self.events)

    def _try_open(self, s: str, sig: pd.Series, price: float, equity: float, now, sym_rp: dict | None = None):
        rp = dict(sym_rp or self.rp)     # per-symbol risk override (e.g. calmer sleeve at 1%)
        rp["min_notional"] = (self.broker.min_notional(s) if isinstance(self.broker, BinanceBroker)
                              else PAPER_MIN_NOTIONAL.get(s, 5.0))
        side = int(sig["side"])
        sz = size_position(equity, price, float(sig["sl"]), float(sig["tp"]), rp)
        if not sz.ok:
            log.info("%s signal %s rejected: %s", s, sig["strategy"], sz.reason)
            return
        p = Position(side, sz.qty, price, float(sig["sl"]), float(sig["tp"]), str(now), sig["strategy"],
                     int(sig["max_bars"]), sz.leverage, sz.risk_usd, s)
        p = self.broker.open(p, price)
        self.risk.on_open()
        self.notify.send(f"OPEN {'LONG' if side == 1 else 'SHORT'} {s} {p.qty} @ {p.entry:.4f} "
                         f"SL {p.sl:.4f} TP {p.tp:.4f} x{p.leverage} risk ${p.risk_usd:.2f} [{p.strategy}]")

    def _on_closed(self, s: str, pos: Position, px: float, pnl: float, reason: str, now):
        self.risk.on_close(pnl, now)
        r = pnl / pos.risk_usd if pos.risk_usd else 0.0
        msg = self.health.add(f"{s}:{pos.strategy}", r) if pos.risk_usd else None
        if msg:
            self.notify.send(msg)
        eq = self.broker.equity()
        self.notify.send(f"CLOSE {s} {reason} @ {px:.4f} PnL ${pnl:.2f} ({r:+.2f}R) equity ${eq:.2f}")
        self._journal({"time": str(now), "symbol": s, "strategy": pos.strategy, "side": pos.side,
                       "entry": pos.entry, "exit": px, "qty": pos.qty, "leverage": pos.leverage,
                       "pnl": pnl, "r": r, "reason": reason, "equity": eq})
        if self.risk.killed:
            self.notify.send("KILL SWITCH: max drawdown hit. Trading stopped. Review before resetting state.")

    def run(self):
        self.notify.send(f"bot started mode={self.cfg['mode']} symbols={self.symbols} "
                         f"equity=${self.broker.equity():.2f} strategies={self.cfg['strategies']}")
        while True:
            try:
                self.step()
            except KeyboardInterrupt:
                raise
            except Exception as e:  # never crash the 24/7 loop
                log.exception("step failed: %s", e)
                time.sleep(10)
            time.sleep(self.cfg["loop_seconds"])
