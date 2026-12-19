"""Endpoint przyjmujący wiadomości do przekazania."""

import time
from email.message import EmailMessage
from functools import lru_cache
from typing import Annotated

import aiosmtplib
import httpx
import ollama
from fastapi import APIRouter, Body, Depends, HTTPException, status
from langchain_core.language_models import BaseChatModel

from app.agent.manual_loop import RoutingFailedError, route_with_manual_loop
from app.agent.model import build_chat_model
from app.agent.tools import EmailSender, RoutingOutcome, make_send_email_tool
from app.config import Settings, get_settings
from app.mailer import send_via_smtp
from app.schemas import MessageRequest, RoutingResult

router = APIRouter(prefix="/messages", tags=["messages"])

EXAMPLES = {
    "awaria": {
        "summary": "Awaria komputera",
        "value": {"email": "jan.nowak@example.com", "message": "Nie działa mi komputer"},
    },
    "urlop": {
        "summary": "Wniosek o urlop",
        "value": {
            "email": "anna.kowalska@example.com",
            "message": "Chciałbym zgłosić urlop na jutro",
        },
    },
}


@lru_cache
def get_chat_model() -> BaseChatModel:
    return build_chat_model(get_settings())


def get_email_sender(settings: Annotated[Settings, Depends(get_settings)]) -> EmailSender:
    async def send(email: EmailMessage) -> None:
        await send_via_smtp(email, settings)

    return send


@router.post(
    "",
    summary="Przekaż wiadomość do właściwego działu",
    responses={status.HTTP_502_BAD_GATEWAY: {"description": "Model lub serwer poczty zawiódł."}},
)
async def route_message(
    request: Annotated[MessageRequest, Body(openapi_examples=EXAMPLES)],
    settings: Annotated[Settings, Depends(get_settings)],
    chat_model: Annotated[BaseChatModel, Depends(get_chat_model)],
    send: Annotated[EmailSender, Depends(get_email_sender)],
) -> RoutingResult:
    started = time.perf_counter()

    outcome = RoutingOutcome()
    tool = make_send_email_tool(
        reply_to=request.email,
        original_message=request.message,
        mail_from=settings.mail_from,
        send=send,
        outcome=outcome,
    )

    try:
        await route_with_manual_loop(
            model=chat_model.bind_tools([tool]),
            tool=tool,
            outcome=outcome,
            message=request.message,
        )
    except RoutingFailedError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    except (httpx.HTTPError, ollama.ResponseError, aiosmtplib.SMTPException, OSError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Usługa zależna nie odpowiada ({type(exc).__name__}).",
        ) from exc

    assert outcome.sent_to is not None  # gwarantuje to pętla: wraca tylko po wysłaniu
    return RoutingResult(
        routed_to=outcome.sent_to,
        reason=outcome.summary,
        fallback_used=False,
        processing_ms=round((time.perf_counter() - started) * 1000),
    )
