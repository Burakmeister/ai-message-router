"""Testy obsługi zgłoszenia: agent z atrapą modelu, narzędzie i zabezpieczenie other@."""

import asyncio
from email.message import EmailMessage

import pytest
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from app.agent.agent import (
    MAX_MODEL_CALLS,
    RequestContext,
    RoutingAgent,
    build_agent,
    send_email,
)
from app.agent.routing import FALLBACK_SUBJECT, route_message
from app.config import Settings
from app.departments import Department
from app.schemas import MessageRequest, RoutingResult
from tests.conftest import DONE, FakeToolModel, Outbox, fake_agent, tool_call

SENDER = "jan.nowak@example.com"
MESSAGE = "Nie działa mi komputer"


async def route(agent: RoutingAgent, outbox: Outbox, **settings: float) -> RoutingResult:
    return await route_message(
        MessageRequest(email=SENDER, message=MESSAGE),
        agent=agent,
        send=outbox.send,
        settings=Settings(**settings),  # type: ignore[arg-type]
        agent_slots=asyncio.Semaphore(),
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


async def test_two_tool_calls_in_one_answer_send_one_email() -> None:
    # LangChain wykonuje oba wywołania równolegle; wolna wysyłka odsłania wyścig.
    calls = tool_call("kadry@example.com", call_id="call-1").tool_calls
    calls += tool_call("it@example.com", call_id="call-2").tool_calls
    outbox = Outbox()

    async def slow_send(email: EmailMessage) -> None:
        await asyncio.sleep(0.05)
        await outbox.send(email)

    result = await route_message(
        MessageRequest(email=SENDER, message=MESSAGE),
        agent=fake_agent(AIMessage(content="", tool_calls=calls), DONE),
        send=slow_send,
        settings=Settings(),
        agent_slots=asyncio.Semaphore(),
    )

    assert len(outbox.emails) == 1
    assert outbox.emails[0]["To"] == result.routed_to.value


async def test_agent_stops_after_email_is_sent(outbox: Outbox) -> None:
    answers = iter([tool_call("help-desk@example.com"), DONE])
    agent = build_agent(FakeToolModel(messages=answers))

    result = await route(agent, outbox)

    assert result.routed_to is Department.HELP_DESK
    assert len(outbox.emails) == 1
    # Model wywołany tylko raz: końcowa odpowiedź (DONE) nie została pobrana.
    assert next(answers) is DONE


async def test_after_invalid_address_model_gets_second_call(outbox: Outbox) -> None:
    answers = iter(
        [
            tool_call("prezes@firma.pl", call_id="call-1"),
            tool_call("it@example.com", call_id="call-2"),
            DONE,
        ]
    )
    agent = build_agent(FakeToolModel(messages=answers))

    result = await route(agent, outbox)

    assert result.routed_to is Department.IT
    assert len(outbox.emails) == 1
    assert next(answers) is DONE


async def test_email_sent_counts_without_final_model_answer(outbox: Outbox) -> None:
    # Atrapa ma tylko jedną odpowiedź: kolejne wywołanie modelu skończyłoby się błędem.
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


async def test_agents_wait_for_a_free_slot_and_time_limit_starts_with_work() -> None:
    # Trzy zgłoszenia naraz, jedno miejsce: razem trwają dłużej niż limit czasu jednego agenta,
    # a mimo to żadne nie trafia na other@, bo limit liczy się od rozpoczęcia pracy.
    running = peak = 0

    class CountingAgent:
        async def ainvoke(self, _input: object, *, context: RequestContext) -> None:
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1
            context.sent_to = Department.IT
            context.summary = "Sprawa dla IT."

    slots = asyncio.Semaphore(1)
    results = await asyncio.gather(
        *(
            route_message(
                MessageRequest(email=SENDER, message=MESSAGE),
                agent=CountingAgent(),  # type: ignore[arg-type]
                send=Outbox().send,
                settings=Settings(agent_timeout_s=0.08),
                agent_slots=slots,
            )
            for _ in range(3)
        )
    )

    assert peak == 1
    assert [r.fallback_used for r in results] == [False, False, False]


async def test_smtp_failure_is_not_hidden() -> None:
    async def broken_send(email: EmailMessage) -> None:
        raise ConnectionRefusedError("SMTP nie działa")

    with pytest.raises(ConnectionRefusedError):
        await route_message(
            MessageRequest(email=SENDER, message=MESSAGE),
            agent=fake_agent(tool_call("kadry@example.com"), DONE),
            send=broken_send,
            settings=Settings(),
            agent_slots=asyncio.Semaphore(),
        )
