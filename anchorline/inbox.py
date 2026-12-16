"""Processes the inbox once per run: verified mail from Karthik's address
changes the rules; anything else is logged, shown on the dashboard, and
never acted on or replied to.
"""
from __future__ import annotations

import logging

from anchorline import mailer, rules_email, storage
from anchorline.clock import iso_now
from anchorline import config
from anchorline.models import EmailRecord, RuleChange

log = logging.getLogger(__name__)


def process_inbox() -> list[RuleChange]:
    seen_ids = {e["message_id"] for e in storage.load("emails")}
    rule_changes: list[RuleChange] = []

    try:
        messages = mailer.fetch_unread_rule_emails()
    except Exception as exc:  # noqa: BLE001 — inbox outage must never crash the trading run
        log.warning("inbox fetch failed: %s", exc)
        return []

    emails_log = storage.load("emails")

    for msg in messages:
        if msg["message_id"] in seen_ids:
            continue

        emails_log.append(
            EmailRecord(
                message_id=msg["message_id"],
                direction="in",
                at=msg["at"],
                from_address=msg["from_address"],
                to_address=config.SETTINGS.gmail_address or "",
                subject=msg["subject"],
                verified=msg["verified"],
                acted_on=False,
            ).__dict__
        )

        if not msg["verified"]:
            log.info("ignoring unverified/other-sender mail: %s <%s>", msg["subject"], msg["from_address"])
            continue

        result = rules_email.parse_and_apply(msg["body"])
        emails_log[-1]["acted_on"] = True

        change = RuleChange(
            received_at=msg["at"],
            from_address=msg["from_address"],
            verified=True,
            subject=msg["subject"],
            raw_excerpt=msg["body"][:500],
            applied_fields={line.split(" = ")[0]: line for line in result["applied"]},
            note="; ".join(result["applied"] + result["standing_instructions"]),
        )
        rule_changes.append(change)

        ack = (
            f"Received and applied.\n\n"
            f"Changes: {'; '.join(result['applied']) or 'none matched a numeric field'}\n"
            f"Standing instructions recorded: {'; '.join(result['standing_instructions']) or 'none'}\n\n"
            f"— Anchorline pilot system"
        )
        try:
            mailer.reply_acknowledging(msg["message_id"], msg["from_address"], msg["subject"], ack)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not send rule-change acknowledgement: %s", exc)

    storage.save("emails", emails_log)
    if rule_changes:
        existing = storage.load("rule_changes")
        storage.save("rule_changes", existing + [c.__dict__ for c in rule_changes])
    return rule_changes
