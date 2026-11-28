"""Guardrails for buying/selling without a dealer license.

Illinois (625 ILCS 5/5-102): engaging in the business of selling vehicles —
selling 5+ vehicles within 12 months — requires a dealer license. Most states have
a similar 'curbstoning' threshold. This module counts YOUR sales and blocks/warns.
Not legal advice — confirm with an Illinois attorney / SOS dealer licensing.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Deal


def status(s: Session, today: date | None = None) -> dict:
    today = today or date.today()
    c = config.rules()["compliance"]
    since = today - timedelta(days=365)
    sold = list(s.scalars(select(Deal).where(Deal.sale_date.is_not(None), Deal.sale_date >= since)))
    n = len(sold)
    limit = c["max_sales_per_12mo_without_license"]
    issues = []
    if c.get("require_title_in_my_name"):
        for d in s.scalars(select(Deal).where(Deal.stage.in_(["listed", "sold"]))):
            if not d.titled_in_my_name:
                issues.append(f"VIN {d.vin}: тайтл не оформлений на вас — перепродаж на відкритому тайтлі (title jumping) незаконний")
    next_free = min((d.sale_date for d in sold), default=None)
    return {
        "state": c["state"], "sales_last_12mo": n, "limit": limit, "remaining": max(0, limit - n),
        "level": "bad" if n >= limit else "warn" if n >= c["warn_at"] else "good",
        "next_slot_frees_on": str(next_free + timedelta(days=365)) if next_free and n >= limit else None,
        "issues": issues,
        "advice": ("Ліміт вичерпано — продаж ще одного авто без ліцензії може вважатися нелегальною дилерською діяльністю. "
                   "Варіанти: оформити ліцензію, або продавати через партнера-дилера (consignment)."
                   if n >= limit else "У межах ліміту приватних продажів."),
    }


def can_list_another(s: Session) -> bool:
    return status(s)["remaining"] > 0
