"""Synthetic DEMO data so the dashboard is explorable before real connectors run.
Everything here is fake and flagged with source='demo'. Delete data/autointel.db to reset."""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from . import ingest, vin as vinlib
from .models import AlertRule, Deal

MODELS = [  # make, model, base price for a 5-yr-old car, wmi
    ("TOYOTA", "CAMRY", 21000, "4T1"), ("TOYOTA", "RAV4", 25000, "2T3"), ("HONDA", "CIVIC", 18500, "2HG"),
    ("HONDA", "CR-V", 23500, "5J6"), ("HONDA", "ACCORD", 22000, "1HG"), ("FORD", "F-150", 31000, "1FT"),
    ("FORD", "ESCAPE", 15500, "1FM"), ("CHEVROLET", "EQUINOX", 16000, "2GN"), ("CHEVROLET", "SILVERADO 1500", 32000, "1GC"),
    ("NISSAN", "ROGUE", 15000, "5N1"), ("JEEP", "GRAND CHEROKEE", 26000, "1C4"), ("HYUNDAI", "ELANTRA", 14500, "5NP"),
    ("SUBARU", "OUTBACK", 22500, "4S4"), ("TESLA", "MODEL 3", 26000, "5YJ"), ("LEXUS", "RX 350", 34000, "2T2"),
    ("KIA", "SORENTO", 19000, "5XY"),
]
ZIPS = ["60601", "60614", "60618", "60625", "60640", "60007", "60016", "60067", "60101", "60137", "60440", "60540", "60010", "60004"]
DEALERS = ["Northside Auto Group", "Lakeview Motors", "Elgin Toyota (demo)", "Schaumburg Honda (demo)", "Midwest Car Outlet",
           "Prairie Pre-Owned", "Windy City Wholesale", "Naperville Auto Mall (demo)"]
DAMAGES = ["front_end", "rear_end", "side", "minor_dent_scratches", "hail", "all_over", "mechanical", "water_flood", "undercarriage"]
LOSS = {"front_end": "collision", "rear_end": "collision", "side": "collision", "minor_dent_scratches": "vandalism",
        "hail": "hail", "all_over": "collision", "mechanical": "mechanical", "water_flood": "flood", "undercarriage": "collision"}
YARDS = [("Chicago North (IL)", "60099"), ("Chicago South (IL)", "60411"), ("Wheeling (IL)", "60090"),
         ("Rockford (IL)", "61109"), ("Gary (IN)", "46406"), ("Milwaukee (WI)", "53216")]


def fake_vin(rng: random.Random, wmi: str, year: int) -> str:
    alphabet = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"
    year_code = "ABCDEFGHJKLMNPRSTVWXY123456789"[(year - 2010) % 30]
    # pos 4-6 free, pos 7 letter (→ 2010+ cycle), pos 8 engine, pos 9 check, 10 year, 11 plant, 12-17 serial
    body = wmi + "".join(rng.choice(alphabet) for _ in range(3)) + rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ") + rng.choice(alphabet)
    v = body + "0" + year_code + rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ") + "".join(rng.choice("0123456789") for _ in range(6))
    return v[:8] + vinlib.check_digit(v) + v[9:]


def price_for(base: float, year: int, miles: int, rng: random.Random, now_year: int) -> float:
    p = base * (1.09 ** (year - (now_year - 5))) - (miles - 60000) * 0.07
    return max(2500, round(p * rng.uniform(0.9, 1.1) / 100) * 100 - 5)


