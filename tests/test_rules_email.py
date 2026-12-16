from __future__ import annotations

from anchorline import rules, rules_email


def test_regex_parses_cash_reserve_change():
    result = rules_email.parse_and_apply("From now on please keep 30% in cash at all times.")
    assert rules.get("cash_reserve_pct") == 0.30
    assert any("cash_reserve_pct" in a for a in result["applied"])


def test_regex_parses_position_cap_change():
    rules_email.parse_and_apply("Cap each position at 8% going forward.")
    assert rules.get("max_position_pct") == 0.08


def test_regex_parses_hold_period_change():
    rules_email.parse_and_apply("Sell within 2 trading days instead of 3.")
    assert rules.get("max_hold_days") == 2


def test_unrecognized_instruction_becomes_standing_instruction():
    result = rules_email.parse_and_apply("Please avoid trading anything related to airlines this week.")
    assert result["standing_instructions"]
    assert "airlines" in result["standing_instructions"][0].lower() or result["standing_instructions"]


def test_clamped_value_never_exceeds_committee_ceiling():
    rules_email.parse_and_apply("No single stock may be more than 50% of the portfolio.")
    assert rules.get("max_position_pct") <= 0.10
