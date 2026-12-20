"""Endpoint przyjmujący wiadomości do przekazania."""

import asyncio
from email.message import EmailMessage
from functools import lru_cache
from typing import Annotated

import aiosmtplib
from fastapi import APIRouter, Body, Depends, HTTPException, status

from app.agent.agent import EmailSender, RoutingAgent, build_agent, build_chat_model
from app.agent.routing import route_message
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


@lru_cache  # agent powstaje raz, przy pierwszym zgłoszeniu
def get_agent() -> RoutingAgent:
    return build_agent(build_chat_model(get_settings()))


@lru_cache  # jeden wspólny limit dla wszystkich zgłoszeń
def get_agent_slots() -> asyncio.Semaphore:
    return asyncio.Semaphore(get_settings().max_concurrent_agents)


def get_email_sender(settings: Annotated[Settings, Depends(get_settings)]) -> EmailSender:
    async def send(email: EmailMessage) -> None:
        await send_via_smtp(email, settings)

    return send


@router.post(
    "",
    summary="Przekaż wiadomość do właściwego działu",
    responses={status.HTTP_502_BAD_GATEWAY: {"description": "Serwer poczty nie odpowiada."}},
)
async def post_message(
    request: Annotated[MessageRequest, Body(openapi_examples=EXAMPLES)],
    settings: Annotated[Settings, Depends(get_settings)],
    agent: Annotated[RoutingAgent, Depends(get_agent)],
    send: Annotated[EmailSender, Depends(get_email_sender)],
    agent_slots: Annotated[asyncio.Semaphore, Depends(get_agent_slots)],
) -> RoutingResult:
    try:
        return await route_message(
            request, agent=agent, send=send, settings=settings, agent_slots=agent_slots
        )
    except (aiosmtplib.SMTPException, OSError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Nie udało się wysłać e-maila ({type(exc).__name__}).",
        ) from exc
