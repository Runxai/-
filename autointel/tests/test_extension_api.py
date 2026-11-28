from fastapi.testclient import TestClient

COPART = {"data": {"results": {"content": [
    {"ln": 55512345, "mkn": "TOYOTA", "lm": "CAMRY", "lcy": 2020, "fv": "4T1B11HK5LU000001", "orr": 41200, "ord": "ACTUAL",
     "dd": "FRONT END", "sdd": "MINOR DENT/SCRATCHES", "td": "IL - SALVAGE CERTIFICATE", "ts": "IL", "la": 21000, "rc": 6500,
     "hb": 2300, "ad": 1796000000000, "yn": "IL - CHICAGO NORTH", "lcd": "RUN AND DRIVE", "hk": "YES"},
    {"ln": 55512346, "mkn": "HONDA", "lm": "CIVIC", "lcy": 2019, "fv": "2HGFC2F5******", "orr": 70000, "td": "CLEAN"}]}}}

JSONLD = {"items": [{"@context": "https://schema.org", "@type": "Car", "name": "2019 Honda CR-V EX",
                     "vehicleIdentificationNumber": "5J6RW2H50KA000002", "modelDate": "2019", "brand": {"@type": "Brand", "name": "Honda"},
                     "model": "CR-V", "mileageFromOdometer": {"@type": "QuantitativeValue", "value": "58,100"},
                     "offers": {"@type": "Offer", "price": "21995", "seller": {"@type": "AutoDealer", "name": "Demo Dealer"}}}]}


def client(tmp_path, monkeypatch):
    from autointel import db
    monkeypatch.setenv("AUTOINTEL_API_TOKEN", "t0k")
    db.init(f"sqlite:///{tmp_path / 'e.db'}")
    from autointel.web import app as appmod
    return TestClient(appmod.app), {"X-AutoIntel-Token": "t0k"}


def test_capture_copart_jsonld_dom_and_overlay(tmp_path, monkeypatch):
    c, h = client(tmp_path, monkeypatch)
    assert c.post("/api/ext/capture", json={"items": []}).status_code == 401
    r = c.post("/api/ext/capture", headers=h, json={"items": [
        {"source": "copart", "kind": "xhr", "url": "https://www.copart.com/public/lots/search-results", "payload": COPART},
        {"source": "jsonld", "kind": "jsonld", "url": "https://dealer.example/vdp/1", "payload": JSONLD},
        {"source": "fb_marketplace", "kind": "dom", "url": "https://www.facebook.com/marketplace/item/1/",
         "payload": {"platform": "fb_marketplace", "external_id": "1", "title": "2016 Toyota RAV4 XLE",
                     "price_text": "$13,500", "mileage_text": "Driven 98,000 miles", "description": "Clean title, one owner"}}]})
    assert r.json() == {"received": 3, "rows": 4}
    o = c.get("/api/ext/lot", params={"source": "copart", "lot": "55512345"}, headers=h).json()
    assert o["found"] and o["max_bid"] is not None and o["verdict"]
    from autointel import db
    from autointel.models import AuctionLot, Listing
    from sqlalchemy import select
    with db.session() as s:
        lot = s.scalar(select(AuctionLot).where(AuctionLot.lot_number == "55512345"))
        assert (lot.make, lot.title_type, lot.primary_damage, lot.run_drive, lot.acv) == ("TOYOTA", "salvage", "front_end", "run_and_drive", 21000)
        masked = s.scalar(select(AuctionLot).where(AuctionLot.lot_number == "55512346"))
        assert masked.vin is None                                   # masked VIN dropped, lot kept
        crv = s.scalar(select(Listing).where(Listing.vin == "5J6RW2H50KA000002"))
        assert crv.price == 21995 and crv.mileage == 58100 and crv.make == "HONDA"
        rav = s.scalar(select(Listing).where(Listing.source == "fb_marketplace"))
        assert (rav.year, rav.make, rav.mileage, rav.price, rav.seller_type) == (2016, "TOYOTA", 98000, 13500, "private")
    assert c.get("/raw").status_code == 200


def test_leads_match_inventory(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c, h = client(tmp_path, monkeypatch)
    from autointel import db, ingest
    from autointel.models import Deal
    with db.session() as s:
        ingest.ensure_vehicle(s, "4T1B11HK5LU000001", year=2020, make="TOYOTA", model="CAMRY")
        s.add(Deal(vin="4T1B11HK5LU000001", stage="listed", list_price=14900, titled_in_my_name=True))
    r = c.post("/api/ext/leads", headers=h, json=[
        {"platform": "fb_group", "url": "https://fb/posts/1", "text": "Looking for a Toyota sedan under $16k for my daughter, 2015+"},
        {"platform": "fb_group", "url": "https://fb/posts/2", "text": "Selling my 2012 Accord, 150k miles, $6,500"}]).json()
    assert len(r) == 1 and r[0]["matches"][0]["vin"] == "4T1B11HK5LU000001" and "$14,900" in r[0]["reply"]
    assert c.get("/leads").status_code == 200
