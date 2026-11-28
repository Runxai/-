"""Advanced exits for the backtester (and the same rules live).

All updates use only CLOSED bars: the stop that applies to bar j is computed from bars <= j-1.
Within a bar the stop is checked before any target (pessimistic).

cfg["exits"] options (all optional, defaults = classic fixed stop + fixed target):
  trail_atr_k:  chandelier trail: stop = max(stop, extreme_since_entry - k * ATR(atr_tf))
  use_target:   False -> no fixed take-profit (let the trail exit)
  breakeven_r:  after the closed-bar favourable excursion reaches X * R, stop moves to entry
  partial_r / partial_frac: close `partial_frac` of the position at partial_r * R (limit-style)
"""
from __future__ import annotations

import numpy as np


def trail_stop(side: int, stop: float, extreme: float, atr: float, k: float) -> float:
    if not np.isfinite(atr):
        return stop
    cand = extreme - side * k * atr
    return max(stop, cand) if side == 1 else min(stop, cand)


def walk_advanced(i, s, entry, sl, tp, qty, o, h, l, c, atr, last, ex, slip, fee):
    risk = abs(entry - sl)
    k = ex.get("trail_atr_k")
    use_tp = ex.get("use_target", True)
    be_r = ex.get("breakeven_r")
    p_r, p_frac = ex.get("partial_r"), ex.get("partial_frac", 0.5)
    stop = sl
    extreme = entry
    rem = qty
    pnl = 0.0
    fees = fee * qty * entry
    partial_done = not p_r
    reason, exit_px, j = "time", None, last
    for j in range(i + 1, last + 1):
        # 1) stop (computed from closed bars up to j-1)
        if (s == 1 and l[j] <= stop) or (s == -1 and h[j] >= stop):
            px = (min(stop, o[j]) if s == 1 else max(stop, o[j])) * (1 - slip * s)
            reason = "trail" if stop != sl and (s * (stop - sl) > 0) else "stop"
            if be_r and abs(stop - entry) < 1e-9 * entry:
                reason = "breakeven"
            exit_px = px
            break
        # 2) partial take profit
        if not partial_done:
            lvl = entry + s * p_r * risk
            if (s == 1 and h[j] >= lvl) or (s == -1 and l[j] <= lvl):
                q = qty * p_frac
                px = lvl * (1 - slip * s)
                pnl += s * (px - entry) * q
                fees += fee * q * px
                rem -= q
                partial_done = True
        # 3) fixed target
        if use_tp and ((s == 1 and h[j] >= tp) or (s == -1 and l[j] <= tp)):
            exit_px, reason = tp * (1 - slip * s), "target"
            break
        # 4) update trail / breakeven from this CLOSED bar (applies from bar j+1)
        extreme = max(extreme, h[j]) if s == 1 else min(extreme, l[j])
        if be_r and s * (extreme - entry) >= be_r * risk:
            stop = max(stop, entry) if s == 1 else min(stop, entry)
        if k:
            stop = trail_stop(s, stop, extreme, atr[j], k)
    if exit_px is None:
        exit_px = c[last] * (1 - slip * s)
        j = last
    pnl += s * (exit_px - entry) * rem
    fees += fee * rem * exit_px
    return exit_px, reason, j, pnl - fees, fees
