from __future__ import annotations

from datetime import date

from anchorline import costs


def test_record_calls_accumulates_same_day():
    costs.record_calls("anthropic", 3)
    costs.record_calls("anthropic", 2)
    today = costs.today_summary()
    assert today["date"] == str(date.today())
    assert today["llm_calls"] == 5
    assert today["estimated_usd"] > 0


def test_record_calls_zero_is_a_noop():
    costs.record_calls("anthropic", 0)
    assert costs.today_summary()["llm_calls"] == 0


def test_rule_based_calls_cost_nothing():
    costs.record_calls("rule_based", 10)
    today = costs.today_summary()
    assert today["llm_calls"] == 10
    assert today["estimated_usd"] == 0.0


def test_unknown_provider_falls_back_to_a_conservative_estimate():
    costs.record_calls("some_future_provider", 1)
    assert costs.today_summary()["estimated_usd"] > 0
