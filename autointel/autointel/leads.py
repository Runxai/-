"""Buyer-lead finder: posts where people are LOOKING for a car → match to our inventory
→ drafted reply. The extension inserts the reply into the comment box; you press Enter."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm
from .models import Deal, LeadPost, Vehicle

BUY_PATTERNS = [r"\blooking for\b", r"\biso\b", r"\bin search of\b", r"\bneed (?:a|an) (?:car|truck|suv)", r"\bwant to buy\b",
                r"\bwtb\b", r"\bшукаю\b", r"\bищу\b", r"\bпотрібн\w* (?:авто|машин)", r"\bнужн\w* (?:авто|машин)",
                r"\bbudget\b", r"\bбюджет\b", r"\bany recommendations\b"]
MAKES = ["TOYOTA", "HONDA", "LEXUS", "NISSAN", "FORD", "CHEVROLET", "CHEVY", "JEEP", "DODGE", "RAM", "HYUNDAI", "KIA", "SUBARU",
         "MAZDA", "TESLA", "BMW", "MERCEDES", "AUDI", "VOLKSWAGEN", "VW", "ACURA", "INFINITI", "GMC", "BUICK", "CADILLAC", "VOLVO"]
BODY = {"suv": "SUV", "truck": "TRUCK", "pickup": "TRUCK", "sedan": "SEDAN", "minivan": "MINIVAN", "van": "VAN", "кросовер": "SUV",
        "позашляховик": "SUV", "седан": "SEDAN"}

WANTS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["intent", "make", "model", "body", "year_min", "budget_max"],
    "properties": {"intent": {"type": "string", "enum": ["buyer", "seller", "other"]},
                   "make": {"type": ["string", "null"]}, "model": {"type": ["string", "null"]},
                   "body": {"type": ["string", "null"]}, "year_min": {"type": ["integer", "null"]},
                   "budget_max": {"type": ["number", "null"]}},
}


def classify(text: str) -> tuple[str, dict]:
    r = llm.ask("triage_comment", "Classify this social-media post about cars. intent=buyer if the author wants to BUY. "
                "Extract what they want; unknown → null.\n\n" + text[:3000], schema=WANTS_SCHEMA)
    if r:
        intent = r.pop("intent")
        return intent, {k: v for k, v in r.items() if v}
    t = text.lower()
    intent = "buyer" if any(re.search(p, t) for p in BUY_PATTERNS) else "other"
    wants: dict = {}
    up = text.upper()
    for mk in MAKES:
        if re.search(rf"\b{mk}\b", up):
            wants["make"] = {"CHEVY": "CHEVROLET", "VW": "VOLKSWAGEN", "MERCEDES": "MERCEDES-BENZ"}.get(mk, mk)
            break
    for k, v in BODY.items():
        if k in t:
            wants["body"] = v
            break
    b = re.search(r"(?:under|below|up to|max|до|budget[: ]*)\s*\$?\s*(\d{1,3}(?:[,.]\d{3})|\d{1,2}\s*k)\b", t)
    if b:
        raw = b[1].replace(",", "").replace(".", "").replace(" ", "")
        wants["budget_max"] = float(raw[:-1]) * 1000 if raw.endswith("k") else float(raw)
    y = re.search(r"\b(20[0-2]\d)\s*(?:\+|or newer|and up|і новіше)", t)
    if y:
        wants["year_min"] = int(y[1])
    return intent, wants


def match(s: Session, wants: dict) -> list[dict]:
    out = []
    for d in s.scalars(select(Deal).where(Deal.stage == "listed")):
        v = s.get(Vehicle, d.vin)
        score = 0.0
        if wants.get("make") and v and v.make == wants["make"]:
            score += 0.5
        if wants.get("model") and v and v.model and wants["model"].upper() in v.model:
            score += 0.3
        if wants.get("body") and v and v.body and wants["body"].lower() in v.body.lower():
            score += 0.2
        if wants.get("budget_max") and d.list_price:
            if d.list_price <= wants["budget_max"]:
                score += 0.3
            elif d.list_price > wants["budget_max"] * 1.1:
                score -= 0.5
        if wants.get("year_min") and v and v.year and v.year < wants["year_min"]:
            score -= 0.5
        if score > 0.2:
            out.append({"deal_id": d.id, "vin": d.vin, "title": v.ymm if v else d.vin, "price": d.list_price, "score": round(score, 2)})
    return sorted(out, key=lambda x: -x["score"])[:3]


def draft_reply(wants: dict, matches: list[dict], landing_base: str = "") -> str | None:
    if not matches:
        return None
    m = matches[0]
    link = f" {landing_base.rstrip('/')}/{m['vin']}/" if landing_base else ""
    base = f"Hi! I have a {m['title']} for ${m['price']:,.0f} that fits what you're looking for. Happy to send photos and the VIN report.{link}"
    txt = llm.ask("buyer_reply", "Rewrite as a short, friendly, non-pushy comment reply (max 2 sentences, no hashtags, "
                  f"keep price and link exactly). Buyer wants: {wants}.\n\n{base}")
    return txt or base


def ingest_post(s: Session, platform: str, url: str, text: str, author: str | None, landing_base: str = "") -> LeadPost:
    lp = s.scalar(select(LeadPost).where(LeadPost.platform == platform, LeadPost.url == url))
    if lp:
        return lp
    intent, wants = classify(text)
    lp = LeadPost(platform=platform, url=url, text=text[:5000], author=author, intent=intent, wants=wants)
    if intent == "buyer":
        lp.matches = match(s, wants)
        lp.reply_draft = draft_reply(wants, lp.matches, landing_base)
    s.add(lp)
    s.flush()
    return lp
