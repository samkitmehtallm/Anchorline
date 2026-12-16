"""Builds and sends the evening report, every run that falls in the report
window, before the US open (per the brief: "each evening before the US
market open"). On a quiet day it still says so, and why.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from anchorline import costs, mailer, storage
from anchorline.clock import IST, now_et


def _today_trades(trades: list[dict], today: date) -> tuple[list[dict], list[dict]]:
    opened_today = [
        t for t in trades
        if t.get("entry_time") and datetime.fromisoformat(t["entry_time"]).astimezone(IST).date() == today
    ]
    closed_today = [
        t for t in trades
        if t.get("exit_time") and datetime.fromisoformat(t["exit_time"]).astimezone(IST).date() == today
    ]
    return opened_today, closed_today


def build_report_body(rule_changes_today: list[dict]) -> tuple[str, str]:
    trades = storage.load("trades")
    today = datetime.now(IST).date()
    opened, closed = _today_trades(trades, today)
    open_positions = [t for t in trades if t["status"] == "open"]
    cost = costs.today_summary()

    lines = [
        f"Anchorline Capital — pilot report for {today.isoformat()}",
        f"(US market opens ~{now_et().strftime('%Y-%m-%d')} 09:30 ET / 8:00pm IST)",
        "",
    ]

    if not opened and not closed:
        lines.append("No trades today. No news cleared the conviction bar for a new position, "
                      "and no open position hit its exit condition — a quiet day was allowed to pass "
                      "without a trade, per the committee's rule that a trade without a good reason "
                      "is worse than no trade.")
    else:
        if opened:
            lines.append(f"Opened {len(opened)} position(s):")
            for t in opened:
                lines.append(
                    f"  • BUY {t['qty']} {t['symbol']} @ {t['entry_price']}\n"
                    f"    Reason: {t['reason']}\n"
                    f"    Source: {t['source']} ({t['event_type']}) — {t['headline']}\n"
                    f"    Link: {t['news_url']}"
                )
        if closed:
            lines.append(f"Closed {len(closed)} position(s):")
            for t in closed:
                pnl = t.get("pnl")
                pnl_str = f"${pnl:+.2f} ({t.get('pnl_pct', 0) * 100:+.2f}%)" if pnl is not None else "n/a"
                lines.append(
                    f"  • SELL {t['symbol']} @ {t.get('exit_price')} — P&L {pnl_str}\n"
                    f"    Exit reason: {t.get('exit_reason')}\n"
                    f"    Original thesis: {t['reason']}"
                )

    lines.append("")
    lines.append(f"Open positions ({len(open_positions)}):")
    if open_positions:
        for t in open_positions:
            lines.append(f"  • {t['symbol']}: {t['qty']} sh, entered {t['entry_time']}, "
                          f"exit deadline {t.get('planned_exit_date')}")
    else:
        lines.append("  • none")

    if rule_changes_today:
        lines.append("")
        lines.append("Rule changes applied from today's emails:")
        for c in rule_changes_today:
            lines.append(f"  • {c.get('note')}")

    lines.append("")
    lines.append(
        f"Running cost today: {cost['llm_calls']} LLM calls, "
        f"≈ ${cost['estimated_usd']:.4f} (estimate; infra is free-tier)."
    )

    completed = sum(1 for t in trades if t["status"] != "open")
    lines.append(f"Completed trades so far: {completed} (committee minimum: 20).")

    subject = f"Anchorline pilot — {today.isoformat()} — {'no trades' if not opened and not closed else f'{len(opened)} opened / {len(closed)} closed'}"
    return subject, "\n".join(lines)


def send_daily_report(rule_changes_today: list[dict]) -> None:
    subject, body = build_report_body(rule_changes_today)
    record = mailer.send_email(subject, body)
    emails = storage.load("emails")
    emails.append(record.__dict__ | {"message_id": f"report-{datetime.now(timezone.utc).isoformat()}"})
    storage.save("emails", emails)
    reports = storage.load("runs")
    reports.append({"at": datetime.now(timezone.utc).isoformat(), "kind": "report", "subject": subject})
    storage.save("runs", reports)
