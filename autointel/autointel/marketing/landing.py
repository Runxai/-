"""Static landing page per car + an inventory index. SEO: schema.org Vehicle/Offer
JSON-LD, OpenGraph tags (pretty previews when shared on FB/IG/Telegram), fast,
no JS frameworks. Output: data/landings/<vin>/index.html — host on any static
host (GitHub Pages, Netlify, Cloudflare Pages)."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .. import config
from .copy import facts, template

OUT = config.ROOT / "data" / "landings"

CSS = """
:root{--bg:#f6f7f9;--fg:#111827;--muted:#6b7280;--card:#fff;--accent:#1d4ed8;--line:#e5e7eb}
@media (prefers-color-scheme:dark){:root{--bg:#0b0f17;--fg:#e5e7eb;--muted:#9ca3af;--card:#111827;--accent:#60a5fa;--line:#1f2937}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg)}
.wrap{max-width:1040px;margin:0 auto;padding:16px}.hero{display:grid;gap:16px;grid-template-columns:1.4fr 1fr}
@media (max-width:760px){.hero{grid-template-columns:1fr}}
.gallery{display:grid;gap:6px;grid-template-columns:repeat(3,1fr)}.gallery img{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:8px}
.gallery img:first-child{grid-column:1/-1}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.price{font-size:32px;font-weight:800}.muted{color:var(--muted)}.btn{display:block;text-align:center;background:var(--accent);color:#fff;
padding:14px;border-radius:10px;text-decoration:none;font-weight:700;margin-top:10px}.specs{display:grid;grid-template-columns:1fr 1fr;gap:6px 16px}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;background:#fef3c7;color:#92400e;font-size:13px;font-weight:600}
pre{white-space:pre-wrap;font:inherit}
"""


def render(car: dict, phone: str = "", business: str = "AutoIntel Cars") -> str:
    f = facts(car)
    e = html.escape
    photos = car.get("photos") or []
    imgs = "".join(f'<img loading="lazy" src="{e(p)}" alt="{e(f["headline"])} photo {i + 1}">' for i, p in enumerate(photos[:12]))
    ld = {"@context": "https://schema.org", "@type": "Car", "name": f["headline"], "vehicleIdentificationNumber": car.get("vin"),
          "modelDate": car.get("year"), "brand": {"@type": "Brand", "name": car.get("make")}, "model": car.get("model"),
          "mileageFromOdometer": {"@type": "QuantitativeValue", "value": car.get("mileage"), "unitCode": "SMI"},
          "image": photos[:5], "itemCondition": "https://schema.org/UsedCondition",
          "offers": {"@type": "Offer", "price": car.get("price"), "priceCurrency": "USD", "availability": "https://schema.org/InStock"}}
    specs = "".join(f"<div class=muted>{e(k)}</div><div>{e(str(v))}</div>" for k, v in (
        ("Year", car.get("year")), ("Mileage", f["miles"]), ("Engine", car.get("engine")), ("Drivetrain", car.get("drivetrain")),
        ("Title", car.get("title_status", "clean")), ("VIN", car.get("vin"))) if v)
    body = template(car, "landing")["body"] if not car.get("description") else car["description"]
    tel = f'<a class=btn href="tel:{e(phone)}">Call {e(phone)}</a><a class=btn href="sms:{e(phone)}">Text</a>' if phone else ""
    badge = "" if car.get("title_status", "clean") == "clean" else f'<span class=badge>{e(car["title_status"].upper())} TITLE</span>'
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{e(f['headline'])} – {e(f['price'])}</title><meta name=description content="{e(f['headline'])}, {e(f['miles'])}, {e(f['price'])}. {e(f['title_line'])}">
<meta property="og:title" content="{e(f['headline'])} – {e(f['price'])}"><meta property="og:description" content="{e(f['miles'])} · {e(f['title_line'])}">
{f'<meta property="og:image" content="{e(photos[0])}">' if photos else ''}
<script type="application/ld+json">{json.dumps(ld)}</script><style>{CSS}</style></head><body><div class=wrap>
<p class=muted><a href="../index.html">← {e(business)} inventory</a></p>
<div class=hero><div class=gallery>{imgs or '<div class=card>Photos coming soon</div>'}</div>
<div><div class=card><h1 style="margin:0 0 4px">{e(f['headline'])}</h1>{badge}<div class=price>{e(f['price'])}</div>
<div class=muted>{e(f['miles'])}</div>{tel}</div><div class="card specs" style="margin-top:12px">{specs}</div></div></div>
<div class=card style="margin-top:16px"><pre>{e(body)}</pre></div></div></body></html>"""


def build(cars: list[dict], phone: str = "", business: str = "AutoIntel Cars") -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    cards = []
    for car in cars:
        d = OUT / car["vin"]
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(render(car, phone, business))
        f = facts(car)
        img = (car.get("photos") or [""])[0]
        cards.append(f'<a class=card href="{car["vin"]}/index.html" style="text-decoration:none;color:inherit">'
                     f'{f"<img src={html.escape(img)} style=width:100%;border-radius:8px>" if img else ""}'
                     f'<b>{html.escape(f["headline"])}</b><div class=price style=font-size:22px>{f["price"]}</div>'
                     f'<div class=muted>{f["miles"]}</div></a>')
    (OUT / "index.html").write_text(
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(business)}</title><style>{CSS}.grid{{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr))}}</style>"
        f"</head><body><div class=wrap><h1>{html.escape(business)}</h1><div class=grid>{''.join(cards)}</div></div></body></html>")
    return OUT
