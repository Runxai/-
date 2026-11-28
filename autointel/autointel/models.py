"""Data model.

Core idea (the "own Carfax"): every fact about a VIN is stored as an
append-only HistoryEvent with source + confidence. Reports are *derived*
from events, never edited by hand. Listings and auction lots are also
snapshotted over time, which gives us price/odometer/relist history that
no single source has.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.utcnow()


class Vehicle(Base):
    __tablename__ = "vehicles"
    vin: Mapped[str] = mapped_column(String(17), primary_key=True)
    year: Mapped[int | None] = mapped_column(Integer)
    make: Mapped[str | None] = mapped_column(String(40), index=True)
    model: Mapped[str | None] = mapped_column(String(60), index=True)
    trim: Mapped[str | None] = mapped_column(String(80))
    body: Mapped[str | None] = mapped_column(String(60))
    engine: Mapped[str | None] = mapped_column(String(80))
    drivetrain: Mapped[str | None] = mapped_column(String(40))
    fuel: Mapped[str | None] = mapped_column(String(40))
    plant_country: Mapped[str | None] = mapped_column(String(40))
    decoded: Mapped[dict] = mapped_column(JSON, default=dict)
    open_recalls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    events: Mapped[list[HistoryEvent]] = relationship(back_populates="vehicle", order_by="HistoryEvent.date")

    @property
    def ymm(self) -> str:
        return " ".join(str(x) for x in (self.year, self.make, self.model, self.trim) if x)


class HistoryEvent(Base):
    __tablename__ = "history_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vin: Mapped[str] = mapped_column(ForeignKey("vehicles.vin"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    # title | registration | ownership_change | service | inspection | accident | insurance_loss |
    # auction_listed | auction_sold | listing_seen | listing_price_change | listing_removed |
    # odometer_reading | recall | theft | emissions
    type: Mapped[str] = mapped_column(String(32), index=True)
    odometer: Mapped[int | None] = mapped_column(Integer)
    price: Mapped[float | None] = mapped_column(Float)
    state: Mapped[str | None] = mapped_column(String(2))
    zip: Mapped[str | None] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(40))          # nmvtis, copart, iaai, marketcheck, manual, dealer_ro, ...
    source_ref: Mapped[str | None] = mapped_column(String(200))
    confidence: Mapped[float] = mapped_column(Float, default=0.7)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    vehicle: Mapped[Vehicle] = relationship(back_populates="events")
    __table_args__ = (UniqueConstraint("vin", "date", "type", "source", "source_ref", name="uq_event"),)


class Seller(Base):
    """A business counterparty (dealer, insurer, wholesaler). Private persons are
    stored only as an opaque hash — see docs/LEGAL_COMPLIANCE.md."""
    __tablename__ = "sellers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # dealer | private | insurer | wholesaler
    source: Mapped[str | None] = mapped_column(String(40))
    zip: Mapped[str | None] = mapped_column(String(10))
    notes: Mapped[str | None] = mapped_column(Text)


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vin: Mapped[str | None] = mapped_column(String(17), index=True)
    source: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(120))
    url: Mapped[str | None] = mapped_column(String(500))
    title: Mapped[str | None] = mapped_column(String(200))
    year: Mapped[int | None] = mapped_column(Integer)
    make: Mapped[str | None] = mapped_column(String(40), index=True)
    model: Mapped[str | None] = mapped_column(String(60), index=True)
    trim: Mapped[str | None] = mapped_column(String(80))
    price: Mapped[float | None] = mapped_column(Float)
    first_price: Mapped[float | None] = mapped_column(Float)
    mileage: Mapped[int | None] = mapped_column(Integer)
    seller_type: Mapped[str] = mapped_column(String(20), default="dealer")  # dealer | private
    seller_id: Mapped[int | None] = mapped_column(ForeignKey("sellers.id"))
    zip: Mapped[str | None] = mapped_column(String(10))
    title_status: Mapped[str] = mapped_column(String(20), default="clean")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | removed | sold
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    photos: Mapped[list] = mapped_column(JSON, default=list)

    seller: Mapped[Seller | None] = relationship()
    snapshots: Mapped[list[ListingSnapshot]] = relationship(back_populates="listing", order_by="ListingSnapshot.seen_at")
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_listing"),)

    @property
    def days_on_market(self) -> int:
        return max(0, (self.last_seen - self.first_seen).days)


class ListingSnapshot(Base):
    __tablename__ = "listing_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"), index=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    price: Mapped[float | None] = mapped_column(Float)
    mileage: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active")
    listing: Mapped[Listing] = relationship(back_populates="snapshots")


class AuctionLot(Base):
    __tablename__ = "auction_lots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(20))   # copart | iaai | manheim | adesa | acv | other
    lot_number: Mapped[str] = mapped_column(String(40))
    vin: Mapped[str | None] = mapped_column(String(17), index=True)
    year: Mapped[int | None] = mapped_column(Integer)
    make: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(60))
    trim: Mapped[str | None] = mapped_column(String(80))
    sale_date: Mapped[date | None] = mapped_column(Date, index=True)
    location: Mapped[str | None] = mapped_column(String(80))
    zip: Mapped[str | None] = mapped_column(String(10))
    title_type: Mapped[str] = mapped_column(String(30), default="salvage")  # clean | salvage | rebuilt | parts_only | cod
    title_state: Mapped[str | None] = mapped_column(String(2))
    loss_type: Mapped[str | None] = mapped_column(String(30))         # collision | flood | hail | theft | vandalism | mechanical | other
    primary_damage: Mapped[str | None] = mapped_column(String(40))
    secondary_damage: Mapped[str | None] = mapped_column(String(40))
    run_drive: Mapped[str] = mapped_column(String(20), default="unknown")  # run_and_drive | starts | stationary | unknown
    keys: Mapped[bool] = mapped_column(Boolean, default=True)
    airbags_deployed: Mapped[bool] = mapped_column(Boolean, default=False)
    odometer: Mapped[int | None] = mapped_column(Integer)
    odometer_brand: Mapped[str] = mapped_column(String(20), default="actual")  # actual | not_actual | exempt | exceeds
    acv: Mapped[float | None] = mapped_column(Float)              # actual cash value claimed by seller
    repair_estimate: Mapped[float | None] = mapped_column(Float)
    current_bid: Mapped[float | None] = mapped_column(Float)
    buy_now: Mapped[float | None] = mapped_column(Float)
    final_price: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="upcoming")  # upcoming | sold | no_sale | on_approval
    seller_name: Mapped[str | None] = mapped_column(String(120))
    photos: Mapped[list] = mapped_column(JSON, default=list)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[float | None] = mapped_column(Float, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    __table_args__ = (UniqueConstraint("source", "lot_number", name="uq_lot"),)


class Deal(Base):
    """A car we bought (or are bidding on). Also feeds the curbstoning counter."""
    __tablename__ = "deals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vin: Mapped[str] = mapped_column(String(17), index=True)
    stage: Mapped[str] = mapped_column(String(20), default="watching")  # watching|bidding|won|repair|listed|sold|lost
    lot_id: Mapped[int | None] = mapped_column(ForeignKey("auction_lots.id"))
    max_bid: Mapped[float | None] = mapped_column(Float)
    purchase_price: Mapped[float | None] = mapped_column(Float)
    purchase_date: Mapped[date | None] = mapped_column(Date)
    buyer_fees: Mapped[float] = mapped_column(Float, default=0)
    transport: Mapped[float] = mapped_column(Float, default=0)
    repair_cost: Mapped[float] = mapped_column(Float, default=0)
    other_costs: Mapped[float] = mapped_column(Float, default=0)
    list_price: Mapped[float | None] = mapped_column(Float)
    sale_price: Mapped[float | None] = mapped_column(Float)
    sale_date: Mapped[date | None] = mapped_column(Date)
    titled_in_my_name: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    photos: Mapped[list] = mapped_column(JSON, default=list)

    @property
    def total_cost(self) -> float:
        return (self.purchase_price or 0) + self.buyer_fees + self.transport + self.repair_cost + self.other_costs

    @property
    def profit(self) -> float | None:
        return None if self.sale_price is None else self.sale_price - self.total_cost


class AlertRule(Base):
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    target: Mapped[str] = mapped_column(String(20), default="auction_lot")  # auction_lot | listing
    criteria: Mapped[dict] = mapped_column(JSON, default=dict)
    channels: Mapped[list] = mapped_column(JSON, default=lambda: ["log"])


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("alert_rules.id"))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(10), default="info")  # info | good | warn
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    rule: Mapped[AlertRule | None] = relationship()
    __table_args__ = (UniqueConstraint("rule_id", "target_type", "target_id", name="uq_alert"),)


class Post(Base):
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    deal_id: Mapped[int | None] = mapped_column(ForeignKey("deals.id"))
    channel: Mapped[str] = mapped_column(String(30))  # facebook_page | instagram | fb_marketplace | craigslist | offerup | autotrader | cars_com | landing
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | scheduled | published | failed | needs_manual
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    external_id: Mapped[str | None] = mapped_column(String(120))
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    deal: Mapped[Deal | None] = relationship()


class RawCapture(Base):
    """Everything the browser extension sees, stored verbatim. Parsers turn it into
    lots/listings; when a site changes its JSON we re-parse history from here."""
    __tablename__ = "raw_captures"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(30), index=True)   # copart | iaai | manheim | fb | craigslist | jsonld | ...
    kind: Mapped[str] = mapped_column(String(20))                  # xhr | jsonld | dom
    url: Mapped[str] = mapped_column(String(1000))
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    parsed: Mapped[int] = mapped_column(Integer, default=0)        # rows produced
    error: Mapped[str | None] = mapped_column(Text)


class LeadPost(Base):
    """A public post where someone is LOOKING for a car (FB group, Marketplace, Craigslist wanted...)."""
    __tablename__ = "lead_posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(30))
    url: Mapped[str] = mapped_column(String(1000))
    author: Mapped[str | None] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    intent: Mapped[str] = mapped_column(String(20), default="unknown")   # buyer | seller | other | unknown
    wants: Mapped[dict] = mapped_column(JSON, default=dict)               # {make, model, year_min, budget_max, body}
    matches: Mapped[list] = mapped_column(JSON, default=list)             # [{deal_id, vin, title, price, score}]
    reply_draft: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="new")       # new | replied | skipped
    __table_args__ = (UniqueConstraint("platform", "url", name="uq_lead"),)
