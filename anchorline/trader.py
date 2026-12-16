"""Orchestrates one run: reconcile, exit, decide, enter, learn.

``run_once`` is written to be safe to call repeatedly in the same trading
day (e.g. a cron that fires every few minutes): every write is keyed by an
idempotent id (news id, trade id, order id) so a second call in the same
window neither double-trades nor double-reports.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone

from anchorline import costs, risk, rules, storage, trust
from anchorline.broker import AlpacaBroker, BrokerError
from anchorline.clock import iso_now
from anchorline import config
from anchorline.decide import decide
from anchorline.models import Trade
from anchorline.news import fetch_all

log = logging.getLogger(__name__)

# A small, liquid watchlist keeps this a tractable pilot rather than a market-wide scan.
WATCHLIST = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "NFLX", "AVGO"]
WATCHLIST_CIKS = {
    "AAPL": "0000320193", "MSFT": "0000789019", "NVDA": "0001045810",
    "AMZN": "0001018724", "GOOGL": "0001652044", "META": "0001326801",
    "TSLA": "0001318605", "AMD": "0000002488", "NFLX": "0001065280", "AVGO": "0001730168",
}

TAKE_PROFIT_PCT = 0.045
STOP_LOSS_PCT = 0.03


def _today() -> date:
    return datetime.now(timezone.utc).astimezone().date()


def reconcile_closed_trades(broker: AlpacaBroker) -> list[Trade]:
    """Pick up fills on bracket child orders (stop/target hit) that closed a
    trade without this process having initiated the sell itself."""
    trades = [Trade(**t) for t in storage.load("trades")]
    changed = []
    for t in trades:
        if t.status != "open":
            continue
        pos = broker.get_position(t.symbol)
        if pos is not None:
            continue  # still open at the broker
        # Position vanished — a bracket leg must have filled. Look up the exit order.
        order_id = t.exit_order_id or t.entry_order_id
        try:
            order = broker.get_order(order_id) if order_id else None
        except BrokerError:
            order = None
        exit_price = float(order["filled_avg_price"]) if order and order.get("filled_avg_price") else None
        _close_trade(t, exit_price, reason="broker-side stop or target filled")
        changed.append(t)
    if changed:
        storage.save("trades", [t.to_dict() for t in trades])
    return changed


def _close_trade(t: Trade, exit_price: float | None, reason: str) -> None:
    t.status = "closed"
    t.exit_time = iso_now()
    t.exit_reason = reason
    t.exit_price = exit_price
    if exit_price is not None and t.entry_price:
        t.pnl = round((exit_price - t.entry_price) * t.qty, 2)
        t.pnl_pct = round((exit_price - t.entry_price) / t.entry_price, 4)
        trust.record_outcome(
            t.source, t.event_type, profitable=t.pnl > 0, magnitude=abs(t.pnl_pct) * 10
        )


def enforce_exit_rules(broker: AlpacaBroker) -> list[Trade]:
    """Day-3 forced exit and oversized-position trims."""
    trades = [Trade(**t) for t in storage.load("trades")]
    account = broker.get_account()
    today = _today()
    changed = []

    for t in trades:
        if t.status != "open":
            continue
        deadline_date = date.fromisoformat(t.planned_exit_date) if t.planned_exit_date else None
        if deadline_date and risk.is_past_deadline(
            datetime.fromisoformat(t.entry_time).date(), today
        ):
            pos = broker.get_position(t.symbol)
            if pos is None:
                _close_trade(t, None, reason="position already gone at deadline")
            else:
                order = broker.submit_market_sell(t.symbol, pos.qty)
                price = order.get("filled_avg_price") or pos.current_price
                t.exit_order_id = order.get("id")
                _close_trade(t, float(price), reason=f"day-{rules.get('max_hold_days')} deadline reached")
            changed.append(t)
            continue

        pos = broker.get_position(t.symbol)
        if pos is None:
            continue
        trim = risk.trim_oversized(
            symbol=t.symbol, position_value=pos.market_value, equity=account.equity
        )
        if trim and pos.current_price > 0:
            trim_qty = round(trim / pos.current_price, 4)
            if 0 < trim_qty < pos.qty:
                broker.submit_market_sell(t.symbol, trim_qty)
                t.qty -= trim_qty
                log.info("trimmed %s by %.4f shares to respect the 10%% cap", t.symbol, trim_qty)

    if changed:
        storage.save("trades", [t.to_dict() for t in trades])
    return changed


def close_untracked_positions(broker: AlpacaBroker) -> list[str]:
    """Rule: every position must come from a tracked, reasoned trade. Anything
    the broker shows that isn't in trades.json gets closed immediately."""
    trades = [Trade(**t) for t in storage.load("trades")]
    tracked_symbols = {t.symbol for t in trades if t.status == "open"}
    closed = []
    for pos in broker.list_positions():
        if pos.symbol not in tracked_symbols:
            broker.submit_market_sell(pos.symbol, pos.qty)
            closed.append(pos.symbol)
            log.warning("closed untracked position in %s (no matching open trade record)", pos.symbol)
    return closed


