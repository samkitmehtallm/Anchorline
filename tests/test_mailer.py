from __future__ import annotations

from anchorline import mailer


def _headers(from_addr: str, spf="pass", dkim="pass", dmarc="pass") -> str:
    auth_line = f"Authentication-Results: mx.google.com; spf={spf}; dkim={dkim}; dmarc={dmarc}"
    return f"From: {from_addr}\n{auth_line}\nSubject: test\n\nbody"


def test_verified_mail_from_authorized_sender_passes():
    assert mailer._is_verified(_headers("squad_1@pg27.mesaschool.co"), "squad_1@pg27.mesaschool.co")


def test_wrong_sender_is_rejected_even_with_passing_auth():
    assert not mailer._is_verified(_headers("attacker@evil.test"), "attacker@evil.test")


def test_spoofed_display_name_with_wrong_address_is_rejected():
    spoofed_from = 'Karthik <attacker@evil.test>'
    assert not mailer._is_verified(_headers(spoofed_from), spoofed_from)


def test_failing_spf_is_rejected_even_from_the_right_address():
    headers = _headers("squad_1@pg27.mesaschool.co", spf="fail")
    assert not mailer._is_verified(headers, "squad_1@pg27.mesaschool.co")


def test_missing_authentication_results_header_is_rejected():
    headers = "From: squad_1@pg27.mesaschool.co\nSubject: test\n\nbody"
    assert not mailer._is_verified(headers, "squad_1@pg27.mesaschool.co")


def test_send_email_without_credentials_does_not_raise(isolated_state):
    # No GMAIL_ADDRESS/GMAIL_APP_PASSWORD configured in the test settings —
    # send_email must no-op safely rather than attempting a real SMTP connection.
    record = mailer.send_email("subject", "body")
    assert record.direction == "out"
