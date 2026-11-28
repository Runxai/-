"""Do Asia / Europe / US sessions move BTC in a predictable direction? (hour-of-day study)

Sessions in UTC (approx.): Asia 00:00-08:00 (Tokyo/HK/Shanghai), Europe 07:00-13:30 (London/Frankfurt),
US 13:30-21:00 (NY cash equities), late US / dead zone 21:00-24:00."""
from __future__ import annotations

import numpy as np
import pandas as pd

SESSIONS = {"Asia 00-08": (0, 8), "Europe 08-13": (8, 13), "US 13-21": (13, 21), "Late 21-24": (21, 24)}


def hourly_table(df1m: pd.DataFrame) -> pd.DataFrame:
    h = df1m["close"].resample("1h").last().dropna()
    r = np.log(h).diff().dropna()
    g = pd.DataFrame({"r": r, "hour": r.index.hour, "year": r.index.year})
    out = g.groupby("hour")["r"].agg(["mean", "std", "count"])
    out["mean_bps"] = out["mean"] * 1e4
    out["t_stat"] = out["mean"] / (out["std"] / np.sqrt(out["count"]))
    out["vol_bps"] = g.assign(a=g.r.abs()).groupby("hour")["a"].mean() * 1e4
    by_year = g.pivot_table(index="hour", columns="year", values="r", aggfunc="mean") * 1e4
    out["sign_consistency"] = (np.sign(by_year).eq(np.sign(out["mean"]), axis=0)).mean(axis=1)
    return out[["mean_bps", "t_stat", "vol_bps", "sign_consistency"]], by_year


def session_table(df1m: pd.DataFrame) -> pd.DataFrame:
    h = df1m["close"].resample("1h").last().dropna()
    r = np.log(h).diff().dropna()
    rows = []
    for name, (a, b) in SESSIONS.items():
        m = (r.index.hour >= a) & (r.index.hour < b)
        daily = r[m].groupby(r[m].index.date).sum()
        daily.index = pd.to_datetime(daily.index)
        for y, g in daily.groupby(daily.index.year):
            rows.append({"session": name, "year": y, "mean_bps": g.mean() * 1e4, "up_days": (g > 0).mean()})
        rows.append({"session": name, "year": "ALL", "mean_bps": daily.mean() * 1e4,
                     "up_days": (daily > 0).mean(), "t_stat": daily.mean() / daily.std() * np.sqrt(len(daily))})
    return pd.DataFrame(rows)


def session_follow_through(df1m: pd.DataFrame) -> pd.DataFrame:
    """Does the Asian session direction predict Europe/US direction (follow vs reversal)?"""
    h = df1m["close"].resample("1h").last().dropna()
    r = np.log(h).diff().dropna()
    d = pd.DataFrame({n: r[(r.index.hour >= a) & (r.index.hour < b)].groupby(r[(r.index.hour >= a) & (r.index.hour < b)].index.date).sum()
                      for n, (a, b) in SESSIONS.items()}).dropna()
    pairs = [("Asia 00-08", "Europe 08-13"), ("Europe 08-13", "US 13-21"), ("Asia 00-08", "US 13-21"),
             ("US 13-21", "Late 21-24")]
    rows = []
    for x, y in pairs:
        same = (np.sign(d[x]) == np.sign(d[y])).mean()
        rows.append({"if": x, "then": y, "corr": d[x].corr(d[y]), "same_direction_%": same * 100, "days": len(d)})
    return pd.DataFrame(rows)
