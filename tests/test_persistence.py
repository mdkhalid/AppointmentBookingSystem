"""Persistence adapter tests — fake Redis/psycopg clients, no servers required."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.app.core.errors import SlotTakenError
from src.app.core.models import Appointment, CallRecord
from src.app.core.postgres_repository import PostgresRepository
from src.app.core.redis_session import RedisSessionStore
from src.app.core.session import SessionState
from src.app.core.state_machine import State


class FakeRedis:
    def __init__(self):
        self.data = {}

    def setex(self, key, ttl, value):
        self.data[key] = (value, ttl)

    def get(self, key):
        item = self.data.get(key)
        return item[0] if item else None

    def delete(self, key):
        self.data.pop(key, None)


def test_redis_session_roundtrip_and_ttl():
    client = FakeRedis()
    store = RedisSessionStore(client=client)
    s = SessionState(
        call_id="ca_r1",
        tenant_id="t_demo",
        lang="hi",
        state=State.CONFIRM,
        turn=4,
        tokens_used=320,
        slots={"intent": "book", "date": "2026-12-23", "time": "16:00"},
    )
    s.add_turn("u", "कल शाम 4 बजे")
    s.add_turn("a", "क्या बुक करूँ?")
    store.save(s, ttl_s=600)
    assert client.data["sess:t_demo:ca_r1"][1] == 600
    got = store.get("t_demo", "ca_r1")
    assert got.lang == "hi" and got.state == State.CONFIRM
    assert got.slots["time"] == "16:00" and got.tokens_used == 320
    assert len(got.history) == 2
    store.delete("t_demo", "ca_r1")
    assert store.get("t_demo", "ca_r1") is None


class FakeCursor:
    def __init__(self, result=None, raise_msg=None):
        self.result = result
        self.raise_msg = raise_msg
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        if self.raise_msg and sql.lstrip().upper().startswith(("INSERT", "UPDATE")):
            raise RuntimeError(self.raise_msg)

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result or []


class FakeConn:
    def __init__(self, cur):
        self.cur = cur

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return self.cur

    def close(self):
        pass


def test_postgres_repo_sets_tenant_context():
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "Clinic",
        "phone_number": "+912240000001",
        "timezone": "Asia/Kolkata",
        "slot_minutes": 15,
        "languages": ["hi", "en"],
        "agent_name": "Sahayika",
        "fallback_number": "",
        "prompt_version": "v1",
        "active": True,
    }
    cur = FakeCursor(result=row)
    repo = PostgresRepository("postgres://fake", connect_fn=lambda: FakeConn(cur))
    cur.result = [
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "tenant_id": row["id"],
            "name": "Dr Sharma",
            "specialty": "General",
            "active": True,
        }
    ]
    doctors = repo.list_doctors(row["id"])
    assert doctors[0].name == "Dr Sharma"
    assert any("set_config('app.tenant_id'" in q for q, _ in cur.queries)
    assert not any("app.bypass_rls" in q for q, _ in cur.queries)


def test_postgres_repo_cross_tenant_lookups_set_bypass_flag():
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "Clinic",
        "phone_number": "+912240000001",
        "timezone": "Asia/Kolkata",
        "slot_minutes": 15,
        "languages": ["hi", "en"],
        "agent_name": "Sahayika",
        "fallback_number": "",
        "prompt_version": "v1",
        "active": True,
    }
    cur = FakeCursor(result=row)
    repo = PostgresRepository("postgres://fake", connect_fn=lambda: FakeConn(cur))

    assert repo.get_tenant_by_number("+912240000001").name == "Clinic"
    assert any("app.bypass_rls" in q for q, _ in cur.queries)

    cur.queries.clear()
    cur.result = [row]
    assert [t.id for t in repo.list_tenants()] == [row["id"]]
    assert any("app.bypass_rls" in q for q, _ in cur.queries)


def test_postgres_add_call_upserts_and_scopes_tenant_context():
    cur = FakeCursor(result={"created_at": datetime.now(UTC)})
    repo = PostgresRepository("postgres://fake", connect_fn=lambda: FakeConn(cur))
    call = CallRecord(id="ca_upsert", tenant_id="t_demo", from_number="+919876543210")
    repo.add_call(call)
    inserts = [q for q, _ in cur.queries if "INSERT INTO calls" in q]
    assert inserts and "ON CONFLICT (id) DO UPDATE" in inserts[0]
    assert any("set_config('app.tenant_id'" in q for q, _ in cur.queries)


def test_postgres_repo_idempotency_is_tenant_scoped():
    cur = FakeCursor(result=None)
    repo = PostgresRepository("postgres://fake", connect_fn=lambda: FakeConn(cur))
    repo.set_idempotency("t_demo", "idem-1", {"appointment_id": "ap_1"})

    queries = [(q, params) for q, params in cur.queries if "idempotency_keys" in q]
    assert queries
    sql, params = queries[0]
    assert "INSERT INTO idempotency_keys" in sql
    assert params[0] == "t_demo:idem-1" and params[1] == "t_demo"
    assert any("set_config('app.tenant_id'" in q for q, _ in cur.queries)

    cur.queries.clear()
    repo.get_idempotency("t_demo", "idem-1")
    select = [(q, params) for q, params in cur.queries if "SELECT result" in q]
    assert select and select[0][1] == ("t_demo", "t_demo:idem-1")


def test_postgres_repo_maps_unique_violation_to_slot_taken():
    cur = FakeCursor(raise_msg="duplicate key value violates unique constraint uq_appt_active_slot")
    repo = PostgresRepository("postgres://fake", connect_fn=lambda: FakeConn(cur))
    appt = Appointment(
        id="",
        tenant_id="t_demo",
        doctor_id="d_sharma",
        patient_name="राम",
        patient_phone="+919876543210",
        starts_at=datetime.now(UTC),
        ends_at=datetime.now(UTC),
    )
    with pytest.raises(SlotTakenError):
        repo.save_appointment(appt)


def test_schema_has_required_tables_constraints_and_rls():
    sql = (Path(__file__).resolve().parents[1] / "src/app/db/schema.sql").read_text(
        encoding="utf-8"
    )
    for token in (
        "CREATE TABLE IF NOT EXISTS tenants",
        "CREATE TABLE IF NOT EXISTS patients",
        "CREATE TABLE IF NOT EXISTS appointments",
        "CREATE TABLE IF NOT EXISTS appointment_events",
        "CREATE TABLE IF NOT EXISTS calls",
        "uq_appt_active_slot",
        "ENABLE ROW LEVEL SECURITY",
        "CREATE POLICY tenant_isolation ON tenants",
        "CREATE POLICY tenant_isolation ON calls",
        "current_setting('app.bypass_rls'",
        "PARTITION BY RANGE",
    ):
        assert token in sql
