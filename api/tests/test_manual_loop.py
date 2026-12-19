"""Testy ręcznej pętli tool callingu z atrapą modelu."""

import pytest
from langchain_core.messages import AIMessage

from app.agent.manual_loop import MAX_TURNS, RoutingFailedError, route_with_manual_loop
from app.agent.tools import RoutingOutcome, make_send_email_tool
from app.departments import Department
from tests.conftest import Outbox, fake_model, tool_call


async def run_loop(outbox: Outbox, *answers: AIMessage) -> RoutingOutcome:
    outcome = RoutingOutcome()
    tool = make_send_email_tool(
        reply_to="jan.nowak@example.com",
        original_message="Nie działa mi komputer",
        mail_from="router@example.com",
        send=outbox.send,
        outcome=outcome,
    )
    await route_with_manual_loop(
        model=fake_model(*answers), tool=tool, outcome=outcome, message="Nie działa mi komputer"
    )
    return outcome


async def test_tool_call_sends_email(outbox: Outbox) -> None:
    outcome = await run_loop(outbox, tool_call("help-desk@example.com"))

    assert outcome.sent_to is Department.HELP_DESK
    assert len(outbox.emails) == 1


async def test_model_can_correct_invalid_address(outbox: Outbox) -> None:
    outcome = await run_loop(
        outbox,
        tool_call("helpdesk@firma.pl", call_id="call-1"),
        tool_call("help-desk@example.com", call_id="call-2"),
    )

    assert outcome.sent_to is Department.HELP_DESK
    assert len(outbox.emails) == 1


async def test_model_is_reminded_when_it_answers_with_text(outbox: Outbox) -> None:
    outcome = await run_loop(
        outbox,
        AIMessage(content="To sprawa dla help desku."),
        tool_call("help-desk@example.com"),
    )

    assert outcome.sent_to is Department.HELP_DESK


async def test_unknown_tool_name_does_not_send_email(outbox: Outbox) -> None:
    outcome = await run_loop(
        outbox,
        tool_call("it@example.com", call_id="call-1", name="send_mail"),
        tool_call("it@example.com", call_id="call-2"),
    )

    assert outcome.sent_to is Department.IT
    assert len(outbox.emails) == 1


async def test_fails_after_max_turns_without_tool_call(outbox: Outbox) -> None:
    answers = [AIMessage(content="Nie wiem.") for _ in range(MAX_TURNS)]

    with pytest.raises(RoutingFailedError):
        await run_loop(outbox, *answers)

    assert outbox.emails == []
