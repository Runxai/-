"""Walk-forward parameter research.

Splits history into TRAIN (choose parameters) and TEST (never seen while choosing). A strategy is
only considered "working" if it is profitable after fees on TEST with a reasonable number of trades.
Guards (daily limit, kill switch, cooldown) are disabled here to measure the raw edge in R."""
from __future__ import annotations

import itertools
from copy import deepcopy

import pandas as pd

from .backtest import run_backtest

GRIDS = {
    "trend_pullback": {
        "rsi_low": [20, 30], "sl_atr": [1.0, 2.0], "tp_r": [1.5, 3.0], "max_bars": [30, 120],
        "_regime.min_trend_score": [0.5, 0.8],
    },
    "flush_reversal": {
        "mode": ["fade", "follow"], "move_atr": [2.5, 4.0], "vol_z": [2.0, 4.0],
        "retrace": [0.3, 0.5], "sl_atr": [0.5, 1.5], "follow_tp": [0.8, 1.5], "max_bars": [10, 60],
    },
    "breakout": {
        "tf": ["15min", "1h", "4h"], "lookback": [20, 55], "sl_atr": [1.5, 3.0],
        "tp_r": [2.0, 4.0], "min_score": [0.0, 0.5],
    },
}


def _apply(cfg: dict, strat: str, combo: dict) -> dict:
    c = deepcopy(cfg)
    c["strategies"] = [strat]
    for k, v in combo.items():
        if k.startswith("_regime."):
            c["regime"][k.split(".", 1)[1]] = v
        else:
            c[strat][k] = v
    c["risk"].update({"max_drawdown": 1.0, "daily_loss_limit": 1.0, "max_consecutive_losses": 10**6,
                      "max_trades_per_day": 10**6, "min_rr": 0.5})
    return c


def sweep(df: pd.DataFrame, cfg: dict, strat: str, split: str, top: int = 5, min_trades: int = 30) -> pd.DataFrame:
    grid = GRIDS[strat]
    keys = list(grid)
    train, test = df[df.index < split], df[df.index >= split]
    rows = []
    combos = list(itertools.product(*grid.values()))
    if strat == "flush_reversal":      # fade ignores follow_tp, follow ignores retrace -> dedupe
        combos = [cmb for cmb in combos if not (
            (cmb[keys.index("mode")] == "fade" and cmb[keys.index("follow_tp")] != grid["follow_tp"][0]) or
            (cmb[keys.index("mode")] == "follow" and cmb[keys.index("retrace")] != grid["retrace"][0]))]
    print(f"{strat}: {len(combos)} combinations on train ({train.index[0]:%Y-%m} .. {split})")
    for cmb in combos:
        combo = dict(zip(keys, cmb))
        r = run_backtest(train, _apply(cfg, strat, combo), verbose=False)
        st = r.stats
        if st["trades"] < min_trades:
            continue
        rows.append({**combo, "train_n": st["trades"], "train_win": st["win_rate"],
                     "train_exp_r": st["expectancy_r"], "train_pf": st["profit_factor"]})
    if not rows:
        print("  no combination produced enough trades")
        return pd.DataFrame()
    res = pd.DataFrame(rows).sort_values("train_exp_r", ascending=False).head(top)
    out = []
    for _, row in res.iterrows():
        combo = {k: row[k] for k in keys}
        st = run_backtest(test, _apply(cfg, strat, combo), verbose=False).stats
        out.append({**row.to_dict(), "test_n": st["trades"], "test_win": st.get("win_rate", 0),
                    "test_exp_r": st.get("expectancy_r", 0), "test_pf": st.get("profit_factor", 0)})
    return pd.DataFrame(out)
