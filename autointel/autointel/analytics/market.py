"""Regional market analytics from the listings DB."""
from __future__ import annotations

import statistics
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Listing


def segments(s: Session, min_n: int = 3) -> list[dict]:
    """Per make/model: supply, turnover, price, DOM, price-cut behaviour, dealer vs private."""
    groups: dict[tuple, list[Listing]] = defaultdict(list)
    for l in s.scalars(select(Listing).where(Listing.price.is_not(None))):
        groups[(l.make, l.model)].append(l)
    out = []
    for (make, model), ls in groups.items():
        if len(ls) < min_n:
            continue
        gone = [l for l in ls if l.status in ("removed", "sold")]
        cuts = [(l.first_price - l.price) / l.first_price for l in ls if l.first_price and l.price and l.first_price > l.price]
        out.append({
            "make": make, "model": model, "listings": len(ls), "active": len(ls) - len(gone), "sold_proxy": len(gone),
            "sell_through": round(len(gone) / len(ls), 2),
            "median_price": round(statistics.median(l.price for l in ls)),
            "median_sold_price": round(statistics.median(l.price for l in gone)) if gone else None,
            "avg_dom_sold": round(statistics.mean(l.days_on_market for l in gone), 1) if gone else None,
            "share_price_cut": round(len(cuts) / len(ls), 2), "avg_cut_pct": round(statistics.mean(cuts), 3) if cuts else 0,
            "private_share": round(sum(1 for l in ls if l.seller_type == "private") / len(ls), 2),
        })
    # hottest first: high sell-through, low DOM
    out.sort(key=lambda x: (-(x["sell_through"]), x["avg_dom_sold"] or 999))
    return out


def price_distribution(s: Session, make: str, model: str, bins: int = 10) -> list[dict]:
    ps = [l.price for l in s.scalars(select(Listing).where(Listing.make == make, Listing.model == model,
                                                            Listing.price.is_not(None)))]
    if not ps:
        return []
    lo, hi = min(ps), max(ps)
    w = max(1, (hi - lo) / bins)
    hist = [0] * bins
    for p in ps:
        hist[min(bins - 1, int((p - lo) / w))] += 1
    return [{"from": round(lo + i * w), "to": round(lo + (i + 1) * w), "count": c} for i, c in enumerate(hist)]


def pricing_advice(s: Session, make: str, model: str, year: int, mileage: int, title: str = "clean") -> dict:
    """Where to price my own car: anchor just under a psychological threshold inside the
    fast-selling band (p25–p50 of comps that actually disappeared)."""
    from .valuation import value
    v = value(s, make, model, year, mileage)
    if not v.retail:
        return {"advice": "Недостатньо даних по регіону", "valuation": v.to_dict()}
    factor = {"clean": 1.0, "rebuilt": 0.78}.get(title, 0.6)
    target = v.retail * factor
    list_price = target * 1.05   # room to negotiate
    # charm pricing: 14,950 instead of 15,000; stay under search-filter thresholds
    thresholds = [5000, 7500, 10000, 12500, 15000, 20000, 25000, 30000, 35000, 40000, 50000]
    for t in thresholds:
        if t < list_price <= t * 1.03:
            list_price = t - 100
            break
    charm = int(list_price // 500 * 500) - 5 if list_price > 1000 else int(list_price)  # 19,146 → 18,995
    return {"list_price": charm, "walkaway_floor": round(target * 0.97), "expected_close": round(target),
            "expected_days": v.avg_days_on_market, "valuation": v.to_dict(),
            "notes": ["Ціна трохи нижче порогу фільтрів пошуку (напр. $14,900 < $15k) — більше показів",
                      "5% простору на торг: покупці з рук майже завжди торгуються",
                      "Якщо 7 днів без дзвінків — оновити фото/текст; 14 днів — знизити на 3%"]}
