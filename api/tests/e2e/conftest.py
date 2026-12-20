"""Testy e2e: prawdziwe API, prawdziwy model i prawdziwy Mailpit.

Wymagają działającego środowiska (docker compose up -d). Uruchamianie: uv run pytest -m e2e
"""

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

API_URL = os.environ.get("E2E_API_URL", "http://localhost:8000")
MAILPIT_URL = os.environ.get("E2E_MAILPIT_URL", "http://localhost:8025")


@dataclass
class Submission:
    """Jedno wysłane zgłoszenie: unikalny adres nadawcy i odpowiedź API."""

    sender: str
    message: str
    response: httpx.Response

    @property
    def body(self) -> dict[str, Any]:
        result: dict[str, Any] = self.response.json()
        return result


class Stack:
    """Klient działającego środowiska: API i Mailpit."""

    def __init__(self) -> None:
        # Model na CPU odpowiada kilka sekund; limit z zapasem na pierwsze, „zimne” wywołanie.
        self.api = httpx.Client(base_url=API_URL, timeout=180)
        self.mailpit = httpx.Client(base_url=MAILPIT_URL, timeout=10)

    def submit(self, message: str, sender: str | None = None) -> Submission:
        """Wysyła zgłoszenie z unikalnym adresem nadawcy, żeby odnaleźć jego e-mail."""
        sender = sender or f"e2e-{uuid.uuid4().hex[:12]}@example.com"
        response = self.api.post("/api/v1/messages", json={"email": sender, "message": message})
        return Submission(sender=sender, message=message, response=response)

    def emails_from(self, sender: str) -> list[dict[str, Any]]:
        """Przechwycone wiadomości, których Reply-To to podany adres."""
        latest = self.mailpit.get("/api/v1/messages", params={"limit": 50}).json()["messages"]
        return [
            mail
            for mail in latest
            if any(address["Address"] == sender for address in mail.get("ReplyTo") or [])
        ]

    def headers(self, mail_id: str) -> dict[str, list[str]]:
        result: dict[str, list[str]] = self.mailpit.get(f"/api/v1/message/{mail_id}/headers").json()
        return result

    def text(self, mail_id: str) -> str:
        return str(self.mailpit.get(f"/api/v1/message/{mail_id}").json()["Text"])

    def close(self) -> None:
        self.api.close()
        self.mailpit.close()


@pytest.fixture(scope="session")
def stack() -> Iterator[Stack]:
    environment = Stack()
    try:
        environment.api.get("/api/v1/health/live", timeout=5).raise_for_status()
        environment.mailpit.get("/api/v1/info").raise_for_status()
    except httpx.HTTPError as error:
        pytest.fail(
            f"Środowisko nie odpowiada ({type(error).__name__}). "
            "Uruchom najpierw: docker compose up -d",
            pytrace=False,
        )
    yield environment
    environment.close()
