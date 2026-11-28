"""LLM router: pick the model by task complexity.

  BRAIN  → claude-fable-5-2   architecture-level / high-stakes decisions:
                               buy/pass verdict on a lot, pricing strategy,
                               resolving conflicting history sources
  WRITER → claude-sonnet-5-5  listing copy, buyer replies, summaries
  BULK   → claude-haiku-5-5   high-volume simple work: parse listing text into
                               fields, classify damage/description, triage comments

Override per tier with env: AUTOINTEL_MODEL_BRAIN / _WRITER / _BULK.
Every call degrades gracefully: no key / no SDK / error → returns None and the
caller uses its deterministic rule-based path. The rules engine stays the
source of truth for numbers (max bid, fees); the LLM explains and judges.
"""
from __future__ import annotations

import json
import logging
from enum import Enum

from . import config

log = logging.getLogger("autointel.llm")


class Tier(str, Enum):
    BRAIN = "brain"
    WRITER = "writer"
    BULK = "bulk"


DEFAULTS = {Tier.BRAIN: "claude-fable-5-2", Tier.WRITER: "claude-sonnet-5-5", Tier.BULK: "claude-haiku-5-5"}
EFFORT = {Tier.BRAIN: "high", Tier.WRITER: "low", Tier.BULK: "low"}
MAX_TOKENS = {Tier.BRAIN: 32000, Tier.WRITER: 4000, Tier.BULK: 2000}

# Which task goes to which tier — single place to rebalance cost vs quality.
TASKS = {
    "lot_verdict": Tier.BRAIN, "pricing_strategy": Tier.BRAIN, "history_conflicts": Tier.BRAIN,
    "listing_copy": Tier.WRITER, "buyer_reply": Tier.WRITER, "market_summary": Tier.WRITER,
    "parse_listing": Tier.BULK, "classify_damage": Tier.BULK, "triage_comment": Tier.BULK,
}


def model_for(tier: Tier) -> str:
    return config.env(f"AUTOINTEL_MODEL_{tier.name}", DEFAULTS[tier])


def available() -> bool:
    if not config.env("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


def _client():
    import anthropic
    return anthropic.Anthropic()


def ask(task: str, prompt: str, system: str | None = None, schema: dict | None = None) -> dict | str | None:
    """Run `task` on its tier's model. With `schema`, returns parsed JSON (structured output)."""
    if not available():
        return None
    tier = TASKS.get(task, Tier.WRITER)
    model = model_for(tier)
    kw: dict = {
        "model": model, "max_tokens": MAX_TOKENS[tier],
        "output_config": {"effort": EFFORT[tier]},
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kw["system"] = system
    if schema:
        kw["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    # Fable 5.2: thinking is always on — never send a `thinking` param.
    # Server-side refusal fallback exists for Fable/Sonnet tiers, not for Haiku.
    if tier in (Tier.BRAIN, Tier.WRITER):
        kw["betas"] = ["server-side-fallback-2026-07-01"]
        kw["fallbacks"] = "default"
    try:
        client = _client()
        if tier is Tier.BRAIN:  # long turns → stream to avoid HTTP timeouts
            with client.beta.messages.stream(**kw) as stream:
                resp = stream.get_final_message()
        elif "betas" in kw:
            resp = client.beta.messages.create(**kw)
        else:
            resp = client.messages.create(**kw)
    except Exception as e:  # never let the LLM break the pipeline
        log.warning("LLM task %s on %s failed: %s", task, model, e)
        return None
    if resp.stop_reason == "refusal":
        log.info("LLM task %s refused (%s)", task, getattr(resp.stop_details, "category", None))
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    if schema:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log.warning("LLM task %s returned invalid JSON", task)
            return None
    return text


# ── task helpers ────────────────────────────────────────────────────────────

VERDICT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["decision", "confidence", "max_bid_adjustment_pct", "key_reasons", "red_flags", "inspect_before_bid"],
    "properties": {
        "decision": {"type": "string", "enum": ["BUY", "BUY_IF_UNDER_MAX", "WATCH", "PASS"]},
        "confidence": {"type": "number"},
        "max_bid_adjustment_pct": {"type": "number", "description": "-30..+10, applied to rule-based max bid"},
        "key_reasons": {"type": "array", "items": {"type": "string"}},
        "red_flags": {"type": "array", "items": {"type": "string"}},
        "inspect_before_bid": {"type": "array", "items": {"type": "string"}},
    },
}

BRAIN_SYSTEM = (
    "You are a senior used-car buyer for a small Illinois flipper who buys salvage/clean cars at Copart/IAA "
    "through a broker and resells retail. You get the rule-engine analysis (valuation, fees, risk points, max bid) "
    "plus the vehicle history. Judge it like an experienced buyer: hidden-damage patterns for this damage type, "
    "model-specific failure modes, how photos/descriptions usually understate damage, resale friction of the "
    "exit title in Illinois, seasonality. Never invent facts that aren't in the input; say what must be checked. "
    "Answer in Ukrainian."
)


def lot_verdict(lot_dict: dict, analysis: dict, history: dict | None) -> dict | None:
    prompt = json.dumps({"lot": lot_dict, "rule_engine": analysis, "history": history}, ensure_ascii=False, default=str)
    return ask("lot_verdict", prompt, system=BRAIN_SYSTEM, schema=VERDICT_SCHEMA)


PARSE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["year", "make", "model", "trim", "mileage", "price", "title_status", "vin", "issues"],
    "properties": {
        "year": {"type": ["integer", "null"]}, "make": {"type": ["string", "null"]}, "model": {"type": ["string", "null"]},
        "trim": {"type": ["string", "null"]}, "mileage": {"type": ["integer", "null"]}, "price": {"type": ["number", "null"]},
        "title_status": {"type": "string", "enum": ["clean", "rebuilt", "salvage", "unknown"]},
        "vin": {"type": ["string", "null"]}, "issues": {"type": "array", "items": {"type": "string"}},
    },
}


def parse_listing_text(text: str) -> dict | None:
    """Free-text ad (Marketplace / Craigslist copy-paste) → structured fields. Cheap tier."""
    return ask("parse_listing", f"Extract fields from this used-car ad. Unknown → null.\n\n{text}", schema=PARSE_SCHEMA)
