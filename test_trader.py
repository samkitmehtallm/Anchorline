from __future__ import annotations

from datetime import date, timedelta

from anchorline import storage, trader
from anchorline.models import Decision, NewsItem, Trade


def _news_item(symbol="AAPL", source="alpaca", event_type="earnings") -> NewsItem:
    return NewsItem(
        id="n1", symbol=symbol, source=source, headline="AAPL beats on strong demand",
        url="https://example.test/n1", published_at="2026-12-14T12:00:00Z",
        body="", event_type=event_type,
    )


def test_generate_entries_opens_a_position_from_a_buy_decision(fake_broker, monkeypatch):
    fake_broker.set_price("AAPL", 200.0)
    item = _news_item()
    monkeypatch.setattr(trader, "fetch_all", lambda watchlist, ciks: [item])
    monkeypatch.setattr(
        trader, "decide",
        lambda n: Decision(news_id=n.id, symbol=n.symbol, action="buy", conviction=0.9,
                            source_trust=0.5, score=0.9, reason="strong demand beat",
                            model="test", decided_at="2026-12-14T12:00:00Z"),
    )
    new_trades = trader.generate_entries(fake_broker, trading_days_elapsed=1, trading_days_total=5)
    assert len(new_trades) == 1
    t = new_trades[0]
    assert t.symbol == "AAPL"
    assert t.reason == "strong demand beat"
    assert t.news_url == item.url
    assert t.qty > 0
    trades = storage.load("trades")
    assert len(trades) == 1 and trades[0]["status"] == "open"


def test_generate_entries_skips_low_conviction(fake_broker, monkeypatch):
    fake_broker.set_price("AAPL", 200.0)
    item = _news_item()
    monkeypatch.setattr(trader, "fetch_all", lambda watchlist, ciks: [item])
    monkeypatch.setattr(
        trader, "decide",
        lambda n: Decision(news_id=n.id, symbol=n.symbol, action="skip", conviction=0.1,
                            source_trust=0.5, score=0.1, reason="not specific enough",
                            model="test", decided_at="2026-12-14T12:00:00Z"),
    )
    new_trades = trader.generate_entries(fake_broker, trading_days_elapsed=1, trading_days_total=5)
    assert new_trades == []


def test_generate_entries_never_doubles_up_same_symbol(fake_broker, monkeypatch):
    fake_broker.set_price("AAPL", 200.0)
    existing = Trade(id="t1", symbol="AAPL", news_id="old", source="alpaca", event_type="earnings",
                      headline="old", news_url="u", reason="r", qty=10, entry_price=190.0,
                      entry_time="2026-12-14T12:00:00Z", planned_exit_date="2026-12-16", status="open")
    storage.save("trades", [existing.to_dict()])
    item = _news_item()
    monkeypatch.setattr(trader, "fetch_all", lambda watchlist, ciks: [item])
    monkeypatch.setattr(
        trader, "decide",
        lambda n: Decision(news_id=n.id, symbol=n.symbol, action="buy", conviction=0.95,
                            source_trust=0.5, score=0.95, reason="great news",
                            model="test", decided_at="2026-12-14T12:00:00Z"),
    )
    new_trades = trader.generate_entries(fake_broker, trading_days_elapsed=1, trading_days_total=5)
    assert new_trades == []  # already holding AAPL


def test_enforce_exit_rules_forces_exit_past_deadline(fake_broker):
    fake_broker.set_price("MSFT", 300.0)
    fake_broker.submit_bracket_buy("MSFT", 10, 0.045, 0.03)
    old_entry = (date.today() - timedelta(days=10)).isoformat() + "T12:00:00+00:00"
    past_deadline = (date.today() - timedelta(days=1)).isoformat()
    trade = Trade(id="t2", symbol="MSFT", news_id="n2", source="alpaca", event_type="earnings",
                  headline="h", news_url="u", reason="r", qty=10, entry_price=300.0,
                  entry_time=old_entry, planned_exit_date=past_deadline, status="open")
    storage.save("trades", [trade.to_dict()])

    changed = trader.enforce_exit_rules(fake_broker)
    assert len(changed) == 1
    assert changed[0].status == "closed"
    assert "deadline" in changed[0].exit_reason


def test_close_untracked_positions_closes_anything_not_in_trades_json(fake_broker):
    fake_broker.set_price("NVDA", 900.0)
    fake_broker.submit_bracket_buy("NVDA", 1, 0.045, 0.03)
    storage.save("trades", [])  # no record of this position at all

    closed = trader.close_untracked_positions(fake_broker)
    assert closed == ["NVDA"]
    assert fake_broker.get_position("NVDA") is None


def test_reconcile_closed_trades_picks_up_broker_side_exit(fake_broker):
    fake_broker.set_price("TSLA", 400.0)
    order = fake_broker.submit_bracket_buy("TSLA", 5, 0.045, 0.03)
    trade = Trade(id="t3", symbol="TSLA", news_id="n3", source="alpaca", event_type="earnings",
                  headline="h", news_url="u", reason="r", qty=5, entry_price=400.0,
                  entry_time="2026-12-14T12:00:00Z", planned_exit_date="2026-12-17",
                  entry_order_id=order["id"], status="open")
    storage.save("trades", [trade.to_dict()])

    # Simulate the bracket's take-profit leg having filled, closing the position at the broker.
    fake_broker.positions.pop("TSLA")

    changed = trader.reconcile_closed_trades(fake_broker)
    assert len(changed) == 1
    assert changed[0].status == "closed"
    assert changed[0].pnl is not None
