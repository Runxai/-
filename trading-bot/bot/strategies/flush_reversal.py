"""Flush reversal ("свічка різко пішла вниз -> часткове відновлення").

Detects an abnormal 1m candle: range >= move_atr * ATR(30), >= min_move_pct of price and volume
z-score >= vol_z (liquidation cascade / stop hunt). Fades it for a PARTIAL retracement only
(retrace * flush size, default 35%), with a stop beyond the extreme and a short time stop.
Never fades a move that goes with a strong higher-timeframe trend (block_against_trend).

The signal fires on the flush candle close only if that close is in the lower/upper 40% of the
candle  -> a candle that already bounced hard is skipped (too late, bad R:R)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta

NAME = "flush_reversal"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    o, h, l, c, v = df["open"], df["high"], df["low"], df["close"], df["volume"]
    a = ta.atr(df, p["atr_len"]).shift(1)          # ATR before the event
    rng = h - l
    vz = ta.zscore(v, 120).fillna(0)
    big = (rng >= p["move_atr"] * a) & (rng / c >= p["min_move_pct"]) & (vz >= p["vol_z"])
    pos = (c - l) / rng.replace(0, np.nan)           # 0 = closed at low, 1 = at high

    dump = big & (c < o) & (pos <= 0.4)
    pump = big & (c > o) & (pos >= 0.6)
    s = reg["score"]
    blk = p["block_against_trend"]
    if p.get("mode", "fade") == "fade":
        long_ = dump & ~(s <= -blk)                   # don't buy a dump in a strong downtrend
        short = pump & ~(s >= blk)                    # don't short a pump in a strong uptrend
    else:                                             # "follow": ride the cascade (momentum)
        long_ = pump & (s >= -blk)
        short = dump & (s <= blk)

    flush_dn = h.rolling(3).max() - l                 # size of the down move (last 3 bars)
    flush_up = h - l.rolling(3).min()
    out = pd.DataFrame(index=df.index)
    out["side"] = np.where(long_, 1, np.where(short, -1, 0))
    if p.get("mode", "fade") == "fade":
        out["sl"] = np.where(out["side"] == 1, l - p["sl_atr"] * a, h + p["sl_atr"] * a)
        # target = close + retrace * distance back to the pre-flush high (mirror for shorts)
        out["tp"] = np.where(out["side"] == 1,
                             c + p["retrace"] * (h.rolling(3).max() - c),
                             c - p["retrace"] * (c - l.rolling(3).min()))
    else:
        # follow: stop at the middle of the impulse candle, target = retrace * impulse beyond close
        mid = (h + l) / 2
        out["sl"] = np.where(out["side"] == 1, mid - p["sl_atr"] * a, mid + p["sl_atr"] * a)
        out["tp"] = np.where(out["side"] == 1, c + p["follow_tp"] * rng, c - p["follow_tp"] * rng)
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    out["flush_size"] = np.where(out["side"] == 1, flush_dn, flush_up)
    return out
