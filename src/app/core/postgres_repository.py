"""PostgreSQL Repository implementation (docs/05-lld.md §5.3).

Uses psycopg3 (sync) to match the synchronous Repository Protocol.
`psycopg[binary]` + `psycopg-pool` are installed only when using this backend;
set REPOSITORY_BACKEND=postgres in .env to activate.
Connection-per-operation here; swap in psycopg_pool.ConnectionPool for production.
"""

from contextlib import contextmanager
from datetime import datetime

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


class PostgresRepository:
    def __init__(self, conninfo: str, connect_fn=None):
        self.conninfo = conninfo
        if connect_fn is not None:
            self._connect_fn = connect_fn
        else:
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:
                raise RuntimeError(
                    "Postgres backend requires: pip install 'psycopg[binary]'"
                ) from exc
            self._connect_fn = lambda: psycopg.connect(conninfo, row_factory=dict_row)

    @contextmanager
    def _conn(self, tenant_id: str | None = None, cross_tenant: bool = False):
        """Open a transaction with tenant RLS context set.

        `tenant_id` sets `app.tenant_id` so row-level security policies in
        `db/schema.sql` scope every statement. `cross_tenant=True` sets
        `app.bypass_rls` for the few explicit lookups that happen before a
        tenant is known (phone-number routing, platform admin listings,
        globally-addressed call/idempotency lookups).
        """
        conn = self._connect_fn()
        try:
            with conn:
                with conn.cursor() as cur:
                    if tenant_id:
                        cur.execute(
                            "SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),)
                        )
                    if cross_tenant:
                        cur.execute("SELECT set_config('app.bypass_rls', 'on', true)")
                    yield cur
        finally:
            conn.close()

    # ---- Tenants ----
    def get_tenant(self, tenant_id: str) -> Tenant | None:
        with self._conn(tenant_id) as cur:
            cur.execute("SELECT * FROM tenants WHERE id = %s AND active = true", (tenant_id,))
            row = cur.fetchone()
            return self._tenant(row) if row else None

    def get_tenant_by_number(self, phone_number: str) -> Tenant | None:
        # Routing happens before the tenant is known.
        with self._conn(cross_tenant=True) as cur:
            cur.execute(
                "SELECT * FROM tenants WHERE phone_number = %s AND active = true", (phone_number,)
            )
            row = cur.fetchone()
            return self._tenant(row) if row else None

    def list_tenants(self) -> list[Tenant]:
        # Platform-admin view; tenant-bound API callers filter to their own tenant.
        with self._conn(cross_tenant=True) as cur:
            cur.execute("SELECT * FROM tenants WHERE active = true ORDER BY name")
            return [self._tenant(r) for r in cur.fetchall()]

    # ---- Doctors & schedule ----
    def list_doctors(self, tenant_id: str) -> list[Doctor]:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT * FROM doctors WHERE tenant_id = %s AND active = true", (tenant_id,)
            )
            return [self._doctor(r) for r in cur.fetchall()]

    def get_doctor(self, tenant_id: str, doctor_id: str) -> Doctor | None:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT * FROM doctors WHERE tenant_id = %s AND id = %s AND active = true",
                (tenant_id, doctor_id),
            )
            row = cur.fetchone()
            return self._doctor(row) if row else None

    def list_working_hours(self, tenant_id: str) -> list[WorkingHours]:
        with self._conn(tenant_id) as cur:
            cur.execute("SELECT * FROM working_hours WHERE tenant_id = %s", (tenant_id,))
            return [
                WorkingHours(
                    tenant_id=str(r["tenant_id"]),
                    doctor_id=str(r["doctor_id"]) if r["doctor_id"] else None,
                    weekday=int(r["weekday"]),
                    start_time=r["start_time"].strftime("%H:%M"),
                    end_time=r["end_time"].strftime("%H:%M"),
                )
                for r in cur.fetchall()
            ]

    def list_blackouts(self, tenant_id: str, start: datetime, end: datetime) -> list[Blackout]:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT * FROM blackouts WHERE tenant_id = %s AND starts_at < %s AND ends_at > %s",
                (tenant_id, end, start),
            )
            return [
                Blackout(
                    tenant_id=str(r["tenant_id"]),
                    doctor_id=str(r["doctor_id"]) if r["doctor_id"] else None,
                    starts_at=r["starts_at"],
                    ends_at=r["ends_at"],
                    reason=r["reason"] or "",
                )
                for r in cur.fetchall()
            ]

    # ---- Patients ----
    def get_or_create_patient(
        self, tenant_id: str, phone: str, name: str = "", preferred_lang: str = "hi"
    ) -> Patient:
        with self._conn(tenant_id) as cur:
            cur.execute(
                """INSERT INTO patients (tenant_id, phone, name, preferred_lang)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (tenant_id, phone) DO UPDATE
                     SET name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE patients.name END
                   RETURNING *""",
                (tenant_id, phone, name, preferred_lang),
            )
            return self._patient(cur.fetchone())

    def get_patient(self, tenant_id: str, patient_id: str) -> Patient | None:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT * FROM patients WHERE tenant_id = %s AND id = %s", (tenant_id, patient_id)
            )
            row = cur.fetchone()
            return self._patient(row) if row else None

    # ---- Appointments ----
    def list_appointments(
        self,
        tenant_id: str,
        doctor_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Appointment]:
        sql = "SELECT * FROM appointments WHERE tenant_id = %s"
        params: list = [tenant_id]
        if doctor_id:
            sql += " AND doctor_id = %s"
            params.append(doctor_id)
        if start:
            sql += " AND starts_at >= %s"
            params.append(start)
        if end:
            sql += " AND starts_at < %s"
            params.append(end)
        sql += " ORDER BY starts_at"
        with self._conn(tenant_id) as cur:
            cur.execute(sql, params)
            return [self._appointment(r) for r in cur.fetchall()]

    def get_appointment(self, tenant_id: str, appointment_id: str) -> Appointment | None:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT * FROM appointments WHERE tenant_id = %s AND id = %s",
                (tenant_id, appointment_id),
            )
            row = cur.fetchone()
            return self._appointment(row) if row else None

    def save_appointment(self, appointment: Appointment) -> Appointment:
        with self._conn(appointment.tenant_id) as cur:
            try:
                if appointment.id:
                    cur.execute(
                        """UPDATE appointments SET doctor_id=%s, patient_id=%s, patient_name=%s,
                             patient_phone=%s, starts_at=%s, ends_at=%s, status=%s, language=%s,
                             updated_at=now() WHERE id=%s AND tenant_id=%s RETURNING *""",
                        (
                            appointment.doctor_id,
                            appointment.patient_id,
                            appointment.patient_name,
                            appointment.patient_phone,
                            appointment.starts_at,
                            appointment.ends_at,
                            appointment.status,
                            appointment.language,
                            appointment.id,
                            appointment.tenant_id,
                        ),
                    )
                    row = cur.fetchone()
                else:
                    cur.execute(
                        """INSERT INTO appointments (tenant_id, doctor_id, patient_id, patient_name,
                             patient_phone, starts_at, ends_at, status, language, source, call_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                        (
                            appointment.tenant_id,
                            appointment.doctor_id,
                            appointment.patient_id,
                            appointment.patient_name,
                            appointment.patient_phone,
                            appointment.starts_at,
                            appointment.ends_at,
                            appointment.status,
                            appointment.language,
                            appointment.source,
                            appointment.call_id,
                        ),
                    )
                    row = cur.fetchone()
            except Exception as exc:
                if "uq_appt_active_slot" in str(exc) or "UniqueViolation" in type(exc).__name__:
                    raise SlotTakenError("Slot is already booked") from exc
                raise
            return self._appointment(row)

    # ---- History / audit ----
    def add_event(self, event: AppointmentEvent) -> AppointmentEvent:
        with self._conn(event.tenant_id) as cur:
            cur.execute(
                """INSERT INTO appointment_events (tenant_id, appointment_id, patient_id, event_type,
                     old_starts_at, new_starts_at, actor, call_id, metadata)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    event.tenant_id,
                    event.appointment_id,
                    event.patient_id,
                    event.event_type,
                    event.old_starts_at,
                    event.new_starts_at,
                    event.actor,
                    event.call_id,
                    __import__("json").dumps(event.metadata),
                ),
            )
            row = cur.fetchone()
            event.id = str(row["id"])
            event.created_at = row["created_at"]
            return event

    def list_events(
        self, tenant_id: str, appointment_id: str | None = None, patient_id: str | None = None
    ) -> list[AppointmentEvent]:
        sql = "SELECT * FROM appointment_events WHERE tenant_id = %s"
        params: list = [tenant_id]
        if appointment_id:
            sql += " AND appointment_id = %s"
            params.append(appointment_id)
        if patient_id:
            sql += " AND patient_id = %s"
            params.append(patient_id)
        sql += " ORDER BY created_at DESC"
        with self._conn(tenant_id) as cur:
            cur.execute(sql, params)
            return [
                AppointmentEvent(
                    id=str(r["id"]),
                    tenant_id=str(r["tenant_id"]),
                    appointment_id=str(r["appointment_id"]),
                    patient_id=str(r["patient_id"]) if r["patient_id"] else None,
                    event_type=r["event_type"],
                    old_starts_at=r["old_starts_at"],
                    new_starts_at=r["new_starts_at"],
                    actor=r["actor"],
                    call_id=r["call_id"] or "",
                    metadata=r["metadata"] or {},
                    created_at=r["created_at"],
                )
                for r in cur.fetchall()
            ]

    def add_call(self, call: CallRecord) -> CallRecord:
        with self._conn(call.tenant_id) as cur:
            cur.execute(
                """INSERT INTO calls (id, tenant_id, direction, from_number, patient_id, language,
                     intent, outcome, turns, tokens_in, tokens_out, cost_inr, duration_s, summary,
                     recording_url, consent_at, consent_declined)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     direction = EXCLUDED.direction,
                     from_number = EXCLUDED.from_number,
                     patient_id = EXCLUDED.patient_id,
                     language = EXCLUDED.language,
                     intent = EXCLUDED.intent,
                     outcome = EXCLUDED.outcome,
                     turns = EXCLUDED.turns,
                     tokens_in = EXCLUDED.tokens_in,
                     tokens_out = EXCLUDED.tokens_out,
                     cost_inr = EXCLUDED.cost_inr,
                     duration_s = EXCLUDED.duration_s,
                     summary = EXCLUDED.summary,
                     recording_url = EXCLUDED.recording_url,
                     consent_at = EXCLUDED.consent_at,
                     consent_declined = EXCLUDED.consent_declined
                   RETURNING *""",
                (
                    call.id,
                    call.tenant_id,
                    call.direction,
                    call.from_number,
                    call.patient_id,
                    call.language,
                    call.intent,
                    call.outcome,
                    call.turns,
                    call.tokens_in,
                    call.tokens_out,
                    call.cost_inr,
                    call.duration_s,
                    call.summary,
                    call.recording_url,
                    call.consent_at,
                    call.consent_declined,
                ),
            )
            row = cur.fetchone()
            call.created_at = row["created_at"]
            return call

    def get_call(self, call_id: str) -> CallRecord | None:
        # Call IDs are globally unique; API routes verify tenant ownership after fetch.
        with self._conn(cross_tenant=True) as cur:
            cur.execute("SELECT * FROM calls WHERE id = %s", (call_id,))
            row = cur.fetchone()
            return self._call_row(row) if row else None

    @staticmethod
    def _call_row(r) -> CallRecord:
        return CallRecord(
            id=r["id"],
            tenant_id=str(r["tenant_id"]),
            direction=r["direction"],
            from_number=r["from_number"] or "",
            patient_id=str(r["patient_id"]) if r["patient_id"] else None,
            language=r["language"],
            intent=r["intent"] or "",
            outcome=r["outcome"] or "",
            turns=r["turns"],
            tokens_in=r["tokens_in"],
            tokens_out=r["tokens_out"],
            cost_inr=float(r["cost_inr"]),
            duration_s=r["duration_s"],
            summary=r["summary"] or "",
            recording_url=r["recording_url"] or "",
            consent_at=r["consent_at"],
            consent_declined=r["consent_declined"],
            created_at=r["created_at"],
        )

    def list_calls(
        self,
        tenant_id: str,
        patient_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[CallRecord]:
        sql = "SELECT * FROM calls WHERE tenant_id = %s"
        params: list = [tenant_id]
        if patient_id:
            sql += " AND patient_id = %s"
            params.append(patient_id)
        if cursor:
            sql += " AND (created_at, id) < (%s::timestamptz, '')"
            params.append(cursor)
        sql += " ORDER BY created_at DESC, id DESC LIMIT %s"
        params.append(limit)
        with self._conn(tenant_id) as cur:
            cur.execute(sql, params)
            return [self._call_row(r) for r in cur.fetchall()]

    # ---- Idempotency (tenant-scoped; DB key is namespaced to keep the PK global) ----
    @staticmethod
    def _idempotency_key(tenant_id: str, key: str) -> str:
        return f"{tenant_id}:{key}"

    def get_idempotency(self, tenant_id: str, key: str) -> dict | None:
        with self._conn(tenant_id) as cur:
            cur.execute(
                "SELECT result FROM idempotency_keys WHERE tenant_id = %s AND key = %s",
                (tenant_id, self._idempotency_key(tenant_id, key)),
            )
            row = cur.fetchone()
            return row["result"] if row else None

    def set_idempotency(self, tenant_id: str, key: str, result: dict) -> None:
        with self._conn(tenant_id) as cur:
            import json

            cur.execute(
                """INSERT INTO idempotency_keys (key, tenant_id, result)
                           VALUES (%s, %s, %s) ON CONFLICT (key) DO NOTHING""",
                (self._idempotency_key(tenant_id, key), tenant_id, json.dumps(result)),
            )

    # ---- Row mappers ----
    @staticmethod
    def _tenant(r) -> Tenant:
        return Tenant(
            id=str(r["id"]),
            name=r["name"],
            phone_number=r["phone_number"],
            timezone=r["timezone"],
            slot_minutes=r["slot_minutes"],
            languages=list(r["languages"] or ["hi", "en"]),
            agent_name=r["agent_name"],
            fallback_number=r["fallback_number"] or "",
            prompt_version=r["prompt_version"] or "v1",
        )

    @staticmethod
    def _doctor(r) -> Doctor:
        return Doctor(
            id=str(r["id"]),
            tenant_id=str(r["tenant_id"]),
            name=r["name"],
            specialty=r["specialty"] or "",
            active=r["active"],
        )

    @staticmethod
    def _patient(r) -> Patient:
        return Patient(
            id=str(r["id"]),
            tenant_id=str(r["tenant_id"]),
            phone=r["phone"],
            name=r["name"] or "",
            preferred_lang=r["preferred_lang"] or "hi",
            consent_at=r["consent_at"],
            consent_declined=r["consent_declined"],
        )

    @staticmethod
    def _appointment(r) -> Appointment:
        return Appointment(
            id=str(r["id"]),
            tenant_id=str(r["tenant_id"]),
            doctor_id=str(r["doctor_id"]),
            patient_id=str(r["patient_id"]) if r["patient_id"] else None,
            patient_name=r["patient_name"],
            patient_phone=r["patient_phone"],
            starts_at=r["starts_at"],
            ends_at=r["ends_at"],
            status=r["status"],
            language=r["language"],
            source=r["source"],
            call_id=r["call_id"] or "",
            confirmation_code=r["confirmation_code"] or "",
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
