"""Replay: run the REAL live trading loop (bot.live.Trader, paper broker) over historical 1m data,
minute by minute, as if it had been running live. Same code path as production: buffers, signals,
guards, portfolio limits, journal and state files. Used to demonstrate behaviour on small capital."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

import bot.live as live
from .data import download_klines


class ReplayExchange:
    def __init__(self, data: dict[str, pd.DataFrame], funding: dict[str, pd.Series] | None = None):
        self.data = data
        self.funding = funding or {}
        self.now = None   # pd.Timestamp of the last CLOSED minute

    def fetch_funding_rate_history(self, symbol, since=None, limit=1000):
        f = self.funding.get(symbol)
        if f is None:
            raise Exception("no funding for " + symbol)
        lo = pd.Timestamp(since, unit="ms", tz="UTC") if since else f.index[0]
        f = f.loc[lo: self.now].iloc[-limit:]
        return [{"timestamp": int(t.timestamp() * 1000), "fundingRate": float(v)} for t, v in f.items()]

    def milliseconds(self):
        return int(self.now.timestamp() * 1000) + 65_000   # 5s after the candle closed

    def fetch_ohlcv(self, symbol, tf="1m", since=None, limit=1500):
        df = self.data[symbol]
        if tf != "1m":   # higher timeframe: resample the 1m history known up to now
            from .indicators import resample
            h = resample(df.loc[: self.now], pd.Timedelta(tf.replace("m", "min")) if tf.endswith("m") else tf)
            h = h.iloc[-limit:]
            return [[int(i.timestamp() * 1000), *r] for i, r in zip(h.index, h[["open", "high", "low", "close", "volume"]].to_numpy())]
        lo = pd.Timestamp(since, unit="ms", tz="UTC") if since else df.index[0]
        d = df.loc[lo: self.now].iloc[:limit]
        return [[int(i.timestamp() * 1000), *r] for i, r in zip(d.index, d[["open", "high", "low", "close", "volume"]].to_numpy())]


def run_replay(cfg: dict, symbols: dict[str, str], start: str, end: str, equity: float, out_dir: str,
               market_of: dict | None = None) -> pd.DataFrame:
    """symbols: {ccxt_symbol: archive_symbol}, e.g. {'BTC/USDT:USDT': 'BTCUSDT'}."""
    warm = pd.Timestamp(start, tz="UTC") - pd.Timedelta(minutes=max(cfg["history_minutes"], live.required_minutes(cfg)) + 10)
    data = {cs: download_klines(a, "1m", warm.strftime("%Y-%m-%d"), end, market=(market_of or {}).get(a, "futures"))
            for cs, a in symbols.items()}
    from .data import download_funding
    fund = {}
    for cs, a in symbols.items():
        if cs in (cfg.get("funding_filter") or {}).get("symbols", []):
            fund[cs] = download_funding(a, (warm - pd.Timedelta("60D")).strftime("%Y-%m-%d"))
    ex = ReplayExchange(data, fund)
    t0 = pd.Timestamp(start, tz="UTC")
    ex.now = t0 - pd.Timedelta("1min")
    orig = (live.make_public_exchange, live.fetch_history)
    live.make_public_exchange = lambda: ex
    live.fetch_history = lambda e, s, m: e.fetch_ohlcv(s, "1m", since=int((e.now - pd.Timedelta(minutes=m)).timestamp() * 1000), limit=10**9)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    c = dict(cfg, mode="paper", state_dir=str(out), log_dir=str(out), symbols=list(symbols), events_file="events.yaml")
    try:
        tr = live.Trader(c, paper_equity=equity)
        minutes = pd.date_range(t0, pd.Timestamp(end, tz="UTC") + pd.Timedelta("1D") - pd.Timedelta("1min"), freq="1min")
        eq = []
        for m in minutes:
            ex.now = m
            tr.step()
            if m.minute == 0 and m.hour == 0:
                eq.append((m, tr.broker.equity()))
        eq.append((minutes[-1], tr.broker.equity()))
    finally:
        live.make_public_exchange, live.fetch_history = orig
    curve = pd.Series(dict(eq))
    curve.to_csv(out / "equity_daily.csv")
    return curve
