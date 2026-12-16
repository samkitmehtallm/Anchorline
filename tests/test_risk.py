from __future__ import annotations

from datetime import date

from anchorline import risk, rules


def test_size_entry_respects_10pct_cap():
    result = risk.size_entry(
        symbol="AAPL", price=200.0, equity=100_000, cash=100_000,
        existing_position_value=9_000,
    )
    assert result.allowed
    # Cap is 10% = $10,000; already holding $9,000, so headroom is $1,000 -> 5 shares
    assert result.qty * 200.0 <= 1_000 + 1e-6


def test_size_entry_blocks_when_already_at_cap():
    result = risk.size_entry(
        symbol="AAPL", price=200.0, equity=100_000, cash=100_000,
        existing_position_value=10_000,
    )
    assert not result.allowed
    assert "10%" in result.reason


def test_size_entry_respects_cash_reserve():
    # Reserve is 10% of equity = $10,000; only $9,500 cash left -> nothing spendable
    result = risk.size_entry(
        symbol="AAPL", price=200.0, equity=100_000, cash=9_500,
        existing_position_value=0,
    )
    assert not result.allowed
    assert "cash" in result.reason.lower()


def test_size_entry_produces_whole_shares_for_bracket_orders():
    # Alpaca rejects fractional quantities on bracket orders ("fractional orders
    # must have order_class=simple") — every entry here is a bracket order, so
    # qty must always come out as a whole number, never e.g. 18.4468.
    result = risk.size_entry(
        symbol="NVDA", price=905.4, equity=100_000, cash=100_000,
        existing_position_value=0,
    )
    assert result.allowed
    assert result.qty == float(int(result.qty))
    assert result.qty > 0


def test_size_entry_skips_when_it_floors_to_zero_shares():
    # Entry budget too small to afford even one whole share at this price.
    result = risk.size_entry(
        symbol="BRK.A", price=900_000.0, equity=100_000, cash=100_000,
        existing_position_value=0,
    )
    assert not result.allowed
    assert "zero" in result.reason.lower()


def test_planned_exit_date_skips_weekend():
    # Friday 2026-12-18 entry -> day 3 deadline should land on Tuesday (Mon is a trading day too)
    friday = date(2026, 12, 18)
    deadline = risk.planned_exit_date(friday)
    assert deadline.weekday() < 5
    assert deadline > friday


def test_min_conviction_floor_relaxes_when_behind_pace_but_has_a_floor():
    strict = risk.min_conviction_floor(completed_trades=20, trading_days_elapsed=1, trading_days_total=5)
    behind = risk.min_conviction_floor(completed_trades=0, trading_days_elapsed=4, trading_days_total=5)
    assert behind <= strict
    assert behind >= 0.50


def test_rule_change_clamps_to_committee_bound():
    ok, note = rules.apply_change("max_position_pct", 0.5)  # try to raise above the 10% ceiling
    assert ok
    assert rules.get("max_position_pct") == 0.10
    assert "clamped" in note
