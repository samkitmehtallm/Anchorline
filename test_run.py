from __future__ import annotations

import dataclasses
from datetime import date

from anchorline import config as config_module
from anchorline import run, storage
from anchorline.clock import add_trading_days, iso_now
from anchorline.models import Decision, NewsItem, Trade


def test_cmd_trade_runs_full_loop_with_fake_broker(monkeypatch, isolated_state, fake_broker):
    # Pin the pilot window around "today" so this test doesn't go stale/skip entries
    # as real time passes, and doesn't depend on the brief's hard-coded dates. End the
    # window a few days out so today isn't the pilot's last day (which force-flattens
    # everything regardless of the 3-day rule) — that path gets its own test below.
    today = date.today()
    monkeypatch.setattr(
        config_module, "SETTINGS",
        dataclasses.replace(isolated_state, pilot_start=today, pilot_end=add_trading_days(today, 3)),
    )

    monkeypatch.setattr(run, "AlpacaBroker", lambda: fake_broker)
    monkeypatch.setattr(run.inbox, "process_inbox", lambda: [])

    item = NewsItem(id="n1", symbol="AAPL", source="alpaca", headline="AAPL beats estimates",
                     url="https://example.test/n1", published_at="2026-12-14T12:00:00Z", event_type="earnings")
    fake_broker.set_price("AAPL", 150.0)
    monkeypatch.setattr(run.trader, "fetch_all", lambda watchlist, ciks: [item])
    monkeypatch.setattr(
        run.trader, "decide",
        lambda n: Decision(news_id=n.id, symbol=n.symbol, action="buy", conviction=0.9,
                            source_trust=0.5, score=0.9, reason="beat", model="test",
                            decided_at="2026-12-14T12:00:00Z"),
    )

    run.cmd_trade()

    trades = storage.load("trades")
    assert len(trades) == 1
    assert trades[0]["status"] == "open"
    equity = storage.load("equity")
    assert len(equity) == 1


def test_cmd_trade_flattens_positions_on_last_pilot_day(monkeypatch, isolated_state, fake_broker):
    today = date.today()
    monkeypatch.setattr(
        config_module, "SETTINGS",
        dataclasses.replace(isolated_state, pilot_start=today, pilot_end=today),
    )
    monkeypatch.setattr(run, "AlpacaBroker", lambda: fake_broker)
    monkeypatch.setattr(run.inbox, "process_inbox", lambda: [])
    monkeypatch.setattr(run.trader, "fetch_all", lambda watchlist, ciks: [])

    fake_broker.set_price("MSFT", 300.0)
    fake_broker.submit_bracket_buy("MSFT", 2, 0.045, 0.03)
    # Entered today, with its normal 3-day deadline still days away — the only
    # reason this should close is the pilot window ending today, not the 3-day rule.
    trade = Trade(id="t1", symbol="MSFT", news_id="n1", source="alpaca", event_type="earnings",
                  headline="h", news_url="u", reason="r", qty=2, entry_price=300.0,
                  entry_time=iso_now(), planned_exit_date=str(add_trading_days(today, 2)), status="open")
    storage.save("trades", [trade.to_dict()])

    run.cmd_trade()

    trades = storage.load("trades")
    assert trades[0]["status"] == "closed"
    assert "flattened" in trades[0]["exit_reason"]
    assert fake_broker.get_position("MSFT") is None


def test_cmd_report_refuses_to_send_twice_same_day(monkeypatch, isolated_state):
    sent = []
    monkeypatch.setattr(run.report, "send_daily_report", lambda rule_changes: sent.append(1))

    run.cmd_report()
    run.cmd_report()

    assert len(sent) == 1
