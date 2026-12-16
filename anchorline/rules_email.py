"""Turn an inbound email from Karthik into one or more rule changes.

Two parsers run on every verified message:

1. A deterministic regex pass that recognizes common, concrete phrasings
   ("keep 30% in cash", "no more than 3 trades a day", "cap each position at
   8%"). This is what actually moves a numeric limit — it can't be fooled by
   a model having an off day.
2. An LLM pass (if configured) that maps looser language onto the same
   fields, for phrasing the regex doesn't recognize. Anything neither parser
   can map to a known field becomes a standing instruction for the news
   analyst (stored, surfaced on the dashboard and in the daily report) rather
   than silently dropped.
"""
from __future__ import annotations

import json
import re

import requests

from anchorline import rules
from anchorline import config

_PCT = r"(\d+(?:\.\d+)?)\s*%"

_PATTERNS: list[tuple[re.Pattern, str, bool]] = [
    # (pattern, field, value_is_percent)
    (re.compile(rf"keep\s+{_PCT}\s+(?:in\s+)?cash", re.I), "cash_reserve_pct", True),
    (re.compile(rf"cash\s+reserve\s+of\s+{_PCT}", re.I), "cash_reserve_pct", True),
    (re.compile(rf"cap\s+(?:each\s+)?position(?:s)?\s+at\s+{_PCT}", re.I), "max_position_pct", True),
    (re.compile(
        rf"no\s+(?:single\s+)?(?:stock|position)s?\s+(?:may\s+be\s+)?(?:above|over|more\s+than)\s+{_PCT}",
        re.I,
    ), "max_position_pct", True),
    (re.compile(r"hold(?:ing)?\s+(?:period|window)?\s*(?:of\s+)?(\d+)\s+trading\s+days?", re.I),
     "max_hold_days", False),
    (re.compile(r"sell\s+within\s+(\d+)\s+trading\s+days?", re.I), "max_hold_days", False),
    (re.compile(r"at\s+least\s+(\d+)\s+(?:completed\s+)?trades", re.I), "min_completed_trades", False),
    (re.compile(rf"size\s+(?:each\s+)?entry\s+at\s+{_PCT}", re.I), "entry_size_pct", True),
    (re.compile(r"no\s+more\s+than\s+(\d+)\s+(?:new\s+)?trades?\s+(?:a|per)\s+day", re.I),
     "max_new_entries_per_run", False),
]

_LLM_SYSTEM = """You translate an email changing the rules of a trading pilot into structured changes.
Known numeric fields: max_position_pct, cash_reserve_pct, max_hold_days, min_completed_trades,
entry_size_pct, max_new_entries_per_run (percentages as decimals, e.g. 10% -> 0.10).
Respond with strict JSON only: {"changes": [{"field": "...", "value": <number>}], "standing_instructions": ["..."]}
Put anything that doesn't map cleanly onto a known field into standing_instructions instead of guessing a field.
"""


def _regex_pass(body: str) -> list[tuple[str, float]]:
    changes = []
    for pattern, field, is_pct in _PATTERNS:
        m = pattern.search(body)
        if m:
            value = float(m.group(1))
            if is_pct:
                value /= 100.0
            changes.append((field, value))
    return changes


def _llm_pass(body: str) -> dict:
    if not config.SETTINGS.llm_api_key:
        return {"changes": [], "standing_instructions": []}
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
                "max_tokens": 400,
                "system": _LLM_SYSTEM,
                "messages": [{"role": "user", "content": body[:2000]}],
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        return json.loads(text[text.find("{"): text.rfind("}") + 1])
    except Exception:  # noqa: BLE001 — a parsing miss just means fewer fields recognized
        return {"changes": [], "standing_instructions": []}


def parse_and_apply(body: str) -> dict:
    """Returns a summary dict: {"applied": [...], "standing_instructions": [...]}."""
    applied: list[str] = []
    seen_fields: set[str] = set()

    for field, value in _regex_pass(body):
        ok, note = rules.apply_change(field, value)
        if ok:
            applied.append(note)
            seen_fields.add(field)

    llm_result = _llm_pass(body)
    for change in llm_result.get("changes", []):
        field = change.get("field")
        if field in seen_fields or field is None:
            continue  # the deterministic parser already handled this field — don't double-apply
        try:
            ok, note = rules.apply_change(field, float(change["value"]))
        except (KeyError, TypeError, ValueError):
            continue
        if ok:
            applied.append(note)
            seen_fields.add(field)

    standing = llm_result.get("standing_instructions", [])
    for instruction in standing:
        rules.add_standing_instruction(str(instruction))

    if not applied and not standing:
        standing = ["Email received but no actionable rule change could be identified; logged for human review."]

    return {"applied": applied, "standing_instructions": standing}
