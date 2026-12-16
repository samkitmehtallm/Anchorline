"""Effective rule values: config.py defaults, overlaid with whatever Karthik's
verified emails have changed since (data/rules.json).

Every numeric limit the committee set is read through this module rather
than straight off ``SETTINGS``, so an emailed change ("keep 30% in cash")
takes effect on the very next run without redeploying anything.
"""
from __future__ import annotations

from typing import Any

from anchorline import storage
from anchorline import config

_DEFAULTS: dict[str, Any] = {
    "max_position_pct": config.SETTINGS.max_position_pct,
    "cash_reserve_pct": config.SETTINGS.cash_reserve_pct,
    "max_hold_days": config.SETTINGS.max_hold_days,
    "min_completed_trades": config.SETTINGS.min_completed_trades,
    "entry_size_pct": config.SETTINGS.entry_size_pct,
    "max_new_entries_per_run": config.SETTINGS.max_new_entries_per_run,
    "standing_instructions": [],
}

_BOUNDS: dict[str, tuple[float, float]] = {
    "max_position_pct": (0.01, 0.10),  # the committee's 10% cap is a ceiling, never raised
    "cash_reserve_pct": (0.05, 0.80),
    "max_hold_days": (1, 3),  # 3-day rule is also a ceiling
    "min_completed_trades": (0, 200),
    "entry_size_pct": (0.01, 0.10),
    "max_new_entries_per_run": (0, 10),
}


def effective() -> dict[str, Any]:
    overrides = storage.load("rules")
    merged = dict(_DEFAULTS)
    merged.update({k: v for k, v in overrides.items() if k in _DEFAULTS})
    return merged


def get(name: str) -> Any:
    return effective()[name]


def apply_change(field: str, value: float) -> tuple[bool, str]:
    """Clamp to bounds and persist. Returns (applied, message)."""
    if field not in _BOUNDS:
        return False, f"unknown field '{field}'"
    lo, hi = _BOUNDS[field]
    clamped = max(lo, min(hi, value))
    overrides = storage.load("rules")
    overrides[field] = clamped
    storage.save("rules", overrides)
    note = f"set {field} = {clamped}"
    if clamped != value:
        note += f" (clamped from requested {value}; committee bound is [{lo}, {hi}])"
    return True, note


def add_standing_instruction(text: str) -> None:
    overrides = storage.load("rules")
    instructions = overrides.get("standing_instructions", [])
    instructions.append(text)
    overrides["standing_instructions"] = instructions
    storage.save("rules", overrides)
