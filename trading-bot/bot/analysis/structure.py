"""Market structure (swing highs/lows, HH/HL vs LH/LL) and regression channels ("tunnels").

Swing points use a fractal of `n` bars on each side, so a swing is CONFIRMED only n bars later;
all outputs are shifted to the confirmation time (no look-ahead).

structure_state:
  +1  last two confirmed swing highs AND lows are rising   (HH + HL  = uptrend)
  -1  both falling                                         (LH + LL  = downtrend)
   0  mixed (range / transition)
`swings` param = how many recent swings must agree (2 = last two highs & lows, 3 = last three)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def swing_points(df: pd.DataFrame, n: int = 3) -> tuple[pd.Series, pd.Series]:
    h, l = df["high"], df["low"]
    win = 2 * n + 1
    is_hi = h == h.rolling(win, center=True).max()
    is_lo = l == l.rolling(win, center=True).min()
    # value known only n bars after the pivot bar
    sh = h.where(is_hi).shift(n)
    sl = l.where(is_lo).shift(n)
    return sh, sl


def structure_state(df: pd.DataFrame, n: int = 3, swings: int = 2) -> pd.Series:
    sh, sl = swing_points(df, n)
    highs = sh.dropna()
    lows = sl.dropna()

    def trend(x: pd.Series) -> pd.Series:
        d = np.sign(x.diff())
        return d.rolling(swings - 1).apply(lambda v: v[0] if (v == v[0]).all() else 0, raw=True)

    th = trend(highs).reindex(df.index).ffill()
    tl = trend(lows).reindex(df.index).ffill()
    st = pd.Series(0, index=df.index, dtype=float)
    st[(th > 0) & (tl > 0)] = 1
    st[(th < 0) & (tl < 0)] = -1
    return st


def regression_channel(close: pd.Series, length: int = 100, k: float = 2.0) -> pd.DataFrame:
    """Rolling linear-regression channel: mid line, +/- k*sigma bands, slope (% per bar), and the
    position of price inside the channel (-1 = lower band, +1 = upper band)."""
    y = np.log(close.to_numpy())
    n = len(y)
    x = np.arange(length, dtype=float)
    xm = x.mean()
    sxx = ((x - xm) ** 2).sum()
    mid = np.full(n, np.nan)
    slope = np.full(n, np.nan)
    sd = np.full(n, np.nan)
    from numpy.lib.stride_tricks import sliding_window_view
    if n >= length:
        w = sliding_window_view(y, length)
        ym = w.mean(axis=1)
        b = ((w - ym[:, None]) * (x - xm)).sum(axis=1) / sxx
        a = ym - b * xm
        fit_last = a + b * (length - 1)
        resid = w - (a[:, None] + b[:, None] * x)
        mid[length - 1:] = fit_last
        slope[length - 1:] = b
        sd[length - 1:] = resid.std(axis=1)
    out = pd.DataFrame(index=close.index)
    out["mid"] = np.exp(mid)
    out["upper"] = np.exp(mid + k * sd)
    out["lower"] = np.exp(mid - k * sd)
    out["slope_pct"] = slope * 100
    out["pos"] = (y - mid) / (k * sd)
    return out


def support_resistance(df: pd.DataFrame, n: int = 5, tolerance: float = 0.004, min_touches: int = 3,
                       lookback: int = 500) -> list[tuple[float, int]]:
    """Horizontal levels where several swing points cluster (for charts/reporting, not signals).
    Returns [(price, touches)] for the last `lookback` bars."""
    d = df.iloc[-lookback:]
    sh, sl = swing_points(d, n)
    pts = np.sort(np.r_[sh.dropna().to_numpy(), sl.dropna().to_numpy()])
    levels, cluster = [], []
    for p in pts:
        if cluster and p > cluster[-1] * (1 + tolerance):
            if len(cluster) >= min_touches:
                levels.append((float(np.mean(cluster)), len(cluster)))
            cluster = []
        cluster.append(p)
    if len(cluster) >= min_touches:
        levels.append((float(np.mean(cluster)), len(cluster)))
    return levels
