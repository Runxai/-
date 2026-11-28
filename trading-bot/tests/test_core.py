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
    b.open(Position(1, 0.01, 0, 49000, 52000, "", "t", 10, 10, 10, "BTC"), 50000)
    pnl = b.close("BTC", 50000, "flat")
    assert pnl < 0 and b.cash == pytest.approx(300 + pnl)


def test_portfolio_limits():
    from bot.risk import portfolio_allows
    rp = load_config()["risk"]
    mk = lambda side: Position(side, 1, 1, 0, 0, "", "t", 1, 1, 300 * rp["risk_per_trade"], "X")
    assert portfolio_allows([], 1, 300, rp)[0]
    assert not portfolio_allows([mk(1)] * rp["max_same_direction"], 1, 300, rp)[0]
    assert not portfolio_allows([mk(1), mk(-1)] * 4, -1, 300, rp)[0]


def test_symbol_overrides():
    from bot.live import symbol_cfg
    cfg = load_config()
    cfg["symbol_overrides"] = {"ETH": {"breakout": {"lookback": 30}}}
    assert symbol_cfg(cfg, "ETH")["breakout"]["lookback"] == 30
    assert symbol_cfg(cfg, "BTC")["breakout"]["lookback"] == cfg["breakout"]["lookback"]


def test_forecaster_scoring_detects_skill_and_luck():
    from bot.analysis.forecaster import score_calls
    df = _bars(60 * 24 * 60, seed=5)
    rng = np.random.default_rng(1)
    times = df.index[::1440][:-2]
    fut = np.sign(df["close"].reindex(times + pd.Timedelta(hours=24)).to_numpy() - df["open"].reindex(times).to_numpy())
    calls = pd.DataFrame({"time_utc": [str(t)[:16] for t in times], "symbol": "X", "horizon_h": 24,
                          "target": np.nan, "stop": np.nan})
    good = calls.assign(author="cheater", direction=fut.astype(int))         # knows the future
    rand = calls.assign(author="coin", direction=rng.choice([-1, 1], len(calls)))
    s, _ = score_calls(pd.concat([good, rand]), {"X": df}, n_perm=2000)
    s = s.set_index("author")
    assert s.loc["cheater", "p_value_vs_random"] < 0.01
    assert s.loc["coin", "p_value_vs_random"] > 0.01


def test_live_window_matches_full_history_signals():
    """Live keeps only `required_minutes` of 1m history; its signals on strategy-bar closes must
    equal the backtest's (full history) - this caught the 'filter silently off live' bug."""
    from bot.live import required_minutes
    from bot.strategies.engine import build_signals
    cfg = load_config()
    cfg["strategies"] = ["breakout"]
    cfg["symbol_overrides"] = {"X": {"strategies": ["rsi2"]}, "Y": {"strategies": ["ensemble"]}}
    need = required_minutes(cfg)
    df = _bars(need + 30 * 1440, seed=7)
    for strat in ("breakout", "rsi2", "ensemble"):
        c = load_config()
        c["strategies"] = [strat]
        _, full = build_signals(df, c)
        closes = [t for t in df.index[-20 * 1440:] if (t + pd.Timedelta("1min")).hour % 4 == 0
                  and (t + pd.Timedelta("1min")).minute == 0]
        for t in closes[-60:]:
            _, win = build_signals(df.loc[:t].iloc[-need:], c)
            assert int(win["side"].iloc[-1]) == int(full.loc[t, "side"]), (strat, t)
            if int(full.loc[t, "side"]) != 0:
                assert abs(win["sl"].iloc[-1] - full.loc[t, "sl"]) < 1e-6 * full.loc[t, "sl"], (strat, t)


def test_ensemble_exit_not_lost_when_extra_bars_arrive():
    """If a boundary bar and later bars arrive in one step, the signal exit must still be seen."""
    from bot.strategies import ensemble
    cfg = load_config()
    df = _bars(60 * 1440, seed=11)
    p = cfg["ensemble"]
    found = 0
    for t in [x for x in df.index[-10 * 1440:] if (x + pd.Timedelta("1min")).minute == 0
              and (x + pd.Timedelta("1min")).hour % 4 == 0]:
        for side in (1, -1):
            at_b = ensemble.exit_now(df.loc[:t], p, side)
            later = df.loc[:t + pd.Timedelta("2min")]
            assert ensemble.exit_now(later.loc[:t], p, side) == at_b
            found += at_b
    assert found > 0


