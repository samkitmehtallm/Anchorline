"""Position sizing and the committee's hard limits.

Every rule the brief sets out lives in exactly one place here, so a reviewer
auditing "no single stock may be more than 10% of the portfolio" or
"the account must never run out of cash" can find the one function that
enforces it rather than hunting through the trading loop.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from anchorline import rules
from anchorline.clock import add_trading_days


@dataclass
class SizingResult:
    allowed: bool
    qty: float
    reason: str


def planned_exit_date(entry_date: date) -> date:
    """Day 1 is the entry day; the position must be sold within 3 trading days,
    i.e. by day 3 at the latest — so the forced deadline is 2 trading days later."""
    return add_trading_days(entry_date, int(rules.get("max_hold_days")) - 1)


def is_past_deadline(entry_date: date, today: date) -> bool:
    return today >= planned_exit_date(entry_date)


def size_entry(
    *,
    symbol: str,
    price: float,
    equity: float,
    cash: float,
    existing_position_value: float,
) -> SizingResult:
    if price <= 0:
        return SizingResult(False, 0.0, "no valid price")

    r = rules.effective()
    reserve = equity * r["cash_reserve_pct"]
    spendable_cash = max(0.0, cash - reserve)
    if spendable_cash <= 0:
        return SizingResult(False, 0.0, "cash reserve floor reached — would risk running out of cash")

    target_value = equity * r["entry_size_pct"]
    cap_value = equity * r["max_position_pct"]
    headroom = max(0.0, cap_value - existing_position_value)
    if headroom <= 0:
        return SizingResult(False, 0.0, f"{symbol} is already at the 10% portfolio cap")

    order_value = min(target_value, headroom, spendable_cash)
    # Alpaca rejects fractional quantities on bracket orders ("fractional orders
    # must have order_class=simple") — every entry here is a bracket order (market
    # buy + stop-loss + take-profit), so qty must be a whole share count.
    qty = float(math.floor(order_value / price))
    if qty <= 0:
        return SizingResult(False, 0.0, "sizing rounded to zero whole shares")

    return SizingResult(True, qty, "sized within 10% cap and cash reserve")


def trim_oversized(
    *, symbol: str, position_value: float, equity: float
) -> float | None:
    """Return the dollar amount that must be sold to bring ``symbol`` back
    under the 10% cap (e.g. after a sharp favorable move), or None if fine."""
    cap_value = equity * rules.get("max_position_pct")
    if position_value > cap_value * 1.02:  # small buffer against noisy marks
        return position_value - cap_value
    return None


def min_conviction_floor(completed_trades: int, trading_days_elapsed: int, trading_days_total: int) -> float:
    """The quality bar: "a trade without a good reason is worse than no trade,"
    but the committee also wants >= MIN_COMPLETED_TRADES by the end of the pilot.

    The bar starts strict and only relaxes if the system is genuinely behind
    the pace needed to reach the minimum — and never below a floor, so a slow
    week never turns into indiscriminate trading.
    """
    base = 0.62
    floor = 0.50
    if trading_days_total <= 0:
        return base
    expected_pace = rules.get("min_completed_trades") * (trading_days_elapsed / trading_days_total)
    behind_by = max(0.0, expected_pace - completed_trades)
    relief = min(0.10, behind_by * 0.02)
    return max(floor, base - relief)
