"""RSI(2) pullback in trend (Connors-style), on 4h bars.

Long: 4h close above its 200-bar SMA (uptrend) and RSI(2) < 10 (sharp short-term dip) -> buy the dip.
Short: mirror (below SMA200 and RSI(2) > 90). Exits identical to the breakout: stop 2 ATR(4h),
target 3R, time stop. Positive in 2017-19 (untouched), 2020-22, 2023-24, 2025-26; monthly correlation
with the breakout strategy only ~0.3-0.4 -> second, partly diversifying strategy."""
from __future__ import annotations

import pandas as pd

from . import zoo

NAME = "rsi2"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    out = zoo.signals(df, reg, {**p, "kind": "rsi2"}, rp)
    out["strategy"] = NAME
    return out
