"""FastAPI app: JSON API + server-rendered dashboard."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from .. import compliance, db, ingest, llm, services, tracking
from ..alerts import rules as alert_rules
from ..analytics import market
from ..connectors.auctions import CSVAuctionImport
from ..marketing import landing, scheduler
from ..models import Alert, AlertRule, AuctionLot, Deal, Listing, Post, Vehicle

HERE = Path(__file__).parent
app = FastAPI(title="AutoIntel", version="0.1.0")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
tpl = Jinja2Templates(directory=HERE / "templates")
tpl.env.filters["money"] = lambda v: "—" if v in (None, "") else f"${v:,.0f}"
tpl.env.filters["num"] = lambda v: "—" if v in (None, "") else f"{v:,.0f}"
tpl.env.filters["pct"] = lambda v: "—" if v is None else f"{v:.0%}"


@app.on_event("startup")
def _startup():
    db.init()


def page(request: Request, name: str, **ctx):
    return tpl.TemplateResponse(request, name, {"nav": name.split(".")[0], **ctx})


# ── dashboard ────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def overview(request: Request):
    with db.session() as s:
        lots = list(s.scalars(select(AuctionLot).where(AuctionLot.status == "upcoming").order_by(AuctionLot.score.desc())))
        since = datetime.utcnow() - timedelta(days=1)
        kpi = {
            "upcoming": len(lots),
            "strong": sum(1 for l in lots if (l.analysis or {}).get("verdict") == "STRONG BUY"),
            "consider": sum(1 for l in lots if (l.analysis or {}).get("verdict") == "CONSIDER"),
            "alerts_24h": s.scalar(select(func.count(Alert.id)).where(Alert.created_at >= since)),
            "listings": s.scalar(select(func.count(Listing.id)).where(Listing.status == "active")),
            "vins": s.scalar(select(func.count(Vehicle.vin))),
            "listed": s.scalar(select(func.count(Deal.id)).where(Deal.stage == "listed")),
        }
        sold = list(s.scalars(select(Deal).where(Deal.stage == "sold")))
        kpi["profit_12m"] = sum(d.profit or 0 for d in sold)
        return page(request, "overview.html", kpi=kpi, top=lots[:10], segs=market.segments(s)[:8],
                    comp=compliance.status(s), todo=scheduler.todo(s))


@app.get("/lots", response_class=HTMLResponse)
def lots_page(request: Request, verdict: str | None = None, make: str | None = None, sort: str = "score"):
    with db.session() as s:
        q = select(AuctionLot).where(AuctionLot.status == "upcoming")
        if make:
            q = q.where(AuctionLot.make == make.upper())
        rows = list(s.scalars(q))
        if verdict:
            rows = [l for l in rows if (l.analysis or {}).get("verdict") == verdict]
        key = {"score": lambda l: -(l.score or 0), "risk": lambda l: (l.analysis or {}).get("risk", 100),
               "date": lambda l: l.sale_date or date.max,
               "headroom": lambda l: -((l.analysis or {}).get("deal", {}).get("max_bid") or 0) + (l.current_bid or 0)}[sort]
        rows.sort(key=key)
        makes = sorted({l.make for l in s.scalars(select(AuctionLot)) if l.make})
        return page(request, "lots.html", rows=rows, verdict=verdict, make=make, sort=sort, makes=makes)


@app.get("/lots/{lot_id}", response_class=HTMLResponse)
def lot_page(request: Request, lot_id: int):
    with db.session() as s:
        lot = s.get(AuctionLot, lot_id)
        if not lot:
            raise HTTPException(404)
        rep = services.vin_report(s, lot.vin) if lot.vin else None
        return page(request, "lot.html", lot=lot, a=lot.analysis or {}, rep=rep, llm_on=llm.available(),
                    brain=llm.model_for(llm.Tier.BRAIN))


@app.post("/lots/{lot_id}/brain", response_class=HTMLResponse)
def lot_brain(request: Request, lot_id: int):
    with db.session() as s:
        lot = s.get(AuctionLot, lot_id)
        rep = services.vin_report(s, lot.vin) if lot.vin else None
        lot_d = {c: getattr(lot, c) for c in ("source", "lot_number", "year", "make", "model", "trim", "title_type",
                                               "loss_type", "primary_damage", "secondary_damage", "run_drive", "keys",
                                               "airbags_deployed", "odometer", "odometer_brand", "acv", "repair_estimate",
                                               "current_bid", "sale_date", "location", "seller_name")}
        v = llm.lot_verdict(lot_d, lot.analysis or {}, rep)
        if v:
            lot.analysis = {**(lot.analysis or {}), "brain": v, "brain_model": llm.model_for(llm.Tier.BRAIN)}
    return RedirectResponse(f"/lots/{lot_id}", status_code=303)


@app.get("/vin", response_class=HTMLResponse)
def vin_page(request: Request, q: str | None = None, online: bool = False):
    rep = None
    if q:
        with db.session() as s:
            rep = services.vin_report(s, q, online=online)
    return page(request, "vin.html", q=q, rep=rep)


@app.get("/market", response_class=HTMLResponse)
def market_page(request: Request):
    with db.session() as s:
        return page(request, "market.html", segs=market.segments(s), resurfaced=tracking.resurfaced(s)[:60],
                    relisted=tracking.relisted(s)[:40])


@app.get("/alerts", response_class=HTMLResponse)
def alerts_page(request: Request):
    with db.session() as s:
        return page(request, "alerts.html", alerts=list(s.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(200))),
                    rules=list(s.scalars(select(AlertRule))))


@app.post("/alerts/run")
def alerts_run():
    with db.session() as s:
        services.analyze_all_lots(s)
        alert_rules.run(s)
    return RedirectResponse("/alerts", status_code=303)


@app.get("/deals", response_class=HTMLResponse)
def deals_page(request: Request):
    with db.session() as s:
        deals = list(s.scalars(select(Deal).order_by(Deal.id.desc())))
        posts = list(s.scalars(select(Post).order_by(Post.scheduled_at)))
        return page(request, "deals.html", deals=deals, posts=posts, todo=scheduler.todo(s), comp=compliance.status(s))


@app.post("/deals/{deal_id}/plan")
def deal_plan(deal_id: int):
    with db.session() as s:
        d = s.get(Deal, deal_id)
        if not compliance.can_list_another(s) and d.stage != "listed":
            raise HTTPException(409, "Ліміт продажів без дилерської ліцензії вичерпано — див. /compliance")
        scheduler.plan_for_deal(s, d)
    return RedirectResponse("/deals", status_code=303)


@app.post("/landings/build")
def landings_build(phone: str = Form("")):
    with db.session() as s:
        cars = [scheduler.car_from_deal(s, d) for d in s.scalars(select(Deal).where(Deal.stage == "listed"))]
        out = landing.build(cars, phone=phone)
    return {"built": len(cars), "path": str(out)}


@app.get("/compliance", response_class=HTMLResponse)
def compliance_page(request: Request):
    with db.session() as s:
        return page(request, "compliance.html", comp=compliance.status(s))


@app.get("/import", response_class=HTMLResponse)
def import_page(request: Request, msg: str | None = None):
    return page(request, "import.html", msg=msg, llm_on=llm.available())


@app.post("/import/lots")
async def import_lots(file: UploadFile = File(...), source: str = Form("copart")):
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    with db.session() as s:
        n = sum(1 for d in CSVAuctionImport(source).lots(text=text) if ingest.upsert_lot(s, d))
        services.analyze_all_lots(s)
        alert_rules.run(s)
    return RedirectResponse(f"/import?msg=Імпортовано+{n}+лотів", status_code=303)


@app.post("/import/listing-text")
def import_listing_text(text: str = Form(...), url: str = Form("")):
    parsed = llm.parse_listing_text(text)
    if not parsed:
        return RedirectResponse("/import?msg=LLM+недоступний+—+додайте+ANTHROPIC_API_KEY", status_code=303)
    with db.session() as s:
        ingest.upsert_listing(s, {"source": "manual", "external_id": url or f"manual-{datetime.utcnow().timestamp():.0f}",
                                  "url": url or None, "seller_type": "private",
                                  "title_status": parsed["title_status"] if parsed["title_status"] != "unknown" else "clean",
                                  **{k: parsed[k] for k in ("year", "make", "model", "trim", "mileage", "price", "vin")}})
    return RedirectResponse("/import?msg=Оголошення+додано", status_code=303)


# ── JSON API ────────────────────────────────────────────────────────────────
@app.get("/api/lots")
def api_lots(limit: int = 100):
    with db.session() as s:
        rows = s.scalars(select(AuctionLot).where(AuctionLot.status == "upcoming").order_by(AuctionLot.score.desc()).limit(limit))
        return [{"id": l.id, "source": l.source, "lot": l.lot_number, "vin": l.vin, "vehicle": f"{l.year} {l.make} {l.model}",
                 "sale_date": l.sale_date, "current_bid": l.current_bid, "score": l.score, **(l.analysis or {})} for l in rows]


@app.get("/api/vin/{vin}")
def api_vin(vin: str, online: bool = False):
    with db.session() as s:
        r = services.vin_report(s, vin, online=online)
        if not r:
            raise HTTPException(400, "invalid VIN")
        return r


@app.get("/api/market/segments")
def api_segments():
    with db.session() as s:
        return market.segments(s)


@app.get("/api/market/pricing")
def api_pricing(make: str, model: str, year: int, mileage: int, title: str = "clean"):
    with db.session() as s:
        return market.pricing_advice(s, make.upper(), model.upper(), year, mileage, title)


@app.get("/api/tracking/resurfaced")
def api_resurfaced():
    with db.session() as s:
        return tracking.resurfaced(s)


@app.get("/api/compliance")
def api_compliance():
    with db.session() as s:
        return compliance.status(s)


@app.get("/api/llm")
def api_llm():
    return {"available": llm.available(), "tiers": {t.value: llm.model_for(t) for t in llm.Tier},
            "tasks": {k: v.value for k, v in llm.TASKS.items()}}
