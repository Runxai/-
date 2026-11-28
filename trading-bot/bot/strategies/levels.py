"""Strategies built on support/resistance levels and trendlines (bot/analysis/levels.py).

mode = "bounce"           buy at support / sell at resistance: the 4h bar wicks into the level
                          (horizontal level of strength >= min_str, or an active trendline) and
                          closes back on the right side. Stop beyond the level, target = nearest
                          opposite level (capped at tp_r * risk). with_trend: only in the
                          direction of the multi-timeframe regime.
mode = "tl_break"         trade the close through an active trendline (tl_tf = 4h small, 1D big).
mode = "breakout_filter"  the 4h Donchian breakout (strategies/breakout.py) + level filters:
                          room_r  - skip if the nearest STRONG level against the trade is closer
                                    than room_r * risk (breaking out straight into a wall);
                          level_stop - put the stop just beyond the nearest level behind the
                                    entry instead of the ATR stop when that is tighter.
All level data are aligned to the 1m bar on which the HTF bar closes (no look-ahead)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta
from ..analysis.levels import horizontal_levels, trendlines

NAME = "levels"

DEFAULTS = {
    "mode": "breakout_filter",
    "tf": "4h",
    "tol": 0.004,
    "min_str": 12.0,
    "source": "horizontal",      # bounce: horizontal | trendline
    "with_trend": True,
    "sl_atr": 0.5,               # bounce: stop = level -/+ sl_atr * ATR(tf)
    "tp_r": 3.0,
    "tl_tf": "4h",
    "max_bars": 20000,
    # breakout_filter
    "breakout": {"tf": "4h", "lookback": 20, "sl_atr": 2.0, "tp_r": 3.0, "min_score": 0.0,
                 "max_bars": 20000, "channel_filter": True},
    "room_r": 1.5,
    "level_stop": False,
}

_CACHE: dict = {}


def _cached(key, fn):
    if key not in _CACHE:
        if len(_CACHE) > 8:
            _CACHE.clear()
        _CACHE[key] = fn()
    return _CACHE[key]


def _key(df, *a):
    return (len(df), df.index[0], df.index[-1], float(df["close"].iloc[-1]), *a)


def _hl(df, tf, tol):
    return _cached(_key(df, "hl", tf, tol), lambda: horizontal_levels(df, tf, tol))


def _tl(df, tf):
    return _cached(_key(df, "tl", tf), lambda: trendlines(ta.resample(df, tf)))


def _fire_mask(df, tf):
    hb_idx = ta.resample(df, tf).index
    return pd.Series(df.index.isin(hb_idx + pd.Timedelta(tf) - pd.Timedelta("1min")), index=df.index)


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    p = {**DEFAULTS, **(p or {})}
    mode = p["mode"]
    if mode == "breakout_filter":
        return _breakout_filter(df, reg, p, rp)

    tf = p["tf"]
    hb = ta.resample(df, tf)
    a_h = ta.atr(hb, 14)
    raw = pd.Series(0, index=hb.index)
    sl = pd.Series(np.nan, index=hb.index)
    tp_lvl = pd.Series(np.nan, index=hb.index)
    if mode == "bounce":
        if p["source"] == "horizontal":
            lv = _hl(df, tf, p["tol"])
            # levels known BEFORE this bar closed: use previous bar's nearest levels
            sup, res = lv["sup_px"].shift(1), lv["res_px"].shift(1)
            sup_ok = lv["sup_str"].shift(1) >= p["min_str"]
            res_ok = lv["res_str"].shift(1) >= p["min_str"]
            opp_long, opp_short = res, sup
        else:
            tl = _tl(df, tf)
            sup, res = tl["sup_line"].shift(1), tl["res_line"].shift(1)
            sup_ok, res_ok = sup.notna(), res.notna()
            lv = _hl(df, tf, p["tol"])
            opp_long, opp_short = lv["res_px"].shift(1), lv["sup_px"].shift(1)
        tol = p["tol"]
        long_ = sup_ok & (hb["low"] <= sup * (1 + tol)) & (hb["close"] > sup)
        short = res_ok & (hb["high"] >= res * (1 - tol)) & (hb["close"] < res)
        raw[long_] = 1
        raw[short & ~long_] = -1
        sl = pd.Series(np.where(raw == 1, np.minimum(hb["low"], sup) - p["sl_atr"] * a_h,
                                np.maximum(hb["high"], res) + p["sl_atr"] * a_h), index=hb.index)
        tp_lvl = pd.Series(np.where(raw == 1, opp_long, opp_short), index=hb.index)
    elif mode == "tl_break":
        ltf = p["tl_tf"]
        tl = _tl(df, ltf)
        hb = ta.resample(df, ltf)
        a_h = ta.atr(hb, 14)
        raw = pd.Series(np.where(tl["brk_up"] == 1, 1, np.where(tl["brk_dn"] == 1, -1, 0)), index=hb.index)
        sl = pd.Series(np.where(raw == 1, hb["close"] - p["sl_atr"] * a_h, hb["close"] + p["sl_atr"] * a_h),
                       index=hb.index)
        tf = ltf
    else:
        raise ValueError(mode)

    side = ta.align_htf(raw, tf, df.index).fillna(0)
    side = side.where(_fire_mask(df, tf), 0).astype(int)
    if p["with_trend"]:
        s = reg["score"]
        side = side.where(~((side == 1) & (s < 0)) & ~((side == -1) & (s > 0)), 0)
    sl1 = ta.align_htf(sl, tf, df.index)
    tpl = ta.align_htf(tp_lvl, tf, df.index)
    c = df["close"]
    risk = (c - sl1).abs()
    tp_r = np.where(side == 1, c + p["tp_r"] * risk, c - p["tp_r"] * risk)
    if mode == "bounce":  # target = nearest opposite level, but never beyond tp_r * risk
        tp = np.where(side == 1, np.fmin(tpl.fillna(np.inf), tp_r), np.fmax(tpl.fillna(-np.inf), tp_r))
    else:
        tp = tp_r
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = sl1
    out["tp"] = tp
    out["max_bars"] = p["max_bars"]
    out["strategy"] = NAME
    return out


def _breakout_filter(df, reg, p, rp):
    from . import breakout
    bp = p["breakout"]
    sig = breakout.signals(df, reg, bp, rp)
    tf = bp["tf"]
    lv = _hl(df, tf, p["tol"])
    a = ta.align_htf(ta.atr(ta.resample(df, tf), 14), tf, df.index)
    res_s = ta.align_htf(lv["strong_res_px"], tf, df.index)
    sup_s = ta.align_htf(lv["strong_sup_px"], tf, df.index)
    sup_n = ta.align_htf(lv["sup_px"], tf, df.index)
    res_n = ta.align_htf(lv["res_px"], tf, df.index)
    c = df["close"]
    side = sig["side"].copy()
    sl = sig["sl"].copy()
    if p["level_stop"]:
        lvl_sl_long = sup_n - 0.3 * a
        lvl_sl_short = res_n + 0.3 * a
        use_l = (side == 1) & (lvl_sl_long < c) & (lvl_sl_long > sl)
        use_s = (side == -1) & (lvl_sl_short > c) & (lvl_sl_short < sl)
        sl = sl.where(~use_l, lvl_sl_long).where(~use_s, lvl_sl_short)
    risk = (c - sl).abs()
    if p["room_r"]:
        block_l = (side == 1) & ((res_s - c) < p["room_r"] * risk)
        block_s = (side == -1) & ((c - sup_s) < p["room_r"] * risk)
        side = side.where(~(block_l | block_s), 0)
    out = sig.copy()
    out["side"] = side.astype(int)
    out["sl"] = sl
    out["tp"] = np.where(side == 1, c + bp["tp_r"] * risk, c - bp["tp_r"] * risk)
    out["strategy"] = NAME
    return out
