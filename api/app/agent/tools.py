"""Narzędzie send_email, które model wywołuje przez tool calling."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Annotated

from langchain.tools import ToolRuntime, tool
from pydantic import Field

from app.departments import Department
from app.mailer import build_email

EmailSender = Callable[[EmailMessage], Awaitable[None]]


@dataclass
class RequestContext:
    """Dane jednego zgłoszenia przekazywane agentowi przy uruchomieniu.

    Model ich nie widzi i nie może ich zmienić. Narzędzie czyta je przez `runtime.context`
    i zapisuje tu wynik (pola `sent_to` i `summary`).
    """

    request_id: str
    reply_to: str
    original_message: str
    mail_from: str
    send: EmailSender
    sent_to: Department | None = None
    summary: str = ""


@tool
async def send_email(
    to: Annotated[Department, Field(description="Adres działu, do którego trafi zgłoszenie.")],
    subject: Annotated[str, Field(description="Krótki temat wiadomości po polsku.")],
    summary: Annotated[str, Field(description="Jedno zdanie o tym, czego dotyczy zgłoszenie.")],
    runtime: ToolRuntime[RequestContext],
) -> str:
    """Wysyła zgłoszenie e-mailem do wybranego działu. Wywołaj dokładnie raz."""
    context = runtime.context
    if context.sent_to is not None:
        return f"E-mail został już wysłany do {context.sent_to.value}. Zakończ."

    email = build_email(
        request_id=context.request_id,
        mail_from=context.mail_from,
        to=to,
        reply_to=context.reply_to,
        subject=subject,
        summary=summary,
        original_message=context.original_message,
    )
    await context.send(email)
    context.sent_to = to
    context.summary = summary.strip()
    return f"Wysłano e-mail do {to.value}."
