"""Patient self-service history link & portal tests (no external providers)."""

from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from src.app.config import settings
from src.app.core.availability import clinic_tz
from src.app.core.security import (
    TokenError,
    create_access_token,
    create_portal_token,
    decode_access_token,
    decode_portal_token,
)
from src.app.main import app

SECRET = "portal_test_secret_789"
PHONE = "+919876543210"


@pytest.fixture
def portal_settings(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", SECRET)
    monkeypatch.setattr(settings, "webhook_signing_secret", "")
    monkeypatch.setattr(settings, "admin_api_token", "")
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "portal_base_url", "https://clinic.example")


def test_portal_token_roundtrip_expiry_and_scope():
    token = create_portal_token("t_demo", PHONE, SECRET, ttl_s=900, now=1000)
    assert decode_portal_token(token, SECRET, now=1000) == ("t_demo", PHONE)
    assert decode_portal_token(token, SECRET, now=1899) == ("t_demo", PHONE)
    with pytest.raises(TokenError):
        decode_portal_token(token, SECRET, now=1900)
    with pytest.raises(TokenError):
        decode_portal_token(token, "other_secret", now=1000)
    # A portal token must never work as a staff bearer token.
    with pytest.raises(TokenError):
        decode_access_token(token, SECRET, now=1000)
    # A staff token must never work as a portal link token.
    staff = create_access_token("staff", "t_demo", "admin", SECRET, ttl_s=900, now=1000)
    with pytest.raises(TokenError):
        decode_portal_token(staff, SECRET, now=1000)


def test_history_link_and_bilingual_portal(portal_settings):
    client = TestClient(app)
    headers = {
        "Authorization": f"Bearer {create_access_token('staff', 't_demo', 'manager', SECRET)}"
    }
    # Seed one confirmed appointment for the patient.
    day = datetime.now(clinic_tz("Asia/Kolkata")) + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    starts = day.replace(hour=10, minute=0, second=0, microsecond=0)
    r = client.post(
        "/v1/appointments",
        headers=headers,
        json={
            "tenant_id": "t_demo",
            "doctor_id": "d_sharma",
            "starts_at": starts.isoformat(),
            "patient_name": "राम",
            "patient_phone": PHONE,
            "language": "hi",
        },
    )
    assert r.status_code == 201, r.text
    code = r.json()["confirmation"]

    link = client.post(
        "/v1/patients/history-link",
        headers=headers,
        json={"tenant_id": "t_demo", "phone": PHONE, "lang": "hi", "send_sms": True},
    )
    assert link.status_code == 200, link.text
    body = link.json()
    assert body["expires_in_s"] == 900 and body["sent"] is True
    assert body["url"].startswith("https://clinic.example/portal/history?token=")
    token = parse_qs(urlparse(body["url"]).query)["token"][0]
    assert decode_portal_token(token, SECRET) == ("t_demo", PHONE)

    hi = client.get("/portal/history", params={"token": token, "lang": "hi"})
    assert hi.status_code == 200 and "मेरा इतिहास" in hi.text
    assert code in hi.text and "राम" in hi.text
    en = client.get("/portal/history", params={"token": token, "lang": "en"})
    assert en.status_code == 200 and "My History" in en.text and code in en.text


def test_history_link_requires_manager_and_portal_rejects_bad_tokens(portal_settings):
    client = TestClient(app)
    staff = create_access_token("staff", "t_demo", "agent", SECRET)
    denied = client.post(
        "/v1/patients/history-link",
        headers={"Authorization": f"Bearer {staff}"},
        json={"phone": PHONE},
    )
    assert denied.status_code == 403

    assert client.get("/portal/history", params={"token": "not-a-token"}).status_code == 401
    expired = create_portal_token("t_demo", PHONE, SECRET, ttl_s=60, now=1000)
    assert client.get("/portal/history", params={"token": expired}).status_code == 401
