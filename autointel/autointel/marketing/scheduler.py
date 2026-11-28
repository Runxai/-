"""Remarketing planner: which listings to refresh, re-price or cross-post today."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import Deal, Post
from . import copy as copygen

DEFAULT_CHANNELS = ["facebook_page", "instagram", "fb_marketplace", "craigslist", "offerup"]


def car_from_deal(s: Session, d: Deal) -> dict:
    from ..models import Vehicle
    v = s.get(Vehicle, d.vin)
    title = "rebuilt" if d.notes and "rebuilt" in d.notes.lower() else "clean"
    return {"vin": d.vin, "year": v.year if v else None, "make": v.make if v else "", "model": v.model if v else "",
            "trim": v.trim if v else None, "engine": v.engine if v else None, "drivetrain": v.drivetrain if v else None,
            "price": d.list_price, "mileage": None, "title_status": title, "photos": d.photos or [], "highlights": []}


def plan_for_deal(s: Session, d: Deal, channels: list[str] | None = None, start: datetime | None = None) -> list[Post]:
    hours = config.rules()["marketing"]["best_post_hours_local"]
    start = start or datetime.now().replace(minute=0, second=0, microsecond=0)
    car = car_from_deal(s, d)
    posts = []
    for i, ch in enumerate(channels or DEFAULT_CHANNELS):
        when = start.replace(hour=hours[i % len(hours)]) + timedelta(days=i // len(hours))
        if when < start:
            when += timedelta(days=1)
        content = copygen.generate(car, ch) | {"photos": car["photos"], "price": car["price"]}
        p = Post(deal_id=d.id, channel=ch, status="draft", scheduled_at=when, content=content)
        s.add(p)
        posts.append(p)
    s.flush()
    return posts


def todo(s: Session, now: datetime | None = None) -> list[dict]:
    """Daily action list for listed cars."""
    now = now or datetime.utcnow()
    m = config.rules()["marketing"]
    out = []
    for d in s.scalars(select(Deal).where(Deal.stage == "listed")):
        posts = list(s.scalars(select(Post).where(Post.deal_id == d.id)))
        published = [p for p in posts if p.published_at or p.status == "needs_manual"]
        first = min((p.published_at or p.scheduled_at or now for p in published), default=None)
        age = (now - first).days if first else 0
        if not posts:
            out.append({"deal_id": d.id, "vin": d.vin, "action": "create_posts", "why": "Авто ще ніде не виставлене"})
            continue
        missing = set(DEFAULT_CHANNELS) - {p.channel for p in posts}
        if missing:
            out.append({"deal_id": d.id, "vin": d.vin, "action": "cross_post", "why": f"Ще не виставлено на: {', '.join(sorted(missing))}"})
        if age >= m["price_drop_after_days"]:
            new = round((d.list_price or 0) * (1 - m["price_drop_pct"]) / 100) * 100 - 100
            out.append({"deal_id": d.id, "vin": d.vin, "action": "price_drop",
                        "why": f"{age} днів у продажу → знизити до ${new:,.0f} і оновити оголошення"})
        elif age >= m["refresh_after_days"]:
            out.append({"deal_id": d.id, "vin": d.vin, "action": "refresh",
                        "why": f"{age} днів: нове головне фото + оновити текст + Renew на Marketplace/Craigslist"})
    return out
