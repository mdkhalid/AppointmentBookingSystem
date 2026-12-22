"""API tests — use in-memory placeholder repository, no external providers."""
from datetime import date, datetime, time, timedelta

from fastapi.testclient import TestClient

from src.app.core.availability import clinic_tz
from src.app.main import app

client = TestClient(app)
PHONE = "+919876543210"


def _future_slot():
    tz = clinic_tz("Asia/Kolkata")
    day = date.today() + timedelta(days=1)
    starts_at = datetime.combine(day, time(10, 0), tzinfo=tz)
    return day.isoformat(), starts_at.isoformat()


def test_health_exposes_only_field_names():
    r = client.get("/health")
    assert r.status_code == 200
    assert isinstance(r.json()["unset_secrets"], list)


def test_tenants_and_config():
    r = client.get("/v1/tenants")
    assert r.status_code == 200 and r.json()[0]["id"] == "t_demo"
    r = client.patch("/v1/tenants/t_demo/config", json={"agent_name": "Priya"})
    assert r.status_code == 200 and r.json()["agent_name"] == "Priya"
    client.patch("/v1/tenants/t_demo/config", json={"agent_name": "Sahayika"})


def test_availability_returns_bilingual_slots():
    day, _ = _future_slot()
    r = client.get("/v1/availability", params={"tenant_id": "t_demo", "day": day,
                                               "doctor_id": "d_sharma", "lang": "hi"})
    assert r.status_code == 200
    slots = r.json()["slots"]
    assert len(slots) == 3 and "बजे" in slots[0]["label_hi"]


def test_booking_reschedule_cancel_and_history():
    day, starts_at = _future_slot()
    r = client.post("/v1/appointments", json={
        "tenant_id": "t_demo", "doctor_id": "d_sharma", "starts_at": starts_at,
        "patient_name": "राम", "patient_phone": PHONE, "language": "hi",
        "call_id": "ca_api_1", "idempotency_key": "idem_api_1",
    })
    assert r.status_code == 201, r.text
    appt = r.json()
    assert appt["confirmation"].startswith("CLN-")

    # idempotency
    again = client.post("/v1/appointments", json={
        "tenant_id": "t_demo", "doctor_id": "d_sharma", "starts_at": starts_at,
        "patient_name": "राम", "patient_phone": PHONE, "idempotency_key": "idem_api_1",
    })
    assert again.status_code == 201 and again.json() == appt

    # double-booking blocked
    dup = client.post("/v1/appointments", json={
        "tenant_id": "t_demo", "doctor_id": "d_sharma", "starts_at": starts_at,
        "patient_name": "सीता", "patient_phone": "+919999999999",
    })
    assert dup.status_code == 409

    # call record linked to patient
    call = client.post("/v1/calls", json={
        "tenant_id": "t_demo", "call_id": "ca_api_1", "from_number": PHONE,
        "language": "hi", "intent": "book", "outcome": "booked", "turns": 6,
        "tokens_in": 1040, "tokens_out": 240, "cost_inr": 0.001, "consent": True,
    })
    assert call.status_code == 201 and call.json()["patient_id"]

    # reschedule + cancel
    new_start = datetime.fromisoformat(starts_at).replace(hour=10, minute=30).isoformat()
    rs = client.patch(f"/v1/appointments/{appt['appointment_id']}/reschedule",
                      params={"tenant_id": "t_demo"}, json={"new_starts_at": new_start})
    assert rs.status_code == 200, rs.text
    assert rs.json()["status"] == "confirmed"
    cancel = client.post(f"/v1/appointments/{appt['appointment_id']}/cancel",
                         params={"tenant_id": "t_demo"}, json={})
    assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"

    # full history
    hist = client.get("/v1/history", params={"tenant_id": "t_demo", "phone": PHONE})
    assert hist.status_code == 200
    body = hist.json()
    assert len(body["appointments"]) == 1
    assert len(body["calls"]) == 1
    assert [e["type"] for e in reversed(body["events"])] == ["created", "rescheduled", "cancelled"]


def test_patient_endpoints_and_analytics():
    client.post("/v1/calls", json={"tenant_id": "t_demo", "from_number": PHONE,
                                   "language": "en", "intent": "faq", "outcome": "faq"})
    pid = client.get("/v1/patients", params={"tenant_id": "t_demo", "phone": PHONE}).json()["id"]
    assert client.get(f"/v1/patients/{pid}/calls").status_code == 200
    assert client.get(f"/v1/patients/{pid}/appointments").status_code == 200
    assert client.get(f"/v1/patients/{pid}/history").status_code == 200
    overview = client.get("/v1/analytics/overview", params={"tenant_id": "t_demo"})
    assert overview.status_code == 200
    assert overview.json()["total_calls"] >= 1


def test_turn_endpoint_greeting_and_emergency_are_token_free():
    r = client.post("/v1/turn", json={"call_id": "ca_http_1", "transcript": ""})
    assert r.status_code == 200
    assert r.json()["llm_called"] is False
    assert ("नमस्ते" in r.json()["reply"] or "Hello" in r.json()["reply"])

    r = client.post("/v1/turn", json={"call_id": "ca_http_1", "transcript": "emergency"})
    assert r.status_code == 200
    assert r.json()["handoff"] is True and r.json()["llm_called"] is False


def test_unknown_tenant_returns_404():
    r = client.get("/v1/availability", params={"tenant_id": "missing"})
    assert r.status_code == 404
