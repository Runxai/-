from __future__ import annotations

from .. import config


def auction_fee(source: str, price: float) -> float:
    """Buyer fee for a hammer price according to rules.yaml (approx tables)."""
    tables = config.rules()["auction_fees"]
    t = tables.get(source, tables["default"])
    fee = 0.0
    for upper, val in t["tiers"]:
        if price <= upper:
            fee = val * price if val < 1 else val
            break
    return round(fee + sum(t.get("fixed", {}).values()), 2)


def transport_cost(distance_mi: float | None) -> float:
    r = config.rules()
    d = distance_mi if distance_mi is not None else 200
    return round(max(r["transport_min"], d * r["transport_per_mile"]), 2)
