"""Testy e2e kryteriów akceptacji: od zapytania HTTP do e-maila w Mailpicie."""

import pytest

from app.departments import Department
from tests.e2e.conftest import Stack

pytestmark = pytest.mark.e2e

DEPARTMENTS = {department.value for department in Department}


def test_swagger_is_available(stack: Stack) -> None:
    response = stack.api.get("/api/v1/docs")

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


def test_environment_is_ready(stack: Stack) -> None:
    response = stack.api.get("/api/v1/health/ready")

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ready", "ollama": "ok", "smtp": "ok"}


def test_model_responds_and_calls_tool(stack: Stack) -> None:
    """Gdy model nie odpowiada, API i tak zwraca 200 (zabezpieczenie other@).

    Dlatego sprawdzamy `fallback_used`: False oznacza, że decyzję podjął model.
    """
    result = stack.submit("Nie działa mi komputer")

    assert result.response.status_code == 200, result.response.text
    assert result.body["fallback_used"] is False, f"Model zawiódł: {result.body['reason']}"
    assert result.body["routed_to"] in DEPARTMENTS
    assert result.body["reason"].strip()


def test_request_results_in_one_email_with_reply_to(stack: Stack) -> None:
    result = stack.submit("Drukarka na drugim piętrze nie drukuje")
    assert result.response.status_code == 200, result.response.text

    emails = stack.emails_from(result.sender)
    assert len(emails) == 1

    mail = emails[0]
    recipients = [address["Address"] for address in mail["To"]]
    headers = stack.headers(mail["ID"])
    assert recipients == [result.body["routed_to"]]
    assert recipients[0] in DEPARTMENTS
    assert headers["Reply-To"] == [result.sender]
    assert headers["X-Request-Id"] == [result.body["request_id"]]
    assert result.message in stack.text(mail["ID"])


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        pytest.param("Nie działa mi komputer", Department.HELP_DESK, id="komputer-help-desk"),
        pytest.param("Chciałbym zgłosić urlop na jutro", Department.KADRY, id="urlop-kadry"),
    ],
)
def test_examples_from_task_reach_expected_department(
    stack: Stack, message: str, expected: Department
) -> None:
    """Przykłady z treści zadania. Wynik zależy od modelu i promptu."""
    result = stack.submit(message)

    assert result.body["routed_to"] == expected.value, result.body["reason"]
    emails = stack.emails_from(result.sender)
    assert [address["Address"] for address in emails[0]["To"]] == [expected.value]


def test_invalid_request_sends_no_email(stack: Stack) -> None:
    result = stack.submit("   ")

    assert result.response.status_code == 422
    assert stack.emails_from(result.sender) == []
