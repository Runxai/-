from datetime import date, timedelta

from autointel import compliance, ingest, llm, vin
from autointel.alerts import rules
from autointel.analytics import deal, fees, market
from autointel.analytics.scoring import analyze_lot
from autointel.connectors.auctions import CSVAuctionImport
from autointel.history.engine import build_report
from autointel.marketing import copy, landing
from autointel.models import AlertRule, AuctionLot, Deal, HistoryEvent


def test_vin_check_digit_and_year():
    assert vin.is_valid("1M8GDM9AXKP042788")          # classic textbook VIN (check digit X)
    assert vin.is_valid("1HGCM82633A004352")
    assert not vin.is_valid("1HGCM82634A004352")
    assert not vin.is_valid("1HGCM8263IA004352")       # I is never allowed
    assert vin.model_year("1HGCM82633A004352") == 2003
    assert vin.model_year("5YJ3E1EA7KF000001") == 2019  # pos7 letter → 2010+ cycle


def test_csv_import_aliases():
    csv = ("Lot number,VIN,Year,Make,Model Group,Sale Date M/D/CY,Yard name,Sale Title Type,Damage Description,"
           "Secondary Damage,Odometer,Odometer Brand,Est. Retail Value,Repair cost,High Bid,Has Keys,Highlights\n"
           "12345,1HGCM82633A004352,2003,Honda,Accord,12/01/2026,IL - CHICAGO NORTH,SALVAGE CERTIFICATE,FRONT END,"
           "MINOR DENT/SCRATCHES,\"150,233\",ACTUAL,\"$4,500\",\"$2,100\",$800,YES,Run and Drive\n")
    (d,) = list(CSVAuctionImport("copart").lots(text=csv))
    assert d["lot_number"] == "12345" and d["make"] == "HONDA" and d["title_type"] == "salvage"
    assert d["primary_damage"] == "front_end" and d["secondary_damage"] == "minor_dent_scratches"
    assert d["odometer"] == 150233 and d["acv"] == 4500 and d["current_bid"] == 800
    assert d["run_drive"] == "run_and_drive" and d["keys"] is True and d["sale_date"] == date(2026, 12, 1)


def test_fees_are_monotonic():
    xs = [fees.auction_fee("copart", p) for p in (50, 400, 900, 3000, 9000, 20000)]
    assert xs == sorted(xs)


def _lot(**kw):
    base = dict(source="copart", lot_number="1", vin=None, year=2021, make="TOYOTA", model="CAMRY", title_type="salvage",
                loss_type="collision", primary_damage="front_end", run_drive="run_and_drive", keys=True,
                airbags_deployed=False, odometer=40000, odometer_brand="actual", acv=20000, repair_estimate=5000,
                current_bid=3000, status="upcoming", raw={})
    base.update(kw)
    return AuctionLot(**base)


def test_max_bid_meets_margin():
    lot = _lot()
    dm = deal.compute(lot, retail_clean=22000, distance_mi=50)
    assert dm.max_bid and dm.max_bid > 0
    lot.current_bid = dm.max_bid
    at_max = deal.compute(lot, retail_clean=22000, distance_mi=50)
    assert at_max.profit_at_current_bid >= 1500            # min_profit_usd
    lot.current_bid = dm.max_bid + 2000
    assert deal.compute(lot, retail_clean=22000, distance_mi=50).profit_at_current_bid < at_max.profit_at_current_bid


def test_rebuild_partner_fee_applies_only_to_salvage():
    assert deal.compute(_lot(), 22000).breakdown["rebuild_partner"] > 0
    assert deal.compute(_lot(title_type="clean"), 22000).breakdown["rebuild_partner"] == 0


def test_flood_is_risky(s):
    a = analyze_lot(s, _lot(loss_type="flood", primary_damage="water_flood"))
    assert a["risk"] >= 70 and a["verdict"] == "PASS"


