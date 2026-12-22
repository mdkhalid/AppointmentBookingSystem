"""Webhook signature verification (vendor-agnostic HMAC-SHA256).

Supports `t=<unix_ts>,v1=<hex>` (Twilio-style) and plain hex signatures.
Secret is loaded from .env (WEBHOOK_SIGNING_SECRET); never logged.
"""
import hashlib
import hmac
import time


def verify_hmac_signature(payload: bytes, signature: str, secret: str,
                          tolerance_s: int = 300, now: float | None = None) -> bool:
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
