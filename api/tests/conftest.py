"""Wspólne elementy testów: atrapy modelu i wysyłki oraz klient HTTP."""

from collections.abc import Iterator, Sequence
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agent.agent import RoutingAgent, build_agent
from app.main import app
from app.routes.messages import get_agent, get_email_sender

DONE = AIMessage(content="Gotowe.")


class FakeToolModel(GenericFakeChatModel):
    """Atrapa modelu: zwraca po kolei przygotowane odpowiedzi, bez łączenia z Ollamą."""

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "FakeToolModel":
        return self


def fake_agent(*answers: AIMessage) -> RoutingAgent:
    """Prawdziwy agent z atrapą modelu, która odpowiada podanymi wiadomościami."""
    return build_agent(FakeToolModel(messages=iter(answers)))


def tool_call(to: str, *, call_id: str = "call-1", name: str = "send_email") -> AIMessage:
    """Odpowiedź modelu, która wywołuje narzędzie z podanym adresem."""
    args = {"to": to, "subject": "Awaria komputera", "summary": "Komputer nie działa."}
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


class Outbox:
    """Atrapa wysyłki: zamiast SMTP zapamiętuje wiadomości."""

    def __init__(self) -> None:
        self.emails: list[EmailMessage] = []

    async def send(self, email: EmailMessage) -> None:
        self.emails.append(email)


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def client(outbox: Outbox) -> Iterator[TestClient]:
    """Klient HTTP wywołujący aplikację w pamięci, z atrapami modelu i wysyłki."""
    app.dependency_overrides[get_agent] = lambda: fake_agent(
        tool_call("help-desk@example.com"), DONE
    )
    app.dependency_overrides[get_email_sender] = lambda: outbox.send
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
