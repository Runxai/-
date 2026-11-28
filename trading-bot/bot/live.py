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
from .sleeve import Sleeve
from .strategies.engine import REGISTRY, build_signals
from .strategies.regime import describe

log = logging.getLogger("bot.live")

PAPER_MIN_NOTIONAL = {"BTC/USDT:USDT": 100.0, "BTC/USDC:USDC": 100.0, "ETH/USDT:USDT": 20.0,
                      "ETH/USDC:USDC": 20.0}
CLOSE_GRACE_MS = 3_000      # a 1m candle is treated as closed only 3s after its end (finalisation lag)


def required_minutes(cfg: dict) -> int:
    """1m history needed so every indicator of the enabled strategies is warmed up (live must see
    the same values as the backtest): 1D channel 55d, SMA200 on 4h 34d, ensemble 150d."""
    names = set(cfg.get("strategies", []))
    for o in (cfg.get("symbol_overrides") or {}).values():
        names |= set(o.get("strategies", []))
    need = 20_000
    if "breakout" in names and cfg.get("breakout", {}).get("channel_filter"):
        need = max(need, (cfg["breakout"].get("channel_len", 50) + 5) * 1440)
    if "rsi2" in names:
        need = max(need, 205 * 240)                                    # SMA200 on 4h
    if "ensemble" in names:
        # breakout states are forward-filled and can date back months: 150 days measured to match
        # the full-history backtest exactly (55 days still differed on 54 of 365 days)
        need = max(need, 150 * 1440)
    return need


class Notifier:
    def __init__(self, tg: dict, name: str = ""):
        self.ok = bool(tg.get("enabled") and tg.get("token") and tg.get("chat_id"))
        self.tg = tg
        self.prefix = f"[{name}] " if name else ""

    def send(self, text: str):
        text = self.prefix + text
        log.info(text)
        if not self.ok:
            return
        try:
            requests.post(f"https://api.telegram.org/bot{self.tg['token']}/sendMessage",
                          json={"chat_id": self.tg["chat_id"], "text": text}, timeout=10)
        except Exception as e:
            log.warning("telegram: %s", e)

    def commands(self) -> list[str]:
        """New messages from YOUR chat only (Telegram getUpdates). Anyone else is ignored."""
        if not self.ok:
            return []
        try:
            r = requests.get(f"https://api.telegram.org/bot{self.tg['token']}/getUpdates",
                             params={"offset": getattr(self, "_offset", 0), "timeout": 0}, timeout=10).json()
        except Exception as e:
            log.warning("telegram poll: %s", e)
            return []
        out = []
        for u in r.get("result", []):
            self._offset = u["update_id"] + 1
            m = u.get("message") or {}
            if str((m.get("chat") or {}).get("id")) == str(self.tg["chat_id"]) and m.get("text"):
                out.append(m["text"].strip())
        return out


