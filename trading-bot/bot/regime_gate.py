"""Market "traffic light" for the turbo sleeve (tested 2017-2026).

Breakout-type signals are 3-4x stronger when the market is CALM (4h ATR% in the lower third of
its recent range) and weak or negative when it is WILD (upper third) or right after a >15% move
in 30 days. The main account trades every signal; the turbo sleeve adds its big size only on GREEN.

  GREEN : atr_rank <= max_vol_rank and |30-day move| < max_move30
  RED   : otherwise
Turbo $200 @ $30/trade, 12 months, real path 2022-25: no gate -> 19% of starts lost ~all;
green-only -> 0%, median $675."""
from __future__ import annotations

import pandas as pd

from . import indicators as ta


def state(h4: pd.DataFrame, window: int = 1500, max_vol_rank: float = 0.33, max_move30: float = 0.15) -> dict:
    """h4: CLOSED 4h candles (oldest -> newest). Uses only the last closed bar (no look-ahead)."""
    atrp = ta.atr(h4, 14) / h4["close"]
    w = atrp.iloc[-window:]
    rank = float((w <= w.iloc[-1]).mean()) if len(w) >= 200 else float("nan")
    move = float(abs(h4["close"].iloc[-1] / h4["close"].iloc[-181] - 1)) if len(h4) > 181 else float("nan")
    green = rank == rank and move == move and rank <= max_vol_rank and move < max_move30
    return {"green": bool(green), "vol_rank": rank, "move30": move}


def series(h4: pd.DataFrame, window: int = 1500, max_vol_rank: float = 0.33, max_move30: float = 0.15) -> pd.Series:
    """Backtest helper: GREEN/RED for every 4h bar, indexed by the time it becomes known."""
    atrp = ta.atr(h4, 14) / h4["close"]
    rank = atrp.rolling(window, min_periods=200).rank(pct=True)
    move = (h4["close"] / h4["close"].shift(180) - 1).abs()
    g = (rank <= max_vol_rank) & (move < max_move30)
    g.index = g.index + pd.Timedelta("4h")
    return g
