"""US market calendar helpers, in both US Eastern and IST for readability.

No external calendar dependency: NYSE holidays are hard-coded for the pilot
window's calendar year, which is all this build needs. If the pilot window
is pushed into a year not listed here, extend ``_NYSE_HOLIDAYS``.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
IST = ZoneInfo("Asia/Kolkata")

_NYSE_HOLIDAYS_2026 = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
}

MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in _NYSE_HOLIDAYS_2026


def next_trading_day(d: date) -> date:
    nxt = d + timedelta(days=1)
    while not is_trading_day(nxt):
        nxt += timedelta(days=1)
    return nxt


def trading_days_between(start: date, end_exclusive: date) -> int:
    """Count trading days in [start, end_exclusive)."""
    count = 0
    cur = start
    while cur < end_exclusive:
        if is_trading_day(cur):
            count += 1
        cur += timedelta(days=1)
    return count


def add_trading_days(d: date, n: int) -> date:
    cur = d
    while n > 0:
        cur = next_trading_day(cur)
        n -= 1
    return cur


def now_et() -> datetime:
    return datetime.now(ET)


def is_market_open(at: datetime | None = None) -> bool:
    at = at or now_et()
    if not is_trading_day(at.date()):
        return False
    t = at.timetz().replace(tzinfo=None)
    return MARKET_OPEN <= t <= MARKET_CLOSE


def iso_now() -> str:
    return datetime.now(ZoneInfo("UTC")).isoformat()


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, including a trailing ``Z`` (UTC) suffix.

    ``datetime.fromisoformat`` only accepts ``Z`` from Python 3.11 onward;
    news/filing feeds commonly use it, so this normalizes it first rather
    than requiring every caller to remember to, or crashing on older
    interpreters / CI images pinned to an earlier Python.
    """
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)
