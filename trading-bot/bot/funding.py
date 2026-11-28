"""Funding-rate filter (adopted after testing): don't trade AGAINST extreme funding.

z = (funding - mean of last 90 fundings) / std of last 90 fundings (90 x 8h = 30 days).
Long only if z < +1 (longs not overcrowded), short only if z > -1. Improved both BTC strategies in
every period 2020-26 (breakout +0.20/+0.31/+0.25R -> +0.33/+0.33/+0.35R). A funding value is used
from its settlement time onward (no look-ahead). Not applied to gold (spot PAXG has no funding)."""
from __future__ import annotations

import pandas as pd


def funding_z(funding: pd.Series, n: int = 90) -> pd.Series:
    f = funding[~funding.index.duplicated()].sort_index()
    return (f - f.rolling(n).mean()) / f.rolling(n).std()


def attach(df1m: pd.DataFrame, funding: pd.Series, n: int = 90) -> pd.DataFrame:
    """Return a copy of the 1m frame with a `funding_z` column (forward-filled)."""
    out = df1m.copy()
    out["funding_z"] = funding_z(funding, n).reindex(df1m.index, method="ffill")
    return out


def from_ccxt(rows: list) -> pd.Series:
    if not rows:
        return pd.Series(dtype=float)
    s = pd.Series({pd.Timestamp(r["timestamp"], unit="ms", tz="UTC"): float(r["fundingRate"]) for r in rows})
    return s.sort_index()
