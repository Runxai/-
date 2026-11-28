"""Multi-timeframe regime: one trend score in [-1, 1] built from 5m/15m/1h/4h."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta


def trend_score(df1m: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Each HTF votes: +1 if close>EMAslow and EMAfast>EMAslow and EMAslow rising, -1 mirror, else
    partial votes. Weighted average -> score. Also returns 1m ATR% for volatility filter."""
    votes = []
    for rule, w in zip(p["htf"], p["weights"]):
        h = ta.resample(df1m, rule)
        ef, es = ta.ema(h["close"], p["ema_fast"]), ta.ema(h["close"], p["ema_slow"])
        v = (np.sign(h["close"] - es) + np.sign(ef - es) + np.sign(es.diff(3))) / 3.0
        votes.append(ta.align_htf(v, rule, df1m.index) * w)
    score = sum(votes) / float(sum(p["weights"]))
    out = pd.DataFrame(index=df1m.index)
    out["score"] = score
    out["atr_pct"] = ta.atr(df1m, 14) / df1m["close"]
    out["vol_ok"] = (out["atr_pct"] >= p["atr_pct_min"]) & (out["atr_pct"] <= p["atr_pct_max"])
    return out


def describe(score: float) -> str:
    if np.isnan(score):
        return "unknown"
    if score >= 0.75:
        return "strong uptrend"
    if score >= 0.4:
        return "uptrend"
    if score <= -0.75:
        return "strong downtrend"
    if score <= -0.4:
        return "downtrend"
    return "range / unclear"
