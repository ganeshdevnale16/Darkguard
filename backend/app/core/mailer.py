"""Outbound email. `console` backend (default) logs messages; `smtp` sends them.

Configure with DG_MAIL_BACKEND=smtp, DG_SMTP_HOST, DG_SMTP_PORT, DG_SMTP_USER,
DG_SMTP_PASSWORD, DG_MAIL_FROM. Amazon SES works through its SMTP interface.
"""
import logging
import os
import smtplib
from email.message import EmailMessage

log = logging.getLogger("darkguard.mail")
OUTBOX: list[dict] = []  # console backend keeps the last messages for local development and tests


def send(to: str, subject: str, body: str) -> None:
    backend = os.environ.get("DG_MAIL_BACKEND", "console")
    if backend == "smtp":
        msg = EmailMessage()
        msg["From"] = os.environ.get("DG_MAIL_FROM", "no-reply@darkguard.local")
        msg["To"], msg["Subject"] = to, subject
        msg.set_content(body)
        with smtplib.SMTP(os.environ["DG_SMTP_HOST"], int(os.environ.get("DG_SMTP_PORT", "587"))) as s:
            s.starttls()
            if os.environ.get("DG_SMTP_USER"):
                s.login(os.environ["DG_SMTP_USER"], os.environ["DG_SMTP_PASSWORD"])
            s.send_message(msg)
        return
    OUTBOX.append({"to": to, "subject": subject, "body": body})
    del OUTBOX[:-50]
    log.info("email to=%s subject=%s\n%s", to, subject, body)
