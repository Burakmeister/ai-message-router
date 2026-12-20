"""Obsługa jednego zgłoszenia: agent, zabezpieczenie other@, pomiar czasu i log."""

import asyncio
import json
import logging
import time
import uuid

from langchain_core.messages import HumanMessage

from app.agent.agent import EmailSender, RequestContext, RoutingAgent, format_user_message
from app.config import Settings
from app.departments import Department
from app.mailer import build_email
from app.schemas import MessageRequest, RoutingResult

logger = logging.getLogger(__name__)

FALLBACK_SUBJECT = "Zgłoszenie do ręcznego przypisania"


async def route_message(
    request: MessageRequest,
    *,
    agent: RoutingAgent,
    send: EmailSender,
    settings: Settings,
    agent_slots: asyncio.Semaphore,
) -> RoutingResult:
    """Przekazuje zgłoszenie do działu. Gdy agent zawiedzie, wysyła je na other@.

    `agent_slots` ogranicza liczbę agentów pracujących naraz; zgłoszenie czeka na wolne miejsce.
    Błąd serwera poczty nie jest tu łapany: bez SMTP niczego nie da się dostarczyć.
    """
    started = time.perf_counter()
    context = RequestContext(
        request_id=uuid.uuid4().hex,
        reply_to=request.email,
        original_message=request.message,
        mail_from=settings.mail_from,
        send=send,
    )

    async with agent_slots:  # limit czasu w _run_agent liczy się od wejścia tutaj
        failure = await _run_agent(agent, context, timeout_s=settings.agent_timeout_s)

    fallback_used = context.sent_to is None
    if fallback_used:
        reason = failure or "Model nie wskazał działu."
        await send(
            build_email(
                request_id=context.request_id,
                mail_from=context.mail_from,
                to=Department.OTHER,
                reply_to=context.reply_to,
                subject=FALLBACK_SUBJECT,
                summary=reason,
                original_message=context.original_message,
            )
        )
        context.sent_to = Department.OTHER
        context.summary = reason

    result = RoutingResult(
        request_id=context.request_id,
        routed_to=context.sent_to,
        reason=context.summary,
        fallback_used=fallback_used,
        processing_ms=round((time.perf_counter() - started) * 1000),
    )
    # Bez treści zgłoszenia, jej streszczenia (reason) i adresu nadawcy: to dane osobowe.
    log_entry = result.model_dump(mode="json", exclude={"reason"})
    logger.info(json.dumps({**log_entry, "message_length": len(request.message)}))
    return result


async def _run_agent(agent: RoutingAgent, context: RequestContext, *, timeout_s: float) -> str:
    """Uruchamia agenta. Zwraca opis błędu albo pusty tekst, gdy agent zakończył pracę."""
    try:
        async with asyncio.timeout(timeout_s):
            await agent.ainvoke(
                {"messages": [HumanMessage(format_user_message(context.original_message))]},
                context=context,
            )
    except TimeoutError:
        return "Model nie odpowiedział w wyznaczonym czasie."
    except Exception as exc:
        # Celowo szeroko: każda awaria agenta ma skończyć się wysyłką na other@, nie błędem.
        logger.warning("Agent zawiódł (%s): %s", type(exc).__name__, exc)
        return f"Błąd agenta ({type(exc).__name__})."
    return ""