def generate_entries(broker: AlpacaBroker, trading_days_elapsed: int, trading_days_total: int) -> list[Trade]:
    trades_all = storage.load("trades")
    seen_ids = set(storage.load("news_seen"))
    open_trades = [Trade(**t) for t in trades_all if t["status"] == "open"]
    completed = sum(1 for t in trades_all if t["status"] != "open")

    news_items = fetch_all(WATCHLIST, WATCHLIST_CIKS)
    new_items = [n for n in news_items if n.id not in seen_ids]

    account = broker.get_account()
    floor = risk.min_conviction_floor(completed, trading_days_elapsed, trading_days_total)

    decisions = []
    for item in new_items:
        d = decide(item)
        decisions.append(d)
        seen_ids.add(item.id)
    storage.save("news_seen", sorted(seen_ids))
    if decisions:
        existing = storage.load("decisions")
        storage.save("decisions", existing + [d.__dict__ for d in decisions])
        provider = "rule_based" if all(d.model == "rule_based" for d in decisions) else config.SETTINGS.llm_provider
        costs.record_calls(provider, len(decisions))

    candidates = sorted(
        (d for d in decisions if d.action == "buy" and d.score >= floor and d.symbol != "MACRO"),
        key=lambda d: d.score,
        reverse=True,
    )

    new_trades: list[Trade] = []
    held_symbols = {t.symbol for t in open_trades}
    for d in candidates[: int(rules.get("max_new_entries_per_run"))]:
        if d.symbol in held_symbols:
            continue  # one open position per symbol at a time keeps risk legible
        item = next(n for n in new_items if n.id == d.news_id)
        try:
            price = broker.latest_trade_price(d.symbol)
        except BrokerError as exc:
            log.warning("could not price %s: %s", d.symbol, exc)
            continue
        pos = broker.get_position(d.symbol)
        sizing = risk.size_entry(
            symbol=d.symbol,
            price=price,
            equity=account.equity,
            cash=account.cash,
            existing_position_value=(pos.market_value if pos else 0.0),
            open_positions_value=sum(p.market_value for p in broker.list_positions()),
        )
        if not sizing.allowed:
            log.info("skipped entry in %s: %s", d.symbol, sizing.reason)
            continue
        order = broker.submit_bracket_buy(d.symbol, sizing.qty, TAKE_PROFIT_PCT, STOP_LOSS_PCT)
        entry_price = float(order.get("filled_avg_price") or price)
        t = Trade(
            id=str(uuid.uuid4())[:8],
            symbol=d.symbol,
            news_id=item.id,
            source=item.source,
            event_type=item.event_type,
            headline=item.headline,
            news_url=item.url,
            reason=d.reason,
            entry_order_id=order.get("id"),
            qty=sizing.qty,
            entry_price=entry_price,
            entry_time=iso_now(),
            planned_exit_date=str(risk.planned_exit_date(_today())),
            status="open",
        )
        new_trades.append(t)
        held_symbols.add(d.symbol)
        account.cash -= sizing.qty * entry_price  # keep local account view in sync for this run

    if new_trades:
        all_trades = trades_all + [t.to_dict() for t in new_trades]
        storage.save("trades", all_trades)
    return new_trades


def record_equity_snapshot(broker: AlpacaBroker) -> None:
    account = broker.get_account()
    snapshot = {
        "at": iso_now(),
        "equity": account.equity,
        "cash": account.cash,
        "portfolio_value": account.portfolio_value,
    }
    storage.append("equity", snapshot)
