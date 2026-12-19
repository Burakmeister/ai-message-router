"""Testy endpointu POST /api/v1/messages."""

from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.departments import Department
from app.main import app
from app.routes.messages import get_email_sender
from app.schemas import MessageRequest
from tests.conftest import Outbox

URL = "/api/v1/messages"
VALID = {"email": "jan.nowak@example.com", "message": "Nie działa mi komputer"}


def test_valid_request_returns_routing_result(client: TestClient) -> None:
    response = client.post(URL, json=VALID)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "request_id",
        "routed_to",
        "reason",
        "fallback_used",
        "processing_ms",
    }
    assert body["routed_to"] in set(Department)
    assert isinstance(body["fallback_used"], bool)
    assert body["processing_ms"] >= 0


def test_valid_request_sends_one_email_with_reply_to(client: TestClient, outbox: Outbox) -> None:
    response = client.post(URL, json=VALID)

    assert response.json()["routed_to"] == "help-desk@example.com"
    assert len(outbox.emails) == 1
    assert outbox.emails[0]["To"] == "help-desk@example.com"
    assert outbox.emails[0]["Reply-To"] == VALID["email"]


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({**VALID, "email": "jan.nowak"}, id="email-bez-malpy"),
        pytest.param({**VALID, "message": ""}, id="pusta-wiadomosc"),
        pytest.param({**VALID, "message": "   "}, id="same-spacje"),
        pytest.param({"email": VALID["email"]}, id="brak-message"),
        pytest.param({"message": VALID["message"]}, id="brak-email"),
        pytest.param({**VALID, "message": "x" * 5001}, id="za-dluga-wiadomosc"),
    ],
)
def test_invalid_request_is_rejected(client: TestClient, payload: dict[str, Any]) -> None:
    response = client.post(URL, json=payload)

    assert response.status_code == 422


def test_message_at_length_limit_is_accepted(client: TestClient) -> None:
    response = client.post(URL, json={**VALID, "message": "x" * 5000})

    assert response.status_code == 200


def test_message_whitespace_is_stripped() -> None:
    request = MessageRequest(email="jan.nowak@example.com", message="  tekst  ")

    assert request.message == "tekst"


def test_smtp_failure_returns_502(client: TestClient) -> None:
    async def broken_send(email: EmailMessage) -> None:
        raise ConnectionRefusedError("SMTP nie działa")

    app.dependency_overrides[get_email_sender] = lambda: broken_send

    response = client.post(URL, json=VALID)

    assert response.status_code == 502
