"""VinAudit — an approved NMVTIS data provider. NMVTIS is the federal title
database (brands: salvage/junk/flood/rebuilt, odometer at title events,
insurer total-loss reports). Costs a fraction of a Carfax report.
Docs: https://www.vinaudit.com/vehicle-history-api (verify params for your account)."""
from __future__ import annotations

from datetime import date

from .. import config
from .base import Connector


class VinAudit(Connector):
    name = "nmvtis"

    def __init__(self, api_key: str | None = None):
        super().__init__()
        self.key = api_key or config.env("VINAUDIT_API_KEY")
        if not self.key:
            raise RuntimeError("VINAUDIT_API_KEY is not set")

    def report(self, vin: str) -> dict:
        return self.get_json("https://api.vinaudit.com/v2/pullreport",
                             params={"key": self.key, "vin": vin, "format": "json", "mode": "prod"})

    @staticmethod
    def to_events(vin: str, rep: dict) -> list[dict]:
        """Convert a report into HistoryEvent dicts (shape depends on account; adapt as needed)."""
        out: list[dict] = []
        for t in rep.get("titles", []):
            out.append({"vin": vin, "date": t.get("date") or str(date.today()), "type": "title",
                        "odometer": _int(t.get("meter")), "state": t.get("state"), "source": "nmvtis",
                        "source_ref": t.get("vin_number") or t.get("id"), "confidence": 0.95,
                        "detail": {"brand": t.get("brand"), "raw": t}})
        for j in rep.get("jsi", []) + rep.get("salvage", []):
            out.append({"vin": vin, "date": j.get("date") or str(date.today()), "type": "insurance_loss",
                        "state": j.get("state"), "source": "nmvtis", "source_ref": j.get("record_id"),
                        "confidence": 0.95, "detail": {"disposition": j.get("disposition"), "raw": j}})
        for b in rep.get("brands", []):
            out.append({"vin": vin, "date": b.get("date") or str(date.today()), "type": "title",
                        "state": b.get("state"), "source": "nmvtis", "source_ref": b.get("code"),
                        "confidence": 0.95, "detail": {"brand": b.get("name"), "raw": b}})
        return out


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None
