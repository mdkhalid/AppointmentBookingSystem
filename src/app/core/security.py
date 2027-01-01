"""Security primitives: webhook HMAC verification and API bearer tokens.

API auth is intentionally dependency-free:
- Platform admin: shared `ADMIN_API_TOKEN` from `.env` (cross-tenant).
- Clinic staff: HS256 JWT signed with `JWT_SECRET`, carrying `tenant_id` and a
  role (`agent` | `manager` | `admin`). Tokens cannot claim `platform_admin`.

Secrets are loaded from `.env` via `config.settings`; never logged.
"""

import base64
import binascii
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from enum import StrEnum


def verify_hmac_signature(
    payload: bytes, signature: str, secret: str, tolerance_s: int = 300, now: float | None = None
) -> bool:
    if not secret or not signature:
        return False
    now = now if now is not None else time.time()
    ts = None
    provided = signature.strip()

    if "," in provided:
        parts = dict(p.split("=", 1) for p in provided.split(",") if "=" in p)
        ts_raw = parts.get("t")
        provided = parts.get("v1", "")
        if not ts_raw or not provided:
            return False
        try:
            ts = int(ts_raw)
        except ValueError:
            return False
        if abs(now - ts) > tolerance_s:
            return False

    signed_payload = f"{ts}.".encode() + payload if ts is not None else payload
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided.lower())


# ---- API auth: roles, principals and HS256 tokens ----


class Role(StrEnum):
    AGENT = "agent"
    MANAGER = "manager"
    ADMIN = "admin"
    PLATFORM_ADMIN = "platform_admin"


# Clinic staff hierarchy (docs/10 §10.4). platform_admin is strictly above all
# and is ONLY issued from ADMIN_API_TOKEN, never from a JWT claim.
_ROLE_RANK = {
    Role.AGENT: 1,
    Role.MANAGER: 2,
    Role.ADMIN: 3,
    Role.PLATFORM_ADMIN: 4,
}
_JWT_ROLES = {Role.AGENT, Role.MANAGER, Role.ADMIN}


class TokenError(ValueError):
    """Raised when a bearer token is malformed, tampered with or expired."""


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role
    tenant_id: str | None = None

    @property
    def cross_tenant(self) -> bool:
        return self.role is Role.PLATFORM_ADMIN

    def has_role(self, minimum: Role | str) -> bool:
        required = Role(minimum)
        return _ROLE_RANK[self.role] >= _ROLE_RANK[required]


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(part: str) -> bytes:
    padding = "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(part + padding)


def _json_segment(segment: str) -> dict:
    try:
        data = json.loads(_b64decode(segment))
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise TokenError("Malformed token segment") from exc
    if not isinstance(data, dict):
        raise TokenError("Malformed token segment")
    return data


def create_access_token(
    subject: str,
    tenant_id: str,
    role: Role | str,
    secret: str,
    ttl_s: int = 3600,
    now: float | None = None,
) -> str:
    """Create a signed tenant-scoped JWT (HS256)."""
    if not secret:
        raise TokenError("JWT_SECRET is not configured")
    role = Role(role)
    if role not in _JWT_ROLES:
        raise TokenError("platform_admin cannot be issued as a tenant token")
    if not subject or not tenant_id:
        raise TokenError("subject and tenant_id are required")
    issued_at = int(now if now is not None else time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "tenant_id": tenant_id,
        "role": role.value,
        "iat": issued_at,
        "exp": issued_at + int(ttl_s),
    }
    header_b64 = _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64encode(signature)}"


def decode_access_token(token: str, secret: str, now: float | None = None) -> Principal:
    """Verify an HS256 JWT and return its `Principal`; raises `TokenError`."""
    if not secret or not token:
        raise TokenError("Missing token or secret")
    parts = token.split(".")
    if len(parts) != 3:
        raise TokenError("Malformed token")
    header_b64, payload_b64, signature_b64 = parts
    header = _json_segment(header_b64)
    if header.get("alg") != "HS256" or header.get("typ", "JWT") != "JWT":
        raise TokenError("Unsupported token algorithm")
    try:
        provided_signature = _b64decode(signature_b64)
    except (ValueError, binascii.Error) as exc:
        raise TokenError("Malformed token signature") from exc
    expected_signature = hmac.new(
        secret.encode("utf-8"), f"{header_b64}.{payload_b64}".encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(expected_signature, provided_signature):
        raise TokenError("Invalid token signature")

    payload = _json_segment(payload_b64)
    exp = payload.get("exp")
    current = now if now is not None else time.time()
    if not isinstance(exp, (int, float)) or exp <= current:
        raise TokenError("Token expired")
    subject = payload.get("sub")
    tenant_id = payload.get("tenant_id")
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(tenant_id, str)
        or not tenant_id
    ):
        raise TokenError("Token is missing required claims")
    try:
        role = Role(payload.get("role"))
    except ValueError as exc:
        raise TokenError("Invalid role claim") from exc
    if role not in _JWT_ROLES:
        raise TokenError("Invalid role claim")
    return Principal(subject=subject, role=role, tenant_id=tenant_id)


# ---- Patient self-service history links (doc 10 A10.3) ----
# A portal token is a short-lived, phone-scoped HS256 JWT with typ="portal".
# It is NOT an API bearer token: `decode_access_token` rejects typ != "JWT",
# and `decode_portal_token` rejects typ != "portal".


def create_portal_token(
    tenant_id: str,
    phone: str,
    secret: str,
    ttl_s: int = 900,
    now: float | None = None,
) -> str:
    """Create a signed, expiring patient-history link token (default 15 min)."""
    if not secret:
        raise TokenError("Portal link secret is not configured")
    if not tenant_id or not phone:
        raise TokenError("tenant_id and phone are required")
    issued_at = int(now if now is not None else time.time())
    header = {"alg": "HS256", "typ": "portal"}
    payload = {
        "tenant_id": tenant_id,
        "phone": phone,
        "purpose": "patient_history",
        "iat": issued_at,
        "exp": issued_at + int(ttl_s),
    }
    header_b64 = _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64encode(signature)}"


def decode_portal_token(token: str, secret: str, now: float | None = None) -> tuple[str, str]:
    """Verify a portal token and return `(tenant_id, phone)`; raises `TokenError`."""
    if not secret or not token:
        raise TokenError("Missing token or secret")
    parts = token.split(".")
    if len(parts) != 3:
        raise TokenError("Malformed token")
    header_b64, payload_b64, signature_b64 = parts
    header = _json_segment(header_b64)
    if header.get("alg") != "HS256" or header.get("typ") != "portal":
        raise TokenError("Unsupported token type")
    try:
        provided_signature = _b64decode(signature_b64)
    except (ValueError, binascii.Error) as exc:
        raise TokenError("Malformed token signature") from exc
    expected_signature = hmac.new(
        secret.encode("utf-8"), f"{header_b64}.{payload_b64}".encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(expected_signature, provided_signature):
        raise TokenError("Invalid token signature")

    payload = _json_segment(payload_b64)
    exp = payload.get("exp")
    current = now if now is not None else time.time()
    if not isinstance(exp, (int, float)) or exp <= current:
        raise TokenError("Token expired")
    if payload.get("purpose") != "patient_history":
        raise TokenError("Invalid token purpose")
    tenant_id = payload.get("tenant_id")
    phone = payload.get("phone")
    if not isinstance(tenant_id, str) or not tenant_id or not isinstance(phone, str) or not phone:
        raise TokenError("Token is missing required claims")
    return tenant_id, phone
