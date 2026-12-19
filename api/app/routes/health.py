"""Endpointy health: live (proces żyje) i ready (zależności gotowe)."""

import asyncio
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.config import Settings, get_settings

router = APIRouter(prefix="/health", tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    ollama: str
    smtp: str


async def check_ollama(settings: Settings) -> str:
    """Sprawdza, czy Ollama odpowiada i czy ma pobrany skonfigurowany model."""
    try:
        async with httpx.AsyncClient(timeout=settings.health_timeout_s) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            response.raise_for_status()
    except httpx.HTTPError as exc:
        return f"unreachable: {type(exc).__name__}"

    models = {m.get("name", "") for m in response.json().get("models", [])}
    # Ollama dopisuje ":latest", gdy nazwa modelu nie ma tagu.
    wanted = settings.ollama_model
    if wanted in models or f"{wanted}:latest" in models:
        return "ok"
    return f"model '{wanted}' not pulled"


async def check_smtp(settings: Settings) -> str:
    """Sprawdza, czy serwer SMTP przyjmuje połączenia i wita się kodem 220."""
    try:
        async with asyncio.timeout(settings.health_timeout_s):
            reader, writer = await asyncio.open_connection(settings.smtp_host, settings.smtp_port)
            try:
                banner = await reader.readline()
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, TimeoutError) as exc:
        return f"unreachable: {type(exc).__name__}"
    return "ok" if banner.startswith(b"220") else "unexpected banner"


@router.get("/live", summary="Czy proces API działa")
async def live() -> LiveResponse:
    return LiveResponse()


@router.get(
    "/ready",
    summary="Czy API może obsługiwać zgłoszenia (Ollama z modelem + SMTP)",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadyResponse}},
)
async def ready(
    response: Response, settings: Annotated[Settings, Depends(get_settings)]
) -> ReadyResponse:
    ollama, smtp = await asyncio.gather(check_ollama(settings), check_smtp(settings))
    is_ready = ollama == "ok" and smtp == "ok"
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ready" if is_ready else "not_ready", ollama=ollama, smtp=smtp)
