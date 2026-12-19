"""Punkt wejścia aplikacji FastAPI."""

from fastapi import APIRouter, FastAPI

from app.routes import health, messages

API_PREFIX = "/api/v1"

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
