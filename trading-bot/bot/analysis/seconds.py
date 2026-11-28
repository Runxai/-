"""Seconds-level "flush -> partial retracement" test on Binance spot 1s klines.

Idea (user's): price drops sharply within 5-30 seconds -> buy for a 25-50% retracement of that drop
within 1-5 minutes, stop beyond the extreme. Mirror for spikes up.

Event at second t (bar CLOSED): z = log-return over k seconds / (1h rolling 1s-vol * sqrt(k)) <= -z_thr
and volume over the k seconds >= vol_mult * its 1h average. Entry = close of second t+1 (one second
of reaction delay; pessimistic vs. buying the extreme). Target = low + retrace * drop_size, stop =
low - stop_frac * drop_size, time stop = hold seconds. Within a bar, stop is checked before target.
Returns per-trade gross return; costs applied afterwards."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

COLS = ["open_time", "open", "high", "low", "close", "volume"]


def load_1s(paths: list[str]) -> pd.DataFrame:
    frames = []
    for p in paths:
        with zipfile.ZipFile(p) as z:
            raw = z.read(z.namelist()[0])
        header = 0 if raw[:1].isalpha() else None
        df = pd.read_csv(io.BytesIO(raw), header=header, usecols=range(6))
        df.columns = COLS
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    t = df["open_time"].astype("int64")
    t = t.where(t < 10**14, t // 1000)
    df.index = pd.to_datetime(t, unit="ms", utc=True)
    df = df[COLS[1:]].astype(float)
    df = df[~df.index.duplicated()].sort_index()
    # fill missing seconds (no trades) with previous close, zero volume
    full = pd.date_range(df.index[0], df.index[-1], freq="1s")
    df = df.reindex(full)
    c = df["close"].ffill()
    for k in ("open", "high", "low"):
        df[k] = df[k].fillna(c)
    df["close"] = c
    df["volume"] = df["volume"].fillna(0.0)
    return df


def simulate(df: pd.DataFrame, k: int = 15, z_thr: float = 4.0, vol_mult: float = 3.0,
             retrace: float = 0.35, stop_frac: float = 0.25, hold: int = 180, mode: str = "fade",
             min_size_bps: float = 0.0) -> pd.DataFrame:
    c = df["close"].to_numpy()
    h = df["high"].to_numpy()
    l = df["low"].to_numpy()
    v = df["volume"].to_numpy()
    lr = np.diff(np.log(c), prepend=np.log(c[0]))
    s = pd.Series(lr)
    vol1s = s.rolling(3600, min_periods=1800).std().shift(k).to_numpy()
    rk = np.log(c / np.r_[np.full(k, c[0]), c[:-k]])
    z = rk / (vol1s * np.sqrt(k))
    vk = pd.Series(v).rolling(k).sum().to_numpy()
    vavg = pd.Series(v).rolling(3600, min_periods=1800).mean().shift(k).to_numpy() * k
    hi_k = pd.Series(h).rolling(k).max().to_numpy()
    lo_k = pd.Series(l).rolling(k).min().to_numpy()
    cand = np.flatnonzero(((z <= -z_thr) | (z >= z_thr)) & (vk >= vol_mult * vavg) & np.isfinite(z))
    n = len(c)
    trades = []
    nxt = 0
    for t in cand:
        if t < nxt or t + 2 + hold >= n:
            continue
        drop = z[t] < 0
        size = hi_k[t] - lo_k[t]
        if size <= 0 or size / c[t] * 1e4 < min_size_bps:
            continue
        side = (1 if drop else -1) * (1 if mode == "fade" else -1)
        e_i = t + 1
        entry = c[e_i]
        if drop:
            tgt_fade, stp_fade = lo_k[t] + retrace * size, lo_k[t] - stop_frac * size
        else:
            tgt_fade, stp_fade = hi_k[t] - retrace * size, hi_k[t] + stop_frac * size
        if mode == "fade":
            tp, sl = tgt_fade, stp_fade
        else:   # follow: target = continuation by retrace*size, stop at the retrace level
            tp = entry + side * retrace * size
            sl = entry - side * stop_frac * size * 2
        if (side == 1 and not (sl < entry < tp)) or (side == -1 and not (tp < entry < sl)):
            continue
        exit_px, reason, j = c[min(n - 1, e_i + hold)], "time", min(n - 1, e_i + hold)
        for j in range(e_i + 1, min(n, e_i + hold + 1)):
            if side == 1:
                if l[j] <= sl:
                    exit_px, reason = sl, "stop"; break
                if h[j] >= tp:
                    exit_px, reason = tp, "target"; break
            else:
                if h[j] >= sl:
                    exit_px, reason = sl, "stop"; break
                if l[j] <= tp:
                    exit_px, reason = tp, "target"; break
        trades.append({"t": df.index[t], "side": side, "size_bps": size / entry * 1e4,
                       "gross_bps": side * (exit_px / entry - 1) * 1e4, "reason": reason, "secs": j - e_i})
        nxt = j + 1
    return pd.DataFrame(trades)


def cost_table(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return {"n": 0}
    g = tr["gross_bps"]
    return {"n": len(tr), "win_gross_%": (g > 0).mean() * 100, "gross_bps": g.mean(),
            "net_taker_bps": g.mean() - 2 * (5 + 2), "net_maker_bps": g.mean() - 2 * 2,
            "avg_move_bps": tr["size_bps"].mean(), "targets_%": (tr.reason == "target").mean() * 100}
