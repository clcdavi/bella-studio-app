"""Envío de emails por SMTP. Sirve cualquier proveedor (Cloudflare, Resend, SES, etc.)."""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from app.config import get_settings

TIMEOUT_SECONDS = 15


def _send(msg: EmailMessage) -> None:
    s = get_settings()
    if s.smtp_security == "ssl":
        smtp = smtplib.SMTP_SSL(
            s.smtp_host, s.smtp_port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
        )
    else:
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT_SECONDS)
    with smtp:
        if s.smtp_security == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


async def send(to: str, subject: str, text: str) -> None:
    """Lanza `OSError` o `smtplib.SMTPException` (subclase de OSError) si no se pudo enviar."""
    mail_from = get_settings().mail_from
    msg = EmailMessage()
    msg["From"] = mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=parseaddr(mail_from)[1].rpartition("@")[2] or None)
    msg.set_content(text)
    await asyncio.to_thread(_send, msg)
