"""Issue a tenant-scoped staff API token (HS256 JWT signed with JWT_SECRET).

Usage:
  python -m src.app.issue_jwt --tenant t_demo --role admin --subject staff@clinic

Roles: agent | manager | admin (platform admin uses ADMIN_API_TOKEN directly).
The secret is read from `.env` / the environment via `config.settings`.
"""

import argparse
import sys
from datetime import datetime

from .config import settings
from .core.security import Role, TokenError, create_access_token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Issue a ClinicAI staff API token")
    parser.add_argument("--tenant", required=True, help="Tenant ID, e.g. t_demo")
    parser.add_argument(
        "--role",
        required=True,
        choices=[Role.AGENT.value, Role.MANAGER.value, Role.ADMIN.value],
        help="Staff role (platform admin uses ADMIN_API_TOKEN)",
    )
    parser.add_argument("--subject", default="staff", help="Staff identifier / email")
    parser.add_argument(
        "--ttl",
        type=int,
        default=8 * 3600,
        help="Token lifetime in seconds (default: 8h shift)",
    )
    args = parser.parse_args(argv)

    secret = settings.jwt_secret
    if not secret:
        parser.error("JWT_SECRET is not set (copy .env.example to .env and fill it in)")
    try:
        token = create_access_token(
            subject=args.subject,
            tenant_id=args.tenant,
            role=args.role,
            secret=secret,
            ttl_s=args.ttl,
        )
    except TokenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    expires = datetime.fromtimestamp(datetime.now().timestamp() + args.ttl).isoformat(
        timespec="minutes"
    )
    print(token)
    print(
        f"# tenant={args.tenant} role={args.role} subject={args.subject} expires={expires}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
