"""Ręczna pętla tool callingu: to samo, co później zrobi za nas create_agent.

Schemat jednej tury:
  1. wysyłamy do modelu listę wiadomości,
  2. model odpowiada wiadomością z polem tool_calls,
  3. wykonujemy narzędzie i dopisujemy wynik jako ToolMessage,
  4. kończymy, gdy e-mail został wysłany; w przeciwnym razie kolejna tura.
"""

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from app.agent.policy import SYSTEM_PROMPT, format_user_message
from app.agent.tools import RoutingOutcome

MAX_TURNS = 3

ChatModelWithTools = Runnable[LanguageModelInput, AIMessage]


class RoutingFailedError(Exception):
    """Model nie doprowadził do wysłania e-maila w dozwolonej liczbie tur."""


async def route_with_manual_loop(
    *,
    model: ChatModelWithTools,
    tool: BaseTool,
    outcome: RoutingOutcome,
    message: str,
) -> None:
    """Prowadzi rozmowę z modelem, aż narzędzie wyśle e-mail. Wynik zapisuje w `outcome`."""
    messages: list[BaseMessage] = [
        SystemMessage(SYSTEM_PROMPT),
        HumanMessage(format_user_message(message)),
    ]

    for _ in range(MAX_TURNS):
        answer = await model.ainvoke(messages)
        messages.append(answer)

        if not answer.tool_calls:
            messages.append(HumanMessage("Nie wywołałeś narzędzia. Wywołaj send_email."))
            continue

        for call in answer.tool_calls:
            if call["name"] != tool.name:
                result = ToolMessage(
                    f"Nie ma narzędzia '{call['name']}'. Użyj {tool.name}.",
                    tool_call_id=call["id"],
                )
            else:
                # Wywołanie z całym tool_call zwraca gotowy ToolMessage z pasującym id.
                result = await tool.ainvoke(call)
            messages.append(result)

        if outcome.sent_to is not None:
            return

    raise RoutingFailedError(f"Model nie wysłał e-maila w {MAX_TURNS} turach.")
