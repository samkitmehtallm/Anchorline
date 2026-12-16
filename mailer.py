"""Send the evening report and read the inbox for Karthik's rule-change mail.

Gmail only (IMAP + SMTP over app password), matching the committee's
``squad_1@pg27.mesaschool.co`` address for both directions. Sender
verification uses the ``Authentication-Results`` header Gmail stamps on
every inbound message — SPF/DKIM/DMARC must all confirm the authorized
domain before a message is treated as a real rule change.
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import smtplib
from email.header import decode_header
from email.mime.text import MIMEText
from email.utils import parseaddr

from anchorline import config
from anchorline.clock import iso_now
from anchorline.models import EmailRecord

log = logging.getLogger(__name__)

IMAP_HOST = "imap.gmail.com"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587


def send_email(subject: str, body: str, to_address: str | None = None) -> EmailRecord:
    to_address = to_address or config.SETTINGS.report_recipient
    record = EmailRecord(
        message_id="",
        direction="out",
        at=iso_now(),
        from_address=config.SETTINGS.gmail_address or "",
        to_address=to_address,
        subject=subject,
    )
    if not (config.SETTINGS.gmail_address and config.SETTINGS.gmail_app_password):
        log.warning("GMAIL_ADDRESS/GMAIL_APP_PASSWORD not set — report not sent: %s", subject)
        return record

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = config.SETTINGS.gmail_address
    msg["To"] = to_address

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as server:
        server.starttls()
        server.login(config.SETTINGS.gmail_address, config.SETTINGS.gmail_app_password)
        server.sendmail(config.SETTINGS.gmail_address, [to_address], msg.as_string())
    return record


def _decode(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    out = []
    for text, enc in parts:
        out.append(text.decode(enc or "utf-8", errors="replace") if isinstance(text, bytes) else text)
    return "".join(out)


def _is_verified(headers: str, from_addr: str) -> bool:
    """Gmail stamps ``Authentication-Results`` with spf/dkim/dmarc verdicts.
    All three must pass and the visible From must match the authorized sender,
    so a spoofed display-name can't pass as the real one."""
    if parseaddr(from_addr)[1].lower() != config.SETTINGS.authorized_sender.lower():
        return False
    auth = re.search(r"Authentication-Results:.*", headers, re.I)
    if not auth:
        return False
    text = auth.group(0)
    return bool(
        re.search(r"spf=pass", text, re.I)
        and re.search(r"dkim=pass", text, re.I)
        and re.search(r"dmarc=pass", text, re.I)
    )


def fetch_unread_rule_emails() -> list[dict]:
    """Returns raw dicts: {message_id, from_address, subject, body, verified, at}."""
    if not (config.SETTINGS.gmail_address and config.SETTINGS.gmail_app_password):
        return []
    out = []
    with imaplib.IMAP4_SSL(IMAP_HOST) as imap:
        imap.login(config.SETTINGS.gmail_address, config.SETTINGS.gmail_app_password)
        imap.select("INBOX")
        status, data = imap.search(None, "UNSEEN")
        if status != "OK":
            return []
        for num in data[0].split():
            status, msg_data = imap.fetch(num, "(RFC822)")
            if status != "OK" or not msg_data or not msg_data[0]:
                continue
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)
            from_addr = _decode(msg.get("From"))
            subject = _decode(msg.get("Subject"))
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode(
                            part.get_content_charset() or "utf-8", errors="replace"
                        )
                        break
            else:
                payload = msg.get_payload(decode=True)
                body = payload.decode(msg.get_content_charset() or "utf-8", errors="replace") if payload else ""

            out.append(
                {
                    "message_id": _decode(msg.get("Message-ID")) or f"no-id-{num.decode()}",
                    "from_address": from_addr,
                    "subject": subject,
                    "body": body,
                    "verified": _is_verified(raw.decode("utf-8", errors="replace"), from_addr),
                    "at": iso_now(),
                }
            )
    return out


def reply_acknowledging(original_message_id: str, to_address: str, subject: str, body: str) -> None:
    send_email(f"Re: {subject}", body, to_address=to_address)
