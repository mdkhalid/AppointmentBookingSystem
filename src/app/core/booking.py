"""Booking service — atomic booking, reschedule/cancel, change trail & history."""

import uuid
from datetime import UTC, datetime, time, timedelta

from .availability import clinic_tz, now_local
from .errors import InvalidSlotError, NotFoundError, SlotTakenError
from .models import Appointment, AppointmentEvent
from .repository import Repository


def _to_utc(value: datetime, tenant) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=clinic_tz(tenant.timezone))
    return value.astimezone(UTC)


class BookingService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def _validate_slot(self, tenant, doctor_id: str, starts_at: datetime) -> None:
        if not self.repo.get_doctor(tenant.id, doctor_id):
            raise InvalidSlotError("Unknown doctor for this clinic")
        tz = clinic_tz(tenant.timezone)
        local = starts_at.astimezone(tz)
        if local <= now_local(tenant):
            raise InvalidSlotError("Slot is in the past")
        hours = [
            h
            for h in self.repo.list_working_hours(tenant.id)
            if h.weekday == local.weekday() and (h.doctor_id is None or h.doctor_id == doctor_id)
        ]
        if not hours:
            raise InvalidSlotError("Doctor is not working on this day")
        t = local.time()
        if not any(
            time.fromisoformat(h.start_time) <= t < time.fromisoformat(h.end_time) for h in hours
        ):
            raise InvalidSlotError("Slot is outside working hours")
        step = timedelta(minutes=tenant.slot_minutes)
        if not any(
            (local - datetime.combine(local.date(), time.fromisoformat(h.start_time), tzinfo=tz))
            % step
            == timedelta(0)
            for h in hours
        ):
            raise InvalidSlotError("Slot does not align with clinic slot duration")
        for b in self.repo.list_blackouts(
            tenant.id, starts_at - timedelta(days=1), starts_at + timedelta(days=1)
        ):
            if b.starts_at <= starts_at < b.ends_at and (
                b.doctor_id is None or b.doctor_id == doctor_id
            ):
                raise InvalidSlotError("Slot is blocked")
        for a in self.repo.list_appointments(
            tenant.id, doctor_id=doctor_id, start=starts_at, end=starts_at + timedelta(minutes=1)
        ):
            if a.status == "confirmed":
                raise SlotTakenError("Slot is already booked")

    def book(
        self,
        tenant_id: str,
        doctor_id: str,
        starts_at: datetime,
        patient_name: str,
        patient_phone: str,
        language: str = "hi",
        call_id: str = "",
        idempotency_key: str | None = None,
    ) -> dict:
        tenant = self.repo.get_tenant(tenant_id)
        if not tenant:
            raise NotFoundError("Tenant not found")
        if idempotency_key:
            cached = self.repo.get_idempotency(tenant_id, idempotency_key)
            if cached:
                return cached

        utc = _to_utc(starts_at, tenant)
        self._validate_slot(tenant, doctor_id, utc)
        patient = self.repo.get_or_create_patient(tenant_id, patient_phone, patient_name, language)

        appt = Appointment(
            id=f"ap_{uuid.uuid4().hex[:10]}",
            tenant_id=tenant_id,
            doctor_id=doctor_id,
            patient_name=patient_name,
            patient_phone=patient_phone,
            starts_at=utc,
            ends_at=utc + timedelta(minutes=tenant.slot_minutes),
            status="confirmed",
            language=language,
            source="voice",
            call_id=call_id,
            patient_id=patient.id,
        )
        appt = self.repo.save_appointment(appt)
        self.repo.add_event(
            AppointmentEvent(
                id=f"ev_{uuid.uuid4().hex[:10]}",
                tenant_id=tenant_id,
                appointment_id=appt.id,
                patient_id=patient.id,
                event_type="created",
                new_starts_at=appt.starts_at,
                call_id=call_id,
            )
        )
        result = {
            "appointment_id": appt.id,
            "confirmation": appt.confirmation_code,
            "doctor_id": appt.doctor_id,
            "starts_at": appt.starts_at.isoformat(),
            "ends_at": appt.ends_at.isoformat(),
            "status": appt.status,
            "patient_name": appt.patient_name,
            "patient_phone": appt.patient_phone,
            "language": appt.language,
        }
        if idempotency_key:
            self.repo.set_idempotency(tenant_id, idempotency_key, result)
        return result

    def reschedule(
        self,
        tenant_id: str,
        appointment_id: str,
        new_starts_at: datetime,
        call_id: str = "",
        actor: str = "voice_agent",
    ) -> dict:
        tenant = self.repo.get_tenant(tenant_id)
        appt = self.repo.get_appointment(tenant_id, appointment_id)
        if not tenant or not appt:
            raise NotFoundError("Appointment not found")
        if appt.status != "confirmed":
            raise InvalidSlotError("Only confirmed appointments can be rescheduled")
        utc = _to_utc(new_starts_at, tenant)
        self._validate_slot(tenant, appt.doctor_id, utc)
        old = appt.starts_at
        appt.starts_at = utc
        appt.ends_at = utc + timedelta(minutes=tenant.slot_minutes)
        self.repo.save_appointment(appt)
        self.repo.add_event(
            AppointmentEvent(
                id=f"ev_{uuid.uuid4().hex[:10]}",
                tenant_id=tenant_id,
                appointment_id=appt.id,
                patient_id=appt.patient_id,
                event_type="rescheduled",
                old_starts_at=old,
                new_starts_at=utc,
                actor=actor,
                call_id=call_id,
            )
        )
        return self._serialize(appt)

    def cancel(
        self, tenant_id: str, appointment_id: str, call_id: str = "", actor: str = "voice_agent"
    ) -> dict:
        appt = self.repo.get_appointment(tenant_id, appointment_id)
        if not appt:
            raise NotFoundError("Appointment not found")
        if appt.status == "cancelled":
            return self._serialize(appt)
        old = appt.starts_at
        appt.status = "cancelled"
        self.repo.save_appointment(appt)
        self.repo.add_event(
            AppointmentEvent(
                id=f"ev_{uuid.uuid4().hex[:10]}",
                tenant_id=tenant_id,
                appointment_id=appt.id,
                patient_id=appt.patient_id,
                event_type="cancelled",
                old_starts_at=old,
                actor=actor,
                call_id=call_id,
            )
        )
        return self._serialize(appt)

    def history(self, tenant_id: str, phone: str) -> dict:
        """Combined patient call + appointment + change-trail history (doc 10)."""
        patient = self.repo.get_or_create_patient(tenant_id, phone)
        appts = [
            a
            for a in self.repo.list_appointments(tenant_id)
            if a.patient_phone == phone or a.patient_id == patient.id
        ]
        calls = self.repo.list_calls(tenant_id, patient_id=patient.id)
        events = self.repo.list_events(tenant_id, patient_id=patient.id)
        return {
            "patient": {
                "id": patient.id,
                "phone": patient.phone,
                "name": patient.name,
                "preferred_lang": patient.preferred_lang,
                "consent": patient.consent_at is not None,
            },
            "appointments": [self._serialize(a) for a in appts],
            "calls": [self._serialize_call(c) for c in calls],
            "events": [self._serialize_event(e) for e in events],
        }

    @staticmethod
    def _serialize(a: Appointment) -> dict:
        return {
            "appointment_id": a.id,
            "doctor_id": a.doctor_id,
            "starts_at": a.starts_at.isoformat(),
            "ends_at": a.ends_at.isoformat(),
            "status": a.status,
            "confirmation": a.confirmation_code,
            "patient_name": a.patient_name,
            "patient_phone": a.patient_phone,
            "language": a.language,
            "call_id": a.call_id,
        }

    @staticmethod
    def _serialize_call(c) -> dict:
        return {
            "id": c.id,
            "at": (c.created_at or datetime.now(UTC)).isoformat(),
            "direction": c.direction,
            "language": c.language,
            "intent": c.intent,
            "outcome": c.outcome,
            "turns": c.turns,
            "tokens_in": c.tokens_in,
            "tokens_out": c.tokens_out,
            "cost_inr": c.cost_inr,
            "duration_s": c.duration_s,
            "recording_url": c.recording_url,
        }

    @staticmethod
    def _serialize_event(e: AppointmentEvent) -> dict:
        return {
            "id": e.id,
            "appointment_id": e.appointment_id,
            "type": e.event_type,
            "actor": e.actor,
            "old_starts_at": e.old_starts_at.isoformat() if e.old_starts_at else None,
            "new_starts_at": e.new_starts_at.isoformat() if e.new_starts_at else None,
            "at": (e.created_at or datetime.now(UTC)).isoformat(),
            "call_id": e.call_id,
        }
