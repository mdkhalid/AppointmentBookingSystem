"""Tenant auth, RBAC and tenant-isolation tests (no live providers)."""

import base64
import hashlib
import hmac
import json
from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.app import main
from src.app.config import settings
from src.app.core.availability import clinic_tz
from src.app.core.memory_repository import InMemoryRepository
from src.app.core.models import CallRecord, Tenant
from src.app.core.security import (
    Principal,
    Role,
    TokenError,
    create_access_token,
    decode_access_token,
)

SECRET = "test_jwt_secret_123"
ADMIN_TOKEN = "test_admin_token_456"
PHONE = "+919876543210"


def _token(tenant_id: str = "t_demo", role: str = "admin", subject: str = "staff@clinic"):
    return create_access_token(subject, tenant_id, role, SECRET, ttl_s=3600)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _forge(payload: dict, secret: str = SECRET) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64(json.dumps(header, separators=(",", ":")).encode())
    p = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
    return f"{h}.{p}.{_b64(signature)}"


@pytest.fixture
def auth_settings(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", SECRET)
    monkeypatch.setattr(settings, "admin_api_token", ADMIN_TOKEN)
    monkeypatch.setattr(settings, "app_env", "development")


@pytest.fixture
def second_tenant():
    tenant = Tenant(id="t_other", name="Other Clinic", phone_number="+912240000002")
    main.repo.tenants[tenant.id] = tenant
    try:
        yield tenant
    finally:
        main.repo.tenants.pop(tenant.id, None)


@pytest.fixture
def client():
    return TestClient(main.app)


def test_token_roundtrip_and_role_hierarchy():
    token = create_access_token("staff@clinic", "t_demo", "manager", SECRET, ttl_s=60, now=1_000)
    principal = decode_access_token(token, SECRET, now=1_001)
    assert principal == Principal(subject="staff@clinic", role=Role.MANAGER, tenant_id="t_demo")
    assert principal.has_role(Role.AGENT)
    assert principal.has_role(Role.MANAGER)
    assert not principal.has_role(Role.ADMIN)
    assert not principal.cross_tenant


def test_token_rejects_tampering_wrong_secret_expiry_and_platform_role():
    token = create_access_token("staff", "t_demo", "agent", SECRET, ttl_s=60, now=1_000)
    header, payload, signature = token.split(".")

    with pytest.raises(TokenError):
        decode_access_token(f"{header}.{payload}.{signature[:-2]}AA", SECRET, now=1_001)
    with pytest.raises(TokenError):
        decode_access_token(token, "wrong-secret", now=1_001)
    with pytest.raises(TokenError):
        decode_access_token(token, SECRET, now=1_061)
    with pytest.raises(TokenError):
        decode_access_token("not-a-jwt", SECRET, now=1_001)

    forged = _forge(
        {
            "sub": "attacker",
            "tenant_id": "t_demo",
            "role": "platform_admin",
            "iat": 1_000,
            "exp": 1_060,
        }
    )
    with pytest.raises(TokenError):
        decode_access_token(forged, SECRET, now=1_001)

    with pytest.raises(TokenError):
        create_access_token("staff", "t_demo", "platform_admin", SECRET)
    with pytest.raises(TokenError):
        create_access_token("staff", "t_demo", "admin", "")


def test_auth_required_once_jwt_secret_is_set(monkeypatch, client, second_tenant):
    monkeypatch.setattr(settings, "jwt_secret", SECRET)
    monkeypatch.setattr(settings, "admin_api_token", "")
    monkeypatch.setattr(settings, "app_env", "development")

    r = client.get("/v1/availability")
    assert r.status_code == 401 and r.headers.get("WWW-Authenticate") == "Bearer"
    assert client.get("/v1/availability", headers=_headers("garbage")).status_code == 401

    # Tenant token resolves its own tenant when tenant_id is omitted.
    r = client.get("/v1/availability", headers=_headers(_token()))
    assert r.status_code == 200 and r.json()["tenant_id"] == "t_demo"

    # ...and cannot reach another tenant explicitly.
    r = client.get("/v1/availability", params={"tenant_id": "t_other"}, headers=_headers(_token()))
    assert r.status_code == 403

    # Health stays public and reports that auth is active.
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["auth_required"] is True


def test_role_enforcement_for_agent_manager_and_admin(auth_settings, client):
    agent = _headers(_token(role="agent"))
    manager = _headers(_token(role="manager"))
    admin = _headers(_token(role="admin"))

    assert client.get("/v1/appointments", headers=agent).status_code == 200
    assert client.get("/v1/availability", headers=agent).status_code == 200
    assert client.get("/v1/analytics/overview", headers=agent).status_code == 403
    assert client.get("/v1/patients", params={"phone": PHONE}, headers=agent).status_code == 403
    assert (
        client.patch(
            "/v1/tenants/t_demo/config", json={"agent_name": "X"}, headers=agent
        ).status_code
        == 403
    )
    assert client.post("/v1/tenants/t_demo/reminders/run", headers=agent).status_code == 403

    assert client.get("/v1/analytics/overview", headers=manager).status_code == 200
    assert client.get("/v1/patients", params={"phone": PHONE}, headers=manager).status_code == 200
    assert (
        client.patch(
            "/v1/tenants/t_demo/config", json={"agent_name": "X"}, headers=manager
        ).status_code
        == 403
    )

    r = client.patch("/v1/tenants/t_demo/config", json={"agent_name": "AuthTest"}, headers=admin)
    assert r.status_code == 200 and r.json()["agent_name"] == "AuthTest"
    client.patch("/v1/tenants/t_demo/config", json={"agent_name": "Sahayika"}, headers=admin)
    assert client.post("/v1/tenants/t_demo/reminders/run", headers=admin).status_code == 200


def test_tenant_token_sees_only_own_tenant_while_admin_sees_all(
    auth_settings, client, second_tenant
):
    tenant_admin = _headers(_token(role="admin"))
    platform_admin = _headers(ADMIN_TOKEN)

    own = client.get("/v1/tenants", headers=tenant_admin)
    assert own.status_code == 200
    assert [t["id"] for t in own.json()] == ["t_demo"]

    everything = client.get("/v1/tenants", headers=platform_admin)
    assert everything.status_code == 200
    assert {t["id"] for t in everything.json()} >= {"t_demo", "t_other"}

    assert (
        client.get(
            "/v1/availability", params={"tenant_id": "t_other"}, headers=platform_admin
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/v1/availability", params={"tenant_id": "t_other"}, headers=tenant_admin
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/v1/tenants/t_other/config", json={"agent_name": "Hijack"}, headers=tenant_admin
        ).status_code
        == 403
    )


def test_cross_tenant_call_mutations_are_hidden(auth_settings, client, second_tenant):
    main.repo.add_call(CallRecord(id="ca_other_1", tenant_id="t_other", from_number=PHONE))
    try:
        tenant_token = _headers(_token(role="agent"))
        r = client.post("/v1/calls/ca_other_1/confirm", json={"digits": "1"}, headers=tenant_token)
        assert r.status_code == 404
        r = client.post(
            "/v1/calls/ca_other_1/handoff", json={"reason": "explicit"}, headers=tenant_token
        )
        assert r.status_code == 404
        assert main.repo.get_call("ca_other_1").outcome == ""

        # The platform admin token can operate on any tenant's call.
        r = client.post(
            "/v1/calls/ca_other_1/confirm", json={"digits": "1"}, headers=_headers(ADMIN_TOKEN)
        )
        assert r.status_code == 200 and r.json()["outcome"] == "confirmed"
    finally:
        main.repo.calls.pop("ca_other_1", None)


def test_booking_body_cannot_target_another_tenant(auth_settings, client, second_tenant):
    tz = clinic_tz("Asia/Kolkata")
    day = date.today() + timedelta(days=1)
    starts_at = datetime.combine(day, time(10, 0), tzinfo=tz).isoformat()
    r = client.post(
        "/v1/appointments",
        headers=_headers(_token(role="agent")),
        json={
            "tenant_id": "t_other",
            "doctor_id": "d_sharma",
            "starts_at": starts_at,
            "patient_name": "Cross Tenant",
            "patient_phone": PHONE,
        },
    )
    assert r.status_code == 403

    r = client.post(
        "/v1/calls",
        headers=_headers(_token(role="agent")),
        json={"tenant_id": "t_other", "call_id": "ca_cross", "from_number": PHONE},
    )
    assert r.status_code == 403
    assert main.repo.get_call("ca_cross") is None


def test_production_without_auth_secrets_refuses_protected_calls(monkeypatch, client):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "jwt_secret", "")
    monkeypatch.setattr(settings, "admin_api_token", "")

    r = client.get("/v1/availability")
    assert r.status_code == 503
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["auth_required"] is True


