"""Vehicle history engine — the self-built "Carfax".

Merges HistoryEvents from all sources into one timeline and derives:
  * title brands & title-washing suspicion (salvage at auction → clean later)
  * odometer consistency / rollback suspicion
  * owner-count estimate (title & registration changes)
  * service pattern: dealer-serviced, last service, miles since last oil change
  * "one-owner dealer-maintained" style flags
  * market trail: every auction & listing appearance with price
Every derived fact carries the events that prove it, so the report is auditable.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

from .. import config
from ..models import HistoryEvent, Vehicle

BAD_BRANDS = ("salvage", "junk", "flood", "rebuilt", "reconstructed", "lemon", "fire", "hail", "non-repairable",
              "dismantled", "parts only", "water")


@dataclass
class Flag:
    code: str
    level: str  # good | warn | bad | info
    text: str
    evidence: list[int] = field(default_factory=list)


@dataclass
class Report:
    vin: str
    vehicle: str
    owners_estimate: int | None
    last_odometer: int | None
    last_odometer_date: str | None
    last_service_odometer: int | None
    last_service_date: str | None
    miles_since_service: int | None
    dealer_service_share: float | None
    title_brands: list[str]
    auction_appearances: int
    listing_appearances: int
    flags: list[Flag]
    timeline: list[dict]
    sources: list[str]
    completeness: float  # 0..1 — how much of the picture we actually have

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


def _odometer_issues(events: list[HistoryEvent]) -> list[Flag]:
    flags: list[Flag] = []
    readings = [e for e in events if e.odometer]
    readings.sort(key=lambda e: (e.date, e.id or 0))
    for prev, cur in zip(readings, readings[1:]):
        # tolerate small decreases from rounding / km-mi mixups at the same date
        if cur.odometer + 500 < prev.odometer:
            flags.append(Flag("odometer_rollback", "bad",
                              f"Пробіг зменшився: {prev.odometer:,} ({prev.date}, {prev.source}) → "
                              f"{cur.odometer:,} ({cur.date}, {cur.source})", [prev.id, cur.id]))
        days = (cur.date - prev.date).days
        if days > 30:
            per_year = (cur.odometer - prev.odometer) / days * 365
            if per_year > 40000:
                flags.append(Flag("high_usage", "warn", f"Дуже інтенсивна експлуатація ≈{per_year:,.0f} mi/рік "
                                  f"між {prev.date} і {cur.date}", [prev.id, cur.id]))
    return flags


def _owners(events: list[HistoryEvent]) -> int | None:
    changes = [e for e in events if e.type in ("ownership_change",)]
    titles = [e for e in events if e.type == "title"]
    if not changes and not titles:
        return None
    if changes:
        return 1 + len(changes)
    # each distinct title issue (state/date) typically = new owner (approximation)
    distinct = {(e.state, e.date.year) for e in titles if not _is_brand_only(e)}
    return max(1, len(distinct))


def _is_brand_only(e: HistoryEvent) -> bool:
    return bool(e.detail.get("brand")) and not e.detail.get("new_owner", True)


def build_report(vehicle: Vehicle, events: list[HistoryEvent], today: date | None = None) -> Report:
    today = today or date.today()
    rules = config.rules()["service"]
    ev = sorted(events, key=lambda e: (e.date, e.id or 0))
    flags: list[Flag] = []

    # ── title brands & washing
    brands: list[str] = []
    brand_events: list[HistoryEvent] = []
    for e in ev:
        b = (e.detail.get("brand") or e.detail.get("title_type") or "").lower()
        if any(k in b for k in BAD_BRANDS):
            brands.append(b)
            brand_events.append(e)
        if e.type == "insurance_loss":
            brands.append("insurance total loss")
            brand_events.append(e)
    if brand_events:
        later_clean = [e for e in ev if e.date > brand_events[0].date
                       and e.type in ("title", "listing_seen")
                       and (e.detail.get("title_type") or e.detail.get("brand") or "").lower() == "clean"]
        if later_clean:
            flags.append(Flag("title_wash", "bad", "Після салваж/тотал-лос історії авто з'являється з 'clean' "
                              "тайтлом — підозра на title washing", [brand_events[0].id, later_clean[0].id]))
        flags.append(Flag("branded", "warn", "Брендований тайтл / страховий тотал: " + ", ".join(sorted(set(brands))),
                          [e.id for e in brand_events]))
    else:
        flags.append(Flag("no_brands", "good", "Брендів тайтлу в доступних джерелах не знайдено", []))

    # ── odometer
    flags += _odometer_issues(ev)
    odo = [e for e in ev if e.odometer]
    last_odo = odo[-1] if odo else None

    # ── service pattern
    services = [e for e in ev if e.type in ("service", "inspection")]
    last_svc = services[-1] if services else None
    miles_since = (last_odo.odometer - last_svc.odometer) if (last_odo and last_svc and last_svc.odometer) else None
    dealer_share = (sum(1 for s in services if s.detail.get("dealer")) / len(services)) if services else None
    if services:
        oil = [s for s in services if "oil" in str(s.detail.get("work", "")).lower()]
        if oil and last_odo and oil[-1].odometer:
            gap = last_odo.odometer - oil[-1].odometer
            if gap > rules["oil_interval_mi"] * rules["overdue_factor"]:
                flags.append(Flag("service_gap", "warn",
                                  f"Остання зафіксована заміна масла {gap:,} mi тому "
                                  f"(на {oil[-1].odometer:,}) — невідомо, що було далі", [oil[-1].id, last_odo.id]))
        # long gaps between records
        for a, b in zip(services, services[1:]):
            if a.odometer and b.odometer and b.odometer - a.odometer > rules["oil_interval_mi"] * 2.5:
                flags.append(Flag("record_gap", "info", f"Пропуск у записах ТО: {a.odometer:,} → {b.odometer:,} mi",
                                  [a.id, b.id]))
        if dealer_share is not None and dealer_share >= 0.7 and len(services) >= 3:
            flags.append(Flag("dealer_maintained", "good",
                              f"Обслуговувалась у дилера ({dealer_share:.0%} з {len(services)} записів)",
                              [s.id for s in services]))
    else:
        flags.append(Flag("no_service_records", "info", "Записів про обслуговування немає в доступних джерелах", []))

    owners = _owners(ev)
    if owners == 1 and dealer_share and dealer_share >= 0.7:
        flags.append(Flag("one_owner_dealer", "good", "Один власник + дилерське обслуговування — цікавий лот", []))
    elif owners and owners >= 4:
        flags.append(Flag("many_owners", "warn", f"Багато власників: ~{owners}", []))

    accidents = [e for e in ev if e.type == "accident"]
    if accidents:
        flags.append(Flag("accidents", "warn", f"ДТП у записах: {len(accidents)}", [a.id for a in accidents]))
    if any(e.type == "theft" for e in ev):
        flags.append(Flag("theft", "bad", "Є запис про викрадення", [e.id for e in ev if e.type == "theft"]))
    if vehicle.open_recalls:
        flags.append(Flag("recalls", "info", f"Відкликань NHTSA для цієї моделі/року: {vehicle.open_recalls}", []))

    auctions = [e for e in ev if e.type in ("auction_listed", "auction_sold")]
    listings = [e for e in ev if e.type == "listing_seen"]
    if len({e.source_ref for e in auctions}) >= 2:
        flags.append(Flag("multi_auction", "warn", "Авто виставлялось на аукціонах кілька разів (перепродаж/неліквід)",
                          [e.id for e in auctions]))

    sources = sorted({e.source for e in ev})
    have = {"title": any(e.type == "title" for e in ev) or any(e.source == "nmvtis" for e in ev),
            "odometer": bool(odo), "service": bool(services), "market": bool(auctions or listings),
            "decode": bool(vehicle.make)}
    completeness = sum(have.values()) / len(have)

    timeline = [{"id": e.id, "date": str(e.date), "type": e.type, "odometer": e.odometer, "price": e.price,
                 "state": e.state, "source": e.source, "confidence": e.confidence, "detail": e.detail} for e in ev]

    return Report(
        vin=vehicle.vin, vehicle=vehicle.ymm, owners_estimate=owners,
        last_odometer=last_odo.odometer if last_odo else None,
        last_odometer_date=str(last_odo.date) if last_odo else None,
        last_service_odometer=last_svc.odometer if last_svc else None,
        last_service_date=str(last_svc.date) if last_svc else None,
        miles_since_service=miles_since, dealer_service_share=dealer_share,
        title_brands=sorted(set(brands)), auction_appearances=len(auctions), listing_appearances=len(listings),
        flags=flags, timeline=timeline, sources=sources, completeness=round(completeness, 2),
    )
