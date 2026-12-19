"""Narzędzie send_email, które model wywołuje przez tool calling."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.message import EmailMessage

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.departments import Department
from app.mailer import build_email

EmailSender = Callable[[EmailMessage], Awaitable[None]]

TOOL_DESCRIPTION = "Wysyła zgłoszenie e-mailem do wybranego działu. Wywołaj dokładnie raz."
INVALID_ARGS_MESSAGE = (
    "Błędne argumenty. Pole 'to' musi być jednym z adresów: "
    + ", ".join(d.value for d in Department)
    + ". Wywołaj send_email ponownie."
)


class SendEmailArgs(BaseModel):
    """Argumenty widoczne dla modelu. Adresu nadawcy tu nie ma: ustawia go kod."""

    to: Department = Field(description="Adres działu, do którego trafi zgłoszenie.")
    subject: str = Field(description="Krótki temat wiadomości po polsku.")
    summary: str = Field(description="Jedno zdanie o tym, czego dotyczy zgłoszenie.")


@dataclass
class RoutingOutcome:
    """Zapis tego, co narzędzie zrobiło w ramach jednego żądania."""

    sent_to: Department | None = None
    summary: str = ""


def make_send_email_tool(
    *,
    reply_to: str,
    original_message: str,
    mail_from: str,
    send: EmailSender,
    outcome: RoutingOutcome,
) -> StructuredTool:
    """Tworzy narzędzie dla jednego żądania.

    Adres nadawcy i oryginalna treść są zaszyte w narzędziu, więc model nie może ich
    zmienić. Model podaje tylko: to, subject, summary.
    """

    async def send_email(to: Department, subject: str, summary: str) -> str:
        if outcome.sent_to is not None:
            return f"E-mail został już wysłany do {outcome.sent_to.value}. Zakończ."

        email = build_email(
            mail_from=mail_from,
            to=to,
            reply_to=reply_to,
            subject=subject,
            summary=summary,
            original_message=original_message,
        )
        await send(email)
        outcome.sent_to = to
        outcome.summary = summary.strip()
        return f"Wysłano e-mail do {to.value}."

    return StructuredTool.from_function(
        coroutine=send_email,
        name="send_email",
        description=TOOL_DESCRIPTION,
        args_schema=SendEmailArgs,
        # Błąd walidacji (np. adres spoza listy) wraca do modelu jako tekst, a nie wyjątek.
        handle_validation_error=INVALID_ARGS_MESSAGE,
    )
