"""Webhook signature verification, tenant mapping and handoff tests."""

import hashlib
import hmac
import time

from fastapi.testclient import TestClient

from src.app import main
from src.app.core.security import verify_hmac_signature

SECRET = "local_test_webhook_secret"


def _sig(payload: bytes, secret: str, ts: int) -> str:
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def test_verify_hmac_valid_invalid_and_stale():
    payload = b"CallSid=ca_1&From=+919876543210"
    ts = int(time.time())
    assert verify_hmac_signature(payload, _sig(payload, SECRET, ts), SECRET, now=ts)
    assert not verify_hmac_signature(payload, _sig(payload, "wrong", ts), SECRET, now=ts)
    assert not verify_hmac_signature(payload, _sig(payload, SECRET, ts), SECRET, now=ts + 1000)
    assert not verify_hmac_signature(payload, "", SECRET)
    assert not verify_hmac_signature(payload, "deadbeef", "")


def test_webhook_requires_signature_when_secret_set():
    old = main.settings.webhook_signing_secret
    main.settings.webhook_signing_secret = SECRET
    try:
        client = TestClient(main.app)
        body = "CallSid=ca_sec_1&From=%2B919876543210&To=%2B912240000001"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        assert client.post("/webhook/incoming", content=body, headers=headers).status_code == 401

        ts = int(time.time())
        signed = {**headers, "X-Signature": _sig(body.encode(), SECRET, ts)}
        r = client.post("/webhook/incoming", content=body, headers=signed)
        assert r.status_code == 200, r.text
        assert r.json()["tenant_id"] == "t_demo" and r.json()["signature_verified"] is True
        assert main.repo.get_call("ca_sec_1") is not None
    finally:
        main.settings.webhook_signing_secret = old


def test_webhook_returns_twiml_for_real_twilio_telephony():
    from src.app.providers.telephony import TwilioTelephonyAdapter

    old = main.telephony
    main.telephony = TwilioTelephonyAdapter()
    try:
        client = TestClient(main.app)
        r = client.post(
            "/webhook/incoming",
            data={
                "CallSid": "ca_twiml_1",
                "From": "+919876543210",
                "To": "+912240000001",
            },
        )
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/xml")
        assert "<Response>" in r.text and "<Connect><Stream url=" in r.text
        assert "/ws/call/ca_twiml_1" in r.text
    finally:
        main.telephony = old


def test_webhook_unknown_clinic_number_returns_404():
    client = TestClient(main.app)
    r = client.post(
        "/webhook/incoming",
        data={"CallSid": "ca_bad", "From": "+919876543210", "To": "+910000000000"},
    )
    assert r.status_code == 404


def test_handoff_endpoint_updates_call_record():
    client = TestClient(main.app)
    client.post(
        "/v1/calls",
        json={
            "tenant_id": "t_demo",
            "call_id": "ca_ho_1",
            "from_number": "+919876543210",
            "language": "hi",
        },
    )
    r = client.post(
        "/v1/calls/ca_ho_1/handoff",
        json={"reason": "explicit", "summary": "Caller wants Dr Sharma tomorrow"},
    )
    assert r.status_code == 200
    assert r.json()["outcome"] == "handoff" and "Dr Sharma" in r.json()["summary"]
    assert (
        r.status_code == 200
        and client.get("/v1/calls", params={"tenant_id": "t_demo"}).status_code == 200
    )
