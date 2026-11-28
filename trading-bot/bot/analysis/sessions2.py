"""Deeper time-based studies.

* handoff reversal: does the next session reverse a strong move of the previous one?
  ("Asia pushed it, went to sleep, Europe/US take it the other way")
* weekday / weekend effects
* CME gap: BTC moves while CME futures are closed (Fri 21:00 -> Sun 22:00 UTC). Is the gap "filled"?
* funding timestamps (00/08/16 UTC): behaviour of the hour before/after
* regime decay: the same hourly pattern in 2020-21 vs 2024-26 (did automation/AI arbitrage it away?)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .sessions import SESSIONS


def _hourly_returns(df1m):
    h = df1m["close"].resample("1h").last().dropna()
    return np.log(h).diff().dropna()


def handoff_reversal(df1m: pd.DataFrame, z: float = 1.5) -> pd.DataFrame:
    r = _hourly_returns(df1m)
    sess = {}
    for n, (a, b) in SESSIONS.items():
        m = (r.index.hour >= a) & (r.index.hour < b)
        s = r[m].groupby(r[m].index.date).sum()
        sess[n] = s
    d = pd.DataFrame(sess).dropna()
    d.index = pd.to_datetime(d.index)
    rows = []
    names = list(SESSIONS)
    for i in range(len(names) - 1):
        x, y = names[i], names[i + 1]
        thr = d[x].rolling(60).std().shift(1) * z
        big_up, big_dn = d[x] > thr, d[x] < -thr
        for label, mask, sgn in (("after BIG UP", big_up, 1), ("after BIG DOWN", big_dn, -1)):
            nxt = d.loc[mask, y]
            rows.append({"move": f"{x} {label}", "next": y, "cases": int(mask.sum()),
                         "next_mean_bps": nxt.mean() * 1e4,
                         "reversal_%": (np.sign(nxt) == -sgn).mean() * 100})
    # next-day Asia after a big US session
    thr = d["US 13-21"].rolling(60).std().shift(1) * z
    nxt_asia = d["Asia 00-08"].shift(-1)
    for label, mask, sgn in (("after BIG UP", d["US 13-21"] > thr, 1), ("after BIG DOWN", d["US 13-21"] < -thr, -1)):
        nxt = nxt_asia[mask].dropna()
        rows.append({"move": f"US {label}", "next": "next-day Asia", "cases": int(mask.sum()),
                     "next_mean_bps": nxt.mean() * 1e4, "reversal_%": (np.sign(nxt) == -sgn).mean() * 100})
    return pd.DataFrame(rows)


def weekday_table(df1m: pd.DataFrame) -> pd.DataFrame:
    d = np.log(df1m["close"].resample("1D").last()).diff().dropna()
    rng = (df1m["high"].resample("1D").max() / df1m["low"].resample("1D").min() - 1).reindex(d.index)
    g = pd.DataFrame({"r": d, "rng": rng, "dow": d.index.day_name(), "year": d.index.year})
    out = g.groupby("dow").agg(mean_bps=("r", lambda x: x.mean() * 1e4), up_days=("r", lambda x: (x > 0).mean()),
                               avg_range_pct=("rng", lambda x: x.mean() * 100), n=("r", "size"))
    out["t_stat"] = g.groupby("dow")["r"].apply(lambda x: x.mean() / x.std() * np.sqrt(len(x)))
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return out.reindex(order)


def cme_gap(df1m: pd.DataFrame, min_gap: float = 0.005, horizon_days: int = 14) -> pd.DataFrame:
    """CME BTC futures trade Sun 22:00 -> Fri 21:00 UTC (approx., ignores DST shifts of 1h).
    gap = Sunday 22:00 price vs Friday 21:00 price. 'filled' = price trades back to Friday's level
    within horizon_days."""
    c = df1m["close"]
    rows = []
    fridays = c[(c.index.dayofweek == 4) & (c.index.hour == 20) & (c.index.minute == 59)]
    for t, fri in fridays.items():
        sun_t = t + pd.Timedelta(days=2, hours=1)
        if sun_t not in c.index:
            continue
        sun = c.loc[sun_t]
        gap = sun / fri - 1
        if abs(gap) < min_gap:
            continue
        fut = df1m.loc[sun_t: sun_t + pd.Timedelta(days=horizon_days)]
        if gap > 0:
            hit = fut.index[fut["low"] <= fri]
        else:
            hit = fut.index[fut["high"] >= fri]
        rows.append({"friday": t, "gap_pct": gap * 100, "filled": len(hit) > 0,
                     "hours_to_fill": (hit[0] - sun_t).total_seconds() / 3600 if len(hit) else np.nan,
                     "year": t.year})
    return pd.DataFrame(rows)


def funding_hours(df1m: pd.DataFrame) -> pd.DataFrame:
    r = _hourly_returns(df1m)
    g = pd.DataFrame({"r": r, "h": r.index.hour})
    out = []
    for fh in (0, 8, 16):
        before = g[g.h == (fh - 1) % 24].r
        after = g[g.h == fh].r
        out.append({"funding_hour_utc": fh, "hour_before_bps": before.mean() * 1e4,
                    "hour_after_bps": after.mean() * 1e4,
                    "abs_before_bps": before.abs().mean() * 1e4, "abs_after_bps": after.abs().mean() * 1e4})
    return pd.DataFrame(out)


def pattern_decay(df1m: pd.DataFrame) -> pd.DataFrame:
    """Correlation of the 24-hour mean-return profile between periods. Near 0 => the hour-of-day
    'pattern' is noise / was arbitraged away. Volatility profile shown for comparison."""
    r = _hourly_returns(df1m)
    periods = {"2020-21": ("2020", "2021"), "2022-23": ("2022", "2023"), "2024-26": ("2024", "2026")}
    prof, vol = {}, {}
    for k, (a, b) in periods.items():
        x = r[a:b]
        prof[k] = x.groupby(x.index.hour).mean()
        vol[k] = x.abs().groupby(x.index.hour).mean()
    p, v = pd.DataFrame(prof), pd.DataFrame(vol)
    return pd.DataFrame({"return_profile_corr": p.corr().stack(), "volatility_profile_corr": v.corr().stack()})
