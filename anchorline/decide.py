"""Turns a news item into a buy/skip decision with a written, checkable reason.

Primary path: one LLM call per news item (batched upstream by the caller is
unnecessary at pilot scale — a handful of items per run), asked to return
strict JSON. If no LLM key is configured, or the call fails, a conservative
rule-based fallback decides instead, and every affected trade's reason notes
that fact so a reviewer can tell the two apart.

Score formula: 0.65 * conviction + 0.35 * learned source trust — conviction
dominates (it reflects the specific news), but a source the system has
learned to distrust is structurally held back even on a convincing-looking
story.
"""
from __future__ import annotations

import json
import logging
import re

import requests

from anchorline import config
from anchorline.models import Decision, NewsItem
from anchorline.clock import iso_now
from anchorline import trust

log = logging.getLogger(__name__)

_NEGATIVE_WORDS = re.compile(
    r"\b(downgrade|lawsuit|investigation|fraud|recall|miss(es|ed)?|plunge|crash|cuts? guidance|"
    r"layoffs?|bankrupt|probe|resigns?|scandal|delist)\b",
    re.I,
)
_POSITIVE_WORDS = re.compile(
    r"\b(upgrade|beats?|surge|record|raises? guidance|approval|partnership|contract win|"
    r"buyback|strong demand|all-time high)\b",
    re.I,
)

SCORE_WEIGHT_CONVICTION = 0.65
SCORE_WEIGHT_TRUST = 0.35

SYSTEM_PROMPT = """You are a cautious equities analyst for a family office paper-trading pilot.
You will be shown one news headline/snippet about a US-listed stock. Decide whether it justifies
opening a new SHORT-TERM LONG position (never short/sell) that would be closed within 3 trading days.
Respond with strict JSON only, no prose, matching this schema:
{"action": "buy" | "skip", "conviction": <float 0..1>, "reason": "<one or two sentences a committee member can check later>"}
Rules: only "buy" if the news is clearly positive for the stock and specific (not vague or stale).
Macro/legal/negative news, rumors, or anything you are unsure about should be "skip".
Conviction reflects how directly and specifically the news supports a near-term price move, not certainty of profit.
"""


def _rule_based_decision(item: NewsItem) -> tuple[str, float, str]:
    text = f"{item.headline} {item.body}"
    if _NEGATIVE_WORDS.search(text):
        return "skip", 0.2, "Rule-based fallback: headline contains negative/legal language."
    if item.event_type in ("macro", "legal"):
        return "skip", 0.25, f"Rule-based fallback: event type '{item.event_type}' is not a single-stock catalyst."
    if _POSITIVE_WORDS.search(text):
        return "buy", 0.55, "Rule-based fallback: headline matches a known positive-catalyst pattern."
    return "skip", 0.3, "Rule-based fallback: no clear positive catalyst detected in headline."


def _call_anthropic(headline: str, body: str) -> dict | None:
    if not config.SETTINGS.llm_api_key:
        return None
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.SETTINGS.llm_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.SETTINGS.llm_model or "claude-sonnet-5",
                "max_tokens": 300,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": f"Headline: {headline}\nDetail: {body[:800]}"}],
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        return json.loads(text[text.find("{"): text.rfind("}") + 1])
    except Exception as exc:  # noqa: BLE001 — any failure falls through to rule-based
        log.warning("anthropic decision call failed: %s", exc)
        return None


def _call_openai_compatible(headline: str, body: str) -> dict | None:
    if not (config.SETTINGS.llm_api_key and config.SETTINGS.llm_base_url):
        return None
    try:
        resp = requests.post(
            f"{config.SETTINGS.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {config.SETTINGS.llm_api_key}"},
            json={
                "model": config.SETTINGS.llm_model or "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"Headline: {headline}\nDetail: {body[:800]}"},
                ],
                "temperature": 0.1,
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return json.loads(text[text.find("{"): text.rfind("}") + 1])
    except Exception as exc:  # noqa: BLE001
        log.warning("openai-compatible decision call failed: %s", exc)
        return None


def decide(item: NewsItem) -> Decision:
    model_used = "rule_based"
    llm_out = None
    if config.SETTINGS.llm_provider == "anthropic":
        llm_out = _call_anthropic(item.headline, item.body)
        model_used = config.SETTINGS.llm_model or "claude-sonnet-5" if llm_out else model_used
    else:
        llm_out = _call_openai_compatible(item.headline, item.body)
        model_used = config.SETTINGS.llm_model or "openai-compatible" if llm_out else model_used

    if llm_out and llm_out.get("action") in ("buy", "skip"):
        action = llm_out["action"]
        conviction = max(0.0, min(1.0, float(llm_out.get("conviction", 0.0))))
        reason = str(llm_out.get("reason", "")).strip() or "LLM gave no reason text."
        # Long-only sanity check: never let an apparently-negative headline through as a buy.
        if action == "buy" and _NEGATIVE_WORDS.search(item.headline):
            action, conviction = "skip", min(conviction, 0.3)
            reason = f"Overridden to skip: headline contains negative language despite model output. ({reason})"
    else:
        action, conviction, reason = _rule_based_decision(item)
        if llm_out is None and config.SETTINGS.llm_api_key:
            reason += " (LLM call failed or returned unusable output; conservative fallback used.)"

    source_trust = trust.get_trust(item.source, item.event_type)
    score = SCORE_WEIGHT_CONVICTION * conviction + SCORE_WEIGHT_TRUST * source_trust

    return Decision(
        news_id=item.id,
        symbol=item.symbol,
        action=action,
        conviction=round(conviction, 4),
        source_trust=round(source_trust, 4),
        score=round(score, 4),
        reason=reason,
        model=model_used,
        decided_at=iso_now(),
    )
