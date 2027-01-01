"""Request schemas (Pydantic v2)."""

from datetime import datetime

from pydantic import BaseModel, Field


class BookingCreate(BaseModel):
    tenant_id: str | None = None
    doctor_id: str
    starts_at: datetime
    patient_name: str = Field(min_length=1, max_length=120)
    patient_phone: str = Field(min_length=10, max_length=20)
    language: str = "hi"
    call_id: str = ""
    idempotency_key: str | None = None


class RescheduleRequest(BaseModel):
    new_starts_at: datetime
    call_id: str = ""
    actor: str = "voice_agent"


class CancelRequest(BaseModel):
    call_id: str = ""
    actor: str = "voice_agent"


class HistoryLinkRequest(BaseModel):
    tenant_id: str | None = None
    phone: str = Field(min_length=10, max_length=20)
    lang: str = "hi"
    send_sms: bool = True


class CallCreate(BaseModel):
    tenant_id: str | None = None
    call_id: str | None = None
    from_number: str = ""
    direction: str = "inbound"
    language: str = "hi"
    intent: str = ""
    outcome: str = ""
    turns: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_inr: float = 0.0
    duration_s: int = 0
    summary: str = ""
    consent: bool = False
