"""Deal economics: what's the maximum I can bid and still hit my margin?

    resale_value  = retail_clean × title_factor(exit_title)
    costs(bid)    = auction_fee(bid) + broker + transport + repair×(1+buffer)
                    + recon + title/registration + rebuilt inspection + holding
    profit(bid)   = resale_value − bid − costs(bid)
    max_bid       = largest bid with profit ≥ max(min_profit, margin × total_cost)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .. import config
from ..models import AuctionLot
from .fees import auction_fee, transport_cost


@dataclass
class DealMath:
    retail_clean: float | None
    exit_title: str
    resale_value: float | None
    repair_with_buffer: float
    fixed_costs: float
    max_bid: float | None
    profit_at_current_bid: float | None
    roi_at_current_bid: float | None
    breakdown: dict

    def to_dict(self) -> dict:
        return asdict(self)


def exit_title_for(lot_title: str) -> str:
    # salvage we repair → rebuilt; clean stays clean; parts-only can't be retitled
    return {"salvage": "rebuilt", "clean": "clean", "rebuilt": "rebuilt"}.get(lot_title, lot_title)


def estimate_repair(lot: AuctionLot) -> float:
    if lot.repair_estimate:
        # insurer repair estimates use new OEM parts + body-shop labour; DIY/used parts often 40-60% of that
        return lot.repair_estimate * 0.55
    base = {"minor_dent_scratches": 600, "front_end": 3500, "rear_end": 2500, "side": 2800, "hail": 1800,
            "vandalism": 1200, "normal_wear": 300, "mechanical": 2500, "electrical": 2000, "suspension": 1500,
            "undercarriage": 3000, "all_over": 7000, "top_roof": 4000, "water_flood": 6000, "burn": 8000,
            "frame_damage": 6000, "rollover": 8000, "biohazard": 1500}
    r = base.get(lot.primary_damage or "", 2500) + 0.5 * base.get(lot.secondary_damage or "", 0)
    if lot.airbags_deployed:
        r += 1800
    if lot.run_drive == "stationary":
        r += 1200
    if not lot.keys:
        r += 350
    return float(r)


def compute(lot: AuctionLot, retail_clean: float | None, distance_mi: float | None = None,
            days_to_sell: int | None = None) -> DealMath:
    r = config.rules()
    exit_title = exit_title_for(lot.title_type)
    factor = r["title_value_factor"].get(exit_title, 0.5)
    resale = retail_clean * factor if retail_clean else None
    repair = estimate_repair(lot) * (1 + r["risk_buffer_pct"])
    days = days_to_sell or r["default_days_to_sell"]
    fixed = {
        "broker": r["broker_fee"],
        "transport": transport_cost(distance_mi),
        "recon": r["recon_default"],
        "title_registration": r["title_registration"],
        "rebuilt_inspection": r["rebuilt_inspection"] if exit_title == "rebuilt" and lot.title_type == "salvage" else 0,
        "rebuild_partner": r.get("rebuild_partner_fee", 0)
        if exit_title == "rebuilt" and lot.title_type == "salvage" and r.get("rebuild_via_partner") else 0,
        "holding": r["holding_cost_per_day"] * days,
    }
    fixed_total = sum(fixed.values()) + repair

    def profit(bid: float) -> float:
        return resale - bid - auction_fee(lot.source, bid) - fixed_total

    def required(bid: float) -> float:
        return max(r["min_profit_usd"], r["target_margin_pct"] * (bid + auction_fee(lot.source, bid) + fixed_total))

    max_bid = None
    if resale:
        lo, hi = 0.0, resale
        if profit(0) >= required(0):
            for _ in range(60):
                mid = (lo + hi) / 2
                if profit(mid) >= required(mid):
                    lo = mid
                else:
                    hi = mid
            max_bid = float(int(lo // 25 * 25))  # round down to bid increment
        else:
            max_bid = 0.0

    cur = lot.current_bid or lot.final_price
    p_cur = profit(cur) if (resale and cur) else None
    roi = p_cur / (cur + auction_fee(lot.source, cur) + fixed_total) if p_cur is not None else None
    return DealMath(retail_clean, exit_title, round(resale) if resale else None, round(repair),
                    round(fixed_total - repair), max_bid, round(p_cur) if p_cur is not None else None,
                    round(roi, 3) if roi is not None else None,
                    {**fixed, "repair_with_buffer": round(repair),
                     "auction_fee_at_max_bid": auction_fee(lot.source, max_bid or 0)})
