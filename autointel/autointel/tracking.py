"""Post-sale tracking: what happened to a car after the auction?
For every sold lot we look for the same VIN showing up later in retail listings
(our own crawl + MarketCheck VIN history) and compute the flip economics of
whoever bought it. This answers: who buys what, for how much, and what they make."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AuctionLot, Listing


def resurfaced(s: Session, limit: int = 200) -> list[dict]:
    out = []
    lots = s.scalars(select(AuctionLot).where(AuctionLot.status == "sold", AuctionLot.vin.is_not(None))
                     .order_by(AuctionLot.sale_date.desc()).limit(limit))
    for lot in lots:
        later = [l for l in s.scalars(select(Listing).where(Listing.vin == lot.vin))
                 if not lot.sale_date or l.first_seen.date() >= lot.sale_date]
        for l in later:
            days = (l.first_seen.date() - lot.sale_date).days if lot.sale_date else None
            sold_proxy = l.price if l.status in ("removed", "sold") else None
            out.append({
                "vin": lot.vin, "vehicle": " ".join(str(x) for x in (lot.year, lot.make, lot.model) if x),
                "auction": lot.source, "lot": lot.lot_number, "damage": lot.primary_damage,
                "auction_title": lot.title_type, "auction_price": lot.final_price,
                "relisted_by": l.seller.name if l.seller else l.seller_type, "relist_source": l.source,
                "first_ask": l.first_price, "last_ask": l.price, "status": l.status,
                "days_auction_to_listing": days, "days_on_market": l.days_on_market,
                "listing_title": l.title_status,
                "gross_spread": round((sold_proxy or l.price) - lot.final_price) if lot.final_price and l.price else None,
                "title_changed": lot.title_type != l.title_status,
            })
    return out


def relisted(s: Session) -> list[dict]:
    """Same VIN listed more than once (different source/id) — re-listing tactics, price games."""
    rows = {}
    for l in s.scalars(select(Listing).where(Listing.vin.is_not(None))):
        rows.setdefault(l.vin, []).append(l)
    out = []
    for vin, ls in rows.items():
        if len(ls) < 2:
            continue
        ls.sort(key=lambda x: x.first_seen)
        out.append({"vin": vin, "vehicle": f"{ls[0].year} {ls[0].make} {ls[0].model}", "appearances": len(ls),
                    "prices": [l.price for l in ls], "sources": [l.source for l in ls],
                    "sellers": [l.seller.name if l.seller else l.seller_type for l in ls],
                    "span_days": (ls[-1].last_seen - ls[0].first_seen).days})
    return out
