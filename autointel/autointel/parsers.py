"""Parsers for raw captures coming from the browser extension.

Copart / IAA pages load data from internal JSON endpoints; the extension records
those responses as the user browses (the user's own logged-in session). Field
names below are tolerant alias lists — after the first real capture, check
/raw in the dashboard and extend the aliases if something isn't mapped.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable

from .connectors.auctions import _norm_damage, _norm_odo_brand, _norm_run, _norm_title, _num


def _first(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, "", []):
            return d[k]
    return default


def _walk(obj: Any) -> Iterable[dict]:
    """Yield every dict nested anywhere in a JSON payload."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def _ts(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and v > 10**11:
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date()
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).date()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v))
    if m:
        return datetime(int(m[1]), int(m[2]), int(m[3])).date()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v))
    return datetime(int(m[3]), int(m[1]), int(m[2])).date() if m else None


def _vin(v) -> str | None:
    v = re.sub(r"[^A-Z0-9*]", "", str(v or "").upper())
    return v if len(v) == 17 and "*" not in v else None   # masked VINs are dropped


# ── Copart ──────────────────────────────────────────────────────────────────
COPART_LOT_KEYS = ("ln", "lotNumberStr", "lot_number", "lotNumber")


def copart(payload: dict) -> list[dict]:
    out = []
    for d in _walk(payload):
        lot = _first(d, *COPART_LOT_KEYS)
        if not lot or not _first(d, "mkn", "make", "lm", "lcy"):
            continue
        out.append({
            "source": "copart", "lot_number": str(lot),
            "vin": _vin(_first(d, "fv", "vin", "vinNumber")),
            "year": int(_num(_first(d, "lcy", "year")) or 0) or None,
            "make": str(_first(d, "mkn", "make", default="")).upper() or None,
            "model": str(_first(d, "lm", "lmg", "model", default="")).upper() or None,
            "trim": _first(d, "ltd", "trim", "series"),
            "sale_date": _ts(_first(d, "ad", "auctionDate", "saleDate")),
            "location": _first(d, "yn", "yardName", "syn"),
            "zip": str(_first(d, "pc", "yardZip", "zip", default="")) or None,
            "title_type": _norm_title(str(_first(d, "td", "tgd", "titleDesc", "titleGroupDescription", default=""))),
            "title_state": str(_first(d, "ts", "titleState", default=""))[:2].upper() or None,
            "primary_damage": _norm_damage(_first(d, "dd", "damageDesc", "primaryDamage")),
            "secondary_damage": _norm_damage(_first(d, "sdd", "secondaryDamage")),
            "run_drive": _norm_run(str(_first(d, "lcd", "lotCond", "highlights", "runAndDrive", default=""))),
            "keys": str(_first(d, "hk", "keys", "hasKeys", default="YES")).upper() in ("YES", "Y", "TRUE", "1"),
            "odometer": int(_num(_first(d, "orr", "odometer")) or 0) or None,
            "odometer_brand": _norm_odo_brand(str(_first(d, "ord", "odometerBrand", default=""))),
            "acv": _num(_first(d, "la", "acv", "estRetailValue")),
            "repair_estimate": _num(_first(d, "rc", "repairCost")),
            "current_bid": _num(_first(d, "hb", "currentBid", "highBid")),
            "buy_now": _num(_first(d, "bnp", "buyNowPrice")),
            "photos": [p for p in [_first(d, "tims", "thumbnail")] if p],
            "status": "upcoming", "raw": d,
        })
    return out


# ── IAA ─────────────────────────────────────────────────────────────────────
def iaai(payload: dict) -> list[dict]:
    out = []
    for d in _walk(payload):
        stock = _first(d, "stockNumber", "StockNumber", "stock_number", "itemId", "ItemID")
        if not stock or not _first(d, "make", "Make", "model", "Model"):
            continue
        out.append({
            "source": "iaai", "lot_number": str(stock),
            "vin": _vin(_first(d, "vin", "VIN", "vinNumber")),
            "year": int(_num(_first(d, "year", "Year", "modelYear")) or 0) or None,
            "make": str(_first(d, "make", "Make", default="")).upper() or None,
            "model": str(_first(d, "model", "Model", default="")).upper() or None,
            "trim": _first(d, "series", "Series", "trim"),
            "sale_date": _ts(_first(d, "auctionDate", "AuctionDate", "saleDate")),
            "location": _first(d, "branchName", "BranchName", "branch"),
            "title_type": _norm_title(str(_first(d, "titleSaleDoc", "saleDocument", "SaleDocument", "titleType", default=""))),
            "loss_type": _norm_damage(_first(d, "lossType", "LossType")),
            "primary_damage": _norm_damage(_first(d, "primaryDamage", "PrimaryDamage")),
            "secondary_damage": _norm_damage(_first(d, "secondaryDamage", "SecondaryDamage")),
            "run_drive": _norm_run(str(_first(d, "startCode", "StartCode", "runAndDrive", default=""))),
            "keys": str(_first(d, "key", "keys", "Keys", default="Present")).lower() in ("present", "yes", "true", "1"),
            "airbags_deployed": "deploy" in str(_first(d, "airbags", "Airbags", default="")).lower(),
            "odometer": int(_num(_first(d, "odometer", "Odometer", "miles")) or 0) or None,
            "odometer_brand": _norm_odo_brand(str(_first(d, "odometerBrand", "OdometerBrand", default=""))),
            "acv": _num(_first(d, "acv", "ACV", "actualCashValue")),
            "current_bid": _num(_first(d, "currentBid", "CurrentBid", "highBid")),
            "buy_now": _num(_first(d, "buyNowPrice", "BuyNowPrice")),
            "seller_name": _first(d, "seller", "Seller"),
            "status": "upcoming", "raw": d,
        })
    return out


