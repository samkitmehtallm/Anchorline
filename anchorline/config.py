"""Central configuration, read from environment variables / GitHub Actions secrets.

Nothing in this module talks to the network. It just resolves settings and
applies sane, documented defaults so the rest of the codebase never guesses.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date


def _env(name: str, default: str | None = None) -> str | None:
    val = os.environ.get(name)
    return val if val not in (None, "") else default


def _env_float(name: str, default: float) -> float:
    val = os.environ.get(name)
    try:
        return float(val) if val not in (None, "") else default
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    try:
        return int(val) if val not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # --- Alpaca paper broker -------------------------------------------------
    alpaca_key: str | None = field(default_factory=lambda: _env("ALPACA_API_KEY"))
    alpaca_secret: str | None = field(default_factory=lambda: _env("ALPACA_SECRET_KEY"))
    # Paper endpoint is hard-coded on purpose: this build must never touch a live account.
    alpaca_base_url: str = "https://paper-api.alpaca.markets"
    alpaca_data_url: str = "https://data.alpaca.markets"

    # --- LLM decision engine --------------------------------------------------
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "anthropic"))
    llm_model: str | None = field(default_factory=lambda: _env("LLM_MODEL"))
    llm_api_key: str | None = field(default_factory=lambda: _env("LLM_API_KEY"))
    llm_base_url: str | None = field(default_factory=lambda: _env("LLM_BASE_URL"))

    # --- Email: outbound reports + inbound rule-change instructions -----------
    gmail_address: str | None = field(default_factory=lambda: _env("GMAIL_ADDRESS"))
    gmail_app_password: str | None = field(default_factory=lambda: _env("GMAIL_APP_PASSWORD"))
    report_recipient: str = field(
        default_factory=lambda: _env("REPORT_RECIPIENT", "squad_1@pg27.mesaschool.co")
    )
    authorized_sender: str = field(
        default_factory=lambda: _env("AUTHORIZED_SENDER", "squad_1@pg27.mesaschool.co")
    )

    # --- Dashboard --------------------------------------------------------
    dashboard_url: str | None = field(default_factory=lambda: _env("DASHBOARD_URL"))

    # --- Pilot window & committee rules (overridable by email, see rules_email.py)
    pilot_start: date = field(
        default_factory=lambda: date.fromisoformat(_env("PILOT_START", "2026-12-14"))
    )
    pilot_end: date = field(
        default_factory=lambda: date.fromisoformat(_env("PILOT_END", "2026-12-18"))
    )

    max_position_pct: float = field(default_factory=lambda: _env_float("MAX_POSITION_PCT", 0.10))
    cash_reserve_pct: float = field(default_factory=lambda: _env_float("CASH_RESERVE_PCT", 0.10))
    max_hold_days: int = field(default_factory=lambda: _env_int("MAX_HOLD_DAYS", 3))
    min_completed_trades: int = field(
        default_factory=lambda: _env_int("MIN_COMPLETED_TRADES", 20)
    )
    entry_size_pct: float = field(default_factory=lambda: _env_float("ENTRY_SIZE_PCT", 0.06))
    max_new_entries_per_run: int = field(
        default_factory=lambda: _env_int("MAX_NEW_ENTRIES_PER_RUN", 5)
    )

    state_dir: str = field(default_factory=lambda: _env("STATE_DIR", "data"))
    dry_run: bool = field(default_factory=lambda: _env("DRY_RUN", "") == "1")

    def require_broker(self) -> None:
        if not (self.alpaca_key and self.alpaca_secret):
            raise RuntimeError(
                "ALPACA_API_KEY / ALPACA_SECRET_KEY are not set — add Alpaca PAPER keys "
                "as repository secrets. This project must never be pointed at a live account."
            )


SETTINGS = Settings()