def run(s, n_listings: int = 600, n_lots: int = 60, seed: int = 7) -> dict:
    rng = random.Random(seed)
    today = date.today()
    now = datetime.utcnow()
    listings = []
    for _ in range(n_listings):
        make, model, base, wmi = rng.choice(MODELS)
        year = rng.randint(today.year - 11, today.year - 1)
        miles = max(3000, int(rng.gauss(13000 * (today.year - year), 15000)))
        vin = fake_vin(rng, wmi, year)
        price = price_for(base, year, miles, rng, today.year)
        private = rng.random() < 0.3
        first_seen = now - timedelta(days=rng.randint(1, 120))
        liq = {"TOYOTA": 18, "HONDA": 20, "LEXUS": 22, "SUBARU": 24, "TESLA": 30, "FORD": 30, "CHEVROLET": 33,
               "HYUNDAI": 32, "KIA": 32, "JEEP": 40, "NISSAN": 45}[make]
        dom = max(2, int(rng.expovariate(1 / liq)))
        gone = (now - first_seen).days > dom
        last_seen = first_seen + timedelta(days=min(dom, (now - first_seen).days))
        cut = rng.random() < min(0.8, dom / 40)
        first_price = round(price * rng.uniform(1.03, 1.10) / 100) * 100 - 5 if cut else price
        d = {"source": "demo", "external_id": f"L{len(listings)}", "vin": vin, "year": year, "make": make, "model": model,
             "price": first_price, "mileage": miles, "seller_type": "private" if private else "dealer",
             "seller_name": None if private else rng.choice(DEALERS), "zip": rng.choice(ZIPS),
             "url": None, "title_status": "rebuilt" if rng.random() < 0.05 else "clean", "status": "active"}
        l = ingest.upsert_listing(s, d, seen_at=first_seen)
        if cut:
            ingest.upsert_listing(s, {**d, "price": price}, seen_at=first_seen + timedelta(days=max(1, dom // 2)))
        if gone:
            ingest.upsert_listing(s, {**d, "price": price, "status": "removed"}, seen_at=last_seen)
            ingest.add_event(s, vin=vin, date=last_seen, type="listing_removed", price=price, odometer=miles, source="demo",
                             source_ref=l.external_id, confidence=0.5, detail={"days_on_market": dom})
        else:
            l.last_seen = now
        listings.append(l)

    lots = []
    for i in range(n_lots):
        make, model, base, wmi = rng.choice(MODELS)
        year = rng.randint(today.year - 9, today.year - 1)
        miles = max(2000, int(rng.gauss(12500 * (today.year - year), 12000)))
        dmg = rng.choice(DAMAGES)
        acv = price_for(base, year, miles, rng, today.year)
        sold = i < n_lots // 4
        yard, yzip = rng.choice(YARDS)
        repair = round(acv * rng.uniform(0.15, 0.8), -1)
        bid = round(acv * rng.uniform(0.15, 0.55), -1)
        lot = ingest.upsert_lot(s, {
            "source": rng.choice(["copart", "iaai"]), "lot_number": str(40000000 + i * 137), "vin": fake_vin(rng, wmi, year),
            "year": year, "make": make, "model": model,
            "sale_date": today - timedelta(days=rng.randint(30, 90)) if sold else today + timedelta(days=rng.randint(0, 10)),
            "location": yard, "zip": yzip, "title_type": rng.choices(["salvage", "clean", "parts_only"], [0.8, 0.15, 0.05])[0],
            "title_state": "IL", "loss_type": LOSS[dmg], "primary_damage": dmg,
            "secondary_damage": rng.choice([None, None, "side", "rear_end", "minor_dent_scratches"]),
            "run_drive": rng.choices(["run_and_drive", "starts", "stationary"], [0.55, 0.3, 0.15])[0],
            "keys": rng.random() > 0.1, "airbags_deployed": dmg in ("front_end", "side", "all_over") and rng.random() < 0.5,
            "odometer": miles, "odometer_brand": rng.choices(["actual", "not_actual", "exempt"], [0.88, 0.07, 0.05])[0],
            "acv": acv, "repair_estimate": repair, "current_bid": None if sold else bid,
            "final_price": round(bid * rng.uniform(1.1, 1.6), -1) if sold else None, "status": "sold" if sold else "upcoming",
            "seller_name": rng.choice(["State Farm", "Allstate", "GEICO", "Progressive", "Rental fleet", "Dealer trade-in"]),
            "raw": {"distance_mi": rng.choice([15, 30, 45, 90, 140, 180])},
        })
        lots.append(lot)
        # Post-auction tracking demo: some sold lots re-appear as rebuilt/clean retail listings
        if sold and rng.random() < 0.6:
            ls = now - timedelta(days=rng.randint(5, 25))
            wash = rng.random() < 0.15
            ingest.upsert_listing(s, {
                "source": "demo", "external_id": f"R{i}", "vin": lot.vin, "year": year, "make": make, "model": model,
                "price": round(acv * rng.uniform(0.75, 0.95), -2) - 5, "mileage": miles + rng.randint(50, 600),
                "seller_type": rng.choice(["dealer", "private"]), "seller_name": rng.choice(DEALERS),
                "zip": rng.choice(ZIPS), "title_status": "clean" if wash else "rebuilt",
                "status": rng.choice(["active", "removed"])}, seen_at=ls)

    # Rich histories for showcase VINs
    showcase = listings[0].vin
    ingest.add_event(s, vin=showcase, date=today - timedelta(days=5 * 365), type="title", odometer=12, state="IL",
                     source="demo", source_ref="t1", confidence=0.95, detail={"brand": "clean", "title_type": "clean"})
    for k, (days_ago, odo, work) in enumerate([(1700, 7400, "oil change, tire rotation"), (1500, 15100, "oil change"),
                                               (1250, 22800, "oil change, cabin filter"), (1000, 30500, "oil change, brakes front"),
                                               (760, 38200, "oil change"), (500, 46000, "oil change, 45k service")]):
        ingest.add_event(s, vin=showcase, date=today - timedelta(days=days_ago), type="service", odometer=odo, source="demo",
                         source_ref=f"s{k}", confidence=0.9, detail={"work": work, "shop": "Dealer (demo)", "dealer": True})
    rollback = listings[1].vin
    ingest.add_event(s, vin=rollback, date=today - timedelta(days=700), type="inspection", odometer=98000, state="IL",
                     source="demo", source_ref="emiss1", confidence=0.9, detail={"work": "emissions test"})
    ingest.add_event(s, vin=rollback, date=today - timedelta(days=200), type="odometer_reading", odometer=61000, state="IL",
                     source="demo", source_ref="odo2", confidence=0.7, detail={})

    # Deals (for compliance + marketing demo)
    for i, (stage, days_ago) in enumerate([("sold", 300), ("sold", 120), ("listed", 0), ("repair", 0)]):
        l = listings[10 + i]
        d = Deal(vin=l.vin, stage=stage, purchase_price=l.price * 0.42, purchase_date=today - timedelta(days=days_ago + 40),
                 buyer_fees=650, transport=180, repair_cost=1800, other_costs=350, list_price=l.price,
                 sale_price=l.price * 0.97 if stage == "sold" else None,
                 sale_date=today - timedelta(days=days_ago) if stage == "sold" else None,
                 titled_in_my_name=True, notes="demo deal")
        s.add(d)

    s.add_all([
        AlertRule(name="Ліквідні японці, run & drive, без флуда", target="auction_lot",
                  criteria={"make": ["TOYOTA", "HONDA", "LEXUS", "SUBARU"], "run_drive_in": ["run_and_drive", "starts"],
                            "loss_not_in": ["flood", "fire"], "title_in": ["salvage", "clean"], "risk_max": 45,
                            "max_bid_headroom_min": 1000}, channels=["log", "telegram"]),
        AlertRule(name="Будь-який лот зі скором 70+", target="auction_lot", criteria={"score_min": 70}, channels=["log"]),
        AlertRule(name="Приватні оголошення на 12% нижче ринку", target="listing",
                  criteria={"seller_type": "private", "below_market_pct": 0.12, "year_min": today.year - 10}, channels=["log"]),
    ])
    s.flush()
    return {"listings": len(listings), "lots": len(lots), "showcase_vin": showcase, "rollback_vin": rollback}
