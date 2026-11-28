"""Cross-sectional momentum (Liu, Tsyvinski & Wu, J. Finance 2022) on liquid USDT-M perpetuals.

Research module operating on a DAILY close panel (columns = symbols). Every `rebalance_days`:
rank coins by past `lookback` day return; long the top `n` (weights ~ 1/30d vol, long side gross 1);
optionally short the bottom `n` (then 0.5 gross long / 0.5 gross short, market neutral).
`market_filter`: long book only when BTC close > its 50d MA, else flat.
Costs: turnover x (taker + slippage). Position at day t close earns day t+1 return (no look-ahead).
Funding is ignored (it is typically paid by longs in bull markets -> real result slightly worse)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def weights(px: pd.DataFrame, lookback=14, n=3, short=False, market_filter=False, rebalance_days=7,
            vol_days=30, btc="BTCUSDT") -> pd.DataFrame:
    ret = px.pct_change(fill_method=None)
    mom = px / px.shift(lookback) - 1
    vol = ret.rolling(vol_days).std()
    ma = px[btc].rolling(50).mean()
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    cur = pd.Series(0.0, index=px.columns)
    for i, t in enumerate(px.index):
        if i % rebalance_days == 0:
            m = mom.loc[t].dropna()
            v = vol.loc[t].reindex(m.index)
            m = m[v.notna() & (v > 0)]
            cur = pd.Series(0.0, index=px.columns)
            if len(m) >= 2 * n:
                top, bot = m.nlargest(n).index, m.nsmallest(n).index
                lw = (1 / vol.loc[t, top]); lw /= lw.sum()
                long_ok = not market_filter or (px.loc[t, btc] > ma.loc[t])
                if short:
                    sw = (1 / vol.loc[t, bot]); sw /= sw.sum()
                    cur[top] = 0.5 * lw * long_ok
                    cur[bot] = -0.5 * sw
                elif long_ok:
                    cur[top] = lw
        w.loc[t] = cur
    return w


def backtest(px: pd.DataFrame, w: pd.DataFrame, cost=0.0007) -> pd.DataFrame:
    ret = px.pct_change(fill_method=None).fillna(0.0)
    gross = (w.shift(1).fillna(0) * ret).sum(axis=1)
    turnover = w.diff().abs().sum(axis=1).fillna(w.abs().sum(axis=1))
    fees = turnover * cost
    return pd.DataFrame({"gross": gross, "fees": fees, "net": gross - fees, "turnover": turnover})
