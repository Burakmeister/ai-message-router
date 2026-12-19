"""Testy endpointów /api/v1/health."""

from collections.abc import Awaitable, Callable

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.routes import health


def fake_check(result: str) -> Callable[[Settings], Awaitable[str]]:
    """Tworzy atrapę funkcji sprawdzającej zależność, która zwraca zadany wynik."""

    async def check(settings: Settings) -> str:
        return result

    return check


def test_live_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_dependencies_work(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_ollama", fake_check("ok"))
    monkeypatch.setattr(health, "check_smtp", fake_check("ok"))

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "ollama": "ok", "smtp": "ok"}


def test_not_ready_when_ollama_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_ollama", fake_check("unreachable: ConnectError"))
    monkeypatch.setattr(health, "check_smtp", fake_check("ok"))

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "ollama": "unreachable: ConnectError",
        "smtp": "ok",
    }


def test_not_ready_when_smtp_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_ollama", fake_check("ok"))
    monkeypatch.setattr(health, "check_smtp", fake_check("unreachable: TimeoutError"))

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["smtp"] == "unreachable: TimeoutError"
