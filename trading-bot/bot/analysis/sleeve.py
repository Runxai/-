"""Aggressive sleeve with "house money" banking - the user's manual method, formalised:

* the sleeve starts with `base` dollars (e.g. $100) and risks `risk` of the CURRENT sleeve per trade
  (aggressive: 10-33%);
* every time the sleeve reaches `bank_at` x base, `bank_share` of the profit is moved to the bank
  ("відклав 100 зароблених") - it is never risked again unless a refill happens;
* if the sleeve falls below `refill_below` x base, it is topped up back to base from the bank
  ("доклав з відкладених"), at most `max_refills` times;
* result = sleeve + bank.
Trade outcomes are drawn (bootstrap) from a real list of R-multiples."""
from __future__ import annotations

import numpy as np
import pandas as pd


def simulate_sleeve(r: np.ndarray, base=100.0, risk=0.2, trades=200, bank_at=2.0, bank_share=0.5,
                    refill_below=0.3, max_refills=2, paths=5000, seed=0) -> dict:
    rng = np.random.default_rng(seed)
    finals, banks, ruins, refills_used = [], [], 0, []
    for _ in range(paths):
        sleeve, bank, refills = base, 0.0, 0
        draws = rng.choice(r, trades)
        for x in draws:
            sleeve += sleeve * risk * x
            sleeve = max(sleeve, 0.0)
            if sleeve >= bank_at * base:
                out = (sleeve - base) * bank_share
                bank += out
                sleeve -= out
            if sleeve < refill_below * base:
                if refills < max_refills and bank >= base - sleeve:
                    bank -= base - sleeve
                    sleeve = base
                    refills += 1
                elif refills >= max_refills or bank < base - sleeve:
                    if sleeve < 0.05 * base:
                        break
        total = sleeve + bank
        finals.append(total)
        banks.append(bank)
        refills_used.append(refills)
        ruins += total < 0.1 * base
    f = np.array(finals)
    return {"risk/trade": risk, "median_total$": np.median(f), "p10_total$": np.percentile(f, 10),
            "p90_total$": np.percentile(f, 90), "P(total<start)": (f < base).mean(),
            "P(lost ~all)": ruins / paths, "median_banked$": np.median(banks),
            "avg_refills": np.mean(refills_used)}


def table(r: np.ndarray, risks=(0.05, 0.10, 0.20, 0.33), **kw) -> pd.DataFrame:
    return pd.DataFrame([simulate_sleeve(r, risk=k, **kw) for k in risks])
