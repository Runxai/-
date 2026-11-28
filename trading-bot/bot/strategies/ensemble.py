"""Donchian ENSEMBLE (Zarattini, Pagani, Barbon, "Catching Crypto Trends", 2025).

On `tf` bars: for each lookback N in `lookbacks`, a state is +1 after a close above the prior N-bar
high, -1 after a close below the prior N-bar low, otherwise it keeps its previous value.
Ensemble = average of the states (-1..+1). Enter long when it crosses above +thr, short below -thr.
Exits: exit_mode="fixed"  -> stop sl_atr*ATR, target tp_r*risk (same as breakout);
       exit_mode="signal" -> stop sl_atr*ATR, no target, exit when the ensemble crosses the opposite
       threshold or back through 0 (exit_level), implemented via a per-signal time stop that ends
       exactly on the 1m bar where that cross is observed (no look-ahead: the exit happens then)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta

NAME = "ensemble"


def ensemble_state(hb: pd.DataFrame, lookbacks) -> pd.Series:
    c = hb["close"]
    states = []
    for n in lookbacks:
        hh = hb["high"].rolling(n).max().shift(1)
        ll = hb["low"].rolling(n).min().shift(1)
        raw = pd.Series(np.where(c > hh, 1.0, np.where(c < ll, -1.0, np.nan)), index=hb.index)
        states.append(raw.ffill().fillna(0.0))
    return sum(states) / len(states)


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    tf = p.get("tf", "4h")
    hb = ta.resample(df, tf)
    e = ensemble_state(hb, p.get("lookbacks", (10, 20, 40, 80, 160)))
    thr = p.get("thr", 0.6)
    up = (e >= thr) & (e.shift(1) < thr)
    dn = (e <= -thr) & (e.shift(1) > -thr)
    raw = pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index)
    if p.get("long_only"):
        raw = raw.clip(lower=0)
    fz = p.get("funding_filter_z")
    if fz and "funding_z" in df:      # don't trade against extreme funding (bot/funding.py)
        fzz = df["funding_z"].reindex(hb.index + pd.Timedelta(tf) - pd.Timedelta("1min")).to_numpy()
        raw = raw.where(~((raw == 1) & ~(fzz < fz)) & ~((raw == -1) & ~(fzz > -fz)), 0)
    a = ta.atr(hb, 14)
    shift = pd.Timedelta(tf) - pd.Timedelta("1min")
    close_ts = hb.index + shift                       # 1m bar on which each HTF bar is known

    mb = pd.Series(float(p.get("max_bars", 20000)), index=hb.index)
    if p.get("exit_mode", "fixed") == "signal":
        lvl = p.get("exit_level", 0.0)
        ev = e.to_numpy()
        n = len(ev)
        # for each entry bar k, find first later bar j where state crosses back through exit level
        exit_long = np.where(ev <= lvl)[0]
        exit_short = np.where(ev >= -lvl)[0]
        rv = raw.to_numpy()
        for k in np.flatnonzero(rv != 0):
            arr = exit_long if rv[k] == 1 else exit_short
            pos = np.searchsorted(arr, k + 1)
            if pos < len(arr):
                j = arr[pos]
                # entry happens at 1m bar after close_ts[k]; exit at close of 1m bar close_ts[j]
                mins = int((close_ts[j] - close_ts[k]) / pd.Timedelta("1min")) - 1
                mb.iloc[k] = max(1, mins)
            else:
                mb.iloc[k] = 10**7
    raw.index, a.index, mb.index = close_ts, close_ts, close_ts
    side = raw.reindex(df.index).fillna(0).astype(int)
    atr1 = a.reindex(df.index).ffill()
    mbars = mb.reindex(df.index).fillna(p.get("max_bars", 20000))
    c = df["close"]
    risk = p.get("sl_atr", 2.0) * atr1
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = np.where(side == 1, c - risk, c + risk)
    if p.get("exit_mode", "fixed") == "fixed":
        tp_r = p.get("tp_r", 3.0)
        out["tp"] = np.where(side == 1, c + tp_r * risk, c - tp_r * risk)
    else:   # no target: a far, always-positive placeholder (live should not place a TP order)
        out["tp"] = np.where(side == 1, c * 6.0, c * 0.01)
    out["max_bars"] = mbars
    out["strategy"] = NAME
    return out


def exit_now(df: pd.DataFrame, p: dict, side: int) -> bool:
    """LIVE helper for exit_mode='signal': call on the 1m bar that closes a `tf` bar while an
    ensemble position is open. True -> close the position at market (same rule as the backtest)."""
    if p.get("exit_mode", "fixed") != "signal":
        return False
    tf = p.get("tf", "4h")
    hb = ta.resample(df, tf)
    if df.index[-1] + pd.Timedelta("1min") != hb.index[-1] + pd.Timedelta(tf):
        return False                     # last HTF bar not closed yet
    e = ensemble_state(hb, p.get("lookbacks", (10, 20, 40, 80, 160))).iloc[-1]
    lvl = p.get("exit_level", 0.0)
    return bool(e <= lvl) if side == 1 else bool(e >= -lvl)