HELP = ("/status - рахунок і позиції\n/pause - без нових входів\n/resume - знову торгувати\n"
        "/close SYMBOL - закрити позицію (напр. /close BTC/USDT:USDT)\n/closeall - закрити все\n"
        "/risk 0.02 - ризик на угоду\n/sleeve - стан агресивного гаманця")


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
        self.notify = Notifier(cfg["telegram"], cfg.get("name", ""))
        self.public = make_public_exchange()
        if cfg["mode"] == "paper":
            self.broker = PaperBroker(paper_equity, self.rp)
        else:
            if not cfg["api_key"]:
                raise SystemExit("BINANCE_API_KEY / BINANCE_API_SECRET are not set")
            self.broker = BinanceBroker(cfg, self.symbols)
        self.risk = RiskState(self.rp)
        self.health = StrategyHealth()
        self.sleeve = Sleeve.from_cfg(cfg["sleeve"]) if cfg.get("sleeve", {}).get("enabled") else None
        self.events = load_events(cfg.get("events_file", "events.yaml"))
        if not self.events:
            self.notify.send("WARNING: no macro events loaded (events.yaml missing/empty) - news blackout is OFF")
        self.last_bar: dict[str, pd.Timestamp] = {}
        self.processed: dict[str, pd.Timestamp] = {}
        self.paused = False
        self._alerted: set[str] = set()
        # strategies on 4h bars only produce signals when a 4h bar closes -> the CPU-heavy signal
        # rebuild runs only then (per symbol, incl. per-symbol strategy overrides).
        self.sig_every: dict[str, int] = {}
        for s in self.symbols:
            c = symbol_cfg(cfg, s)
            tfs = [pd.Timedelta(c.get(n, {}).get("tf", "1min")) for n in c["strategies"]]
            self.sig_every[s] = max(1, int(min(tfs).total_seconds() // 60)) if tfs else 1
        self.history = max(cfg["history_minutes"], required_minutes(cfg))
        self._load_state()
        self.buf: dict[str, pd.DataFrame] = {}
        self.tail: dict[str, pd.DataFrame | None] = {}
        for s in self.symbols:
            self.buf[s] = ohlcv_from_ccxt(fetch_history(self.public, s, self.history))
            log.info("%s: loaded %d bars, last %s", s, len(self.buf[s]), self.buf[s].index[-1])
            if len(self.buf[s]) < required_minutes(cfg) * 0.95:
                self.notify.send(f"WARNING {s}: only {len(self.buf[s])} 1m bars of history, indicators not warmed up")
            self.processed.setdefault(s, self.buf[s].index[-1] - pd.Timedelta("1min"))

    # --- persistence -----------------------------------------------------------------------
    def _load_state(self):
        if not self.state_file.exists():
            return
        st = json.loads(self.state_file.read_text())
        self.risk = RiskState.from_dict(self.rp, st.get("risk"))
        self.health.r = st.get("health_r", {})
        self.health.disabled = set(st.get("health_disabled", []))
        self.broker.pos = {s: Position(**p) for s, p in (st.get("positions") or {}).items()}
        self.processed = {s: pd.Timestamp(t) for s, t in (st.get("processed") or {}).items()}
        self.paused = bool(st.get("paused", False))
        if self.sleeve is not None and st.get("sleeve"):
            self.sleeve = Sleeve.from_cfg(self.cfg["sleeve"], st["sleeve"])
        if isinstance(self.broker, PaperBroker):
            self.broker.cash = st.get("paper_cash", self.broker.cash)

    def _save_state(self):
        st = {"risk": self.risk.to_dict(), "positions": {s: asdict(p) for s, p in self.broker.pos.items()},
              "health_r": self.health.r, "health_disabled": sorted(self.health.disabled),
              "processed": {s: str(t) for s, t in self.processed.items()}, "paused": self.paused,
              "sleeve": self.sleeve.to_dict() if self.sleeve is not None else None}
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
    def _last_ts(self, s: str) -> pd.Timestamp:
        t = self.tail.get(s)
        return t.index[-1] if t is not None and len(t) else self.buf[s].index[-1]

    def _update_bars(self, s: str):
        """New closed candles go to a small `tail` frame; the big history buffer is only rebuilt
        when strategies need it (strategy-bar closes) - cheap on a small VPS."""
        last_ms = int(self._last_ts(s).timestamp() * 1000)
        now = self.public.milliseconds()
        gap = max(2, int((now - last_ms) // 60_000) + 2)
        rows = self.public.fetch_ohlcv(s, "1m", since=last_ms + 60_000, limit=min(1500, gap))
        rows = [r for r in rows if r[0] + 60_000 + CLOSE_GRACE_MS <= now]
        if rows:
            t = pd.concat([self.tail.get(s), ohlcv_from_ccxt(rows)]) if self.tail.get(s) is not None else ohlcv_from_ccxt(rows)
            self.tail[s] = t[~t.index.duplicated(keep="last")]

    def _full(self, s: str) -> pd.DataFrame:
        """History + tail as one frame (consolidates the tail into the buffer)."""
        t = self.tail.get(s)
        if t is not None and len(t):
            b = pd.concat([self.buf[s], t])
            self.buf[s] = b[~b.index.duplicated(keep="last")].iloc[-self.history:]
            self.tail[s] = None
        return self.buf[s]

    def _handle_commands(self):
        """Manual control from the phone: watch, pause, close, change risk - decisions stay yours."""
        if time.time() - getattr(self, "_last_poll", 0) < 20:
            return
        self._last_poll = time.time()
        for text in self.notify.commands():
            cmd, *args = text.split()
            cmd = cmd.lower().split("@")[0]
            try:
                if cmd == "/status":
                    pos = "\n".join(f"{s} {'LONG' if p.side == 1 else 'SHORT'} {p.qty} @ {p.entry:.2f} SL {p.sl:.2f} "
                                    f"[{p.strategy}]" for s, p in self.broker.pos.items()) or "позицій немає"
                    lights = ""
                    if self.sleeve is not None:
                        lights = "\nсвітлофор турбо: " + ", ".join(
                            f"{s}: {'ЗЕЛЕНИЙ' if (l := self._traffic_light(s))['green'] else 'ЧЕРВОНИЙ'}"
                            f" (вол. {l['vol_rank']:.0%}, рух {l['move30']:.0%})" for s in self.symbols)
                    self.notify.send(f"equity ${self.broker.equity():.2f} | paused={self.paused} | "
                                     f"risk {self.rp['risk_per_trade']:.1%}\n{pos}{lights}")
                elif cmd == "/pause":
                    self.paused = True
                    self.notify.send("пауза: нових входів не буде, відкриті позиції зі стопами на біржі")
                elif cmd == "/resume":
                    self.paused = False
                    self.notify.send("торгівлю відновлено")
                elif cmd in ("/close", "/closeall"):
                    targets = list(self.broker.pos) if cmd == "/closeall" else [a for a in args if a in self.broker.pos]
                    if not targets:
                        self.notify.send("немає такої позиції. Відкриті: " + ", ".join(self.broker.pos) or "-")
                    for s in targets:
                        pos = self.broker.pos[s]
                        px = float(self.buf[s]["close"].iloc[-1])
                        pnl = self.broker.close(s, px, "manual")
                        self._on_closed(s, pos, px, pnl, "manual close", self.last_bar.get(s, pd.Timestamp.now(tz="UTC")))
                elif cmd == "/risk" and args:
                    v = float(args[0])
                    if not 0.001 <= v <= 0.10:
                        raise ValueError("ризик має бути від 0.001 до 0.10")
                    self.rp["risk_per_trade"] = v
                    self.notify.send(f"ризик на угоду тепер {v:.1%} (до перезапуску; назавжди - у config.yaml)")
                elif cmd == "/sleeve":
                    self.notify.send(self.sleeve.status() if self.sleeve else "агресивний гаманець вимкнено")
                else:
                    self.notify.send(HELP)
            except Exception as e:
                self.notify.send(f"помилка команди {text}: {e}")
        self._save_state()

    def step(self):
        try:
            self._handle_commands()
        except Exception as e:
            log.warning("commands: %s", e)
        for s in self.symbols:
            try:
                self._update_bars(s)
                self._step_symbol(s)
            except Exception as e:   # one symbol failing must not stop the others; bars stay unprocessed
                log.exception("%s: step failed: %s", s, e)
        try:
            self._daily_report()
        except Exception as e:
            log.warning("daily report: %s", e)
        self._save_state()
        (Path(self.cfg["state_dir"]) / "heartbeat").write_text(str(pd.Timestamp.now(tz="UTC")))

    def _daily_report(self):
        """Once per UTC day: equity, day/month result, open positions -> log + Telegram."""
        if not self.last_bar:
            return
        today = max(self.last_bar.values()).strftime("%Y-%m-%d")
        rep = getattr(self, "_report", None) or {"day": today, "day_eq": None, "month": today[:7], "month_eq": None}
        eq = self.broker.equity()
        if rep["day_eq"] is None:
            rep.update(day_eq=eq, month_eq=eq)
        if today != rep["day"]:
            d = (eq / rep["day_eq"] - 1) * 100 if rep["day_eq"] else 0.0
            m = (eq / rep["month_eq"] - 1) * 100 if rep["month_eq"] else 0.0
            pos = ", ".join(f"{s} {'L' if p.side == 1 else 'S'} @{p.entry:.2f}" for s, p in self.broker.pos.items()) or "none"
            self.notify.send(f"DAILY {rep['day']}: equity ${eq:.2f} | day {d:+.2f}% | month {m:+.2f}% | "
                             f"open: {pos}" + (" | KILL SWITCH ON" if self.risk.killed else "")
                             + (f" | {self.sleeve.status()}" if self.sleeve is not None else ""))
            rep["day"], rep["day_eq"] = today, eq
            if today[:7] != rep["month"]:
                rep["month"], rep["month_eq"] = today[:7], eq
        self._report = rep

    def _with_funding(self, s: str, buf: pd.DataFrame) -> pd.DataFrame:
        """Attach `funding_z` (30-day z-score of the symbol's funding rate) for the funding filter.
        If funding cannot be fetched, the filter BLOCKS entries on that symbol (NaN = block)."""
        ff = self.cfg.get("funding_filter") or {}
        if not ff.get("enabled") or s not in ff.get("symbols", []):
            return buf
        from .funding import attach, from_ccxt
        try:
            since = self.public.milliseconds() - 45 * 86_400_000
            fund = from_ccxt(self.public.fetch_funding_rate_history(s, since=since, limit=1000))
        except Exception as e:
            log.warning("%s: funding history unavailable (%s) - entries blocked this bar", s, e)
            fund = pd.Series(dtype=float)
        if fund.empty:
            out = buf.copy()
            out["funding_z"] = float("nan")
            return out
        return attach(buf, fund)

    def _traffic_light(self, s: str) -> dict:
        """GREEN/RED for the turbo sleeve from 4h candles (1 request, cached per 4h bar)."""
        g = (self.cfg.get("sleeve") or {}).get("gate") or {}
        if not g.get("enabled", True):
            return {"green": True, "vol_rank": float("nan"), "move30": float("nan")}
        from . import regime_gate
        now_ms = self.public.milliseconds()
        key = (s, now_ms // (4 * 3_600_000))
        cache = getattr(self, "_light_cache", {})
        if key not in cache:
            try:
                rows = self.public.fetch_ohlcv(s, "4h", limit=1500)
                rows = [r for r in rows if r[0] + 4 * 3_600_000 <= now_ms]       # closed bars only
                h4 = ohlcv_from_ccxt(rows)
                cache[key] = regime_gate.state(h4, g.get("window", 1500), g.get("max_vol_rank", 0.33),
                                               g.get("max_move30", 0.15))
            except Exception as e:
                log.warning("%s: traffic light unavailable (%s) -> RED", s, e)
                cache[key] = {"green": False, "vol_rank": float("nan"), "move30": float("nan")}
            self._light_cache = {k: v for k, v in cache.items() if k[1] == key[1]}
            self._light_cache[key] = cache[key]
        return self._light_cache[key]

    def _is_boundary(self, s: str, t: pd.Timestamp) -> bool:
        return int((t + pd.Timedelta("1min")).timestamp() // 60) % self.sig_every[s] == 0

    def _step_symbol(self, s: str):
        pr = self.processed[s]
        t = self.tail.get(s)
        parts = [self.buf[s].loc[self.buf[s].index > pr]]
        if t is not None:
            parts.append(t.loc[t.index > pr])
        new = pd.concat(parts) if len(parts) > 1 else parts[0]
        if new.empty:
            return
        buf = None
        cfg = symbol_cfg(self.cfg, s)
        now = new.index[-1]
        price = float(new["close"].iloc[-1])
        hi, lo, op = float(new["high"].max()), float(new["low"].min()), float(new["open"].iloc[0])
        if isinstance(self.broker, PaperBroker):
            self.broker.last_px[s] = price
        equity = self.broker.equity()
        glob_now = max([now] + list(self.last_bar.values()))   # one clock for day roll-over
        self.risk.new_bar(glob_now, equity)
        boundaries = [t for t in new.index if self._is_boundary(s, t)]
        sig = None
        if boundaries:
            buf = self._with_funding(s, self._full(s))
            _, sig = build_signals(buf, cfg)

        # 1) position closed on the exchange by its own SL/TP
        if self.broker.closed_on_exchange(s):
            meta = self.broker.pos[s]
            pnl = self.broker.forget(s, price)
            self._on_closed(s, meta, price, pnl, "exchange SL/TP", now)

        pos = self.broker.position(s)
        if pos is not None and not pos.sl_ok:
            msg = self.broker.ensure_protection(s, price)
            self.notify.send(f"CRITICAL {msg}" if msg else f"CRITICAL {s}: position WITHOUT STOP, retrying")
            if msg and "closed" in msg:
                self._on_closed(s, pos, price, 0.0, "no stop", now)
                self._save_state()
            pos = self.broker.position(s)
        if pos is not None:   # 2) manage
            if pos.strategy == "external" and s not in self._alerted:
                self._alerted.add(s)
                self.notify.send(f"ALERT {s}: position not opened by the bot (or state lost) - NOT managed, "
                                 f"no bot stop. Check it manually!")
            age_min = (now - pd.Timestamp(pos.opened_at)).total_seconds() / 60 if pos.opened_at else 0
            if isinstance(self.broker, BinanceBroker):   # real stops live on the exchange: the software
                recent = new.iloc[-2:]                    # fallback only looks at the latest bars
                hi, lo, op = float(recent["high"].max()), float(recent["low"].min()), float(recent["open"].iloc[0])
            hit = self.broker.check_levels(s, hi, lo, op)
            reason, exit_px = None, price
            if hit:
                exit_px, reason = hit
            elif pos.opened_at and age_min >= pos.max_bars:
                reason = "time stop"
            elif self.risk.killed and pos.strategy != "external":
                reason = "kill switch"
            elif boundaries and pos.strategy in REGISTRY and hasattr(REGISTRY[pos.strategy], "exit_now") \
                    and any(REGISTRY[pos.strategy].exit_now(buf.loc[:b], cfg[pos.strategy], pos.side)
                            for b in boundaries):
                reason = "signal exit"
            if reason:
                pnl = self.broker.close(s, exit_px, reason)
                self._on_closed(s, pos, exit_px, pnl, reason, now)
                self._save_state()
        elif sig is not None:   # 3) entry - only on a fresh boundary bar
            t = boundaries[-1]
            row = sig.loc[t]
            if int(row["side"]) != 0:
                wall_lag = self.public.milliseconds() - (t.timestamp() * 1000 + 60_000)
                if (now - t) > pd.Timedelta(minutes=2) or wall_lag > 150_000:
                    log.info("%s signal at %s is stale (now %s) - skipped", s, t, now)
                else:
                    self._consider_entry(s, cfg, row, price, equity, now)
        if s not in self.last_bar or now.minute % 15 == 0:
            sc = float(sig["score"].iloc[-1]) if sig is not None else float("nan")
            log.info("heartbeat %s %s price=%.4f equity=%.2f regime=%s pos=%s", s, now, price, equity,
                     describe(sc) if sig is not None else "-", "yes" if self.broker.position(s) else "flat")
        self.last_bar[s] = now
        self.processed[s] = now      # only after everything above succeeded

    def _consider_entry(self, s, cfg, row, price, equity, now):
        key = f"{s}:{row['strategy']}"
        ok, why = self.risk.can_trade(now, equity)
        if ok and self.paused:
            ok, why = False, "paused from Telegram"
        if ok and key in self.health.disabled:
            ok, why = False, "disabled by health monitor"
        if ok and self._near_event(now):
            ok, why = False, "macro event blackout"
        if ok:
            self._try_open(s, row, price, equity, now, cfg)
        else:
            log.info("%s signal %s %+d ignored: %s", s, row["strategy"], int(row["side"]), why)

    def _near_event(self, now) -> bool:
        b, a = self.cfg.get("event_blackout_min", [30, 60])
        return any(-pd.Timedelta(minutes=b) <= now - e <= pd.Timedelta(minutes=a) for e in self.events)

    def _try_open(self, s: str, sig: pd.Series, price: float, equity: float, now, cfg: dict):
        rp = dict(cfg["risk"])     # per-symbol risk override (e.g. calmer sleeve at 1%)
        rp["min_notional"] = (self.broker.min_notional(s) if isinstance(self.broker, BinanceBroker)
                              else PAPER_MIN_NOTIONAL.get(s, 5.0))
        side, sl, tp = int(sig["side"]), float(sig["sl"]), float(sig["tp"])
        if self.sleeve is not None and (self.cfg.get("sleeve") or {}).get("only"):
            return self._try_open_turbo_only(s, sig, price, equity, now, cfg, rp)
        sz = size_position(equity, price, sl, tp, rp)
        if not sz.ok:
            log.info("%s signal %s rejected: %s", s, sig["strategy"], sz.reason)
            return
        qty = self.broker.round_qty(s, sz.qty)                  # exchange step size (truncates)
        costs = 2 * rp["taker_fee"] + 2 * rp["slippage"]
        if qty <= 0 or qty * price < rp["min_notional"]:
            log.info("%s signal rejected: rounded size %.6f (=$%.2f) below exchange minimum", s, qty, qty * price)
            return
        risk_usd = qty * (abs(price - sl) + price * costs)
        main_risk = risk_usd
        ok, why = portfolio_allows([p for p in self.broker.pos.values()], side, equity, rp, new_risk=risk_usd)
        if not ok:
            log.info("%s signal %s ignored: %s", s, sig["strategy"], why)
            return
        sleeve_frac, lev = 0.0, sz.leverage
        light = self._traffic_light(s) if self.sleeve is not None and self.sleeve.eligible(sig["strategy"]) else None
        if light is not None and not light["green"]:
            self.notify.send(f"TURBO skipped on {s}: market RED (volatility rank {light['vol_rank']:.0%}, "
                             f"30-day move {light['move30']:.0%}) - main position only")
        if light is not None and light["green"]:
            extra = self.sleeve.extra_risk()
            per_unit = abs(price - sl) + price * costs
            add_qty = self.broker.round_qty(s, extra / per_unit) if per_unit > 0 else 0.0
            if add_qty > 0:
                tot_qty = self.broker.round_qty(s, qty + add_qty)
                tot_notional = tot_qty * price
                # leverage: keep liquidation >= liq_buffer x stop away, and margin within equity
                stop_pct = abs(price - sl) / price
                from .risk import MAINT_MARGIN
                lev_cap = int(max(1, min(rp["max_leverage"], 1.0 / (rp["liq_buffer"] * stop_pct + MAINT_MARGIN))))
                if tot_notional / lev_cap <= equity * 0.95:
                    qty, lev = tot_qty, lev_cap
                    risk_usd = qty * per_unit
                    sleeve_frac = max(0.0, 1 - main_risk / risk_usd)
                else:
                    log.info("%s: sleeve size does not fit margin - main size only", s)
        if not self.broker.is_clean(s):
            self.notify.send(f"{s}: leftover orders could not be cancelled - entry skipped")
            return
        use_tp = cfg.get(sig["strategy"], {}).get("exit_mode", "fixed") != "signal"
        p = Position(side, qty, price, sl, tp, str(now), sig["strategy"], int(min(sig["max_bars"], 10**9)),
                     lev, risk_usd, s, use_tp=use_tp, sleeve_frac=sleeve_frac)
        try:
            p = self.broker.open(p, price)
        except Exception as e:
            self.notify.send(f"CRITICAL {s}: open failed: {e}")
            self._save_state()
            return
        self.risk.on_open()
        self._save_state()
        self.notify.send(f"OPEN {'LONG' if side == 1 else 'SHORT'} {s} {p.qty} @ {p.entry:.4f} "
                         f"SL {p.sl:.4f}" + (f" TP {p.tp:.4f}" if use_tp else " (exit on signal)") +
                         f" x{p.leverage} risk ${p.risk_usd:.2f} [{p.strategy}]"
                         + (f" incl. sleeve {p.sleeve_frac:.0%}" if p.sleeve_frac else ""))

    def _try_open_turbo_only(self, s, sig, price, equity, now, cfg, rp):
        """Whole account = turbo sleeve (small real-money test): size comes only from the sleeve,
        and ONLY on a GREEN traffic light; on RED the signal is skipped entirely."""
        from .risk import MAINT_MARGIN
        side, sl, tp = int(sig["side"]), float(sig["sl"]), float(sig["tp"])
        if not self.sleeve.eligible(sig["strategy"]):
            log.info("%s: turbo stopped/not eligible - signal skipped", s)
            return
        light = self._traffic_light(s)
        if not light["green"]:
            self.notify.send(f"TURBO skipped {s}: market RED (volatility rank {light['vol_rank']:.0%}, "
                             f"30-day move {light['move30']:.0%})")
            return
        costs = 2 * rp["taker_fee"] + 2 * rp["slippage"]
        per_unit = abs(price - sl) + price * costs
        qty = self.broker.round_qty(s, self.sleeve.extra_risk() / per_unit) if per_unit > 0 else 0.0
        if qty <= 0 or qty * price < rp["min_notional"]:
            log.info("%s: turbo size $%.2f below exchange minimum", s, qty * price)
            return
        stop_pct = abs(price - sl) / price
        lev = int(max(1, min(rp["max_leverage"], 1.0 / (rp["liq_buffer"] * stop_pct + MAINT_MARGIN))))
        if qty * price / lev > equity * 0.95:
            log.info("%s: turbo size does not fit the margin", s)
            return
        risk_usd = qty * per_unit
        ok, why = portfolio_allows(list(self.broker.pos.values()), side, equity,
                                   dict(rp, risk_per_trade=self.sleeve.risk, max_total_risk=1.0), new_risk=risk_usd)
        if not ok or not self.broker.is_clean(s):
            log.info("%s turbo ignored: %s", s, why or "leftover orders")
            return
        use_tp = cfg.get(sig["strategy"], {}).get("exit_mode", "fixed") != "signal"
        p = Position(side, qty, price, sl, tp, str(now), sig["strategy"], int(min(sig["max_bars"], 10**9)),
                     lev, risk_usd, s, use_tp=use_tp, sleeve_frac=1.0)
        try:
            p = self.broker.open(p, price)
        except Exception as e:
            self.notify.send(f"CRITICAL {s}: open failed: {e}")
            self._save_state()
            return
        self.risk.on_open()
        self._save_state()
        self.notify.send(f"TURBO OPEN {'LONG' if side == 1 else 'SHORT'} {s} {p.qty} @ {p.entry:.4f} SL {p.sl:.4f}"
                         + (f" TP {p.tp:.4f}" if use_tp else " (exit on signal)")
                         + f" x{p.leverage} risk ${p.risk_usd:.2f} | {self.sleeve.status()}")

    def _on_closed(self, s: str, pos: Position, px: float, pnl: float, reason: str, now):
        self.risk.on_close(pnl, now)
        r = pnl / pos.risk_usd if pos.risk_usd else 0.0
        msg = self.health.add(f"{s}:{pos.strategy}", r) if pos.risk_usd else None
        if msg:
            self.notify.send(msg)
        eq = self.broker.equity()
        self.notify.send(f"CLOSE {s} {reason} @ {px:.4f} PnL ${pnl:.2f} ({r:+.2f}R) equity ${eq:.2f}")
        if self.sleeve is not None and pos.sleeve_frac:
            for m in self.sleeve.on_trade(pnl * pos.sleeve_frac):
                self.notify.send(m)
            self.notify.send("SLEEVE " + self.sleeve.status())
        self._journal({"time": str(now), "symbol": s, "strategy": pos.strategy, "side": pos.side,
                       "entry": pos.entry, "exit": px, "qty": pos.qty, "leverage": pos.leverage,
                       "pnl": pnl, "r": r, "reason": reason, "equity": eq})
        if self.risk.killed:
            self.notify.send("KILL SWITCH: max drawdown hit. Trading stopped. Review, then "
                             "`python main.py reset-kill`.")

    def run(self):
        self.notify.send(f"bot started mode={self.cfg['mode']} symbols={self.symbols} "
                         f"equity=${self.broker.equity():.2f}")
        while True:
            try:
                self.step()
            except KeyboardInterrupt:
                raise
            except Exception as e:  # never crash the 24/7 loop
                log.exception("step failed: %s", e)
                time.sleep(10)
            time.sleep(self.cfg["loop_seconds"])
