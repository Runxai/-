"""High-level operations used by API, CLI and scheduler."""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ingest, vin as vinlib
from .analytics.scoring import analyze_lot
from .history.engine import build_report
from .models import AuctionLot, HistoryEvent, Vehicle

log = logging.getLogger("autointel")


def analyze_all_lots(s: Session, only_upcoming: bool = True) -> int:
    q = select(AuctionLot)
    if only_upcoming:
        q = q.where(AuctionLot.status == "upcoming")
    n = 0
    for lot in s.scalars(q):
        a = analyze_lot(s, lot)
        lot.analysis, lot.score = a, a["score"]
        n += 1
    return n


def enrich_vin(s: Session, vin: str, online: bool = True) -> Vehicle | None:
    """Decode via NHTSA (free) + recalls; paid NMVTIS/MarketCheck if keys are configured."""
    vin = vinlib.normalize(vin)
    v = ingest.ensure_vehicle(s, vin)
    if not v or not online:
        return v
    from . import config
    from .connectors.nhtsa import NHTSA
    try:
        n = NHTSA()
        d = n.decode(vin)
        for k in ("year", "make", "model", "trim", "body", "engine", "drivetrain", "fuel", "plant_country"):
            if d.get(k):
                setattr(v, k, d[k])
        v.decoded = d["raw"]
        if v.make and v.model and v.year:
            v.open_recalls = len(n.recalls(v.make, v.model, v.year))
    except Exception as e:
        log.warning("NHTSA lookup failed: %s", e)
    if config.env("VINAUDIT_API_KEY"):
        try:
            from .connectors.vinaudit import VinAudit
            va = VinAudit()
            for e in va.to_events(vin, va.report(vin)):
                ingest.add_event(s, **e)
        except Exception as e:
            log.warning("NMVTIS lookup failed: %s", e)
    if config.env("MARKETCHECK_API_KEY"):
        try:
            from .connectors.marketcheck import MarketCheck
            for l in MarketCheck().vin_history(vin):
                if l.get("external_id"):
                    ingest.upsert_listing(s, l)
        except Exception as e:
            log.warning("MarketCheck history failed: %s", e)
    return v


def vin_report(s: Session, vin: str, online: bool = False) -> dict | None:
    vin = vinlib.normalize(vin)
    v = s.get(Vehicle, vin)
    if online or not v:
        v = enrich_vin(s, vin, online=online) or v
    if not v:
        return None
    events = list(s.scalars(select(HistoryEvent).where(HistoryEvent.vin == vin)))
    r = build_report(v, events).to_dict()
    r["valid_check_digit"] = vinlib.is_valid(vin)
    r["decoded"] = {k: getattr(v, k) for k in ("year", "make", "model", "trim", "body", "engine", "drivetrain", "fuel", "plant_country")}
    r["manufacturer"] = vinlib.manufacturer(vin)
    return r


def add_service_record(s: Session, vin: str, when: date, odometer: int, work: str, shop: str, dealer: bool,
                       source: str = "manual") -> HistoryEvent:
    """Add a service record you obtained yourself (seller's receipts, dealer printout, OEM app)."""
    ingest.ensure_vehicle(s, vin)
    return ingest.add_event(s, vin=vinlib.normalize(vin), date=when, type="service", odometer=odometer, source=source,
                            source_ref=f"{shop}:{when}", confidence=0.8 if source == "manual" else 0.9,
                            detail={"work": work, "shop": shop, "dealer": dealer})
