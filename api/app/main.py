"""Punkt wejścia aplikacji FastAPI."""

import logging

from fastapi import APIRouter, FastAPI

from app.routes import health, messages

API_PREFIX = "/api/v1"

# Logi aplikacji na standardowe wyjście kontenera (docker compose logs api).
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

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