def test_websocket_requires_token_when_auth_enabled(monkeypatch, auth_settings):
    ws_client = TestClient(main.app)
    token = _token(role="agent")

    with pytest.raises(WebSocketDisconnect):
        with ws_client.websocket_connect("/ws/call/ca_ws_noauth") as ws:
            ws.send_bytes(b"audio-chunk")

    with ws_client.websocket_connect(f"/ws/call/ca_ws_ok?token={token}") as ws:
        ws.send_bytes(b"audio-chunk")
        data = ws.receive_json()
    assert "reply" in data


def test_idempotency_keys_are_scoped_per_tenant():
    repo = InMemoryRepository()
    repo.set_idempotency("t_a", "same-key", {"appointment_id": "ap_a"})
    assert repo.get_idempotency("t_a", "same-key") == {"appointment_id": "ap_a"}
    assert repo.get_idempotency("t_b", "same-key") is None
    repo.set_idempotency("t_b", "same-key", {"appointment_id": "ap_b"})
    assert repo.get_idempotency("t_b", "same-key") == {"appointment_id": "ap_b"}


def test_issue_jwt_cli(monkeypatch, capsys):
    from src.app import issue_jwt

    monkeypatch.setattr(settings, "jwt_secret", SECRET)
    assert issue_jwt.main(["--tenant", "t_demo", "--role", "manager", "--subject", "me"]) == 0
    token = capsys.readouterr().out.strip()
    principal = decode_access_token(token, SECRET)
    assert principal.tenant_id == "t_demo"
    assert principal.role is Role.MANAGER and principal.subject == "me"

    monkeypatch.setattr(settings, "jwt_secret", "")
    with pytest.raises(SystemExit):
        issue_jwt.main(["--tenant", "t_demo", "--role", "agent"])
