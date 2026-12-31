"""API authentication, role checks and tenant resolution.

Local development without any configured auth secret stays open (so the demo
dashboard and test suite work out of the box). As soon as `ADMIN_API_TOKEN` or
`JWT_SECRET` is set — or `APP_ENV=production` — every `/v1` endpoint requires a
bearer token, and tenant-bound tokens can only touch their own tenant.
"""

import hmac

from fastapi import Depends, HTTPException, Request

from ..config import settings
from ..core.security import Principal, Role, TokenError, decode_access_token

DEV_PRINCIPAL = Principal(subject="local-dev", role=Role.PLATFORM_ADMIN, tenant_id=None)


def _unauthorized(detail: str = "Authentication required") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = value.strip()
    return token or None


def authenticate_token(token: str | None) -> Principal:
    """Resolve a raw bearer token to a `Principal` or raise 401/503."""
    if settings.production and not settings.auth_configured:
        raise HTTPException(503, "Authentication is not configured")
    if not settings.auth_required:
        return DEV_PRINCIPAL
    if not token:
        raise _unauthorized()
    if settings.admin_api_token and hmac.compare_digest(token, settings.admin_api_token):
        return Principal(subject="admin-api-token", role=Role.PLATFORM_ADMIN, tenant_id=None)
    if settings.jwt_secret:
        try:
            return decode_access_token(token, settings.jwt_secret)
        except TokenError:
            pass
    raise _unauthorized("Invalid or expired token")


def get_principal(request: Request) -> Principal:
    token = _bearer_token(request.headers.get("Authorization"))
    return authenticate_token(token)


def require_role(minimum: Role):
    """FastAPI dependency factory: authenticate and enforce the minimum role."""

    def _dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has_role(minimum):
            raise HTTPException(403, "Insufficient role for this operation")
        return principal

    return _dependency


require_agent = require_role(Role.AGENT)
require_manager = require_role(Role.MANAGER)
require_admin = require_role(Role.ADMIN)


def resolve_tenant(principal: Principal, tenant_id: str | None) -> str:
    """Return the effective tenant for a request, enforcing tenant isolation.

    - Platform admin (and local dev) may target any tenant; defaults to `t_demo`.
    - Tenant-bound tokens always resolve to their own tenant; naming a different
      tenant is a 403 (does not reveal whether that tenant exists).
    """
    if principal.cross_tenant:
        return tenant_id or "t_demo"
    if not principal.tenant_id:
        raise HTTPException(403, "Tenant context required")
    if tenant_id and tenant_id != principal.tenant_id:
        raise HTTPException(403, "Tenant access denied")
    return principal.tenant_id


def authenticate_ws_token(token: str | None) -> Principal | None:
    """WebSocket auth: returns None when the connection must be rejected."""
    if not settings.auth_required:
        return DEV_PRINCIPAL
    if not settings.auth_configured or not token:
        return None
    try:
        return authenticate_token(token)
    except HTTPException:
        return None
