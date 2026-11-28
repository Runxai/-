"""Trend pullback: trade WITH the multi-timeframe trend, enter on a short-term dip/rally.

Long: HTF score >= min_trend_score, price above 1m EMA50 zone was tested (low touched EMA20 or
VWAP), RSI(7) was oversold within last 3 bars and the current bar closes above previous high
(momentum turned back). Stop = sl_atr * ATR below entry (or below the pullback low if tighter
is impossible), target = tp_r * risk. Short is the mirror image."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta

NAME = "trend_pullback"


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    c, h, l = df["close"], df["high"], df["low"]
    e20 = ta.ema(c, 20)
    vwap = ta.session_vwap(df)
    r = ta.rsi(c, p["rsi_len"])
    a = ta.atr(df, p["atr_len"])

    touched_dn = (l <= np.maximum(e20, vwap)).rolling(3).max().astype(bool)
    touched_up = (h >= np.minimum(e20, vwap)).rolling(3).max().astype(bool)
    oversold = (r < p["rsi_low"]).rolling(3).max().astype(bool)
    overbought = (r > p["rsi_high"]).rolling(3).max().astype(bool)
    turn_up = c > h.shift(1)
    turn_dn = c < l.shift(1)

    s = reg["score"]
    long_ = (s >= rp["min_trend_score"]) & reg["vol_ok"] & touched_dn & oversold & turn_up
    short = (s <= -rp["min_trend_score"]) & reg["vol_ok"] & touched_up & overbought & turn_dn

    swing_lo = l.rolling(5).min()
    swing_hi = h.rolling(5).max()
    out = pd.DataFrame(index=df.index)
    out["side"] = np.where(long_, 1, np.where(short, -1, 0))
    risk_l = np.maximum(c - swing_lo + 0.2 * a, p["sl_atr"] * a)
    risk_s = np.maximum(swing_hi - c + 0.2 * a, p["sl_atr"] * a)
    out["sl"] = np.where(out["side"] == 1, c - risk_l, c + risk_s)
    out["tp"] = np.where(out["side"] == 1, c + p["tp_r"] * risk_l, c - p["tp_r"] * risk_s)
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    return out
