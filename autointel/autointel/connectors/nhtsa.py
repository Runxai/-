"""NHTSA public APIs — free, no key. vPIC decode, recalls, complaints."""
from __future__ import annotations

from .base import Connector

VPIC = "https://vpic.nhtsa.dot.gov/api/vehicles"
RECALLS = "https://api.nhtsa.gov/recalls/recallsByVehicle"
COMPLAINTS = "https://api.nhtsa.gov/complaints/complaintsByVehicle"


class NHTSA(Connector):
    name = "nhtsa"
    min_interval_s = 0.5

    def decode(self, vin: str) -> dict:
        data = self.get_json(f"{VPIC}/DecodeVinValues/{vin}", params={"format": "json"})
        r = (data.get("Results") or [{}])[0]
        return {
            "year": int(r["ModelYear"]) if r.get("ModelYear", "").isdigit() else None,
            "make": (r.get("Make") or "").upper() or None,
            "model": (r.get("Model") or "").upper() or None,
            "trim": r.get("Trim") or r.get("Series") or None,
            "body": r.get("BodyClass") or None,
            "engine": " ".join(x for x in (r.get("DisplacementL") and f"{float(r['DisplacementL']):.1f}L",
                                           r.get("EngineCylinders") and f"{r['EngineCylinders']}cyl",
                                           r.get("EngineModel")) if x) or None,
            "drivetrain": r.get("DriveType") or None,
            "fuel": r.get("FuelTypePrimary") or None,
            "plant_country": r.get("PlantCountry") or None,
            "error_code": r.get("ErrorCode"),
            "raw": {k: v for k, v in r.items() if v},
        }

    def recalls(self, make: str, model: str, year: int) -> list[dict]:
        data = self.get_json(RECALLS, params={"make": make, "model": model, "modelYear": year})
        return data.get("results", [])

    def complaints(self, make: str, model: str, year: int) -> list[dict]:
        data = self.get_json(COMPLAINTS, params={"make": make, "model": model, "modelYear": year})
        return data.get("results", [])
