"""Budowanie wiadomości e-mail i wysyłka przez SMTP."""

from email.message import EmailMessage

import aiosmtplib

from app.config import Settings
from app.departments import Department

MAX_SUBJECT_LENGTH = 120


def build_email(
    *,
    request_id: str,
    mail_from: str,
    to: Department,
    reply_to: str,
    subject: str,
    summary: str,
    original_message: str,
) -> EmailMessage:
    """Składa wiadomość dla działu. Odpowiedź na nią trafi do nadawcy zgłoszenia (Reply-To)."""
    email = EmailMessage()
    email["From"] = mail_from
    email["To"] = to.value
    email["Reply-To"] = reply_to
    email["X-Request-ID"] = request_id  # łączy e-mail z odpowiedzią API i logiem
    # Temat pochodzi od modelu: usuwamy znaki nowej linii (nagłówek) i przycinamy długość.
    email["Subject"] = " ".join(subject.split())[:MAX_SUBJECT_LENGTH] or "Nowe zgłoszenie"
    email.set_content(
        f"Podsumowanie: {summary.strip()}\n"
        f"Nadawca: {reply_to}\n"
        "\n"
        "Treść zgłoszenia:\n"
        f"{original_message}\n"
    )
    return email


async def send_via_smtp(email: EmailMessage, settings: Settings) -> None:
    await aiosmtplib.send(
        email,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        timeout=settings.smtp_timeout_s,
    )
