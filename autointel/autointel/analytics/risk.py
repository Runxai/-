from __future__ import annotations

from .. import config
from ..models import AuctionLot


def problem_model_note(make: str | None, model: str | None, year: int | None) -> str | None:
    for pm in config.rules().get("problem_models", []):
        if make and pm["make"] == make.upper() and model and any(m in model.upper() for m in pm["models"]):
            lo, hi = pm["years"]
            if year is None or lo <= year <= hi:
                return pm["note"]
    return None


def lot_risk(lot: AuctionLot, history_flags: list[str] | None = None, open_recalls: int = 0) -> tuple[int, list[str]]:
    """Additive risk points (0 safe … 100 avoid) and human-readable reasons."""
    rp = config.rules()["risk_points"]
    pts, why = 0, []

    def add(n, reason):
        nonlocal pts
        if n:
            pts += n
            why.append(f"+{n} {reason}")

    add(rp["loss_type"].get(lot.loss_type or "", 0), f"тип збитку: {lot.loss_type}")
    for dmg in filter(None, (lot.primary_damage, lot.secondary_damage)):
        add(rp["damage"].get(dmg, 10 if dmg else 0), f"пошкодження: {dmg}")
    add(rp["run_drive"].get(lot.run_drive, 15), f"стан запуску: {lot.run_drive}")
    if not lot.keys:
        add(rp["no_keys"], "без ключів")
    if lot.airbags_deployed:
        add(rp["airbags_deployed"], "спрацювали подушки")
    add(rp["odometer_brand"].get(lot.odometer_brand, 0), f"одометр: {lot.odometer_brand}")
    add(rp["title"].get(lot.title_type, 15), f"тайтл: {lot.title_type}")
    if lot.repair_estimate and lot.acv and lot.repair_estimate / lot.acv > 0.6:
        add(rp["high_repair_ratio"], f"ремонт {lot.repair_estimate / lot.acv:.0%} від ACV")
    note = problem_model_note(lot.make, lot.model, lot.year)
    if note:
        add(rp["problem_model"], f"проблемна модель: {note}")
    if open_recalls:
        add(min(10, open_recalls * rp["open_recalls_each"]), f"відкликань: {open_recalls}")
    for f in history_flags or []:
        if f == "odometer_rollback":
            add(rp["odometer_rollback_suspect"], "підозра на скручування пробігу")
        if f == "title_wash":
            add(rp["title_wash_suspect"], "підозра на title washing")
    return min(100, pts), why
