"""Repository interface — swap in-memory dev store for Postgres (docs/05-lld.md)."""

from datetime import datetime
from typing import Protocol

from .models import (
    Appointment,
    AppointmentEvent,
    Blackout,
    CallRecord,
    Doctor,
    Patient,
    Tenant,
    WorkingHours,
)


class Repository(Protocol):
    # Tenants
    def get_tenant(self, tenant_id: str) -> Tenant | None: ...
    def get_tenant_by_number(self, phone_number: str) -> Tenant | None: ...
    def list_tenants(self) -> list[Tenant]: ...

    # Doctors & schedule
    def list_doctors(self, tenant_id: str) -> list[Doctor]: ...
    def get_doctor(self, tenant_id: str, doctor_id: str) -> Doctor | None: ...
    def list_working_hours(self, tenant_id: str) -> list[WorkingHours]: ...
    def list_blackouts(self, tenant_id: str, start: datetime, end: datetime) -> list[Blackout]: ...

    # Patients
    def get_or_create_patient(
        self, tenant_id: str, phone: str, name: str = "", preferred_lang: str = "hi"
    ) -> Patient: ...
    def get_patient(self, tenant_id: str, patient_id: str) -> Patient | None: ...

    # Appointments
    def list_appointments(
        self,
        tenant_id: str,
        doctor_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Appointment]: ...
    def get_appointment(self, tenant_id: str, appointment_id: str) -> Appointment | None: ...
    def save_appointment(
        self, appointment: Appointment
    ) -> Appointment: ...  # must enforce active-slot uniqueness

    # History / audit
    def add_event(self, event: AppointmentEvent) -> AppointmentEvent: ...
    def list_events(
        self, tenant_id: str, appointment_id: str | None = None, patient_id: str | None = None
    ) -> list[AppointmentEvent]: ...
    def add_call(self, call: CallRecord) -> CallRecord: ...
    def get_call(self, call_id: str) -> CallRecord | None: ...
    def list_calls(
        self,
        tenant_id: str,
        patient_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[CallRecord]: ...

    # Idempotency (scoped per tenant; keys from different tenants never collide)
    def get_idempotency(self, tenant_id: str, key: str) -> dict | None: ...
    def set_idempotency(self, tenant_id: str, key: str, result: dict) -> None: ...
