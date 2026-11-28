"""Indicator zoo: popular TA entries tested with IDENTICAL exits (stop 2 ATR(4h), target 3R,
time stop), so only the entry idea differs. Also usable as FILTERS on the default breakout.

p["kind"]: ichimoku | supertrend | macd | bb_squeeze | donchian | fib618 | vp_breakout | rsi2
           filters (p["as_filter"]=True): any of the above states, plus ethbtc, halving.
All indicators are computed on CLOSED `tf` bars and only become visible on the 1m bar that closes
that HTF bar (no look-ahead)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import indicators as ta
from ..analysis.structure import swing_points

NAME = "zoo"
HALVINGS = [pd.Timestamp(x, tz="UTC") for x in ("2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20")]


# ---------------------------------------------------------------------------------------------
# entry generators on HTF bars: return Series of +1/-1/0 (entry events)
def _ichimoku(hb):
    hi, lo, c = hb["high"], hb["low"], hb["close"]
    tenkan = (hi.rolling(9).max() + lo.rolling(9).min()) / 2
    kijun = (hi.rolling(26).max() + lo.rolling(26).min()) / 2
    span_a = ((tenkan + kijun) / 2).shift(26)
    span_b = ((hi.rolling(52).max() + lo.rolling(52).min()) / 2).shift(26)
    top, bot = np.maximum(span_a, span_b), np.minimum(span_a, span_b)
    up_x = (tenkan > kijun) & (tenkan.shift() <= kijun.shift())
    dn_x = (tenkan < kijun) & (tenkan.shift() >= kijun.shift())
    state = pd.Series(np.where(c > top, 1, np.where(c < bot, -1, 0)), index=hb.index)
    ent = pd.Series(np.where(up_x & (c > top), 1, np.where(dn_x & (c < bot), -1, 0)), index=hb.index)
    return ent, state


def _supertrend(hb, n=10, mult=3.0):
    a = ta.atr(hb, n).to_numpy()
    hl2 = ((hb["high"] + hb["low"]) / 2).to_numpy()
    c = hb["close"].to_numpy()
    up, dn = hl2 - mult * a, hl2 + mult * a
    fu, fd = up.copy(), dn.copy()
    d = np.zeros(len(c))
    for i in range(1, len(c)):
        if np.isnan(a[i]):
            continue
        fu[i] = max(up[i], fu[i - 1]) if c[i - 1] > fu[i - 1] else up[i]
        fd[i] = min(dn[i], fd[i - 1]) if c[i - 1] < fd[i - 1] else dn[i]
        if c[i] > fd[i - 1]:
            d[i] = 1
        elif c[i] < fu[i - 1]:
            d[i] = -1
        else:
            d[i] = d[i - 1]
    state = pd.Series(d, index=hb.index)
    ent = state.where(state != state.shift(), 0).fillna(0)
    return ent, state


def _macd(hb):
    c = hb["close"]
    m = ta.ema(c, 12) - ta.ema(c, 26)
    s = ta.ema(m, 9)
    e200 = ta.ema(c, 200)
    up = (m > s) & (m.shift() <= s.shift()) & (c > e200)
    dn = (m < s) & (m.shift() >= s.shift()) & (c < e200)
    state = pd.Series(np.where(c > e200, 1, np.where(c < e200, -1, 0)), index=hb.index)
    return pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index), state


def _bb_squeeze(hb, n=20, k=2.0, look=1080, recent=10):
    c = hb["close"]
    mid, sd = c.rolling(n).mean(), c.rolling(n).std()
    upper, lower = mid + k * sd, mid - k * sd
    bw = (upper - lower) / mid
    squeeze = (bw <= bw.rolling(look, min_periods=look // 2).min() * 1.0001).rolling(recent).max().astype(bool)
    up = squeeze & (c > upper) & (c.shift() <= upper.shift())
    dn = squeeze & (c < lower) & (c.shift() >= lower.shift())
    state = pd.Series(np.where(squeeze, 1, 0), index=hb.index)   # 1 = volatility compressed recently
    return pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index), state


def _donchian(hb, n=55):
    hh = hb["high"].rolling(n).max().shift()
    ll = hb["low"].rolling(n).min().shift()
    c = hb["close"]
    ent = pd.Series(np.where(c > hh, 1, np.where(c < ll, -1, 0)), index=hb.index)
    ent = ent.where(ent != ent.shift(), 0)   # first close beyond only
    return ent, ent


def _fib618(hb, n=5, tol=0.05):
    c, h, l = hb["close"], hb["high"], hb["low"]
    e50, e200 = ta.ema(c, 50), ta.ema(c, 200)
    sh, sl = swing_points(hb, n)
    last_h, last_l = sh.ffill(), sl.ffill()
    # time of last confirmed swings, to know the order (low then high = up-leg)
    th = pd.Series(np.where(sh.notna(), np.arange(len(hb)), np.nan), index=hb.index).ffill()
    tl = pd.Series(np.where(sl.notna(), np.arange(len(hb)), np.nan), index=hb.index).ffill()
    rng = last_h - last_l
    lvl_up = last_h - 0.618 * rng
    lvl_dn = last_l + 0.618 * rng
    up = (e50 > e200) & (th > tl) & (l <= lvl_up * (1 + tol * rng / c)) & (c > lvl_up) & (c > last_l) & (c > c.shift())
    dn = (e50 < e200) & (tl > th) & (h >= lvl_dn * (1 - tol * rng / c)) & (c < lvl_dn) & (c < last_h) & (c < c.shift())
    ent = pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index)
    ent = ent.where(ent != ent.shift(), 0)
    state = pd.Series(np.where(e50 > e200, 1, -1), index=hb.index)
    return ent, state


def _vp_breakout(hb, window=180, bins=40, va=0.7):
    tp = ((hb["high"] + hb["low"] + hb["close"]) / 3).to_numpy()
    vol = hb["volume"].to_numpy()
    c = hb["close"].to_numpy()
    n = len(c)
    vah = np.full(n, np.nan)
    val = np.full(n, np.nan)
    for i in range(window, n):
        x, w = tp[i - window:i], vol[i - window:i]          # profile of PREVIOUS window bars
        hist, edges = np.histogram(x, bins=bins, weights=w)
        order = np.argsort(hist)[::-1]
        cum, sel = 0.0, []
        tot = hist.sum()
        for j in order:
            sel.append(j)
            cum += hist[j]
            if cum >= va * tot:
                break
        vah[i] = edges[max(sel) + 1]
        val[i] = edges[min(sel)]
    vah_s, val_s = pd.Series(vah, index=hb.index), pd.Series(val, index=hb.index)
    cs = hb["close"]
    up = (cs > vah_s) & (cs.shift() <= vah_s.shift())
    dn = (cs < val_s) & (cs.shift() >= val_s.shift())
    state = pd.Series(np.where(cs > vah_s, 1, np.where(cs < val_s, -1, 0)), index=hb.index)
    return pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index), state


def _rsi2(hb):
    c = hb["close"]
    r = ta.rsi(c, 2)
    sma = c.rolling(200).mean()
    up = (c > sma) & (r < 10)
    dn = (c < sma) & (r > 90)
    ent = pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=hb.index)
    return ent, pd.Series(np.where(c > sma, 1, -1), index=hb.index)


GEN = {"ichimoku": _ichimoku, "supertrend": _supertrend, "macd": _macd, "bb_squeeze": _bb_squeeze,
       "donchian": _donchian, "fib618": _fib618, "vp_breakout": _vp_breakout, "rsi2": _rsi2}


def _to_1m(s: pd.Series, tf: str, idx: pd.DatetimeIndex, events: bool) -> pd.Series:
    s = s.copy()
    s.index = s.index + pd.Timedelta(tf) - pd.Timedelta("1min")
    if events:
        return s.reindex(idx).fillna(0)
    return s.reindex(idx, method="ffill")


# ---------------------------------------------------------------------------------------------
def _state_ethbtc(df, p):
    eth = p["eth_close"]                          # 1m ETH close series, injected by the script
    ratio = (eth.reindex(df.index).ffill() / df["close"]).resample(p.get("tf", "4h")).last()
    mom = np.sign(ratio / ratio.shift(p.get("ethbtc_lookback", 42)) - 1)   # 42 x 4h = 7 days
    return _to_1m(mom, p.get("tf", "4h"), df.index, events=False)


def _state_halving(df, p):
    idx = df.index
    last = pd.Series(pd.NaT, index=idx, dtype="datetime64[ns, UTC]")
    for h in HALVINGS:
        last[idx >= h] = h
    months = (idx - pd.DatetimeIndex(last)).days / 30.44
    return pd.Series(np.where(months <= p.get("halving_months", 18), 1, 0), index=idx)


def signals(df: pd.DataFrame, reg: pd.DataFrame, p: dict, rp: dict) -> pd.DataFrame:
    tf = p.get("tf", "4h")
    hb = ta.resample(df, tf)
    a = ta.atr(hb, 14)
    atr1 = _to_1m(a, tf, df.index, events=False)
    if p.get("as_filter"):
        from . import breakout
        base = breakout.signals(df, reg, p["base"], rp)
        side = base["side"].copy()
        kind = p["kind"]
        if kind == "ethbtc":
            st = _state_ethbtc(df, p)
        elif kind == "halving":
            st = _state_halving(df, p)
            # in the 0-18m post-halving phase: longs only; outside it: shorts only? -> test 'longs only'
            side = side.where(~((side == -1) & (st == 1)), 0)
            side = side.where(~((side == 1) & (st == 0) & p.get("halving_block_longs_outside", False)), 0)
            base["side"] = side.astype(int)
            return base
        else:
            _, st_h = GEN[kind](hb)
            st = _to_1m(st_h, tf, df.index, events=False)
        if kind == "bb_squeeze":
            side = side.where(st == 1, 0)
        else:
            side = side.where(~((side == 1) & (st != 1)) & ~((side == -1) & (st != -1)), 0)
        base["side"] = side.fillna(0).astype(int)
        return base

    ent_h, _ = GEN[p["kind"]](hb)
    side = _to_1m(ent_h, tf, df.index, events=True).astype(int)
    c = df["close"]
    risk = p.get("sl_atr", 2.0) * atr1
    out = pd.DataFrame(index=df.index)
    out["side"] = side
    out["sl"] = np.where(side == 1, c - risk, c + risk)
    out["tp"] = np.where(side == 1, c + p.get("tp_r", 3.0) * risk, c - p.get("tp_r", 3.0) * risk)
    out["max_bars"] = p.get("max_bars", 20000)
    out["strategy"] = NAME + ":" + p["kind"]
    return out
