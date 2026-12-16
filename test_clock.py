from __future__ import annotations

from datetime import date, timezone

from anchorline.clock import add_trading_days, is_trading_day, parse_iso, trading_days_between


def test_parse_iso_accepts_z_suffix():
    dt = parse_iso("2026-12-14T19:05:00Z")
    assert dt.tzinfo is not None
    assert dt.utcoffset().total_seconds() == 0
    assert dt.astimezone(timezone.utc).hour == 19


def test_parse_iso_accepts_explicit_offset():
    dt = parse_iso("2026-12-14T19:05:00+00:00")
    assert dt.hour == 19


def test_weekend_is_not_a_trading_day():
    assert not is_trading_day(date(2026, 12, 19))  # Saturday
    assert not is_trading_day(date(2026, 12, 20))  # Sunday


def test_christmas_is_not_a_trading_day():
    assert not is_trading_day(date(2026, 12, 25))


def test_add_trading_days_skips_weekend():
    friday = date(2026, 12, 18)
    assert add_trading_days(friday, 1) == date(2026, 12, 21)  # Monday


def test_trading_days_between_excludes_weekend():
    # Mon 14th through Mon 21st (exclusive) spans one weekend -> 5 trading days
    assert trading_days_between(date(2026, 12, 14), date(2026, 12, 21)) == 5