def test_ensemble_live_window_matches_backtest_on_real_data():
    import os
    from bot.data import download_klines
    from bot.live import required_minutes
    from bot.strategies.engine import build_signals
    if not os.path.isdir("data") or not any(f.startswith("BTCUSDT-1m-2026") for f in os.listdir("data")):
        pytest.skip("real data cache not present")
    cfg = load_config()
    cfg["strategies"] = ["ensemble"]
    df = download_klines("BTCUSDT", "1m", "2025-06-01", "2026-11-20")
    need = required_minutes(cfg)
    _, full = build_signals(df, cfg)
    from bot.strategies.ensemble import ensemble_state
    from bot import indicators as ta
    st_full = ensemble_state(ta.resample(df, "4h"), cfg["ensemble"]["lookbacks"])
    for t in st_full.index[-180::3]:
        end = t + pd.Timedelta("4h") - pd.Timedelta("1min")
        win = df.loc[:end].iloc[-need:]
        st_win = ensemble_state(ta.resample(win, "4h"), cfg["ensemble"]["lookbacks"])
        assert abs(st_win.loc[t] - st_full.loc[t]) < 1e-9, t


def test_sleeve_banks_profit_and_refills():
    from bot.sleeve import Sleeve
    s = Sleeve(base=100, risk=0.1, bank_at=2.0, bank_share=0.5, refill_below=0.3, max_refills=2)
    assert s.extra_risk() == pytest.approx(10)
    s.on_trade(+110)                     # 210 -> bank (210-100)*0.5 = 55
    assert s.bank == pytest.approx(55) and s.balance == pytest.approx(155)
    s.on_trade(-140)                     # 15 < 30 -> refill to 100 from bank (85 > 55? no) -> not enough
    assert s.balance == pytest.approx(15)
    s.on_trade(-14.5)                    # 0.5 < 5 -> stopped
    assert s.dead and s.extra_risk() == 0
    s2 = Sleeve(base=100, bank=200)
    s2.on_trade(-80)                     # 20 -> refilled to 100
    assert s2.balance == 100 and s2.bank == pytest.approx(120) and s2.refills == 1


def test_funding_filter_blocks_trades_against_extreme_funding():
    from bot.funding import attach
    from bot.strategies.engine import build_signals
    cfg = load_config()
    cfg["strategies"] = ["breakout"]
    cfg["breakout"].update(channel_filter=False, tf="1h")
    df = _bars(20000, seed=3)
    _, base = build_signals(df, cfg)
    idx = pd.date_range(df.index[0] - pd.Timedelta("40D"), df.index[-1], freq="8h")
    hot = pd.Series(0.0001, index=idx)
    hot.iloc[-10:] = 0.01                  # funding explodes at the end -> z >> 1
    _, filt = build_signals(attach(df, hot), cfg)
    late = filt.index >= hot.index[-10]
    assert (filt.loc[late, "side"] == 1).sum() == 0              # no longs while longs pay extreme funding
    nan = attach(df, pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC")))
    _, blocked = build_signals(nan, cfg)
    assert (blocked["side"] != 0).sum() == 0 or (base["side"] != 0).sum() == 0   # NaN funding blocks


def test_traffic_light_green_in_calm_red_in_wild():
    from bot import regime_gate
    from bot import indicators as ta
    calm = _bars(1600 * 240, seed=2)
    h4 = ta.resample(calm, "4h")
    wild = h4.copy()
    k = len(wild) - 10                     # last bars: volatility explodes
    for c in ("high", "low"):
        wild.iloc[k:, wild.columns.get_loc(c)] = wild["close"].iloc[k:] * (1.08 if c == "high" else 0.92)
    assert regime_gate.state(wild)["green"] is False
    st = regime_gate.state(h4, max_vol_rank=1.0, max_move30=10)
    assert st["green"] is True and 0 <= st["vol_rank"] <= 1