def test_history_rollback_and_title_wash(s):
    v = ingest.ensure_vehicle(s, "1HGCM82633A004352", make="HONDA", model="ACCORD")
    t = date.today()
    ev = [HistoryEvent(id=1, vin=v.vin, date=t - timedelta(days=900), type="auction_sold", odometer=120000, source="copart",
                       detail={"title_type": "salvage"}),
          HistoryEvent(id=2, vin=v.vin, date=t - timedelta(days=300), type="listing_seen", odometer=80000, source="cars",
                       detail={"title_type": "clean"})]
    codes = {f.code for f in build_report(v, ev).flags}
    assert {"odometer_rollback", "title_wash", "branded"} <= codes


def test_history_dealer_maintained_one_owner(s):
    v = ingest.ensure_vehicle(s, "1HGCM82633A004352")
    t = date.today()
    ev = [HistoryEvent(id=i + 1, vin=v.vin, date=t - timedelta(days=1000 - i * 200), type="service", odometer=8000 + i * 7000,
                       source="dealer", detail={"work": "oil change", "dealer": True}) for i in range(4)]
    ev.append(HistoryEvent(id=10, vin=v.vin, date=t - timedelta(days=1100), type="title", source="nmvtis", state="IL",
                           detail={"brand": "clean"}))
    ev.append(HistoryEvent(id=11, vin=v.vin, date=t, type="listing_seen", odometer=60000, source="cars", detail={}))
    r = build_report(v, ev)
    codes = {f.code for f in r.flags}
    assert "dealer_maintained" in codes and "one_owner_dealer" in codes and "service_gap" in codes
    assert r.miles_since_service == 60000 - 29000


def test_listing_tracking_and_segments(s):
    from datetime import datetime
    now = datetime.utcnow()
    for i in range(5):
        d = {"source": "t", "external_id": str(i), "vin": None, "year": 2020, "make": "Honda", "model": "Civic",
             "price": 18000 + i * 100, "mileage": 50000, "seller_type": "dealer", "title_status": "clean"}
        ingest.upsert_listing(s, d, seen_at=now - timedelta(days=20))
        if i < 3:
            ingest.upsert_listing(s, {**d, "price": d["price"] - 500}, seen_at=now - timedelta(days=5))
    assert ingest.mark_missing_as_removed(s, "t", {"3", "4"}, at=now) == 3
    (seg,) = market.segments(s)
    assert seg["sold_proxy"] == 3 and seg["avg_dom_sold"] == 15 and seg["share_price_cut"] == 0.6


def test_compliance_limit(s):
    for i in range(4):
        s.add(Deal(vin=f"V{i}", stage="sold", sale_date=date.today() - timedelta(days=30 * i), titled_in_my_name=True))
    s.flush()
    st = compliance.status(s)
    assert st["level"] == "bad" and st["remaining"] == 0 and not compliance.can_list_another(s)


def test_alert_rule_matches_once(s):
    lot = ingest.upsert_lot(s, {"source": "copart", "lot_number": "9", "year": 2020, "make": "TOYOTA", "model": "RAV4",
                                "title_type": "salvage", "run_drive": "run_and_drive", "current_bid": 1000, "status": "upcoming"})
    lot.analysis, lot.score = {"risk": 20, "deal": {"max_bid": 6000}}, 75
    s.add(AlertRule(name="r", criteria={"make": ["TOYOTA"], "max_bid_headroom_min": 3000, "risk_max": 30}))
    s.flush()
    assert len(rules.run(s, deliver=False)) == 1
    assert len(rules.run(s, deliver=False)) == 0      # deduplicated


def test_copy_always_discloses_title():
    car = {"vin": "1HGCM82633A004352", "year": 2019, "make": "HONDA", "model": "CIVIC", "price": 12900, "mileage": 70000,
           "title_status": "rebuilt"}
    assert "REBUILT" in copy.generate(car, "fb_marketplace")["body"]
    html = landing.render(car, phone="+1 312 555 0100")
    assert "application/ld+json" in html and "REBUILT" in html


def test_llm_router_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm.ask("lot_verdict", "x") is None
    assert llm.model_for(llm.TASKS["lot_verdict"]) == "claude-fable-5-2"
    assert llm.model_for(llm.TASKS["parse_listing"]) == "claude-haiku-5-5"
    assert llm.model_for(llm.TASKS["listing_copy"]) == "claude-sonnet-5-5"
