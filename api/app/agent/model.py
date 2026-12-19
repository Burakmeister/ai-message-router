"""Połączenie z modelem językowym w Ollamie."""

from langchain_ollama import ChatOllama

from app.config import Settings


def build_chat_model(settings: Settings) -> ChatOllama:
    return ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=0,  # te same dane wejściowe mają dawać tę samą decyzję
        client_kwargs={"timeout": settings.llm_timeout_s},
    )
