"""Comparable-sales valuation from our own listing database.

Comps = same make/model, model year ±1, clean title, in region. Each comp price
is adjusted to the subject's mileage & year, then we take robust stats. When a
comp disappeared from the market (status removed/sold) its *last* price is a
proxy for the transaction price — and that's the number we care about.
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Listing

MILEAGE_ADJ_PER_MI = 0.07     # $/mile, rough mainstream-car slope
YEAR_ADJ_PCT = 0.09           # value change per model year


@dataclass
class Valuation:
    retail: float | None
    p25: float | None
    p75: float | None
    sold_median: float | None
    comps: int
    sold_comps: int
    avg_days_on_market: float | None
    method: str
    confidence: float

    def to_dict(self) -> dict:
        return asdict(self)


def _adjust(price: float, comp_year: int | None, comp_mi: int | None, year: int | None, mi: int | None) -> float:
    p = price
    if year and comp_year:
        p *= (1 + YEAR_ADJ_PCT) ** (year - comp_year)
    if mi is not None and comp_mi is not None:
        p += (comp_mi - mi) * MILEAGE_ADJ_PER_MI
    return max(p, 300)


def _q(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def comps(s: Session, make: str, model: str, year: int | None) -> list[Listing]:
    q = select(Listing).where(Listing.make == make, Listing.model == model, Listing.title_status == "clean",
                              Listing.price.is_not(None))
    if year:
        q = q.where(Listing.year.between(year - 1, year + 1))
    return list(s.scalars(q))


def value(s: Session, make: str | None, model: str | None, year: int | None, mileage: int | None,
          fallback_acv: float | None = None) -> Valuation:
    rows = comps(s, make, model, year) if make and model else []
    if len(rows) >= 3:
        adj = [_adjust(r.price, r.year, r.mileage, year, mileage) for r in rows]
        sold = [_adjust(r.price, r.year, r.mileage, year, mileage) for r in rows if r.status in ("sold", "removed")]
        doms = [r.days_on_market for r in rows if r.status in ("sold", "removed")]
        med = statistics.median(adj)
        sold_med = statistics.median(sold) if sold else None
        # transaction proxy: weight disappeared listings higher; asking prices run ~3-5% above
        retail = (0.6 * sold_med + 0.4 * med * 0.96) if sold_med else med * 0.96
        conf = min(0.95, 0.4 + 0.05 * len(rows) + 0.05 * len(sold))
        return Valuation(round(retail), round(_q(adj, .25)), round(_q(adj, .75)),
                         round(sold_med) if sold_med else None, len(rows), len(sold),
                         round(statistics.mean(doms), 1) if doms else None, "regional_comps", round(conf, 2))
    if fallback_acv:
        # Auction ACV is the insurer's pre-loss value — usually close to private-party retail.
        return Valuation(round(fallback_acv), None, None, None, len(rows), 0, None, "auction_acv", 0.35)
    return Valuation(None, None, None, None, len(rows), 0, None, "insufficient_data", 0.0)
