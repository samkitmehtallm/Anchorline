"""Running-cost tracking: "the cost of running the system each day," per the brief.

This is intentionally approximate — exact token accounting would need the
provider's usage field threaded through every call site. Instead each LLM
call is counted and multiplied by a documented per-call estimate, which is
enough for the committee to see the pilot's operating cost is near zero on
free-tier models and modest on paid ones. The estimate and the provider are
always shown together so nobody mistakes it for a precise invoice.
"""
from __future__ import annotations

from datetime import date

from anchorline import storage

# Rough $/call estimates for a short classification prompt (few hundred tokens in/out).
_PER_CALL_USD = {
    "anthropic": 0.004,
    "openai_compatible": 0.001,
    "rule_based": 0.0,
}


def record_calls(provider: str, call_count: int) -> None:
    if call_count <= 0:
        return
    today = str(date.today())
    costs = storage.load("costs")
    per_call = _PER_CALL_USD.get(provider, 0.002)
    row = next((c for c in costs if c["date"] == today), None)
    if row is None:
        row = {"date": today, "llm_calls": 0, "estimated_usd": 0.0, "infra_usd": 0.0}
        costs.append(row)
    row["llm_calls"] += call_count
    row["estimated_usd"] = round(row["estimated_usd"] + per_call * call_count, 4)
    storage.save("costs", costs)


def today_summary() -> dict:
    today = str(date.today())
    costs = storage.load("costs")
    row = next((c for c in costs if c["date"] == today), None)
    return row or {"date": today, "llm_calls": 0, "estimated_usd": 0.0, "infra_usd": 0.0}
