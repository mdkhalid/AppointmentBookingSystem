"""Reminder & confirmation IVR tests — fake messaging provider, in-memory repo."""

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from src.app import reminders
from src.app.core.memory_repository import InMemoryRepository, seed_demo_clinic
from src.app.core.models import Appointment, CallRecord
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
