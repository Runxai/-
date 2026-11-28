"""Funding carry (market-neutral): long spot + short perp of the same coin, collect funding.
No bet on direction; income = funding paid by longs to shorts every 8h.

Dynamic rule: enter when the trailing `lookback` funding (annualized) > enter_ann, exit when it falls
below exit_ann. Costs per open+close cycle: spot taker 0.1% x2 + futures taker 0.05% x2 = 0.3% of
the hedged notional. Capital efficiency: notional / capital = 1/(1+1/short_leverage) (spot leg fully
paid, short leg needs margin), e.g. 2x short -> 0.67."""
from __future__ import annotations

import numpy as np
import pandas as pd


def carry_backtest(funding: pd.Series, enter_ann=0.15, exit_ann=0.05, lookback=9, cycle_cost=0.003,
                   short_lev=2.0) -> dict:
    f = funding[~funding.index.duplicated()].sort_index()
    ann = f.rolling(lookback).mean() * 3 * 365
    eff = 1 / (1 + 1 / short_lev)
    on, ret, cycles = False, [], 0
    for i in range(len(f)):
        r = 0.0
        if on:
            r += f.iloc[i] * eff
        a = ann.iloc[i]
        if not on and a > enter_ann:
            on, cycles = True, cycles + 1
            r -= cycle_cost / 2 * eff
        elif on and a < exit_ann:
            on = False
            r -= cycle_cost / 2 * eff
        ret.append(r)
    r = pd.Series(ret, index=f.index)
    yearly = r.groupby(r.index.year).sum() * 100
    eq = (1 + r).cumprod()
    return {"yearly_%": yearly.round(2).to_dict(), "total_%": (eq.iloc[-1] - 1) * 100,
            "max_dd_%": ((eq / eq.cummax()) - 1).min() * 100, "cycles": cycles,
            "time_in_market_%": None}
