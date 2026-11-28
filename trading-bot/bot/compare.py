"""One command that compares every strategy variant on the same data, same costs, same periods.
Re-run it every month on fresh data: if the live strategy falls behind or turns negative,
you see it here first."""
from __future__ import annotations

import pandas as pd

from .backtest import run_backtest
from .research import _apply

B4 = {"tf": "4h", "lookback": 20, "sl_atr": 2.0, "tp_r": 3.0, "min_score": 0.0, "max_bars": 20000}
VARIANTS = {
    "breakout 4h + 1D channel (DEFAULT)": ("breakout", {**B4, "channel_filter": True}),
    "breakout 4h": ("breakout", B4),
    "breakout 4h + structure 4h strict": ("breakout", {**B4, "structure_filter": "strict", "structure_tf": "4h", "swings": 3}),
    "breakout 1h": ("breakout", {"tf": "1h", "lookback": 20, "sl_atr": 3.0, "tp_r": 4.0, "min_score": 0.5}),
    "breakout 1D": ("breakout", {"tf": "1D", "lookback": 20, "sl_atr": 2.0, "tp_r": 4.0, "min_score": 0.0, "max_bars": 60000}),
    "channel 4h (tunnel bounce)": ("channel", {}),
    "sweep 1h (SMC stop-hunt)": ("sweep", {"tf": "1h", "max_bars": 2880}),
    "trend pullback 1m (scalp)": ("trend_pullback", {"rsi_low": 20, "sl_atr": 2.0, "tp_r": 1.5, "max_bars": 120,
                                                       "_regime.min_trend_score": 0.8}),
    "flush fade 1m (scalp)": ("flush_reversal", {"mode": "fade"}),
}


def compare(df: pd.DataFrame, cfg: dict, periods: dict[str, tuple[str, str]] | None = None) -> pd.DataFrame:
    years = sorted(set(df.index.year))
    periods = periods or {str(y): (f"{y}-01-01", f"{y + 1}-01-01") for y in years}
    rows = []
    for name, (strat, combo) in VARIANTS.items():
        c = _apply(cfg, strat, combo)
        t = run_backtest(df, c, verbose=False).trades
        row = {"variant": name, "trades": len(t)}
        if not t.empty:
            row["expR_all"] = t.r_multiple.mean()
            row["PF_all"] = t[t.pnl > 0].pnl.sum() / max(1e-9, -t[t.pnl <= 0].pnl.sum())
            for p, (a, b) in periods.items():
                m = (t.open_time >= pd.Timestamp(a, tz="UTC")) & (t.open_time < pd.Timestamp(b, tz="UTC"))
                row[f"R {p}"] = t.loc[m, "r_multiple"].sum()
            row["positive_periods"] = sum(row.get(f"R {p}", 0) > 0 for p in periods)
        rows.append(row)
        print(f"  {name}: done", flush=True)
    return pd.DataFrame(rows).sort_values("expR_all", ascending=False)
