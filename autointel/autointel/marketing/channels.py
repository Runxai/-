"""Publishing channels.

API channels (official, ToS-compliant):
  facebook_page — Meta Graph API, posts to YOUR business Page
  instagram     — Instagram Graph API (Business/Creator account linked to the Page)
Manual-assist channels (no public posting API for individuals, automation violates ToS):
  fb_marketplace, craigslist, offerup, cars_com, autotrader, carsandbids
  → we prepare a "posting kit" (title, body, price, ordered photos, checklist) and
    mark the post `needs_manual`; you paste it in 60 seconds from your phone.
Never: fake accounts, fake comments/reviews, bot likes, mass DM — see docs/LEGAL_COMPLIANCE.md.
"""
from __future__ import annotations

from datetime import datetime

import httpx

from .. import config
from ..models import Post

GRAPH = "https://graph.facebook.com/v21.0"
API_CHANNELS = {"facebook_page", "instagram"}
MANUAL_CHANNELS = {"fb_marketplace", "craigslist", "offerup", "cars_com", "autotrader", "carsandbids"}


def publish(post: Post) -> Post:
    c = post.content
    try:
        if post.channel == "facebook_page":
            page, tok = config.env("META_PAGE_ID"), config.env("META_PAGE_TOKEN")
            if not (page and tok):
                raise RuntimeError("META_PAGE_ID / META_PAGE_TOKEN not set")
            if c.get("photos"):
                r = httpx.post(f"{GRAPH}/{page}/photos", data={"url": c["photos"][0], "caption": c["body"], "access_token": tok})
            else:
                r = httpx.post(f"{GRAPH}/{page}/feed", data={"message": c["body"], "link": c.get("link", ""), "access_token": tok})
            r.raise_for_status()
            post.external_id = r.json().get("post_id") or r.json().get("id")
        elif post.channel == "instagram":
            ig, tok = config.env("IG_BUSINESS_ACCOUNT_ID"), config.env("META_PAGE_TOKEN")
            if not (ig and tok and c.get("photos")):
                raise RuntimeError("IG_BUSINESS_ACCOUNT_ID / META_PAGE_TOKEN / photo required")
            m = httpx.post(f"{GRAPH}/{ig}/media", data={"image_url": c["photos"][0], "caption": c["body"], "access_token": tok})
            m.raise_for_status()
            r = httpx.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": m.json()["id"], "access_token": tok})
            r.raise_for_status()
            post.external_id = r.json().get("id")
        elif post.channel in MANUAL_CHANNELS:
            post.status = "needs_manual"
            post.content = {**c, "checklist": manual_checklist(post.channel)}
            return post
        else:
            raise RuntimeError(f"unknown channel {post.channel}")
        post.status, post.published_at, post.error = "published", datetime.utcnow(), None
    except Exception as e:
        post.status, post.error = "failed", str(e)
    return post


def manual_checklist(channel: str) -> list[str]:
    common = ["Перше фото — 3/4 спереду, при денному світлі, чисте авто", "12-20 фото: салон, одометр, шини, двигун, дефекти чесно",
              "Ціна нижче круглого порогу (напр. $14,900)", "VIN у тексті — збільшує довіру"]
    per = {
        "fb_marketplace": ["Category: Vehicles → заповнити ВСІ поля (пробіг, тайтл, трансмісія) — впливає на видачу",
                           "Відповідати на повідомлення < 15 хв — Marketplace показує швидкість відповіді",
                           "Оновлювати оголошення (Renew) коли FB пропонує; не дублювати те саме авто — бан"],
        "craigslist": ["cars+trucks → by owner (якщо продаєте як приватна особа) / by dealer", "Renew раз на 48 год, якщо доступно"],
        "offerup": ["Підтвердити профіль (TruYou) — більше довіри", "Boost — тільки на авто з хорошою ціною"],
    }
    return common + per.get(channel, [])
