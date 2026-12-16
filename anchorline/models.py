"""Plain dataclasses for everything persisted to data/*.json.

Kept deliberately simple (dict-friendly, no ORM) because the state directory
*is* the audit trail: every file is committed to git on every run, so a
reviewer can `git log` their way through what the system believed and did.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

TradeStatus = Literal["open", "closed", "closed_forced", "closed_untracked"]


@dataclass
class NewsItem:
    id: str
    symbol: str
    source: str
    headline: str
    url: str
    published_at: str  # ISO8601
    body: str = ""
    event_type: str = "other"  # e.g. earnings, guidance, filing, macro, analyst, legal


@dataclass
class Decision:
    news_id: str
    symbol: str
    action: Literal["buy", "skip"]
    conviction: float  # 0..1, from the LLM
    source_trust: float  # 0..1, learned prior for this (source, event_type)
    score: float  # weighted combination used against the day's bar
    reason: str  # the written reason a reviewer can check later
    model: str
    decided_at: str


@dataclass
class Trade:
    id: str
    symbol: str
    news_id: str
    source: str
    event_type: str
    headline: str
    news_url: str
    reason: str
    entry_order_id: str | None = None
    exit_order_id: str | None = None
    qty: float = 0.0
    entry_price: float | None = None
    exit_price: float | None = None
    entry_time: str | None = None
    exit_time: str | None = None
    planned_exit_date: str | None = None  # day-3 deadline, see risk.py
    status: TradeStatus = "open"
    pnl: float | None = None
    pnl_pct: float | None = None
    exit_reason: str | None = None  # e.g. "day-3 deadline", "stop", "target", "untracked"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceTrust:
    """Beta-distribution style win/loss counters per (source, event_type)."""

    source: str
    event_type: str
    wins: float = 1.0  # prior pseudo-count, so a brand-new source starts near neutral
    losses: float = 1.0

    @property
    def trust(self) -> float:
        return self.wins / (self.wins + self.losses)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"trust": round(self.trust, 4)}


@dataclass
class RuleChange:
    received_at: str
    from_address: str
    verified: bool
    subject: str
    raw_excerpt: str
    applied_fields: dict[str, Any] = field(default_factory=dict)
    note: str = ""


@dataclass
class EmailRecord:
    message_id: str
    direction: Literal["in", "out"]
    at: str
    from_address: str
    to_address: str
    subject: str
    verified: bool | None = None
    acted_on: bool = False
