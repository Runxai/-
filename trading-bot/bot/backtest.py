"""Event-driven backtester on 1m bars.

Realism rules (deliberately pessimistic):
* signal is computed on bar i CLOSE, entry happens at bar i+1 OPEN + slippage;
* stop/take-profit are absolute price levels, checked with bar high/low;
* if stop and target are both inside one bar -> assume the STOP was hit first;
* taker fee on both sides, slippage on both sides; one position at a time;
* position size and leverage come from risk.size_position, guards from risk.RiskState."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .risk import RiskState, size_position
from .strategies.engine import build_signals


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series
    stats: dict
    skipped: dict


def run_backtest(df1m: pd.DataFrame, cfg: dict, start_equity: float = 300.0, verbose: bool = True) -> Result:
    rp = cfg["risk"]
    _, sig = build_signals(df1m, cfg)
    idx = df1m.index
    o, h, l, c = (df1m[k].to_numpy() for k in ("open", "high", "low", "close"))
    side = sig["side"].fillna(0).to_numpy().astype(int)
    sl_a, tp_a = sig["sl"].to_numpy(), sig["tp"].to_numpy()
    mb_a = sig["max_bars"].to_numpy()
    strat = sig["strategy"].to_numpy()
    slip, fee = rp["slippage"], rp["taker_fee"]

    ex_cfg = cfg.get("exits") or {}
    adv = any(ex_cfg.get(k) for k in ("trail_atr_k", "breakeven_r", "partial_r")) or ex_cfg.get("use_target") is False
    atr_tf = vol_scale = None
    if adv or ex_cfg.get("record_vol_scale", True):
        from . import indicators as ta
        hb = ta.resample(df1m, ex_cfg.get("atr_tf", "4h"))
        a = ta.atr(hb, 14)
        atr_tf = ta.align_htf(a, ex_cfg.get("atr_tf", "4h"), idx).to_numpy()
        ap = a / hb["close"]
        med = ap.rolling(ex_cfg.get("vol_lookback", 500), min_periods=50).median()
        vol_scale = ta.align_htf((med / ap).clip(0.5, 1.5), ex_cfg.get("atr_tf", "4h"), idx).fillna(1.0).to_numpy()

    eq = start_equity
    risk = RiskState(rp, peak_equity=eq)
    trades, eq_t, eq_v = [], [idx[0]], [eq]
    skipped: dict[str, int] = {}
    n = len(df1m)
    i = 0
    cand = np.flatnonzero(side != 0)
    ci = 0
    while ci < len(cand):
        i = cand[ci]
        ci += 1
        if i + 1 >= n:
            break
        now = idx[i]
        risk.new_bar(now, eq)
        ok, why = risk.can_trade(now, eq)
        if not ok:
            skipped[why.split(" until")[0]] = skipped.get(why.split(" until")[0], 0) + 1
            continue
        s = side[i]
        entry = o[i + 1] * (1 + slip * s)
        sl, tp = sl_a[i], tp_a[i]
        if (s == 1 and not (sl < entry < tp)) or (s == -1 and not (tp < entry < sl)):
            skipped["gap past levels"] = skipped.get("gap past levels", 0) + 1
            continue
        sz = size_position(eq, entry, sl, tp, rp)
        if not sz.ok:
            key = sz.reason.split(" ")[0] + " " + sz.reason.split(" ")[1]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        risk.on_open()
        if adv:
            from .exits import walk_advanced
            exit_px, reason, j, pnl, fees = walk_advanced(i, s, entry, sl, tp, sz.qty, o, h, l, c, atr_tf,
                                                         min(n - 1, i + 1 + int(mb_a[i])), ex_cfg, slip, fee)
            eq += pnl
            risk.on_close(pnl, idx[j])
            risk.new_bar(idx[j], eq)
            trades.append({
                "open_time": idx[i + 1], "close_time": idx[j], "strategy": strat[i], "side": "LONG" if s == 1 else "SHORT",
                "entry": entry, "exit": exit_px, "sl": sl, "tp": tp, "qty": sz.qty, "leverage": sz.leverage,
                "notional": sz.notional, "risk_usd": sz.risk_usd, "pnl": pnl, "fees": fees,
                "r_multiple": pnl / sz.risk_usd if sz.risk_usd else 0, "reason": reason, "equity": eq,
                "bars": j - i, "vol_scale": vol_scale[i] if vol_scale is not None else 1.0,
            })
            eq_t.append(idx[j])
            eq_v.append(eq)
            while ci < len(cand) and cand[ci] <= j:
                ci += 1
            if eq <= rp["min_notional"] / rp["max_leverage"]:
                break
            continue
        # walk forward
        last = min(n - 1, i + 1 + int(mb_a[i]))
        exit_px, reason, j = None, "time", last
        close_mode = rp.get("stop_mode", "touch") == "close"
        if close_mode:  # hard (catastrophe) stop farther away; soft stop acts on candle close
            soft = sl
            sl = entry - s * abs(entry - soft) * rp.get("hard_stop_mult", 1.5)
        for j in range(i + 1, last + 1):
            if close_mode and ((s == 1 and c[j] <= soft and l[j] > sl) or (s == -1 and c[j] >= soft and h[j] < sl)):
                exit_px, reason = c[j] * (1 - slip * s), "soft stop"
                break
            if s == 1:
                if l[j] <= sl:
                    exit_px, reason = min(sl, o[j]) * (1 - slip), "stop"
                    break
                if h[j] >= tp:
                    exit_px, reason = tp * (1 - slip), "target"
                    break
            else:
                if h[j] >= sl:
                    exit_px, reason = max(sl, o[j]) * (1 + slip), "stop"
                    break
                if l[j] <= tp:
                    exit_px, reason = tp * (1 + slip), "target"
                    break
        if exit_px is None:
            exit_px = c[last] * (1 - slip * s)
            j = last
        gross = s * (exit_px - entry) * sz.qty
        fees = fee * sz.qty * (entry + exit_px)
        pnl = gross - fees
        eq += pnl
        risk.on_close(pnl, idx[j])
        risk.new_bar(idx[j], eq)
        trades.append({
            "open_time": idx[i + 1], "close_time": idx[j], "strategy": strat[i], "side": "LONG" if s == 1 else "SHORT",
            "entry": entry, "exit": exit_px, "sl": sl, "tp": tp, "qty": sz.qty, "leverage": sz.leverage,
            "notional": sz.notional, "risk_usd": sz.risk_usd, "pnl": pnl, "fees": fees,
            "r_multiple": pnl / sz.risk_usd if sz.risk_usd else 0, "reason": reason, "equity": eq,
            "bars": j - i, "vol_scale": vol_scale[i] if vol_scale is not None else 1.0,
        })
        eq_t.append(idx[j])
        eq_v.append(eq)
        # skip signals that happened while in the trade
        while ci < len(cand) and cand[ci] <= j:
            ci += 1
        if eq <= rp["min_notional"] / rp["max_leverage"]:
            break  # account effectively blown

    tdf = pd.DataFrame(trades)
    equity = pd.Series(eq_v, index=eq_t, name="equity")
    stats = compute_stats(tdf, equity, start_equity)
    if verbose:
        print_report(stats, tdf, skipped)
    return Result(tdf, equity, stats, skipped)


def compute_stats(t: pd.DataFrame, equity: pd.Series, start: float) -> dict:
    if t.empty:
        return {"trades": 0, "final_equity": start}
    wins = t[t.pnl > 0]
    losses = t[t.pnl <= 0]
    dd = (equity / equity.cummax() - 1).min()
    days = max(1.0, (t.close_time.iloc[-1] - t.open_time.iloc[0]).total_seconds() / 86400)
    return {
        "trades": len(t),
        "win_rate": len(wins) / len(t),
        "avg_win_r": wins.r_multiple.mean() if len(wins) else 0,
        "avg_loss_r": losses.r_multiple.mean() if len(losses) else 0,
        "expectancy_r": t.r_multiple.mean(),
        "profit_factor": wins.pnl.sum() / abs(losses.pnl.sum()) if len(losses) and losses.pnl.sum() else float("inf"),
        "total_fees": t.fees.sum(),
        "final_equity": equity.iloc[-1],
        "return_pct": (equity.iloc[-1] / start - 1) * 100,
        "max_drawdown_pct": dd * 100,
        "trades_per_day": len(t) / days,
        "avg_leverage": t.leverage.mean(),
    }


def print_report(stats: dict, t: pd.DataFrame, skipped: dict):
    print("\n=== BACKTEST ===")
    for k, v in stats.items():
        print(f"  {k:18s} {v:,.3f}" if isinstance(v, float) else f"  {k:18s} {v}")
    if not t.empty:
        print("\n  by strategy:")
        g = t.groupby("strategy").agg(n=("pnl", "size"), win=("pnl", lambda x: (x > 0).mean()),
                                      exp_r=("r_multiple", "mean"), pnl=("pnl", "sum"))
        print(g.to_string(float_format=lambda x: f"{x:,.3f}"))
        print("\n  exit reasons:", t.reason.value_counts().to_dict())
        m = t.set_index("close_time").pnl.resample("ME").sum()
        print("\n  monthly PnL ($):")
        print(m.to_string(float_format=lambda x: f"{x:,.2f}"))
    if skipped:
        print("\n  signals skipped:", skipped)
