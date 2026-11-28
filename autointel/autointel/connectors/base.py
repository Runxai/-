from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Iterable

import httpx

USER_AGENT = "AutoIntel/0.1 (+self-hosted market research tool)"


class Connector(ABC):
    """Base class. Connectors must:
    - use official APIs, licensed feeds or user-exported files where available;
    - respect rate limits and the source's Terms of Service;
    - never bypass CAPTCHAs, paywalls or anti-bot protections.
    """
    name: str = "base"
    min_interval_s: float = 1.0

    def __init__(self) -> None:
        self._last = 0.0
        self.http = httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT})

    def _throttle(self) -> None:
        wait = self.min_interval_s - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()

    def get_json(self, url: str, **kw) -> dict:
        self._throttle()
        r = self.http.get(url, **kw)
        r.raise_for_status()
        return r.json()


class ListingSource(Connector):
    @abstractmethod
    def search(self, **criteria) -> Iterable[dict]:
        """Yield listing dicts: source, external_id, vin, year, make, model, trim, price, mileage,
        seller_type, seller_name, zip, url, photos, title_status."""


class AuctionSource(Connector):
    @abstractmethod
    def lots(self, **criteria) -> Iterable[dict]:
        """Yield lot dicts matching AuctionLot columns."""
