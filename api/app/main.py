"""Punkt wejścia aplikacji FastAPI."""

import logging

from fastapi import APIRouter, FastAPI
from langchain_core.globals import set_debug

from app.config import get_settings
from app.routes import health, messages

API_PREFIX = "/api/v1"

# Logi aplikacji na standardowe wyjście kontenera (docker compose logs api).
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

if get_settings().agent_debug:
    set_debug(True)  # tryb diagnostyczny LangChaina, włączany zmienną AGENT_DEBUG=true

app = FastAPI(
    title="Message Router",
    summary="PoC: agent AI, który kategoryzuje wiadomości i przekazuje je do właściwego działu.",
    version="0.1.0",
    docs_url=f"{API_PREFIX}/docs",
    redoc_url=f"{API_PREFIX}/redoc",
    openapi_url=f"{API_PREFIX}/openapi.json",
)

api_router = APIRouter(prefix=API_PREFIX)
api_router.include_router(messages.router)
api_router.include_router(health.router)
app.include_router(api_router)
