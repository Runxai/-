"""Upserts from connectors → DB. Every write also lands in the VIN history
as an event, so the history graph grows automatically from market monitoring."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import vin as vinlib
from .models import AuctionLot, HistoryEvent, Listing, ListingSnapshot, Seller, Vehicle


def ensure_vehicle(s: Session, vin: str, **attrs) -> Vehicle | None:
    vin = vinlib.normalize(vin)
    if len(vin) != 17:
        return None
    v = s.get(Vehicle, vin)
    if not v:
        v = Vehicle(vin=vin, year=attrs.get("year") or vinlib.model_year(vin))
        s.add(v)
    for k in ("year", "make", "model", "trim", "body", "engine", "drivetrain", "fuel", "plant_country"):
        if attrs.get(k) and not getattr(v, k):
            setattr(v, k, attrs[k])
    s.flush()
    return v


def add_event(s: Session, **e) -> HistoryEvent | None:
    if isinstance(e.get("date"), str):
        e["date"] = date.fromisoformat(e["date"][:10])
    if isinstance(e.get("date"), datetime):
        e["date"] = e["date"].date()
    exists = s.scalar(select(HistoryEvent).where(
        HistoryEvent.vin == e["vin"], HistoryEvent.date == e["date"], HistoryEvent.type == e["type"],
        HistoryEvent.source == e["source"], HistoryEvent.source_ref == e.get("source_ref")))
    if exists:
        return exists
    ev = HistoryEvent(**e)
    s.add(ev)
    s.flush()
    return ev


def _seller(s: Session, name: str | None, kind: str, source: str, zip_: str | None) -> Seller | None:
    if not name:
        return None
    sel = s.scalar(select(Seller).where(Seller.name == name, Seller.kind == kind))
    if not sel:
        sel = Seller(name=name, kind=kind, source=source, zip=zip_)
        s.add(sel)
        s.flush()
    return sel


def upsert_listing(s: Session, d: dict, seen_at: datetime | None = None) -> Listing:
    seen_at = seen_at or datetime.utcnow()
    l = s.scalar(select(Listing).where(Listing.source == d["source"], Listing.external_id == str(d["external_id"])))
    price_changed = False
    if not l:
        l = Listing(source=d["source"], external_id=str(d["external_id"]), first_seen=seen_at,
                    first_price=d.get("price"))
        s.add(l)
    elif d.get("price") and l.price and abs(d["price"] - l.price) >= 1:
        price_changed = True
    for k in ("vin", "url", "title", "year", "make", "model", "trim", "price", "mileage", "seller_type", "zip",
              "photos", "title_status"):
        if d.get(k) is not None:
            setattr(l, k, d[k])
    if l.make:
        l.make = l.make.upper()
    if l.model:
        l.model = l.model.upper()
    l.status = d.get("status", "active")
    l.last_seen = seen_at
    sel = _seller(s, d.get("seller_name"), l.seller_type, d["source"], d.get("zip"))
    if sel:
        l.seller_id = sel.id
    s.flush()
    s.add(ListingSnapshot(listing_id=l.id, seen_at=seen_at, price=l.price, mileage=l.mileage, status=l.status))
    if l.vin and ensure_vehicle(s, l.vin, year=l.year, make=l.make, model=l.model, trim=l.trim):
        add_event(s, vin=l.vin, date=seen_at, type="listing_price_change" if price_changed else "listing_seen",
                  odometer=l.mileage, price=l.price, zip=l.zip, source=l.source, source_ref=l.external_id,
                  confidence=0.6, detail={"seller_type": l.seller_type, "seller": d.get("seller_name"),
                                          "title_type": l.title_status, "url": l.url})
    return l


def mark_missing_as_removed(s: Session, source: str, seen_ids: set[str], at: datetime | None = None) -> int:
    """Listings not seen in a full crawl of `source` are 'removed' — a proxy for 'sold'."""
    at = at or datetime.utcnow()
    n = 0
    for l in s.scalars(select(Listing).where(Listing.source == source, Listing.status == "active")):
        if l.external_id not in seen_ids:
            l.status = "removed"
            s.add(ListingSnapshot(listing_id=l.id, seen_at=at, price=l.price, mileage=l.mileage, status="removed"))
            if l.vin:
                add_event(s, vin=l.vin, date=at, type="listing_removed", price=l.price, odometer=l.mileage,
                          source=source, source_ref=l.external_id, confidence=0.5,
                          detail={"days_on_market": (at - l.first_seen).days})
            n += 1
    return n


def upsert_lot(s: Session, d: dict) -> AuctionLot:
    lot = s.scalar(select(AuctionLot).where(AuctionLot.source == d["source"], AuctionLot.lot_number == d["lot_number"]))
    if not lot:
        lot = AuctionLot(source=d["source"], lot_number=d["lot_number"])
        s.add(lot)
    for k, v in d.items():
        if hasattr(lot, k) and v is not None and k not in ("id",):
            setattr(lot, k, v)
    s.flush()
    if lot.vin and ensure_vehicle(s, lot.vin, year=lot.year, make=lot.make, model=lot.model, trim=lot.trim):
        when = lot.sale_date or date.today()
        detail = {"lot": lot.lot_number, "title_type": lot.title_type, "damage": lot.primary_damage,
                  "loss_type": lot.loss_type, "run_drive": lot.run_drive, "seller": lot.seller_name,
                  "acv": lot.acv, "repair_estimate": lot.repair_estimate}
        add_event(s, vin=lot.vin, date=when, type="auction_sold" if lot.status == "sold" else "auction_listed",
                  odometer=lot.odometer if lot.odometer_brand == "actual" else None,
                  price=lot.final_price or lot.current_bid, state=lot.title_state, zip=lot.zip,
                  source=lot.source, source_ref=lot.lot_number, confidence=0.85, detail=detail)
    return lot
