"""Endpoint przyjmujący wiadomości do przekazania."""

import time
from typing import Annotated

from fastapi import APIRouter, Body

from app.departments import Department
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


@router.post("", summary="Przekaż wiadomość do właściwego działu")
async def route_message(
    request: Annotated[MessageRequest, Body(openapi_examples=EXAMPLES)],
) -> RoutingResult:
    started = time.perf_counter()

    # Zaślepka do czasu podłączenia agenta (krok 4): nic nie wysyła, zawsze wybiera fallback.
    routed_to = Department.OTHER
    reason = "Agent nie jest jeszcze podłączony."
    fallback_used = True

    return RoutingResult(
        routed_to=routed_to,
        reason=reason,
        fallback_used=fallback_used,
        processing_ms=round((time.perf_counter() - started) * 1000),
    )
