"""Auction connectors.

Copart / IAA do not offer a public API to members. Supported legal paths:
  1. CSV import — export search results / watchlist / "sales history" from the
     member portal while logged in with the account you are authorised to use,
     then `autointel import-lots file.csv --source copart`.
  2. Licensed data resellers / auction-data APIs (paid) — plug into `ApiFeed`.
  3. Manheim / ADESA (OPENLANE) / ACV — official dealer APIs; the partner dealer
     requests developer access and gives you an API key scoped to *their* account.
We deliberately do NOT ship credential-stuffing headless scrapers for member
portals: it breaks their Terms, risks the partner dealer's account ban, and
anti-bot evasion is off-limits for this project. See docs/LEGAL_COMPLIANCE.md.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from typing import Iterable

from .base import AuctionSource

# Column aliases seen across Copart / IAA / generic exports (case-insensitive).
ALIASES = {
    "lot_number": ["lot", "lot number", "lot #", "lot_number", "stock #", "stock number", "item#"],
    "vin": ["vin", "vin number"],
    "year": ["year", "model year"],
    "make": ["make"],
    "model": ["model", "model group", "model detail"],
    "trim": ["trim", "series"],
    "sale_date": ["sale date", "auction date", "sale_date", "sale date m/d/cy"],
    "location": ["location", "yard name", "branch", "selling branch", "yard"],
    "zip": ["zip", "location zip", "zip code"],
    "title_type": ["title", "title type", "sale title type", "doc type", "title/sale doc"],
    "title_state": ["title state", "sale title state", "doc state"],
    "loss_type": ["loss type", "loss"],
    "primary_damage": ["damage", "primary damage", "damage description"],
    "secondary_damage": ["secondary damage"],
    "run_drive": ["run and drive", "highlights", "start code", "run & drive", "condition"],
    "keys": ["keys", "has keys", "key"],
    "airbags_deployed": ["airbags", "airbags deployed"],
    "odometer": ["odometer", "odometer reading", "miles"],
    "odometer_brand": ["odometer brand", "odometer status", "odometer type"],
    "acv": ["acv", "est. retail value", "actual cash value", "retail value", "est retail value"],
    "repair_estimate": ["repair cost", "repair estimate", "est. repair cost"],
    "current_bid": ["current bid", "high bid", "bid"],
    "buy_now": ["buy it now", "buy now", "buy it now price"],
    "final_price": ["sale price", "final bid", "sold price", "hammer price"],
    "seller_name": ["seller", "seller name"],
}


def _num(v) -> float | None:
    if v in (None, ""):
        return None
    s = re.sub(r"[^0-9.]", "", str(v))
    return float(s) if s else None


def _norm_title(v: str) -> str:
    s = (v or "").lower()
    if any(k in s for k in ("parts only", "non-repairable", "nonrepairable", "junk")):
        return "parts_only"
    if "destruction" in s or "cod" == s.strip():
        return "cod"
    if "rebuil" in s or "reconstruct" in s:
        return "rebuilt"
    if "salvage" in s or "sv" in s.split() or "certificate of title-salvage" in s:
        return "salvage"
    if "clean" in s or "clear" in s or s.strip() in ("ct", "certificate of title", "title"):
        return "clean"
    return "salvage" if s else "salvage"


def _norm_run(v: str) -> str:
    s = (v or "").lower()
    if "run" in s and "drive" in s:
        return "run_and_drive"
    if "start" in s or "engine start" in s:
        return "starts"
    if "stationary" in s or "does not start" in s or "won't start" in s:
        return "stationary"
    return "unknown"


def _norm_odo_brand(v: str) -> str:
    s = (v or "").lower()
    if "not actual" in s or "tmu" in s or "true mileage unknown" in s:
        return "not_actual"
    if "exempt" in s:
        return "exempt"
    if "exceed" in s:
        return "exceeds"
    return "actual"


def _norm_damage(v: str) -> str | None:
    if not v:
        return None
    return re.sub(r"[^a-z]+", "_", v.lower()).strip("_")


def _date(v):
    if not v:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y%m%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(str(v).strip()[:10], fmt).date()
        except ValueError:
            continue
    return None


class CSVAuctionImport(AuctionSource):
    name = "csv"

    def __init__(self, source: str = "copart"):
        super().__init__()
        self.source = source

    def lots(self, text: str = "", **_) -> Iterable[dict]:
        reader = csv.DictReader(io.StringIO(text))
        header = {h.lower().strip(): h for h in (reader.fieldnames or [])}
        colmap = {field: header[a] for field, aliases in ALIASES.items() for a in aliases if a in header}
        for row in reader:
            g = lambda f: row.get(colmap[f]) if f in colmap else None  # noqa: E731
            lot = g("lot_number")
            if not lot:
                continue
            yield {
                "source": self.source, "lot_number": str(lot).strip(),
                "vin": (g("vin") or "").strip().upper() or None,
                "year": int(_num(g("year"))) if _num(g("year")) else None,
                "make": (g("make") or "").upper().strip() or None,
                "model": (g("model") or "").upper().strip() or None,
                "trim": g("trim"), "sale_date": _date(g("sale_date")),
                "location": g("location"), "zip": g("zip"),
                "title_type": _norm_title(g("title_type")), "title_state": (g("title_state") or "")[:2].upper() or None,
                "loss_type": _norm_damage(g("loss_type")),
                "primary_damage": _norm_damage(g("primary_damage")),
                "secondary_damage": _norm_damage(g("secondary_damage")),
                "run_drive": _norm_run(g("run_drive")),
                "keys": str(g("keys") or "yes").lower() in ("yes", "y", "true", "1", "present"),
                "airbags_deployed": str(g("airbags_deployed") or "").lower() in ("yes", "y", "true", "1", "deployed"),
                "odometer": int(_num(g("odometer"))) if _num(g("odometer")) else None,
                "odometer_brand": _norm_odo_brand(g("odometer_brand")),
                "acv": _num(g("acv")), "repair_estimate": _num(g("repair_estimate")),
                "current_bid": _num(g("current_bid")), "buy_now": _num(g("buy_now")),
                "final_price": _num(g("final_price")), "seller_name": g("seller_name"),
                "status": "sold" if _num(g("final_price")) else "upcoming",
                "raw": dict(row),
            }


class ApiFeed(AuctionSource):
    """Template for a licensed auction-data API or the partner dealer's Manheim API key."""
    name = "api_feed"

    def __init__(self, base_url: str, api_key: str, source: str):
        super().__init__()
        self.base_url, self.key, self.source = base_url.rstrip("/"), api_key, source

    def lots(self, **criteria) -> Iterable[dict]:  # pragma: no cover - depends on vendor
        data = self.get_json(f"{self.base_url}/lots", params=criteria, headers={"Authorization": f"Bearer {self.key}"})
        for x in data.get("items", []):
            yield {"source": self.source, **x}
