"""Agent LangChain: model, narzędzie send_email i kontekst jednego zgłoszenia."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Annotated, Any

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, before_model
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models import BaseChatModel
from langchain_ollama import ChatOllama
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from pydantic import Field

from app.config import Settings
from app.departments import Department
from app.mailer import build_email

# Prompt systemowy leży obok jako zwykły tekst, żeby dało się go czytać i zmieniać bez kodu.
SYSTEM_PROMPT = (Path(__file__).parent / "system_prompt.md").read_text(encoding="utf-8")

# Typowo wystarcza jedno wywołanie (wybór działu). Reszta to zapas na poprawkę błędnego adresu.
MAX_MODEL_CALLS = 3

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
    # Model może zwrócić kilka wywołań naraz, a LangChain wykonuje je równolegle.
    # Blokada sprawia, że sprawdzenie i wysyłka idą po kolei, więc wychodzi jeden e-mail.
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


RoutingAgent = CompiledStateGraph[Any, RequestContext, Any, Any]


@tool
async def send_email(
    to: Annotated[Department, Field(description="Adres działu, do którego trafi zgłoszenie.")],
    subject: Annotated[str, Field(description="Krótki temat wiadomości po polsku.")],
    summary: Annotated[str, Field(description="Jedno zdanie o tym, czego dotyczy zgłoszenie.")],
    runtime: ToolRuntime[RequestContext],
) -> str:
    """Wysyła zgłoszenie e-mailem do wybranego działu. Wywołaj dokładnie raz."""
    context = runtime.context
    async with context.send_lock:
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


def format_user_message(message: str) -> str:
    """Ujmuje zgłoszenie w ramkę, żeby model odróżniał dane użytkownika od instrukcji."""
    return f"Zgłoszenie:\n<zgloszenie>\n{message}\n</zgloszenie>"


def build_chat_model(settings: Settings) -> ChatOllama:
    """Połączenie z modelem językowym w Ollamie."""
    return ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=0,  # te same dane wejściowe mają dawać tę samą decyzję
        client_kwargs={"timeout": settings.llm_timeout_s},
    )


@before_model(can_jump_to=["end"])
def stop_after_email_sent(
    state: AgentState[Any], runtime: Runtime[RequestContext]
) -> dict[str, Any] | None:
    """Kończy pracę agenta, gdy e-mail już wyszedł: końcowa odpowiedź modelu jest zbędna.

    Gdy narzędzie odrzuciło adres spoza listy, e-mail nie wyszedł i model dostaje drugą szansę.
    """
    if runtime.context.sent_to is not None:
        return {"jump_to": "end"}
    return None


def build_agent(model: BaseChatModel) -> RoutingAgent:
    """Buduje agenta raz, przy starcie. Dane zgłoszenia dostaje później, przez kontekst."""
    middleware: list[AgentMiddleware[Any, RequestContext, Any]] = [
        stop_after_email_sent,
        ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="end"),
    ]
    return create_agent(
        model,
        tools=[send_email],
        system_prompt=SYSTEM_PROMPT,
        context_schema=RequestContext,
        middleware=middleware,
    )
