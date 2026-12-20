"""Konfiguracja aplikacji czytana ze zmiennych środowiskowych."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:7b"

    # Limit czasu jednej odpowiedzi modelu (sekundy). Na CPU odpowiedź trwa kilka-kilkanaście s.
    llm_timeout_s: float = 120.0
    # Łączny limit czasu pracy agenta nad jednym zgłoszeniem. Po nim wysyłka idzie na other@.
    agent_timeout_s: float = 60.0
    # Ilu agentów pracuje naraz. Pozostałe zgłoszenia czekają na swoją kolej, a limit czasu
    # agenta liczy się dopiero od rozpoczęcia pracy, więc w szczycie nie kończą na other@.
    max_concurrent_agents: int = 1

    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_timeout_s: float = 10.0
    mail_from: str = "router@example.com"

    # Wypisuje do logów każdy krok agenta (wiadomości, wywołania narzędzi). Tylko lokalnie:
    # logi zawierają wtedy treść zgłoszeń.
    agent_debug: bool = False

    # Limit czasu pojedynczego sprawdzenia zależności w /health/ready (sekundy).
    health_timeout_s: float = 3.0


@lru_cache  # Leniwe wczytanie
def get_settings() -> Settings:
    return Settings()
