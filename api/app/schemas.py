"""Modele żądania i odpowiedzi endpointu /messages."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.departments import Department


class MessageRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr = Field(description="Adres e-mail nadawcy. Trafi do nagłówka Reply-To.")
    message: str = Field(
        min_length=1,
        max_length=5000,
        description="Treść zgłoszenia w dowolnej formie.",
    )


class RoutingResult(BaseModel):
    request_id: str = Field(
        description="Identyfikator zgłoszenia. Ten sam jest w nagłówku X-Request-ID e-maila."
    )
    routed_to: Department = Field(description="Adres działu, do którego przekazano wiadomość.")
    reason: str = Field(description="Krótkie uzasadnienie decyzji.")
    fallback_used: bool = Field(
        description="True, gdy agent nie podjął decyzji i wiadomość trafiła na adres awaryjny."
    )
    processing_ms: int = Field(description="Czas obsługi żądania w milisekundach.")
