"""Portfolio simulation: several symbols x strategies on ONE account, in time order, with the same
portfolio limits as the live bot (max open positions, max same direction, max total risk).

Input = per-symbol trade lists from run_backtest (their R-multiples). Each accepted trade risks
risk_per_trade * CURRENT equity (compounding), so the result is a real path through history, not a
shuffled Monte Carlo - clustered losing streaks are included."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .backtest import run_backtest
from .data import download_klines
from .research import _apply


def collect_trades(cfg: dict, symbols: list[str], strategy: str, combo: dict, start: str,
                   market_of: dict | None = None) -> pd.DataFrame:
    frames = []
    for sym in symbols:
        mk = (market_of or {}).get(sym, "futures")
        df = download_klines(sym, "1m", start, market=mk)
        c = _apply(cfg, strategy, combo)
        c["risk"]["min_notional"] = 1.0
        t = run_backtest(df, c, start_equity=10_000, verbose=False).trades
        if not t.empty:
            t["symbol"] = sym
            frames.append(t[["open_time", "close_time", "symbol", "strategy", "side", "r_multiple"]])
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def simulate(trades: pd.DataFrame, rp: dict, start_equity=300.0, withdraw_share: float = 0.0,
             risk_col: str | None = None) -> tuple[pd.DataFrame, pd.Series, dict]:
    """withdraw_share: at each month end, this share of the month's profit (if positive) is taken
    out of the account (your income); the rest keeps compounding.
    risk_col: optional per-trade risk fraction column (to mix calm and aggressive sleeves)."""
    ev = []
    for i, t in trades.iterrows():
        ev.append((t.open_time, 1, i))
        ev.append((t.close_time, 0, i))       # closes processed before opens at same timestamp
    ev.sort(key=lambda x: (x[0], x[1]))
    eq = start_equity
    open_: dict[int, tuple[float, int]] = {}  # idx -> (risk_usd, side)
    taken, curve = [], [(trades.open_time.min(), eq)]
    month, month_start_eq, withdrawn, monthly = None, eq, 0.0, []
    hwm = eq   # high-water mark: only NEW profit above the previous peak is shared out
    for ts, kind, i in ev:
        m = (ts.year, ts.month)
        if m != month:
            if month is not None:
                profit = eq - month_start_eq
                out = max(0.0, eq - hwm) * withdraw_share
                hwm = max(hwm, eq - out)
                eq -= out
                withdrawn += out
                monthly.append({"month": f"{month[0]}-{month[1]:02d}", "start": month_start_eq,
                                "profit": profit, "ret_%": profit / month_start_eq * 100, "withdrawn": out})
            month, month_start_eq = m, eq
        t = trades.loc[i]
        side = 1 if t.side == "LONG" else -1
        if kind == 0:
            if i in open_:
                risk_usd, _ = open_.pop(i)
                eq += risk_usd * t.r_multiple
                curve.append((ts, eq))
                taken.append({**t.to_dict(), "risk_usd": risk_usd, "pnl": risk_usd * t.r_multiple, "equity": eq})
            continue
        if eq <= 1:
            continue
        if len(open_) >= rp["max_open_positions"]:
            continue
        if sum(1 for r, s in open_.values() if s == side) >= rp["max_same_direction"]:
            continue
        risk_usd = eq * (float(t[risk_col]) if risk_col else rp["risk_per_trade"])
        if sum(r for r, _ in open_.values()) + risk_usd > eq * rp["max_total_risk"] + 1e-9:
            continue
        open_[i] = (risk_usd, side)
    tk = pd.DataFrame(taken)
    curve_s = pd.Series([v for _, v in curve], index=[k for k, _ in curve])
    dd = (curve_s / curve_s.cummax() - 1).min()
    years = max(0.1, (curve_s.index[-1] - curve_s.index[0]).days / 365.25)
    stats = {"trades": len(tk), "trades_per_year": len(tk) / years, "final_equity": eq,
             "CAGR_%": ((eq / start_equity) ** (1 / years) - 1) * 100 if eq > 0 else -100,
             "max_drawdown_%": dd * 100, "expR": tk.r_multiple.mean() if len(tk) else np.nan,
             "years": years, "withdrawn": withdrawn}
    mo = pd.DataFrame(monthly)
    if len(mo):
        stats.update({"months": len(mo), "positive_months_%": (mo["ret_%"] > 0).mean() * 100,
                      "median_month_%": mo["ret_%"].median(), "mean_month_%": mo["ret_%"].mean(),
                      "worst_month_%": mo["ret_%"].min(), "best_month_%": mo["ret_%"].max()})
    stats["monthly"] = mo
    return tk, curve_s, stats
