"""Check a forecaster / signal channel / copy-trader honestly.

Input CSV (one row per call, logged at the moment it was published - never after the fact):
    time_utc,author,symbol,direction,horizon_h,target,stop
    2026-03-01 14:00,channelA,BTCUSDT,1,24,,      (direction: 1 long/up, -1 short/down)
target/stop optional (prices). If both given, the call is scored by which is hit first.

Scores per author:
* hit rate and average return in the called direction over the horizon (fees not included);
* baseline 1: "always long" over the same windows (in a bull market everybody looks smart);
* baseline 2: p-value vs RANDOM directions (permutation test): the probability that a coin flip
  would score at least as well. p < 0.05 with n >= 50 is the minimum to take someone seriously."""
from __future__ import annotations

import numpy as np
import pandas as pd


def score_calls(calls: pd.DataFrame, prices: dict[str, pd.DataFrame], n_perm: int = 5000, seed: int = 0):
    rows = []
    for _, c in calls.iterrows():
        df = prices[c.symbol]
        t = pd.Timestamp(c.time_utc, tz="UTC")
        win = df.loc[t: t + pd.Timedelta(hours=float(c.horizon_h))]
        if len(win) < 2:
            continue
        p0, p1 = win["open"].iloc[0], win["close"].iloc[-1]
        ret = np.log(p1 / p0)
        res = {"author": c.author, "time": t, "dir": int(c.direction), "ret": ret, "dir_ret": ret * c.direction}
        tgt, stp = c.get("target"), c.get("stop")
        if pd.notna(tgt) and pd.notna(stp):
            hit_t = win.index[(win["high"] >= tgt) if c.direction == 1 else (win["low"] <= tgt)]
            hit_s = win.index[(win["low"] <= stp) if c.direction == 1 else (win["high"] >= stp)]
            ft = hit_t[0] if len(hit_t) else None
            fs = hit_s[0] if len(hit_s) else None
            res["outcome"] = "target" if ft is not None and (fs is None or ft < fs) else ("stop" if fs is not None else "open")
        rows.append(res)
    r = pd.DataFrame(rows)
    rng = np.random.default_rng(seed)
    out = []
    for a, g in r.groupby("author"):
        obs = g["dir_ret"].mean()
        perms = g["ret"].to_numpy()[None, :] * rng.choice([-1, 1], (n_perm, len(g)))
        p = (perms.mean(axis=1) >= obs).mean()
        row = {"author": a, "calls": len(g), "hit_rate_%": (g["dir_ret"] > 0).mean() * 100,
               "avg_dir_return_%": obs * 100, "always_long_avg_%": g["ret"].mean() * 100,
               "p_value_vs_random": p}
        if "outcome" in g:
            o = g["outcome"].dropna()
            if len(o):
                row["target_first_%"] = (o == "target").mean() * 100
        row["verdict"] = ("SKILL? (p<0.05, n>=50)" if p < 0.05 and len(g) >= 50 else
                          "not enough calls" if len(g) < 50 else "indistinguishable from luck")
        out.append(row)
    return pd.DataFrame(out).sort_values("p_value_vs_random"), r
