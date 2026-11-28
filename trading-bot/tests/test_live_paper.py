"""Run the real live loop (paper mode) on synthetic bars served by a fake exchange."""
import numpy as np
import pandas as pd

import bot.live as live
from bot.config import load_config
from tests.test_core import _bars


class FakeEx:
    def __init__(self, df):
        self.df = df
        self.t = 0

    def milliseconds(self):
        return int(self.df.index[self.t].timestamp() * 1000) + 65_000

    def fetch_ohlcv(self, symbol, tf, since=None, limit=1500):
        d = self.df.iloc[: self.t + 1]
        d = d[d.index >= pd.Timestamp(since, unit="ms", tz="UTC")].iloc[:limit]
        return [[int(i.timestamp() * 1000), *r] for i, r in zip(d.index, d[["open", "high", "low", "close", "volume"]].to_numpy())]


def test_paper_loop_runs_and_trades(tmp_path, monkeypatch):
    df = _bars(30000, seed=3)
    # inject a few strong trends so the breakout strategy fires
    drift = np.zeros(len(df)); drift[16000:20000] = 0.0004; drift[24000:27000] = -0.0004
    mult = np.exp(np.cumsum(drift))
    for k in ("open", "high", "low", "close"):
        df[k] = df[k] * mult
    ex = FakeEx(df)
    ex.t = 14999
    monkeypatch.setattr(live, "make_public_exchange", lambda: ex)
    monkeypatch.setattr(live, "fetch_history", lambda e, s, m: e.fetch_ohlcv(s, "1m", since=0, limit=10**9))
    cfg = load_config()
    cfg.update(state_dir=str(tmp_path / "s"), log_dir=str(tmp_path / "l"), history_minutes=15000)
    cfg["breakout"].update(tf="1h", channel_filter=False, min_score=0.0)  # more signals on synthetic data
    cfg["sleeve"].update(enabled=True, base=50.0, risk=0.10)
    cfg["sleeve"]["gate"]["enabled"] = False    # fake exchange serves only 1m candles
    cfg["funding_filter"]["enabled"] = False    # fake exchange has no funding history (it would block)
    tr = live.Trader(cfg, paper_equity=300)
    opened = 0
    for t in range(15000, len(df)):
        ex.t = t
        had = tr.broker.position(cfg["symbol"]) is not None
        tr.step()
        opened += (not had) and tr.broker.position(cfg["symbol"]) is not None
    assert opened > 0
    assert (tmp_path / "l" / "trades_paper.csv").exists()
    assert (tmp_path / "s" / "state_paper.json").exists()
    import json
    st = json.loads((tmp_path / "s" / "state_paper.json").read_text())
    assert st["sleeve"] is not None and st["sleeve"]["balance"] != 50.0   # sleeve took part in trades
    import pandas as pd
    j = pd.read_csv(tmp_path / "l" / "trades_paper.csv")
    assert len(j) > 0


def test_telegram_commands_pause_and_close(tmp_path, monkeypatch):
    df = _bars(30000, seed=3)
    ex = FakeEx(df)
    ex.t = 25000
    monkeypatch.setattr(live, "make_public_exchange", lambda: ex)
    monkeypatch.setattr(live, "fetch_history", lambda e, s, m: e.fetch_ohlcv(s, "1m", since=0, limit=10**9))
    cfg = load_config()
    cfg.update(state_dir=str(tmp_path / "s"), log_dir=str(tmp_path / "l"))
    cfg["funding_filter"]["enabled"] = False
    tr = live.Trader(cfg, paper_equity=300)
    sent, inbox = [], ["/pause"]
    monkeypatch.setattr(tr.notify, "send", lambda t: sent.append(t))
    monkeypatch.setattr(tr.notify, "commands", lambda: [inbox.pop(0)] if inbox else [])
    tr._handle_commands()
    assert tr.paused and any("пауза" in t for t in sent)
    from bot.exchange import Position
    s = cfg["symbol"]
    tr.broker.open(Position(1, 0.001, 0, 1.0, 10**7, str(df.index[25000]), "breakout", 100, 5, 3.0, s), float(df.close.iloc[25000]))
    inbox.append(f"/close {s}")
    tr._last_poll = 0
    tr._handle_commands()
    assert s not in tr.broker.pos and any("manual close" in t for t in sent)


def test_turbo_only_account_trades_with_sleeve_size(tmp_path, monkeypatch):
    df = _bars(30000, seed=3)
    drift = np.zeros(len(df)); drift[16000:20000] = 0.0004; drift[24000:27000] = -0.0004
    mult = np.exp(np.cumsum(drift))
    for k in ("open", "high", "low", "close"):
        df[k] = df[k] * mult
    ex = FakeEx(df)
    ex.t = 14999
    monkeypatch.setattr(live, "make_public_exchange", lambda: ex)
    monkeypatch.setattr(live, "fetch_history", lambda e, s, m: e.fetch_ohlcv(s, "1m", since=0, limit=10**9))
    cfg = load_config()
    cfg.update(state_dir=str(tmp_path / "s"), log_dir=str(tmp_path / "l"))
    cfg["breakout"].update(tf="1h", channel_filter=False, min_score=0.0)
    cfg["funding_filter"]["enabled"] = False
    cfg["sleeve"].update(enabled=True, only=True, base=200.0, risk=0.15, bank_share=1.0, max_refills=0)
    cfg["sleeve"]["gate"]["enabled"] = False
    cfg["risk"].update(max_drawdown=0.85, daily_loss_limit=0.5)
    tr = live.Trader(cfg, paper_equity=200)
    risks = []
    for t in range(15000, len(df)):
        ex.t = t
        had = tr.broker.position(cfg["symbol"])
        tr.step()
        p = tr.broker.position(cfg["symbol"])
        if p is not None and had is None:
            risks.append(p.risk_usd)
    assert risks and abs(risks[0] - 30) < 3            # ~$30 per trade (15% of $200)
