"""Liquidity sweep / stop hunt reversal (the "SMC" idea).

Stops cluster just below obvious swing lows (and above swing highs). A sweep = the bar trades
below the last confirmed swing low (runs those stops) but CLOSES back above it with high volume.
Long on that close; stop below the sweep wick; target tp_r * risk. Mirror for highs.
Evaluated on `tf` bars (15m / 1h), executed on 1m."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta
from ..analysis.structure import swing_points

NAME = "sweep"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    tf = p.get("tf", "15min")
    hb = ta.resample(df, tf)
    sh, sl = swing_points(hb, p["swing_n"])
    last_lo, last_hi = sl.ffill(), sh.ffill()
    a = ta.atr(hb, 14)
    vz = ta.zscore(hb["volume"], 96).fillna(0)
    depth_lo = (last_lo - hb["low"]) / a
    depth_hi = (hb["high"] - last_hi) / a
    long_ = (hb["low"] < last_lo) & (hb["close"] > last_lo) & (depth_lo <= p["max_depth_atr"]) & (vz >= p["vol_z"])
    short = (hb["high"] > last_hi) & (hb["close"] < last_hi) & (depth_hi <= p["max_depth_atr"]) & (vz >= p["vol_z"])
    raw = pd.Series(np.where(long_, 1, np.where(short, -1, 0)), index=hb.index)
    slp = pd.Series(np.where(raw == 1, hb["low"] - p["sl_atr"] * a, hb["high"] + p["sl_atr"] * a), index=hb.index)
    shift = pd.Timedelta(tf) - pd.Timedelta("1min")
    for s_ in (raw, slp):
        s_.index = s_.index + shift
    side = raw.reindex(df.index).fillna(0).astype(int)
    sl_ = slp.reindex(df.index)
    s = reg["score"]
    if p.get("with_trend"):
        side = side.where(~((side == 1) & (s < 0)) & ~((side == -1) & (s > 0)), 0)
    c = df["close"]
    risk = (c - sl_).abs()
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = sl_
    out["tp"] = np.where(side == 1, c + p["tp_r"] * risk, c - p["tp_r"] * risk)
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    return out
