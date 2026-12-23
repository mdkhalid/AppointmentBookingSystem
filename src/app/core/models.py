"""Domain models (mirrors the PostgreSQL schema in docs/05-lld.md)."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Tenant:
    id: str
    name: str
    phone_number: str
    timezone: str = "Asia/Kolkata"
    slot_minutes: int = 15
    languages: list[str] = field(default_factory=lambda: ["hi", "en"])
    agent_name: str = "Sahayika"
    fallback_number: str = ""
    prompt_version: str = "v1"
    active: bool = True


@dataclass
class Doctor:
    id: str
    tenant_id: str
    name: str
    specialty: str = ""
    active: bool = True


@dataclass
class WorkingHours:
    tenant_id: str
    weekday: int  # 0=Mon .. 6=Sun (Python weekday())
    start_time: str  # "HH:MM"
    end_time: str  # "HH:MM"
    doctor_id: str | None = None  # None = clinic-wide


@dataclass
class Blackout:
    tenant_id: str
    starts_at: datetime
    ends_at: datetime
    doctor_id: str | None = None
    reason: str = ""


@dataclass
class Patient:
    id: str
    tenant_id: str
    phone: str
    name: str = ""
    preferred_lang: str = "hi"
    consent_at: datetime | None = None
    consent_declined: bool = False


@dataclass
class Appointment:
    id: str
    tenant_id: str
    doctor_id: str
    patient_name: str
    patient_phone: str
    starts_at: datetime
    ends_at: datetime
    status: str = "confirmed"  # confirmed|cancelled|completed|no_show
    language: str = "hi"
    source: str = "voice"
    call_id: str = ""
    patient_id: str | None = None
    confirmation_code: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class CallRecord:
    id: str
    tenant_id: str
    direction: str = "inbound"
    from_number: str = ""
    patient_id: str | None = None
    language: str = "hi"
    intent: str = ""
    outcome: str = ""
    turns: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_inr: float = 0.0
    duration_s: int = 0
    summary: str = ""
    consent_at: datetime | None = None
    consent_declined: bool = False
    recording_url: str = ""
    created_at: datetime | None = None


@dataclass
class AppointmentEvent:
    id: str
    tenant_id: str
    appointment_id: str
    event_type: str  # created|rescheduled|cancelled|completed|no_show|confirmed
    actor: str = "voice_agent"  # voice_agent|patient|staff|system
    patient_id: str | None = None
    old_starts_at: datetime | None = None
    new_starts_at: datetime | None = None
    call_id: str = ""
    metadata: dict = field(default_factory=dict)
    created_at: datetime | None = None


@dataclass
class Slot:
    starts_at: datetime
    doctor_id: str
    doctor_name: str
    label_hi: str
    label_en: str
    iso: str
