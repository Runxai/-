import numpy as np
import pandas as pd
import pytest

from bot import indicators as ta
from bot.config import load_config
from bot.exchange import PaperBroker, Position
from bot.risk import RiskState, size_position


def _bars(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-01-01", periods=n, freq="1min", tz="UTC")
    c = 50000 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + rng.random(n) * 0.001)
    l = np.minimum(o, c) * (1 - rng.random(n) * 0.001)
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": rng.random(n) * 10 + 1}, index=idx)


def test_htf_alignment_has_no_lookahead():
    df = _bars()
    h = ta.resample(df, "1h")
    aligned = ta.align_htf(h["close"], "1h", df.index)
    # value of the 00:00-01:00 hourly bar must first appear at 00:59 (close of that minute = 01:00)
    assert np.isnan(aligned.loc["2026-01-01 00:58"])
    assert aligned.loc["2026-01-01 00:59"] == df["close"].loc["2026-01-01 00:59"]
    assert aligned.loc["2026-01-01 01:30"] == h["close"].iloc[0]


def test_signals_do_not_change_when_future_is_appended():
    from bot.strategies.engine import build_signals
    cfg = load_config()
    cfg["strategies"] = ["breakout", "trend_pullback", "flush_reversal"]
    df = _bars(20000)
    _, full = build_signals(df, cfg)
    _, part = build_signals(df.iloc[:15000], cfg)
    a, b = full["side"].iloc[:15000].to_numpy(), part["side"].to_numpy()
    assert (a == b).all()


def test_sizing_respects_risk_and_liquidation_buffer():
    rp = load_config()["risk"]
    s = size_position(300, 50000, 49500, 52000, rp)       # 1% stop
    assert s.ok
    assert s.risk_usd == pytest.approx(300 * rp["risk_per_trade"], rel=1e-6)
    liq_dist = 1 / s.leverage - 0.004
    assert liq_dist >= rp["liq_buffer"] * s.stop_pct
    assert s.leverage <= rp["max_leverage"]


def test_sizing_rejects_bad_rr_and_tiny_positions():
    rp = load_config()["risk"]
    assert not size_position(300, 50000, 49900, 50050, rp).ok       # target smaller than stop
    assert not size_position(10, 50000, 45000, 70000, rp).ok        # below min notional


def test_guards():
    rp = load_config()["risk"]
    st = RiskState(rp)
    t = pd.Timestamp("2026-01-01", tz="UTC")
    st.new_bar(t, 300)
    for _ in range(rp["max_consecutive_losses"]):
        st.on_close(-5, t)
    assert not st.can_trade(t, 300)[0]
    st2 = RiskState(rp)
    st2.new_bar(t, 300)
    st2.new_bar(t, 300 * (1 - rp["max_drawdown"]) - 1)
    assert st2.killed


def test_paper_broker_round_trip_includes_fees():
    rp = load_config()["risk"]
    b = PaperBroker(300, rp)
    b.open(Position(1, 0.01, 0, 49000, 52000, "", "t", 10, 10, 10), 50000)
    pnl = b.close(50000, "flat")
    assert pnl < 0 and b.cash == pytest.approx(300 + pnl)
