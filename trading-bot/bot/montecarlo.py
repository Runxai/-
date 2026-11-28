"""Monte Carlo: probability of growing START -> TARGET before going broke, for a given edge & risk.

Each trade's result is drawn either from a backtest's real R-multiples (bootstrap) or from a
simple win-rate / reward:risk model. Equity compounds: risk per trade is a % of current equity."""
from __future__ import annotations

import numpy as np
import pandas as pd


def simulate(r_multiples: np.ndarray, risk: float, start=300.0, target=30_000.0, ruin=30.0,
             max_trades=3000, paths=5000, seed=1) -> dict:
    rng = np.random.default_rng(seed)
    draws = rng.choice(r_multiples, size=(paths, max_trades), replace=True)
    log_steps = np.log1p(np.clip(risk * draws, -0.999, None))
    curve = np.log(start) + np.cumsum(log_steps, axis=1)
    hit_t = curve >= np.log(target)
    hit_r = curve <= np.log(ruin)
    first_t = np.where(hit_t.any(1), hit_t.argmax(1), max_trades + 1)
    first_r = np.where(hit_r.any(1), hit_r.argmax(1), max_trades + 1)
    success = first_t < first_r
    ruined = first_r < first_t
    final = np.exp(curve[:, -1])
    return {
        "risk_per_trade": risk,
        "P(reach target)": success.mean(),
        "P(ruin)": ruined.mean(),
        "median_trades_to_target": float(np.median(first_t[success])) if success.any() else np.nan,
        "median_final_equity": float(np.median(np.where(ruined, ruin, final))),
    }


def model_r(win_rate: float, rr: float, fee_r: float = 0.0, n: int = 10_000, seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w = rng.random(n) < win_rate
    return np.where(w, rr, -1.0) - fee_r


def table(r_multiples: np.ndarray, risks=(0.01, 0.02, 0.05, 0.1, 0.2), **kw) -> pd.DataFrame:
    return pd.DataFrame([simulate(r_multiples, r, **kw) for r in risks])
