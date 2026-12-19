"""Agent LangChain: model + narzędzie send_email + limit wywołań modelu."""

from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agent.policy import SYSTEM_PROMPT
from app.agent.tools import RequestContext, send_email

# Typowo: 1. wywołanie wybiera dział, 2. kończy pracę. Trzecie to zapas na poprawkę adresu.
MAX_MODEL_CALLS = 3

RoutingAgent = CompiledStateGraph[Any, RequestContext, Any, Any]


def build_agent(model: BaseChatModel) -> RoutingAgent:
    """Buduje agenta raz, przy starcie. Dane zgłoszenia dostaje później, przez kontekst."""
    return create_agent(
        model,
        tools=[send_email],
        system_prompt=SYSTEM_PROMPT,
        context_schema=RequestContext,
        middleware=[ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="end")],
    )
