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


# ── Browser extension API ───────────────────────────────────────────────────
import json as _json  # noqa: E402

from fastapi import Depends, Header  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from .. import config, leads as leadlib, parsers  # noqa: E402
from ..models import LeadPost, RawCapture  # noqa: E402

app.add_middleware(CORSMiddleware, allow_origin_regex=r"^(chrome-extension://.*|http://(127\.0\.0\.1|localhost)(:\d+)?)$",
                   allow_methods=["*"], allow_headers=["*"])


def ext_auth(x_autointel_token: str = Header(default="")):
    tok = config.env("AUTOINTEL_API_TOKEN")
    if tok and x_autointel_token != tok:
        raise HTTPException(401, "bad token")


class Capture(BaseModel):
    source: str
    kind: str            # xhr | jsonld | dom
    url: str
    payload: dict | list


class CaptureBatch(BaseModel):
    items: list[Capture]


def _process_capture(s, c: RawCapture) -> int:
    rows = 0
    p = c.payload if isinstance(c.payload, dict) else {"items": c.payload}
    if c.kind == "xhr" and c.source in parsers.PARSERS:
        for d in parsers.PARSERS[c.source](p):
            ingest.upsert_lot(s, d)
            rows += 1
    elif c.kind == "jsonld":
        for d in parsers.jsonld(p, c.url):
            ingest.upsert_listing(s, d)
            rows += 1
    elif c.kind == "dom":
        for d in parsers.dom_listing(p, c.url):
            ingest.upsert_listing(s, d)
            rows += 1
    return rows


@app.post("/api/ext/capture", dependencies=[Depends(ext_auth)])
def ext_capture(batch: CaptureBatch):
    total = 0
    with db.session() as s:
        for it in batch.items:
            c = RawCapture(source=it.source, kind=it.kind, url=it.url[:1000],
                           payload=it.payload if isinstance(it.payload, dict) else {"items": it.payload})
            s.add(c)
            s.flush()
            try:
                with s.begin_nested():
                    c.parsed = _process_capture(s, c)
            except Exception as e:  # keep raw even if parsing fails
                c.error = f"{type(e).__name__}: {e}"[:2000]
            total += c.parsed
        if total:
            services.analyze_all_lots(s)
            alert_rules.run(s)
    return {"received": len(batch.items), "rows": total}


@app.get("/api/ext/lot", dependencies=[Depends(ext_auth)])
def ext_lot(source: str, lot: str):
    """Analysis shown as an overlay right on the Copart/IAA lot page."""
    with db.session() as s:
        l = s.scalar(select(AuctionLot).where(AuctionLot.source == source, AuctionLot.lot_number == str(lot)))
        if not l:
            return {"found": False}
        if not l.analysis:
            services.analyze_all_lots(s)
        a = l.analysis or {}
        rep = services.vin_report(s, l.vin) if l.vin else None
        return {"found": True, "id": l.id, "score": l.score, "verdict": a.get("verdict"), "risk": a.get("risk"),
                "risk_reasons": a.get("risk_reasons", [])[:6], "max_bid": a.get("deal", {}).get("max_bid"),
                "resale": a.get("deal", {}).get("resale_value"), "retail": a.get("deal", {}).get("retail_clean"),
                "brain": a.get("brain"),
                "history_flags": [f["text"] for f in (rep or {}).get("flags", []) if f["level"] in ("bad", "warn")][:5],
                "seen_before": (rep or {}).get("auction_appearances", 0)}


@app.get("/api/ext/kits", dependencies=[Depends(ext_auth)])
def ext_kits(channel: str = "fb_marketplace"):
    """Posting kits for the form-autofill feature."""
    from ..marketing import copy as copygen
    with db.session() as s:
        out = []
        for d in s.scalars(select(Deal).where(Deal.stage == "listed")):
            car = scheduler.car_from_deal(s, d)
            out.append({"deal_id": d.id, "vin": d.vin, **car, **copygen.template(car, channel)})
        return out


class LeadIn(BaseModel):
    platform: str
    url: str
    text: str
    author: str | None = None


@app.post("/api/ext/leads", dependencies=[Depends(ext_auth)])
def ext_leads(posts: list[LeadIn]):
    base = config.env("AUTOINTEL_LANDING_BASE")
    with db.session() as s:
        res = []
        for p in posts:
            lp = leadlib.ingest_post(s, p.platform, p.url, p.text, p.author, base)
            if lp.intent == "buyer" and lp.reply_draft and lp.status == "new":
                res.append({"id": lp.id, "url": lp.url, "wants": lp.wants, "matches": lp.matches, "reply": lp.reply_draft})
        return res


@app.post("/api/ext/leads/{lead_id}/status", dependencies=[Depends(ext_auth)])
def ext_lead_status(lead_id: int, status: str = Form(...)):
    with db.session() as s:
        lp = s.get(LeadPost, lead_id)
        if lp:
            lp.status = status
    return {"ok": True}


@app.get("/api/ext/crawl-plan", dependencies=[Depends(ext_auth)])
def ext_crawl_plan():
    """URLs the extension walks in a background tab (user's own session). Edit config/crawl.yaml."""
    import yaml
    p = config.ROOT / "config" / "crawl.yaml"
    return yaml.safe_load(p.read_text()) if p.exists() else {"targets": []}


@app.get("/leads", response_class=HTMLResponse)
def leads_page(request: Request):
    with db.session() as s:
        rows = list(s.scalars(select(LeadPost).order_by(LeadPost.seen_at.desc()).limit(300)))
        return page(request, "leads.html", rows=rows)


@app.get("/raw", response_class=HTMLResponse)
def raw_page(request: Request, id: int | None = None):
    with db.session() as s:
        if id:
            c = s.get(RawCapture, id)
            return HTMLResponse("<pre>" + __import__("html").escape(_json.dumps(c.payload, indent=1, ensure_ascii=False)[:200000]) + "</pre>")
        rows = list(s.scalars(select(RawCapture).order_by(RawCapture.captured_at.desc()).limit(300)))
        return page(request, "raw.html", rows=rows)
