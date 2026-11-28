"""News event study: what did BTC react to, how strongly, with what delay, and in which direction.

For every event time t (UTC, from events_data/*.csv):
* move ratio: |return| in [t, t+15m] vs the same clock time on the 4 surrounding non-event weeks
  (> 1 means the event really moves the market; ~1 means the timestamp is wrong or nobody cares);
* reaction delay: minute (0..60) by which 50% / 90% of the max 60-min excursion was reached;
* follow-through: does the first 5 minutes' direction continue to +4h / +24h or reverse?
* pre-event drift: [t-60m, t] return (positioning before the news);
* for CPI: surprise sign = actual - previous (consensus not available) vs reaction.
Crypto events with date-only timestamps are studied on a daily horizon (expected vs actual)."""
from __future__ import annotations

import numpy as np
import pandas as pd

H = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "24h": 1440}


def load_events(path_macro="events_data/macro_events.csv", path_crypto="events_data/crypto_events.csv"):
    m = pd.read_csv(path_macro, parse_dates=["datetime_utc"])
    c = pd.read_csv(path_crypto, parse_dates=["datetime_utc"])
    return m, c


def _px(close: pd.Series, t) -> float:
    i = close.index.searchsorted(t)
    return float(close.iloc[min(i, len(close) - 1)]) if len(close) else np.nan


def event_reactions(df1m: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    c = df1m["close"]
    rows = []
    for _, e in events.iterrows():
        t = pd.Timestamp(e.datetime_utc).tz_convert("UTC") if pd.Timestamp(e.datetime_utc).tzinfo else pd.Timestamp(e.datetime_utc, tz="UTC")
        if t < c.index[0] + pd.Timedelta("30D") or t > c.index[-1] - pd.Timedelta("2D"):
            continue
        p0 = _px(c, t - pd.Timedelta("1min"))          # last close before release
        row = {"time": t, "event": e.event}
        for k, m in H.items():
            row[f"ret_{k}_bps"] = (np.log(_px(c, t + pd.Timedelta(minutes=m - 1)) / p0)) * 1e4
        row["pre_1h_bps"] = np.log(p0 / _px(c, t - pd.Timedelta("61min"))) * 1e4
        win = df1m.loc[t: t + pd.Timedelta("59min")]
        exc = np.log(np.r_[win["high"].to_numpy(), win["low"].to_numpy()] / p0)
        if len(win):
            path = np.log(win["close"] / p0).abs().to_numpy()
            mx = np.abs(exc).max()
            row["max_exc_60m_bps"] = mx * 1e4
            row["min_to_50%"] = int(np.argmax(path >= 0.5 * mx)) if mx > 0 else np.nan
            row["min_to_90%"] = int(np.argmax(path >= 0.9 * mx)) if mx > 0 else np.nan
        base = []
        for w in (-14, -7, 7, 14):
            tb = t + pd.Timedelta(days=w)
            pb = _px(c, tb - pd.Timedelta("1min"))
            base.append(abs(np.log(_px(c, tb + pd.Timedelta("14min")) / pb)))
        row["move_ratio_15m"] = abs(row["ret_15m_bps"] / 1e4) / max(np.mean(base), 1e-6)
        for col in ("actual", "previous", "forecast", "expected_direction", "category"):
            if col in e:
                row[col] = e[col]
        rows.append(row)
    r = pd.DataFrame(rows)
    if len(r):
        r["follow_4h"] = np.sign(r["ret_5m_bps"]) == np.sign(r["ret_4h_bps"] - r["ret_5m_bps"])
        r["follow_24h"] = np.sign(r["ret_5m_bps"]) == np.sign(r["ret_24h_bps"] - r["ret_5m_bps"])
    return r


def summary(r: pd.DataFrame) -> pd.DataFrame:
    g = r.groupby("event")
    out = pd.DataFrame({
        "n": g.size(),
        "median_move_ratio_15m": g["move_ratio_15m"].median(),
        "share_ratio>2": g["move_ratio_15m"].apply(lambda x: (x > 2).mean()),
        "median_abs_15m_bps": g["ret_15m_bps"].apply(lambda x: x.abs().median()),
        "median_max_exc_60m_bps": g["max_exc_60m_bps"].median(),
        "median_min_to_50%": g["min_to_50%"].median(),
        "median_min_to_90%": g["min_to_90%"].median(),
        "first5m_continues_4h_%": g["follow_4h"].mean() * 100,
        "first5m_continues_24h_%": g["follow_24h"].mean() * 100,
        "mean_pre_1h_bps": g["pre_1h_bps"].mean(),
        "mean_ret_24h_bps": g["ret_24h_bps"].mean(),
    })
    return out


def cpi_surprise(r: pd.DataFrame) -> pd.DataFrame:
    x = r[(r.event == "CPI") & r.actual.notna() & r.previous.notna()].copy()
    x["surprise"] = np.sign(x.actual.astype(float) - x.previous.astype(float))
    return x.groupby("surprise")[["ret_5m_bps", "ret_1h_bps", "ret_24h_bps"]].agg(["mean", "count"])


def crypto_daily(df1m: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    d = df1m["close"].resample("1D").last()
    rows = []
    for _, e in ev.iterrows():
        t = pd.Timestamp(e.datetime_utc)
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        day = t.floor("D")
        if day - pd.Timedelta("1D") not in d.index or day + pd.Timedelta("7D") not in d.index:
            continue
        p0 = d.loc[day - pd.Timedelta("1D")]
        row = {"time": t, "event": e.event, "category": e.category, "expected": e.expected_direction}
        for k in (1, 3, 7):
            row[f"ret_{k}d_%"] = (d.loc[day + pd.Timedelta(days=k - 1)] / p0 - 1) * 100
        row["pre_7d_%"] = (p0 / d.loc[day - pd.Timedelta("8D")] - 1) * 100 if day - pd.Timedelta("8D") in d.index else np.nan
        rows.append(row)
    r = pd.DataFrame(rows)
    if len(r):
        r["matched_expected_1d"] = np.sign(r["ret_1d_%"]) == np.sign(r["expected"])
        r["matched_expected_7d"] = np.sign(r["ret_7d_%"]) == np.sign(r["expected"])
    return r
