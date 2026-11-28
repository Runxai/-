"""Daily time-series momentum (Moskowitz-Ooi-Pedersen; crypto evidence: Liu & Tsyvinski) with
volatility targeting and Carver-style position buffering.

target position (fraction of capital) = sign(return over `lookback` days) * min(cap, target_vol / vol)
vol = 30d realized daily vol annualized (sqrt 365). Trade only when the current position differs from
the target by more than `buffer` (relative to the target size) -> fewer, cheaper trades.
`long_only`: negative signal -> flat instead of short. Position at day t close earns day t+1 return."""
from __future__ import annotations

import numpy as np
import pandas as pd


def positions(px: pd.Series, lookback=90, target_vol=0.40, cap=2.0, buffer=0.10, long_only=False,
              vol_days=30) -> pd.Series:
    r = px.pct_change(fill_method=None)
    vol = r.rolling(vol_days).std() * np.sqrt(365)
    sig = np.sign(px / px.shift(lookback) - 1)
    if long_only:
        sig = sig.clip(lower=0)
    tgt = (sig * (target_vol / vol).clip(upper=cap)).fillna(0.0)
    pos = np.zeros(len(px))
    cur = 0.0
    for i, t in enumerate(tgt.to_numpy()):
        if (t == 0 and cur != 0) or (np.sign(t) != np.sign(cur)) or abs(t - cur) > buffer * max(abs(t), 1e-9):
            cur = t
        pos[i] = cur
    return pd.Series(pos, index=px.index)


def backtest(px: pd.Series, pos: pd.Series, cost=0.0007) -> pd.DataFrame:
    r = px.pct_change(fill_method=None).fillna(0.0)
    gross = pos.shift(1).fillna(0) * r
    turnover = pos.diff().abs().fillna(pos.abs())
    fees = turnover * cost
    return pd.DataFrame({"gross": gross, "fees": fees, "net": gross - fees, "turnover": turnover})
