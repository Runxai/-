"""Higher-timeframe breakout (time-series momentum / Donchian channel).

The approach with the most published evidence for crypto (trend following, e.g. the "Turtle"
rules and academic time-series-momentum studies). Trades rarely, holds hours to days.

Long: 1h close breaks above the highest high of the last `lookback` 1h bars, and the regime score
agrees (>= min_score). Stop = sl_atr * ATR(1h); target = tp_r * risk; time stop max_bars (1m).
Signals are evaluated on the 1m bar that closes the 1h bar (no look-ahead)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta

NAME = "breakout"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    rule = p.get("tf", "1h")
    hb = ta.resample(df, rule)
    hh = hb["high"].rolling(p["lookback"]).max().shift(1)
    ll = hb["low"].rolling(p["lookback"]).min().shift(1)
    a = ta.atr(hb, 14)
    up = (hb["close"] > hh).astype(int)
    dn = (hb["close"] < ll).astype(int)
    raw = pd.Series(np.where(up == 1, 1, np.where(dn == 1, -1, 0)), index=hb.index)
    # keep only the bar where the HTF bar closes: shift index to its last 1m bar
    raw.index = raw.index + pd.Timedelta(rule) - pd.Timedelta("1min")
    a.index = raw.index
    side = raw.reindex(df.index).fillna(0).astype(int)
    atr_h = a.reindex(df.index).ffill()

    s = reg["score"]
    side = side.where(~((side == 1) & (s < p["min_score"])), 0)
    side = side.where(~((side == -1) & (s > -p["min_score"])), 0)
    side = apply_filters(df, side, p)

    c = df["close"]
    risk = p["sl_atr"] * atr_h
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = np.where(side == 1, c - risk, c + risk)
    out["tp"] = np.where(side == 1, c + p["tp_r"] * risk, c - p["tp_r"] * risk)
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    return out


def apply_filters(df: pd.DataFrame, side: pd.Series, p: dict) -> pd.Series:
    """Optional confirmation filters (all default off; enabled via config):
    structure_filter: 'strict' -> long only in HH/HL structure, short only in LH/LL;
                      'not_against' -> block only trades against a clear opposite structure.
    channel_filter:   long only if regression channel on structure_tf slopes up (short: down).
    positioning_z:    contrarian crowd filter - block longs when funding_z or crowd_ls_z > z,
                      block shorts when < -z (needs columns funding_z / crowd_ls_z in df).
    hours:            list of UTC hours when entries are allowed."""
    from ..analysis.structure import regression_channel, structure_state
    tf = p.get("structure_tf", "1D")
    mode = p.get("structure_filter")
    if mode or p.get("channel_filter"):
        hb = ta.resample(df, tf)
    if mode:
        st = ta.align_htf(structure_state(hb, p.get("swing_n", 3), p.get("swings", 2)), tf, df.index)
        if mode == "strict":
            side = side.where(~((side == 1) & (st != 1)) & ~((side == -1) & (st != -1)), 0)
        else:
            side = side.where(~((side == 1) & (st == -1)) & ~((side == -1) & (st == 1)), 0)
    if p.get("channel_filter"):
        ch = ta.align_htf(regression_channel(hb["close"], p.get("channel_len", 50))["slope_pct"], tf, df.index)
        # NaN (not enough history to fit the channel) BLOCKS the trade instead of silently passing
        side = side.where(~((side == 1) & ~(ch > 0)) & ~((side == -1) & ~(ch < 0)), 0)
    z = p.get("positioning_z")
    if z:
        for col in ("funding_z", "crowd_ls_z"):
            if col in df:   # long only if z < +thr, short only if z > -thr; NaN (no data) blocks
                side = side.where(~((side == 1) & ~(df[col] < z)) & ~((side == -1) & ~(df[col] > -z)), 0)
    hrs = p.get("hours")
    if hrs:
        side = side.where(df.index.hour.isin(hrs), 0)
    return side.fillna(0).astype(int)
