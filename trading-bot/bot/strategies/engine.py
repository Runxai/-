"""Combine strategies into one signal frame. Shared by backtester and live loop."""
from __future__ import annotations

import pandas as pd

from . import breakout, channel, ensemble, flush_reversal, levels, rsi2, sweep, trend_pullback, zoo
from .regime import trend_score

REGISTRY = {
    trend_pullback.NAME: trend_pullback,
    flush_reversal.NAME: flush_reversal,
    breakout.NAME: breakout,
    channel.NAME: channel,
    sweep.NAME: sweep,
    levels.NAME: levels,
    rsi2.NAME: rsi2,
    ensemble.NAME: ensemble,
    zoo.NAME: zoo,
}


def build_signals(df1m: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (regime_frame, signals_frame). If several strategies fire on one bar, the first in
    cfg['strategies'] wins (order = priority). Bars with side==0 mean 'no trade'."""
    reg = trend_score(df1m, cfg["regime"])
    combined = None
    for name in cfg["strategies"]:
        mod = REGISTRY[name]
        sig = mod.signals(df1m, reg, cfg[name], cfg["regime"])
        if combined is None:
            combined = sig
        else:
            free = combined["side"] == 0
            combined.loc[free & (sig["side"] != 0), ["side", "sl", "tp", "max_bars", "strategy"]] = \
                sig.loc[free & (sig["side"] != 0), ["side", "sl", "tp", "max_bars", "strategy"]]
    combined["score"] = reg["score"]
    return reg, combined
