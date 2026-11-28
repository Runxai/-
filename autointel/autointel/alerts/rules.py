"""Alert rules engine.

Criteria is a flat JSON object, all conditions AND-ed. Supported keys:
  make, model (str or list), year_min, year_max, odometer_max, title_in [..], title_not_in [..],
  damage_not_in [..], loss_not_in [..], run_drive_in [..], keys (bool), airbags_deployed (bool),
  score_min, risk_max, max_bid_headroom_min ($ between max_bid and current bid),
  price_max, profit_min, sale_within_days, zip_prefix_in [..]
Listing rules (target=listing): make, model, year_min, year_max, price_max, mileage_max,
  seller_type, below_market_pct (e.g. 0.12 = 12% under comps).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics import valuation
from ..models import Alert, AlertRule, AuctionLot, Listing
from . import notifiers


def _in(val, allowed) -> bool:
    if isinstance(allowed, str):
        allowed = [allowed]
    return (val or "").upper() in [a.upper() for a in allowed]


def match_lot(c: dict, lot: AuctionLot) -> bool:
    a = lot.analysis or {}
    d = a.get("deal", {})
    checks = [
        ("make", lambda v: _in(lot.make, v)), ("model", lambda v: _in(lot.model, v)),
        ("year_min", lambda v: (lot.year or 0) >= v), ("year_max", lambda v: (lot.year or 9999) <= v),
        ("odometer_max", lambda v: lot.odometer is not None and lot.odometer <= v),
        ("title_in", lambda v: lot.title_type in v), ("title_not_in", lambda v: lot.title_type not in v),
        ("damage_not_in", lambda v: lot.primary_damage not in v and lot.secondary_damage not in v),
        ("loss_not_in", lambda v: lot.loss_type not in v),
        ("run_drive_in", lambda v: lot.run_drive in v), ("keys", lambda v: lot.keys == v),
        ("airbags_deployed", lambda v: lot.airbags_deployed == v),
        ("score_min", lambda v: (lot.score or 0) >= v), ("risk_max", lambda v: a.get("risk", 100) <= v),
        ("max_bid_headroom_min", lambda v: (d.get("max_bid") or 0) - (lot.current_bid or 0) >= v),
        ("price_max", lambda v: (lot.current_bid or 0) <= v),
        ("profit_min", lambda v: (d.get("profit_at_current_bid") or 0) >= v),
        ("sale_within_days", lambda v: lot.sale_date is not None and 0 <= (lot.sale_date - date.today()).days <= v),
        ("zip_prefix_in", lambda v: any((lot.zip or "").startswith(p) for p in v)),
    ]
    return all(fn(c[k]) for k, fn in checks if k in c)


def match_listing(s: Session, c: dict, l: Listing) -> tuple[bool, str]:
    checks = [
        ("make", lambda v: _in(l.make, v)), ("model", lambda v: _in(l.model, v)),
        ("year_min", lambda v: (l.year or 0) >= v), ("year_max", lambda v: (l.year or 9999) <= v),
        ("price_max", lambda v: (l.price or 1e9) <= v), ("mileage_max", lambda v: (l.mileage or 1e9) <= v),
        ("seller_type", lambda v: l.seller_type == v),
    ]
    if not all(fn(c[k]) for k, fn in checks if k in c) or l.status != "active":
        return False, ""
    if "below_market_pct" in c:
        v = valuation.value(s, l.make, l.model, l.year, l.mileage)
        if not v.retail or not l.price or l.price > v.retail * (1 - c["below_market_pct"]):
            return False, ""
        return True, f"на {1 - l.price / v.retail:.0%} нижче ринку (оцінка ${v.retail:,.0f})"
    return True, ""


def run(s: Session, deliver: bool = True) -> list[Alert]:
    new: list[Alert] = []
    for rule in s.scalars(select(AlertRule).where(AlertRule.enabled)):
        if rule.target == "auction_lot":
            for lot in s.scalars(select(AuctionLot).where(AuctionLot.status == "upcoming")):
                if match_lot(rule.criteria, lot):
                    a = lot.analysis or {}
                    d = a.get("deal", {})
                    msg = (f"{lot.year} {lot.make} {lot.model} · {lot.source.upper()} #{lot.lot_number} · {lot.location}\n"
                           f"Тайтл: {lot.title_type}, пошкодж.: {lot.primary_damage}, {lot.run_drive}, "
                           f"{lot.odometer or '?'} mi\n"
                           f"Ставка зараз: ${lot.current_bid or 0:,.0f} · МАКС. ставка: ${d.get('max_bid') or 0:,.0f}\n"
                           f"Ринок: ${d.get('retail_clean') or 0:,.0f} → вихід {d.get('exit_title')} "
                           f"${d.get('resale_value') or 0:,.0f} · ризик {a.get('risk')} · скор {lot.score}\n"
                           f"Торги: {lot.sale_date}")
                    new += _create(s, rule, "auction_lot", lot.id, f"{a.get('verdict', '')}: {lot.year} {lot.make} {lot.model}",
                                   msg, "good" if (lot.score or 0) >= 70 else "info")
        else:
            for l in s.scalars(select(Listing).where(Listing.status == "active")):
                ok, why = match_listing(s, rule.criteria, l)
                if ok:
                    msg = f"{l.year} {l.make} {l.model} · ${l.price:,.0f} · {l.mileage or '?'} mi · {l.seller_type} · {why}\n{l.url or ''}"
                    new += _create(s, rule, "listing", l.id, f"Лістинг: {l.year} {l.make} {l.model}", msg, "good")
    if deliver:
        for a in new:
            notifiers.deliver(a)
    return new


def _create(s: Session, rule: AlertRule, ttype: str, tid: int, title: str, msg: str, sev: str) -> list[Alert]:
    if s.scalar(select(Alert).where(Alert.rule_id == rule.id, Alert.target_type == ttype, Alert.target_id == tid)):
        return []
    a = Alert(rule_id=rule.id, target_type=ttype, target_id=tid, title=title, message=msg, severity=sev)
    a.rule = rule
    s.add(a)
    s.flush()
    return [a]
