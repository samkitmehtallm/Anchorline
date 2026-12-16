from __future__ import annotations

from anchorline import report, storage
from anchorline.models import Trade


def test_quiet_day_report_says_so_and_why():
    storage.save("trades", [])
    subject, body = report.build_report_body(rule_changes_today=[])
    assert "no trades" in subject.lower()
    assert "quiet day was allowed to pass" in body


def test_report_lists_opened_and_closed_trades_with_reasons():
    from datetime import datetime
    from anchorline.clock import IST

    today_iso = datetime.now(IST).isoformat()
    opened = Trade(id="t1", symbol="AAPL", news_id="n1", source="alpaca", event_type="earnings",
                   headline="AAPL beats", news_url="https://example.test/a", reason="strong beat",
                   qty=5, entry_price=150.0, entry_time=today_iso, planned_exit_date="2026-12-18",
                   status="open")
    closed = Trade(id="t2", symbol="MSFT", news_id="n2", source="sec_edgar", event_type="filing",
                    headline="MSFT 8-K", news_url="https://example.test/m", reason="material filing",
                    qty=3, entry_price=300.0, exit_price=310.0, entry_time=today_iso,
                    exit_time=today_iso, planned_exit_date="2026-12-17", status="closed",
                    pnl=30.0, pnl_pct=0.01, exit_reason="day-3 deadline reached")
    storage.save("trades", [opened.to_dict(), closed.to_dict()])

    subject, body = report.build_report_body(rule_changes_today=[])
    # Both trades were entered today (the closed one too), so both count as "opened today".
    assert "2 opened" in subject and "1 closed" in subject
    assert "AAPL" in body and "strong beat" in body
    assert "MSFT" in body and "30.00" in body
    assert "Open positions (1)" in body


def test_report_surfaces_todays_rule_changes():
    storage.save("trades", [])
    change = {"note": "set cash_reserve_pct = 0.3", "subject": "Pilot update"}
    _, body = report.build_report_body(rule_changes_today=[change])
    assert "set cash_reserve_pct = 0.3" in body


def test_report_shows_running_cost_and_completed_count():
    storage.save("trades", [])
    from anchorline import costs
    costs.record_calls("anthropic", 4)
    _, body = report.build_report_body(rule_changes_today=[])
    assert "4 LLM calls" in body
    assert "Completed trades so far: 0" in body
