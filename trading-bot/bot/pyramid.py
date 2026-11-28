"""Pyramiding (anti-martingale, Turtle style) research walker. Backtest only.

One signal = one initial unit (risk R0 = |entry - stop| per unit). Every time price moves
`step_r` x R0 further in favour, another identical unit is added with a stop-entry order (filled at
the trigger level + slippage). After each add the stop of the WHOLE position moves to:
  lock="be"   -> average entry of all units (+ round-trip costs): worst case ~ 0 ("house money")
  lock="prev" -> the previous add level (locks profit, Turtle-like)
Exits: the strategy's own target (applies to all units), its time/signal exit (max_bars), or the
moved stop. Pessimistic like bot/backtest.py: entry next bar open, stop checked before target,
on an add bar the new stop is checked against that same bar's low/high.
Returns trades with r_multiple measured in units of the INITIAL risk (incl. costs)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def walk(df: pd.DataFrame, sig: pd.DataFrame, rp: dict, step_r: float = 1.0, max_adds: int = 0,
         lock: str = "be") -> pd.DataFrame:
    idx = df.index
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    side = sig["side"].fillna(0).to_numpy().astype(int)
    sl_a, tp_a, mb_a = sig["sl"].to_numpy(), sig["tp"].to_numpy(), sig["max_bars"].to_numpy()
    fee, slip = rp["taker_fee"], rp["slippage"]
    costs = 2 * fee + 2 * slip
    n = len(df)
    cand = np.flatnonzero(side != 0)
    out = []
    ci = 0
    while ci < len(cand):
        i = cand[ci]
        ci += 1
        if i + 1 >= n:
            break
        s = side[i]
        e0 = o[i + 1] * (1 + slip * s)
        stop, tp = sl_a[i], tp_a[i]
        if (s == 1 and not (stop < e0 < tp)) or (s == -1 and not (tp < e0 < stop)):
            continue
        r0 = abs(e0 - stop)
        unit_risk = r0 + e0 * costs                  # same definition as risk.size_position
        entries = [e0]
        next_lvl = e0 + s * step_r * r0
        last = min(n - 1, i + 1 + int(mb_a[i]))
        exit_px, reason, j = None, "time", last
        be_exit = False
        worst = 0.0
        for j in range(i + 1, last + 1):
            # 1) stop first (pessimistic)
            if (s == 1 and l[j] <= stop) or (s == -1 and h[j] >= stop):
                exit_px = (min(stop, o[j]) if s == 1 else max(stop, o[j])) * (1 - slip * s)
                reason = "stop" if len(entries) == 1 else "stop_after_add"
                break
            # 2) adds triggered inside this bar
            added = False
            while len(entries) <= max_adds and ((s == 1 and h[j] >= next_lvl) or (s == -1 and l[j] <= next_lvl)):
                px = (max(next_lvl, o[j]) if s == 1 else min(next_lvl, o[j])) * (1 + slip * s)
                entries.append(px)
                next_lvl += s * step_r * r0
                added = True
                avg = float(np.mean(entries))
                if lock == "be":
                    new_stop = avg + s * avg * costs          # break-even incl. costs
                else:
                    new_stop = entries[-2]                      # previous add level
                stop = max(stop, new_stop) if s == 1 else min(stop, new_stop)
            if added and ((s == 1 and l[j] <= stop) or (s == -1 and h[j] >= stop)):
                exit_px = stop * (1 - slip * s)
                reason = "stop_after_add"
                break
            # 3) target
            if (s == 1 and h[j] >= tp) or (s == -1 and l[j] <= tp):
                exit_px = tp * (1 - slip * s)
                reason = "target"
                break
            adverse = (l[j] if s == 1 else h[j])
            worst = min(worst, sum(s * (adverse - e) for e in entries) / unit_risk)
        if exit_px is None:
            exit_px = c[last] * (1 - slip * s)
            j = last
        gross = sum(s * (exit_px - e) for e in entries)
        fees = fee * sum(e + exit_px for e in entries)
        r = (gross - fees) / unit_risk
        be_exit = reason == "stop_after_add" and abs(r) < 0.25
        out.append({"open_time": idx[i + 1], "close_time": idx[j], "side": "LONG" if s == 1 else "SHORT",
                    "units": len(entries), "r_multiple": r, "reason": reason, "be_exit": be_exit,
                    "max_adverse_r": worst, "pnl": r})
        while ci < len(cand) and cand[ci] <= j:
            ci += 1
    return pd.DataFrame(out)
