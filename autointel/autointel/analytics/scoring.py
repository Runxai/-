"""Ties valuation + risk + deal math + liquidity into one 0..100 opportunity score."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..history.engine import build_report
from ..models import AuctionLot, HistoryEvent, Vehicle
from . import deal, risk, valuation


def liquidity(s: Session, make: str | None, model: str | None, year: int | None) -> tuple[float, str]:
    v = valuation.value(s, make, model, year, None)
    if v.sold_comps >= 3 and v.avg_days_on_market is not None:
        # 10 days → 1.0, 60+ days → 0.2
        return round(max(0.2, min(1.0, 1.15 - v.avg_days_on_market / 60)), 2), "regional_dom"
    d = config.rules()["liquidity_defaults"]
    return d.get((make or "").upper(), d["_default"]), "default_table"


def analyze_lot(s: Session, lot: AuctionLot, distance_mi: float | None = None) -> dict:
    veh = s.get(Vehicle, lot.vin) if lot.vin else None
    hist_flags: list[str] = []
    report = None
    if veh:
        events = list(s.scalars(select(HistoryEvent).where(HistoryEvent.vin == veh.vin)))
        report = build_report(veh, events)
        hist_flags = [f.code for f in report.flags]
    val = valuation.value(s, lot.make, lot.model, lot.year, lot.odometer, fallback_acv=lot.acv)
    liq, liq_src = liquidity(s, lot.make, lot.model, lot.year)
    days = int(val.avg_days_on_market) if val.avg_days_on_market else None
    dm = deal.compute(lot, val.retail, distance_mi=distance_mi or (lot.raw or {}).get("distance_mi"), days_to_sell=days)
    rpts, reasons = risk.lot_risk(lot, hist_flags, veh.open_recalls if veh else 0)

    # Opportunity score
    if dm.max_bid is None:
        score = 0.0
    else:
        bid = lot.current_bid or 0
        headroom = (dm.max_bid - bid) / max(dm.max_bid, 1) if dm.max_bid else -1  # >0 = room to bid
        econ = max(0.0, min(1.0, 0.5 + headroom))                                 # 0..1
        score = 100 * (0.45 * econ + 0.25 * liq + 0.30 * (1 - rpts / 100)) * val.confidence ** 0.25
        if dm.max_bid <= 0:
            score *= 0.2
    verdict = ("STRONG BUY" if score >= 70 else "CONSIDER" if score >= 55 else "WATCH" if score >= 40 else "PASS")
    if rpts >= 70:
        verdict, score = "PASS", min(score, 35.0)
    return {
        "score": round(score, 1), "verdict": verdict, "risk": rpts, "risk_reasons": reasons,
        "liquidity": liq, "liquidity_source": liq_src, "valuation": val.to_dict(), "deal": dm.to_dict(),
        "history_flags": hist_flags, "history_completeness": report.completeness if report else 0.0,
        "problem_model": risk.problem_model_note(lot.make, lot.model, lot.year),
    }
