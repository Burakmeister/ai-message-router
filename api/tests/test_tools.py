"""Testy narzędzia send_email."""

from langchain_core.tools import StructuredTool

from app.agent.tools import RoutingOutcome, make_send_email_tool
from app.departments import Department
from tests.conftest import Outbox

ARGS = {"to": "kadry@example.com", "subject": "Urlop", "summary": "Wniosek o urlop."}


def make_tool(outbox: Outbox, outcome: RoutingOutcome) -> StructuredTool:
    return make_send_email_tool(
        reply_to="jan.nowak@example.com",
        original_message="Chciałbym zgłosić urlop na jutro",
        mail_from="router@example.com",
        send=outbox.send,
        outcome=outcome,
    )


def test_model_sees_only_three_arguments(outbox: Outbox) -> None:
    tool = make_tool(outbox, RoutingOutcome())

    assert set(tool.args) == {"to", "subject", "summary"}


async def test_sends_email_with_reply_to_of_original_sender(outbox: Outbox) -> None:
    outcome = RoutingOutcome()
    tool = make_tool(outbox, outcome)

    await tool.ainvoke(ARGS)

    assert len(outbox.emails) == 1
    assert outbox.emails[0]["To"] == "kadry@example.com"
    assert outbox.emails[0]["Reply-To"] == "jan.nowak@example.com"
    assert outcome.sent_to is Department.KADRY
    assert outcome.summary == "Wniosek o urlop."


async def test_address_outside_the_list_is_rejected(outbox: Outbox) -> None:
    outcome = RoutingOutcome()
    tool = make_tool(outbox, outcome)

    result = await tool.ainvoke({**ARGS, "to": "prezes@example.com"})

    assert "Błędne argumenty" in result
    assert outbox.emails == []
    assert outcome.sent_to is None


async def test_second_call_does_not_send_another_email(outbox: Outbox) -> None:
    outcome = RoutingOutcome()
    tool = make_tool(outbox, outcome)

    await tool.ainvoke(ARGS)
    result = await tool.ainvoke({**ARGS, "to": "it@example.com"})

    assert "już wysłany" in result
    assert len(outbox.emails) == 1
    assert outcome.sent_to is Department.KADRY
