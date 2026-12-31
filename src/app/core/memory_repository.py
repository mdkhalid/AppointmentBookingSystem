"""Thread-safe in-memory Repository for local development and tests.

PLACEHOLDER persistence — replace with Postgres implementation (docs/05-lld.md §5.3).
Enforces the same active-slot uniqueness constraint as the Postgres partial unique index.
"""

import threading
import uuid
from datetime import UTC, datetime

from .errors import SlotTakenError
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


def _now() -> datetime:
    return datetime.now(UTC)


class InMemoryRepository:
    def __init__(self):
        self._lock = threading.RLock()
        self.tenants: dict[str, Tenant] = {}
        self.doctors: dict[str, Doctor] = {}
        self.hours: list[WorkingHours] = []
        self.blackouts: list[Blackout] = []
        self.patients: dict[str, Patient] = {}
        self.appointments: dict[str, Appointment] = {}
        self.events: list[AppointmentEvent] = []
        self.calls: dict[str, CallRecord] = {}
        self.idempotency: dict[str, dict] = {}

    # ---- Tenants ----
    def get_tenant(self, tenant_id: str) -> Tenant | None:
        with self._lock:
            return self.tenants.get(tenant_id)

    def get_tenant_by_number(self, phone_number: str) -> Tenant | None:
        with self._lock:
            for t in self.tenants.values():
                if t.phone_number == phone_number:
                    return t
            return None

    def list_tenants(self) -> list[Tenant]:
        with self._lock:
            return list(self.tenants.values())

    # ---- Doctors & schedule ----
    def list_doctors(self, tenant_id: str) -> list[Doctor]:
        with self._lock:
            return [d for d in self.doctors.values() if d.tenant_id == tenant_id and d.active]

    def get_doctor(self, tenant_id: str, doctor_id: str) -> Doctor | None:
        with self._lock:
            d = self.doctors.get(doctor_id)
            return d if d and d.tenant_id == tenant_id else None

    def list_working_hours(self, tenant_id: str) -> list[WorkingHours]:
        with self._lock:
            return [h for h in self.hours if h.tenant_id == tenant_id]

    def list_blackouts(self, tenant_id: str, start: datetime, end: datetime) -> list[Blackout]:
        with self._lock:
            return [
                b
                for b in self.blackouts
                if b.tenant_id == tenant_id and b.starts_at < end and b.ends_at > start
            ]

    # ---- Patients ----
    def get_or_create_patient(
        self, tenant_id: str, phone: str, name: str = "", preferred_lang: str = "hi"
    ) -> Patient:
        with self._lock:
            for p in self.patients.values():
                if p.tenant_id == tenant_id and p.phone == phone:
                    if name and not p.name:
                        p.name = name
                    return p
            pid = f"pat_{uuid.uuid4().hex[:10]}"
            patient = Patient(
                id=pid, tenant_id=tenant_id, phone=phone, name=name, preferred_lang=preferred_lang
            )
            self.patients[pid] = patient
            return patient

    def get_patient(self, tenant_id: str, patient_id: str) -> Patient | None:
        with self._lock:
            p = self.patients.get(patient_id)
            return p if p and p.tenant_id == tenant_id else None

    # ---- Appointments ----
    def list_appointments(
        self,
        tenant_id: str,
        doctor_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Appointment]:
        with self._lock:
            out = []
            for a in self.appointments.values():
                if a.tenant_id != tenant_id:
                    continue
                if doctor_id and a.doctor_id != doctor_id:
                    continue
                if start and a.starts_at < start:
                    continue
                if end and a.starts_at >= end:
                    continue
                out.append(a)
            return sorted(out, key=lambda x: x.starts_at)

    def get_appointment(self, tenant_id: str, appointment_id: str) -> Appointment | None:
        with self._lock:
            a = self.appointments.get(appointment_id)
            return a if a and a.tenant_id == tenant_id else None

    def save_appointment(self, appointment: Appointment) -> Appointment:
        with self._lock:
            if appointment.status == "confirmed":
                for a in self.appointments.values():
                    if (
                        a.id != appointment.id
                        and a.tenant_id == appointment.tenant_id
                        and a.doctor_id == appointment.doctor_id
                        and a.starts_at == appointment.starts_at
                        and a.status == "confirmed"
                    ):
                        raise SlotTakenError("Slot is already booked")
            if not appointment.id:
                appointment.id = f"ap_{uuid.uuid4().hex[:10]}"
            if not appointment.confirmation_code:
                appointment.confirmation_code = f"CLN-{uuid.uuid4().hex[:6].upper()}"
            appointment.created_at = appointment.created_at or _now()
            appointment.updated_at = _now()
            self.appointments[appointment.id] = appointment
            return appointment

    # ---- History / audit ----
    def add_event(self, event: AppointmentEvent) -> AppointmentEvent:
        with self._lock:
            event.id = event.id or f"ev_{uuid.uuid4().hex[:10]}"
            event.created_at = event.created_at or _now()
            self.events.append(event)
            return event

    def list_events(
        self, tenant_id: str, appointment_id: str | None = None, patient_id: str | None = None
    ) -> list[AppointmentEvent]:
        with self._lock:
            return sorted(
                [
                    e
                    for e in self.events
                    if e.tenant_id == tenant_id
                    and (not appointment_id or e.appointment_id == appointment_id)
                    and (not patient_id or e.patient_id == patient_id)
                ],
                key=lambda x: x.created_at or _now(),
                reverse=True,
            )

    def add_call(self, call: CallRecord) -> CallRecord:
        with self._lock:
            call.id = call.id or f"ca_{uuid.uuid4().hex[:10]}"
            call.created_at = call.created_at or _now()
            self.calls[call.id] = call
            return call

    def get_call(self, call_id: str) -> CallRecord | None:
        with self._lock:
            return self.calls.get(call_id)

    def list_calls(
        self,
        tenant_id: str,
        patient_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[CallRecord]:
        with self._lock:
            rows = [
                c
                for c in self.calls.values()
                if c.tenant_id == tenant_id and (not patient_id or c.patient_id == patient_id)
            ]
            rows.sort(key=lambda x: (x.created_at or _now(), x.id), reverse=True)
            if cursor:
                rows = [c for c in rows if (c.created_at or _now()).isoformat() < cursor]
            return rows[:limit]

    # ---- Idempotency (keyed by tenant + client key) ----
    @staticmethod
    def _idempotency_key(tenant_id: str, key: str) -> str:
        return f"{tenant_id}:{key}"

    def get_idempotency(self, tenant_id: str, key: str) -> dict | None:
        with self._lock:
            return self.idempotency.get(self._idempotency_key(tenant_id, key))

    def set_idempotency(self, tenant_id: str, key: str, result: dict) -> None:
        with self._lock:
            self.idempotency[self._idempotency_key(tenant_id, key)] = result


def seed_demo_clinic(repo: InMemoryRepository) -> Tenant:
    """Populate a sample clinic so the local API is immediately usable."""
    tenant = Tenant(id="t_demo", name="Sunshine Clinic", phone_number="+912240000001")
    repo.tenants[tenant.id] = tenant
    d1 = Doctor(id="d_sharma", tenant_id=tenant.id, name="Dr Sharma", specialty="General")
    d2 = Doctor(id="d_patel", tenant_id=tenant.id, name="Dr Patel", specialty="Pediatrics")
    repo.doctors[d1.id] = d1
    repo.doctors[d2.id] = d2
    for d in (d1, d2):
        for wd in range(5):  # Mon-Fri
            repo.hours.append(
                WorkingHours(
                    tenant_id=tenant.id,
                    doctor_id=d.id,
                    weekday=wd,
                    start_time="09:00",
                    end_time="18:00",
                )
            )
    return tenant
