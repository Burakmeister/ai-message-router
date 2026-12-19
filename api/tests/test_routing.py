"""Testy obsługi zgłoszenia: agent z atrapą modelu, narzędzie i zabezpieczenie other@."""

import asyncio
from email.message import EmailMessage

import pytest
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from app.agent.agent import MAX_MODEL_CALLS, RoutingAgent
from app.agent.routing import FALLBACK_SUBJECT, route_message
from app.agent.tools import send_email
from app.config import Settings
from app.departments import Department
from app.schemas import MessageRequest, RoutingResult
from tests.conftest import DONE, Outbox, fake_agent, tool_call

SENDER = "jan.nowak@example.com"
MESSAGE = "Nie działa mi komputer"


async def route(agent: RoutingAgent, outbox: Outbox, **settings: float) -> RoutingResult:
    return await route_message(
        MessageRequest(email=SENDER, message=MESSAGE),
        agent=agent,
        send=outbox.send,
        settings=Settings(**settings),  # type: ignore[arg-type]
    )


def assert_single_fallback_email(outbox: Outbox, result: RoutingResult) -> None:
    assert result.routed_to is Department.OTHER
    assert result.fallback_used is True
    assert len(outbox.emails) == 1
    email = outbox.emails[0]
    assert email["To"] == "other@example.com"
    assert email["Reply-To"] == SENDER
    assert email["Subject"] == FALLBACK_SUBJECT
    assert MESSAGE in email.get_content()


def test_model_sees_only_three_tool_arguments() -> None:
    # Dokładnie ten opis narzędzia dostaje model.
    visible = convert_to_openai_tool(send_email)["function"]["parameters"]["properties"]

    assert set(visible) == {"to", "subject", "summary"}


async def test_tool_call_sends_email_to_chosen_department(outbox: Outbox) -> None:
    result = await route(fake_agent(tool_call("help-desk@example.com"), DONE), outbox)

    assert result.routed_to is Department.HELP_DESK
    assert result.reason == "Komputer nie działa."
    assert result.fallback_used is False
    assert len(outbox.emails) == 1
    email = outbox.emails[0]
    assert email["To"] == "help-desk@example.com"
    assert email["Reply-To"] == SENDER
    assert email["X-Request-ID"] == result.request_id
    assert MESSAGE in email.get_content()


async def test_model_can_correct_address_outside_the_list(outbox: Outbox) -> None:
    agent = fake_agent(
        tool_call("prezes@firma.pl", call_id="call-1"),
        tool_call("it@example.com", call_id="call-2"),
        DONE,
    )

    result = await route(agent, outbox)

    assert result.routed_to is Department.IT
    assert result.fallback_used is False
    assert len(outbox.emails) == 1


async def test_second_tool_call_does_not_send_another_email(outbox: Outbox) -> None:
    agent = fake_agent(
        tool_call("kadry@example.com", call_id="call-1"),
        tool_call("it@example.com", call_id="call-2"),
        DONE,
    )

    result = await route(agent, outbox)

    assert result.routed_to is Department.KADRY
    assert len(outbox.emails) == 1


async def test_email_sent_counts_even_if_model_fails_afterwards(outbox: Outbox) -> None:
    # Brak drugiej odpowiedzi: atrapa zgłasza błąd przy końcowym wywołaniu modelu.
    result = await route(fake_agent(tool_call("kadry@example.com")), outbox)

    assert result.routed_to is Department.KADRY
    assert result.fallback_used is False
    assert len(outbox.emails) == 1


async def test_fallback_when_model_answers_with_text(outbox: Outbox) -> None:
    result = await route(fake_agent(AIMessage(content="To chyba help desk.")), outbox)

    assert_single_fallback_email(outbox, result)
    assert result.reason == "Model nie wskazał działu."


async def test_fallback_when_model_keeps_giving_invalid_address(outbox: Outbox) -> None:
    answers = [tool_call("x@firma.pl", call_id=f"call-{i}") for i in range(MAX_MODEL_CALLS + 2)]

    result = await route(fake_agent(*answers), outbox)

    assert_single_fallback_email(outbox, result)


async def test_fallback_when_model_raises_error(outbox: Outbox) -> None:
    result = await route(fake_agent(), outbox)  # atrapa bez odpowiedzi zgłasza błąd

    assert_single_fallback_email(outbox, result)
    assert "Błąd agenta" in result.reason


async def test_fallback_when_agent_exceeds_time_limit(outbox: Outbox) -> None:
    class SlowAgent:
        async def ainvoke(self, *args: object, **kwargs: object) -> None:
            await asyncio.sleep(5)

    result = await route(SlowAgent(), outbox, agent_timeout_s=0.01)  # type: ignore[arg-type]

    assert_single_fallback_email(outbox, result)
    assert "czasie" in result.reason


async def test_smtp_failure_is_not_hidden() -> None:
    async def broken_send(email: EmailMessage) -> None:
        raise ConnectionRefusedError("SMTP nie działa")

    with pytest.raises(ConnectionRefusedError):
        await route_message(
            MessageRequest(email=SENDER, message=MESSAGE),
            agent=fake_agent(tool_call("kadry@example.com"), DONE),
            send=broken_send,
            settings=Settings(),
        )
