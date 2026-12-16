"""Single entrypoint, invoked by GitHub Actions on two schedules:

  python -m anchorline.run trade    reconcile, exits, inbox, new entries   (every ~10 min, US market hours)
  python -m anchorline.run report   send the evening report, once/day     (daily, ~19:00 IST / 08:30 ET)

Both subcommands are idempotent: re-running ``trade`` in the same window
reconciles against the broker's current state rather than replaying actions,
and ``report`` refuses to send twice for the same IST calendar date.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

from anchorline import inbox, report, storage, trader
from anchorline.broker import AlpacaBroker
from anchorline.clock import IST, now_et, is_trading_day, trading_days_between
from anchorline import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("anchorline.run")


def _pilot_progress() -> tuple[int, int]:
    today = now_et().date()
    total = trading_days_between(config.SETTINGS.pilot_start, config.SETTINGS.pilot_end) + (
        1 if is_trading_day(config.SETTINGS.pilot_end) else 0
    )
    elapsed = trading_days_between(config.SETTINGS.pilot_start, min(today, config.SETTINGS.pilot_end)) + (
        1 if is_trading_day(today) and config.SETTINGS.pilot_start <= today <= config.SETTINGS.pilot_end else 0
    )
    return max(0, elapsed), max(1, total)


def cmd_trade() -> None:
    broker = AlpacaBroker()
    rule_changes = inbox.process_inbox()

    trader.close_untracked_positions(broker)
    trader.reconcile_closed_trades(broker)
    trader.enforce_exit_rules(broker)

    today = now_et().date()
    within_window = config.SETTINGS.pilot_start <= today <= config.SETTINGS.pilot_end
    if within_window and is_trading_day(today):
        elapsed, total = _pilot_progress()
        new_trades = trader.generate_entries(broker, elapsed, total)
        log.info("opened %d new position(s)", len(new_trades))
    else:
        log.info("outside the pilot trading window (%s–%s) — no new entries this run",
                  config.SETTINGS.pilot_start, config.SETTINGS.pilot_end)

    if today >= config.SETTINGS.pilot_end and is_trading_day(today):
        _flatten_remaining(broker)

    trader.record_equity_snapshot(broker)

    if rule_changes:
        storage.append("runs", {
            "at": now_et().isoformat(),
            "kind": "rule_change",
            "count": len(rule_changes),
        })


def _flatten_remaining(broker: AlpacaBroker) -> None:
    """Flat by Friday close, per the brief's implicit requirement that the
    pilot's final state is fully reconciled, not holding open risk past the window."""
    from anchorline.models import Trade

    trades = [Trade(**t) for t in storage.load("trades")]
    changed = False
    for t in trades:
        if t.status != "open":
            continue
        pos = broker.get_position(t.symbol)
        if pos is None:
            continue
        order = broker.submit_market_sell(t.symbol, pos.qty)
        price = float(order.get("filled_avg_price") or pos.current_price)
        t.exit_order_id = order.get("id")
        t.status = "closed"
        t.exit_time = now_et().isoformat()
        t.exit_price = price
        t.exit_reason = "pilot window closed — flattened"
        if t.entry_price:
            t.pnl = round((price - t.entry_price) * t.qty, 2)
            t.pnl_pct = round((price - t.entry_price) / t.entry_price, 4)
        changed = True
    if changed:
        storage.save("trades", [t.to_dict() for t in trades])


def cmd_report() -> None:
    today_str = datetime.now(IST).date().isoformat()
    already = [r for r in storage.load("runs") if r.get("kind") == "report" and r.get("date") == today_str]
    if already:
        log.info("report already sent today (%s); skipping", today_str)
        return
    rule_changes_today = [
        c for c in storage.load("rule_changes")
        if datetime.fromisoformat(c["received_at"]).astimezone(IST).date().isoformat() == today_str
    ]
    report.send_daily_report(rule_changes_today)
    storage.append("runs", {"at": datetime.now(IST).isoformat(), "kind": "report", "date": today_str})
    log.info("evening report sent for %s", today_str)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anchorline")
    parser.add_argument("mode", choices=["trade", "report"])
    args = parser.parse_args(argv)

    try:
        if args.mode == "trade":
            cmd_trade()
        else:
            cmd_report()
    except Exception:
        log.exception("run failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
