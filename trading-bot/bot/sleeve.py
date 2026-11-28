"""Aggressive sleeve ("гаманець для ризику") - live ledger of the user's house-money method.

A virtual sub-balance inside the same Binance account. On every entry of an eligible strategy the
bot adds EXTRA size worth `risk` x sleeve balance at the same stop - so the sleeve rides the same
tested signals with much higher risk. Its share of each trade's PnL goes to the sleeve:
  * sleeve >= bank_at x base  -> bank_share of the profit above base moves to the BANK (kept safe);
  * sleeve < refill_below x base -> refilled back to base from the bank (max `max_refills` times);
  * sleeve dead (no money, no refills left) -> sleeve stops; the main strategy continues.
Simulation (docs/RESEARCH.md): $100 sleeve, 10% risk, 200 trades -> median $979 (sleeve+bank),
4% chance to lose ~all; at 20% risk 25%; at 33% 43%. 10% is the sweet spot."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Sleeve:
    base: float = 100.0
    risk: float = 0.10
    bank_at: float = 2.0
    bank_share: float = 0.5
    refill_below: float = 0.3
    max_refills: int = 2
    strategies: tuple = ()
    balance: float = -1.0       # -1 = not started yet (initialised to base)
    bank: float = 0.0
    refills: int = 0
    dead: bool = False

    def __post_init__(self):
        if self.balance < 0:
            self.balance = self.base

    def eligible(self, strategy: str) -> bool:
        return not self.dead and (not self.strategies or strategy in self.strategies)

    def extra_risk(self) -> float:
        return max(0.0, self.balance * self.risk) if not self.dead else 0.0

    def on_trade(self, pnl: float) -> list[str]:
        """Apply the sleeve's share of a closed trade. Returns messages for Telegram."""
        msgs = []
        self.balance = max(0.0, self.balance + pnl)
        if self.balance >= self.bank_at * self.base:
            out = (self.balance - self.base) * self.bank_share
            self.balance -= out
            self.bank += out
            msgs.append(f"SLEEVE banked ${out:.2f} (bank ${self.bank:.2f}, sleeve ${self.balance:.2f})")
        if self.balance < self.refill_below * self.base:
            need = self.base - self.balance
            if self.refills < self.max_refills and self.bank >= need:
                self.bank -= need
                self.balance = self.base
                self.refills += 1
                msgs.append(f"SLEEVE refilled from bank (${need:.2f}), refill {self.refills}/{self.max_refills}")
            elif self.balance < 0.05 * self.base:
                self.dead = True
                msgs.append(f"SLEEVE stopped: balance ${self.balance:.2f}, bank ${self.bank:.2f}")
        return msgs

    def status(self) -> str:
        return (f"sleeve ${self.balance:.2f} | bank ${self.bank:.2f} | refills {self.refills}/{self.max_refills}"
                + (" | STOPPED" if self.dead else ""))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["strategies"] = list(self.strategies)
        return d

    @classmethod
    def from_cfg(cls, c: dict, state: dict | None = None) -> "Sleeve":
        keys = ("base", "risk", "bank_at", "bank_share", "refill_below", "max_refills")
        s = cls(**{k: c[k] for k in keys if k in c}, strategies=tuple(c.get("strategies") or ()))
        for k in ("balance", "bank", "refills", "dead"):
            if state and k in state:
                setattr(s, k, state[k])
        return s
