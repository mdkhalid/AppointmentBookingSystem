"""Reminder & confirmation IVR tests — fake messaging provider, in-memory repo."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.app import reminders, scheduler
from src.app.config import Settings
from src.app.core.memory_repository import InMemoryRepository, seed_demo_clinic
from src.app.core.models import Appointment, CallRecord, Tenant
from src.app.main import app

PHONE = "+919876543210"
NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


class FakeMessaging:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def send_sms(self, to, text, lang):
        if self.fail:
            raise RuntimeError("sms provider unavailable")
        self.sent.append((to, text, lang))
        return "fake_sms_id"

    async def send_whatsapp(self, to, text, lang):
        self.sent.append((to, text, lang))
        return "fake_wa_id"


def _appointment(tenant_id: str, starts_at: datetime, **overrides) -> Appointment:
    fields = {
        "id": "ap_rem",
        "tenant_id": tenant_id,
        "doctor_id": "d_sharma",
        "patient_name": "राम",
        "patient_phone": PHONE,
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(minutes=15),
        "language": "hi",
        "confirmation_code": "CLN-ABC123",
    }
    fields.update(overrides)
    return Appointment(**fields)


def test_reminder_sent_within_window_and_skipped_outside(monkeypatch):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    messaging = FakeMessaging()
    monkeypatch.setattr(reminders, "get_messaging", lambda: messaging)

    due = _appointment(tenant.id, NOW + timedelta(hours=3))
    assert (
        asyncio.run(
            reminders.send_appointment_reminder(tenant.id, due, days_before=1, repo=repo, now=NOW)
        )
        is True
    )
    assert len(messaging.sent) == 1
    to, text, lang = messaging.sent[0]
    assert to == PHONE and lang == "hi"
    assert "Dr Sharma" in text and "CLN-ABC123" in text

    later = _appointment(tenant.id, NOW + timedelta(days=3), id="ap_rem_later")
    assert (
        asyncio.run(
            reminders.send_appointment_reminder(tenant.id, later, days_before=1, repo=repo, now=NOW)
        )
        is False
    )

    past = _appointment(tenant.id, NOW - timedelta(hours=1), id="ap_rem_past")
    assert (
        asyncio.run(
            reminders.send_appointment_reminder(tenant.id, past, days_before=1, repo=repo, now=NOW)
        )
        is False
    )
    assert len(messaging.sent) == 1


def test_reminder_provider_failure_is_caught(monkeypatch):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    monkeypatch.setattr(reminders, "get_messaging", lambda: FakeMessaging(fail=True))
    due = _appointment(tenant.id, NOW + timedelta(hours=2))
    assert (
        asyncio.run(
            reminders.send_appointment_reminder(tenant.id, due, days_before=1, repo=repo, now=NOW)
        )
        is False
    )


def test_check_and_send_reminders_filters_appointments(monkeypatch):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    messaging = FakeMessaging()
    monkeypatch.setattr(reminders, "get_messaging", lambda: messaging)

    repo.save_appointment(_appointment(tenant.id, NOW + timedelta(hours=2), id="ap_due"))
    repo.save_appointment(
        _appointment(tenant.id, NOW + timedelta(hours=2), id="ap_cancelled", status="cancelled")
    )
    repo.save_appointment(_appointment(tenant.id, NOW + timedelta(days=5), id="ap_far"))

    result = asyncio.run(reminders.check_and_send_reminders(tenant.id, repo, now=NOW))
    assert result == {"reminders_sent": 1, "confirmations_requested": 0}
    assert len(messaging.sent) == 1


def test_reminder_is_not_sent_twice(monkeypatch):
    repo = InMemoryRepository()
    tenant = seed_demo_clinic(repo)
    messaging = FakeMessaging()
    monkeypatch.setattr(reminders, "get_messaging", lambda: messaging)

    repo.save_appointment(_appointment(tenant.id, NOW + timedelta(hours=2), id="ap_once"))
    first = asyncio.run(reminders.check_and_send_reminders(tenant.id, repo, now=NOW))
    second = asyncio.run(reminders.check_and_send_reminders(tenant.id, repo, now=NOW))
    assert first["reminders_sent"] == 1
    assert second["reminders_sent"] == 0
    assert len(messaging.sent) == 1


def test_run_reminder_sweep_covers_active_tenants_and_dedupes(monkeypatch):
    repo = InMemoryRepository()
    t1 = seed_demo_clinic(repo)
    t2 = Tenant(id="t_other", name="Other Clinic", phone_number="+910000000002")
    t3 = Tenant(id="t_off", name="Inactive", phone_number="+910000000003", active=False)
    repo.tenants[t2.id] = t2
    repo.tenants[t3.id] = t3
    messaging = FakeMessaging()
    monkeypatch.setattr(reminders, "get_messaging", lambda: messaging)

    now = datetime.now(UTC)
    repo.save_appointment(_appointment(t1.id, now + timedelta(hours=2), id="ap_sweep_1"))
    repo.save_appointment(_appointment(t2.id, now + timedelta(hours=2), id="ap_sweep_2"))
    repo.save_appointment(_appointment(t3.id, now + timedelta(hours=2), id="ap_sweep_3"))

    result = asyncio.run(scheduler.run_reminder_sweep(repo))
    assert result == {
        "tenants": 2,
        "reminders_sent": 2,
        "confirmations_requested": 0,
        "errors": 0,
    }
    assert len(messaging.sent) == 2

    again = asyncio.run(scheduler.run_reminder_sweep(repo))
    assert again["reminders_sent"] == 0
    assert len(messaging.sent) == 2


def test_scheduler_loop_runs_sweep_and_cancels_cleanly(monkeypatch):
    calls = []

    async def fake_sweep(repo=None):
        calls.append(repo)
        return {"tenants": 0, "reminders_sent": 0, "confirmations_requested": 0, "errors": 0}

    monkeypatch.setattr(scheduler, "run_reminder_sweep", fake_sweep)

    async def run():
        sentinel = object()
        task = asyncio.create_task(scheduler.reminder_scheduler_loop(3600, repo=sentinel))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return sentinel

    sentinel = asyncio.run(run())
    assert calls == [sentinel]


def test_reminder_scheduler_settings_read_from_env(monkeypatch):
    monkeypatch.setenv("REMINDER_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("REMINDER_INTERVAL_MINUTES", "15")
    cfg = Settings()
    assert cfg.reminder_scheduler_enabled is True
    assert cfg.reminder_interval_minutes == 15


def test_confirmation_request_formats_code(monkeypatch):
    messaging = FakeMessaging()
    monkeypatch.setattr(reminders, "get_messaging", lambda: messaging)
    result = asyncio.run(
        reminders.send_confirmation_request("ca_1", "t_demo", PHONE, "en", "CLN-9")
    )
    assert result is not None
    assert "CLN-9" in result["text"] and "{code}" not in result["text"]
    assert (
        asyncio.run(reminders.send_confirmation_request("ca_1", "t_demo", "", "en", "CLN-9"))
        is None
    )


def test_confirmation_ivr_updates_call_outcome():
    repo = InMemoryRepository()
    repo.add_call(CallRecord(id="ca_ivr_1", tenant_id="t_demo", from_number=PHONE))
    repo.add_call(CallRecord(id="ca_ivr_2", tenant_id="t_demo", from_number=PHONE))

    confirmed = asyncio.run(reminders.handle_confirmation_ivr("ca_ivr_1", "1", repo))
    assert confirmed["outcome"] == "confirmed"
    assert repo.get_call("ca_ivr_1").outcome == "confirmed"

    cancelled = asyncio.run(reminders.handle_confirmation_ivr("ca_ivr_2", "2", repo))
    assert cancelled["outcome"] == "cancelled"
    assert repo.get_call("ca_ivr_2").outcome == "cancelled"

    invalid = asyncio.run(reminders.handle_confirmation_ivr("ca_ivr_2", "9", repo))
    assert invalid["outcome"] == "invalid_input"

    missing = asyncio.run(reminders.handle_confirmation_ivr("missing", "1", repo))
    assert missing["outcome"] == "not_found"


def test_confirm_and_reminders_endpoints():
    client = TestClient(app)
    client.post(
        "/v1/calls",
        json={
            "tenant_id": "t_demo",
            "call_id": "ca_ivr_http",
            "from_number": PHONE,
            "language": "hi",
        },
    )
    r = client.post("/v1/calls/ca_ivr_http/confirm", json={"digits": "1"})
    assert r.status_code == 200 and r.json()["outcome"] == "confirmed"
    assert client.post("/v1/calls/missing_ivr/confirm", json={"digits": "1"}).status_code == 404

    r = client.post("/v1/tenants/t_demo/reminders/run")
    assert r.status_code == 200 and "reminders_sent" in r.json()
