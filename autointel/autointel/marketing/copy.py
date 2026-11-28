"""Listing copy for every channel.

Rules baked in (both legal and psychological):
  * Title status is ALWAYS disclosed (rebuilt/salvage). Hiding it = fraud, and
    buyers find out from a $3 NMVTIS report anyway — honesty sells faster.
  * Lead with the 3 things buyers filter by: year/make/model, miles, price.
  * Specific > vague: "new brakes at 152k" beats "well maintained".
  * Answer objections before they're asked (why selling, title, keys, test drive).
"""
from __future__ import annotations


LIMITS = {"fb_marketplace": 1000, "craigslist": 4000, "instagram": 2200, "facebook_page": 5000, "offerup": 1000,
          "landing": 10000}
HASHTAGS = ["#usedcars", "#carsforsale", "#chicagocars", "#chicago", "#cardeals", "#autosales"]


def facts(car: dict) -> dict:
    title = car.get("title_status", "clean")
    return {
        "headline": f"{car.get('year')} {str(car.get('make', '')).title()} {str(car.get('model', '')).title()} "
                    f"{car.get('trim') or ''}".strip(),
        "price": f"${car['price']:,.0f}" if car.get("price") else "Call",
        "miles": f"{car['mileage']:,} mi" if car.get("mileage") else "",
        "title_line": {"clean": "Clean title in hand",
                       "rebuilt": "REBUILT title (IL inspected) — repair photos & receipts available, priced accordingly",
                       "salvage": "SALVAGE title — sold as-is, priced accordingly"}.get(title, f"Title: {title}"),
    }


def template(car: dict, channel: str) -> dict:
    f = facts(car)
    hl = car.get("highlights") or []
    lines = [
        f"{f['headline']} — {f['price']}",
        " · ".join(x for x in (f["miles"], car.get("engine"), car.get("drivetrain")) if x),
        "",
        f"✅ {f['title_line']}",
        *[f"✅ {h}" for h in hl],
        "",
        "Free VIN / history report on request. Test drives welcome, pre-purchase inspection welcome.",
        f"VIN: {car.get('vin', '')}",
    ]
    if channel == "instagram":
        lines += ["", "DM for details 📩", " ".join(HASHTAGS + [f"#{str(car.get('make', '')).lower()}"])]
    text = "\n".join(lines)[: LIMITS.get(channel, 2000)]
    return {"title": f"{f['headline']} · {f['miles']}"[:100], "body": text, "generator": "template"}


def generate(car: dict, channel: str, tone: str = "friendly, direct, trustworthy") -> dict:
    """LLM-written copy (WRITER tier, see autointel/llm.py) with template fallback."""
    from .. import llm
    f = facts(car)
    prompt = (
        f"Write a used-car listing for {channel} (max {LIMITS.get(channel, 2000)} characters). Tone: {tone}.\n"
        f"Facts (use only these, never invent features or history):\n{car}\n"
        f"Mandatory line, keep it verbatim: \"{f['title_line']}\".\n"
        "Structure: strong first line with year/make/model, price and miles; 4-6 short specific benefit lines; "
        "one line answering common objections; call to action. Return only the listing text."
    )
    body = llm.ask("listing_copy", prompt)
    if not body:
        return template(car, channel)
    if f["title_line"] not in body:           # enforce disclosure no matter what the model wrote
        body = f"{f['title_line']}\n\n{body}"
    return {"title": template(car, channel)["title"], "body": body[: LIMITS.get(channel, 2000)],
            "generator": llm.model_for(llm.TASKS["listing_copy"])}
