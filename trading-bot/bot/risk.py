"""Position sizing and account guards. Used identically in backtest and live trading.

Core idea: leverage is NOT chosen first. We choose how many dollars we are willing to lose if the
stop is hit (risk_per_trade * equity). Position size follows from stop distance. Leverage is only
the tool that lets this size fit into the margin, and it is capped so that the liquidation price
is always much farther away than the stop."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

MAINT_MARGIN = 0.004  # BTCUSDT tier-1 maintenance margin rate (approx.)


@dataclass
class Sizing:
    ok: bool
    reason: str = ""
    notional: float = 0.0
    qty: float = 0.0
    leverage: int = 0
    margin: float = 0.0
    risk_usd: float = 0.0
    net_rr: float = 0.0
    stop_pct: float = 0.0


def size_position(equity: float, entry: float, sl: float, tp: float, rp: dict) -> Sizing:
    if equity <= 0 or entry <= 0:
        return Sizing(False, "no equity")
    stop_pct = abs(entry - sl) / entry
    tp_pct = abs(tp - entry) / entry
    if stop_pct <= 0:
        return Sizing(False, "zero stop")
    costs = 2 * rp["taker_fee"] + 2 * rp["slippage"]
    net_rr = (tp_pct - costs) / (stop_pct + costs)
    if net_rr < rp["min_rr"]:
        return Sizing(False, f"R:R after fees {net_rr:.2f} < {rp['min_rr']}", net_rr=net_rr, stop_pct=stop_pct)

    risk_usd = equity * rp["risk_per_trade"]
    notional = risk_usd / (stop_pct + costs)

    # leverage so that liquidation distance >= liq_buffer * stop distance
    lev_cap_liq = 1.0 / (rp["liq_buffer"] * stop_pct + MAINT_MARGIN)
    lev = int(max(1, min(rp["max_leverage"], math.floor(lev_cap_liq))))
    margin = notional / lev
    if margin > equity * 0.95:              # not enough margin -> shrink the position
        margin = equity * 0.95
        notional = margin * lev
        risk_usd = notional * (stop_pct + costs)
    if notional < rp["min_notional"]:
        return Sizing(False, f"notional {notional:.0f} < exchange min {rp['min_notional']}")
    return Sizing(True, "", notional, notional / entry, lev, margin, risk_usd, net_rr, stop_pct)


@dataclass
class RiskState:
    rp: dict
    peak_equity: float = 0.0
    day: str = ""
    day_start_equity: float = 0.0
    trades_today: int = 0
    consecutive_losses: int = 0
    cooldown_until: pd.Timestamp | None = None
    killed: bool = False
    log: list = field(default_factory=list)

    def new_bar(self, now: pd.Timestamp, equity: float):
        d = now.strftime("%Y-%m-%d")
        if d != self.day:
            self.day, self.day_start_equity, self.trades_today = d, equity, 0
        self.peak_equity = max(self.peak_equity, equity)
        if self.peak_equity and equity <= self.peak_equity * (1 - self.rp["max_drawdown"]):
            if not self.killed:
                self.log.append((now, "KILL SWITCH: max drawdown reached"))
            self.killed = True

    def can_trade(self, now: pd.Timestamp, equity: float) -> tuple[bool, str]:
        if self.killed:
            return False, "kill switch (max drawdown) - manual reset required"
        if self.cooldown_until is not None and now < self.cooldown_until:
            return False, f"cooldown until {self.cooldown_until}"
        if self.day_start_equity and equity <= self.day_start_equity * (1 - self.rp["daily_loss_limit"]):
            return False, "daily loss limit"
        if self.trades_today >= self.rp["max_trades_per_day"]:
            return False, "max trades per day"
        return True, ""

    def on_open(self):
        self.trades_today += 1

    def on_close(self, pnl: float, now: pd.Timestamp):
        if pnl < 0:
            self.consecutive_losses += 1
            if self.consecutive_losses >= self.rp["max_consecutive_losses"]:
                self.cooldown_until = now + pd.Timedelta(minutes=self.rp["cooldown_minutes"])
                self.consecutive_losses = 0
        else:
            self.consecutive_losses = 0

    def to_dict(self) -> dict:
        return {"peak_equity": self.peak_equity, "day": self.day, "day_start_equity": self.day_start_equity,
                "trades_today": self.trades_today, "consecutive_losses": self.consecutive_losses,
                "cooldown_until": str(self.cooldown_until) if self.cooldown_until is not None else None,
                "killed": self.killed}

    @classmethod
    def from_dict(cls, rp: dict, d: dict) -> "RiskState":
        st = cls(rp)
        for k, v in (d or {}).items():
            if k == "cooldown_until":
                v = pd.Timestamp(v) if v else None
            setattr(st, k, v)
        return st


def portfolio_allows(open_positions: list, side: int, equity: float, rp: dict,
                     new_risk: float | None = None) -> tuple[bool, str]:
    """Portfolio-level limits across symbols (crypto is highly correlated: 4 alt longs ~ 1 big bet)."""
    if len(open_positions) >= rp.get("max_open_positions", 1):
        return False, f"max open positions ({rp.get('max_open_positions', 1)})"
    same = sum(1 for p in open_positions if p.side == side)
    if same >= rp.get("max_same_direction", 1):
        return False, f"max positions in the same direction ({rp.get('max_same_direction', 1)})"
    # positions without known risk (adopted/external) count as one full risk unit
    open_risk = sum(p.risk_usd if p.risk_usd else equity * rp["risk_per_trade"] for p in open_positions)
    add = new_risk if new_risk is not None else equity * rp["risk_per_trade"]
    if equity > 0 and open_risk + add > equity * rp.get("max_total_risk", 1.0) + 1e-9:
        return False, "max total open risk"
    return True, ""


def leverage_calc(wallet: float, notional: float, leverage: float, mode: str = "cross",
                  stop_pct: float | None = None, tp_pct: float | None = None, fee: float = 0.0005,
                  mmr: float = MAINT_MARGIN) -> dict:
    """What leverage REALLY changes. PnL depends only on position size (notional), not on the
    leverage setting. Leverage only decides how much margin is locked:
      isolated: losses are limited to the locked margin -> liquidation at ~ (1/leverage - mmr) move;
      cross:    the whole wallet backs the position -> liquidation at ~ (wallet/notional - mmr) move.
    So "75x + spare balance in a cross wallet" = effective leverage notional/wallet."""
    margin = notional / leverage
    backing = margin if mode == "isolated" else wallet
    liq_move = max(0.0, backing / notional - mmr)
    out = {"notional_$": notional, "locked_margin_$": margin, "effective_leverage_x": notional / wallet,
           "liquidation_move_%": liq_move * 100, "pnl_per_1%_move_$": notional * 0.01,
           "fees_round_trip_$": notional * fee * 2}
    if stop_pct:
        out["loss_at_stop_$"] = notional * (stop_pct + 2 * fee)
        out["loss_at_stop_%_wallet"] = out["loss_at_stop_$"] / wallet * 100
        out["stop_before_liquidation"] = stop_pct < liq_move
    if tp_pct:
        out["gain_at_target_$"] = notional * (tp_pct - 2 * fee)
        out["gain_at_target_%_wallet"] = out["gain_at_target_$"] / wallet * 100
    return out