# ── schema.org Vehicle (dealer sites, CarGurus, Cars.com, Autotrader...) ────
def jsonld(payload: dict, url: str) -> list[dict]:
    out = []
    for d in _walk(payload):
        t = d.get("@type")
        types = t if isinstance(t, list) else [t]
        if not any(x in ("Car", "Vehicle", "Product", "Motorcycle") for x in types if x):
            continue
        vin = _vin(_first(d, "vehicleIdentificationNumber", "vin", "sku"))
        offer = d.get("offers") or {}
        if isinstance(offer, list):
            offer = offer[0] if offer else {}
        price = _num(offer.get("price") if isinstance(offer, dict) else None)
        if not (vin or price):
            continue
        brand = d.get("brand") or d.get("manufacturer") or {}
        mileage = d.get("mileageFromOdometer") or {}
        seller = (offer.get("seller") or {}) if isinstance(offer, dict) else {}
        out.append({
            "source": _domain(url), "external_id": vin or url, "vin": vin, "url": url, "title": d.get("name"),
            "year": int(_num(_first(d, "modelDate", "vehicleModelDate", "productionDate")) or 0) or None,
            "make": str(brand.get("name") if isinstance(brand, dict) else brand or "").upper() or None,
            "model": str(_first(d, "model", default="") if not isinstance(d.get("model"), dict) else d["model"].get("name", "")).upper() or None,
            "trim": d.get("vehicleConfiguration"), "price": price,
            "mileage": int(_num(mileage.get("value") if isinstance(mileage, dict) else mileage) or 0) or None,
            "seller_type": "dealer" if seller.get("@type") in ("AutoDealer", "Organization", "AutomotiveBusiness") else "dealer",
            "seller_name": seller.get("name"),
            "photos": [i if isinstance(i, str) else i.get("url") for i in (d.get("image") if isinstance(d.get("image"), list) else [d.get("image")]) if i][:20],
        })
    return out


# ── Marketplace-style pages (FB, Craigslist, OfferUp) — extension sends DOM extract
def dom_listing(payload: dict, url: str) -> list[dict]:
    """payload: {platform, title, price_text, description, mileage_text, location, seller, photos, external_id}"""
    title = payload.get("title") or ""
    m = re.match(r"\s*((?:19|20)\d{2})\s+([A-Za-z\-]+)\s+(.+)", title)
    text = f"{title}\n{payload.get('description', '')}\n{payload.get('mileage_text', '')}"
    miles = re.search(r"([\d,.]+)\s*(k)?\s*(?:mi|miles)\b", text, re.I)
    mileage = None
    if miles:
        mileage = int(float(miles[1].replace(",", "")) * (1000 if miles[2] else 1))
    title_status = "rebuilt" if re.search(r"rebuil|reconstruct", text, re.I) else "salvage" if re.search(r"salvage", text, re.I) else "clean"
    vinm = re.search(r"\b([A-HJ-NPR-Z0-9]{17})\b", text.upper())
    return [{
        "source": payload.get("platform") or _domain(url), "external_id": payload.get("external_id") or url, "url": url,
        "title": title, "vin": vinm[1] if vinm else None,
        "year": int(m[1]) if m else None, "make": m[2].upper() if m else None,
        "model": m[3].split()[0].upper() if m else None, "price": _num(payload.get("price_text")),
        "mileage": mileage, "seller_type": "private", "seller_name": payload.get("seller"),
        "zip": payload.get("zip"), "title_status": title_status, "photos": payload.get("photos", [])[:20],
    }] if title else []


def _domain(url: str) -> str:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    return (m[1] if m else "web")[:40]


PARSERS = {"copart": copart, "iaai": iaai}
