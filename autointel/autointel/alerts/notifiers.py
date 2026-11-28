from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from .. import config

log = logging.getLogger("autointel.alerts")


def telegram(text: str) -> bool:
    tok, chat = config.env("TELEGRAM_BOT_TOKEN"), config.env("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    r = httpx.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": text}, timeout=15)
    return r.status_code == 200


def email(subject: str, text: str) -> bool:
    host, to = config.env("SMTP_HOST"), config.env("ALERT_EMAIL_TO")
    if not (host and to):
        return False
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, config.env("SMTP_USER") or "autointel@localhost", to
    m.set_content(text)
    with smtplib.SMTP(host, int(config.env("SMTP_PORT", "587"))) as smtp:
        smtp.starttls()
        if config.env("SMTP_USER"):
            smtp.login(config.env("SMTP_USER"), config.env("SMTP_PASSWORD"))
        smtp.send_message(m)
    return True


def webhook(url: str, payload: dict) -> bool:
    return httpx.post(url, json=payload, timeout=15).status_code < 300


def deliver(alert) -> None:
    channels = (alert.rule.channels if alert.rule else None) or ["log"]
    ok = False
    for ch in channels:
        try:
            if ch == "log":
                log.info("ALERT %s\n%s", alert.title, alert.message)
                ok = True
            elif ch == "telegram":
                ok |= telegram(f"🚗 {alert.title}\n{alert.message}")
            elif ch == "email":
                ok |= email(alert.title, alert.message)
            elif ch.startswith("webhook:"):
                ok |= webhook(ch.split(":", 1)[1], {"title": alert.title, "message": alert.message})
        except Exception as e:  # never let a notifier crash the pipeline
            log.warning("notifier %s failed: %s", ch, e)
    alert.delivered = ok
