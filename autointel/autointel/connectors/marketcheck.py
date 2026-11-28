"""MarketCheck API (paid, has free tier) — active/expired dealer listings across
~most US dealer sites + per-VIN listing history. Best legal way to get market-wide
comps and "where did this car show up later and for how much".
Docs: https://apidocs.marketcheck.com  (verify endpoint names for your plan)."""
from __future__ import annotations

from typing import Iterable

from .. import config
from .base import ListingSource

BASE = "https://mc-api.marketcheck.com/v2"


class MarketCheck(ListingSource):
    name = "marketcheck"

    def __init__(self, api_key: str | None = None):
        super().__init__()
        self.key = api_key or config.env("MARKETCHECK_API_KEY")
        if not self.key:
            raise RuntimeError("MARKETCHECK_API_KEY is not set")

    @staticmethod
    def _map(x: dict) -> dict:
        b = x.get("build") or {}
        d = x.get("dealer") or {}
        return {
            "source": "marketcheck", "external_id": x.get("id"), "vin": x.get("vin"),
            "year": b.get("year"), "make": (b.get("make") or "").upper(), "model": (b.get("model") or "").upper(),
            "trim": b.get("trim"), "price": x.get("price"), "mileage": x.get("miles"),
            "seller_type": "dealer" if d else "private", "seller_name": d.get("name"),
            "zip": d.get("zip"), "url": x.get("vdp_url"),
            "photos": (x.get("media") or {}).get("photo_links", [])[:20],
            "first_seen_at": x.get("first_seen_at_date"), "last_seen_at": x.get("last_seen_at_date"),
            "dom": x.get("dom"),
        }

    def search(self, zip: str | None = None, radius: int = 100, rows: int = 50, start: int = 0, **criteria) -> Iterable[dict]:
        params = {"api_key": self.key, "zip": zip or config.REGION_ZIP, "radius": radius,
                  "rows": rows, "start": start, "car_type": "used", **criteria}
        for x in self.get_json(f"{BASE}/search/car/active", params=params).get("listings", []):
            yield self._map(x)

    def vin_history(self, vin: str) -> list[dict]:
        """Every listing of this VIN MarketCheck has seen — price, miles, dealer, dates."""
        data = self.get_json(f"{BASE}/history/car/{vin}", params={"api_key": self.key})
        return [self._map(x) for x in (data if isinstance(data, list) else data.get("listings", []))]
