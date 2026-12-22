"""HMAC-SHA256 approval token helpers enforcing Human-in-the-Loop write guards.

Tokens bind together:
- thread_id (LangGraph checkpoint thread)
- device_id (target equipment ID)
- action_type (e.g. "create_maintenance_order")
- canonical SHA-256 hash of action parameters (so tampered params are rejected)
- issued-at and expiry timestamps (Unix epoch seconds)
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from backend.app.core.config import get_settings


def canonical_params_hash(params: dict[str, Any]) -> str:
    """Return a stable SHA-256 hex digest for JSON-serializable parameters."""
    serialized = json.dumps(
        params,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def _resolve_secret(secret: str | None) -> bytes:
    value = secret if secret is not None else get_settings().approval_token_secret
    return value.encode("utf-8")


def create_approval_token(
    thread_id: str,
    device_id: str,
    action_type: str,
    params: dict[str, Any],
    secret: str | None = None,
    ttl_seconds: int | None = None,
) -> str:
    """Create a signed, expiring approval token for a specific write operation."""
    now = int(time.time())
    ttl = ttl_seconds if ttl_seconds is not None else get_settings().approval_token_ttl_seconds
    payload = {
        "tid": thread_id,
        "did": device_id,
        "act": action_type,
        "ph": canonical_params_hash(params),
        "iat": now,
        "exp": now + int(ttl),
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    sig = hmac.new(_resolve_secret(secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_approval_token(
    token: str,
    thread_id: str,
    device_id: str,
    action_type: str,
    params: dict[str, Any],
    secret: str | None = None,
) -> tuple[bool, str]:
    """Verify signature, expiration, and exact binding of an approval token.

    Returns:
        (is_valid, reason_message)
    """
    if not token or not isinstance(token, str) or "." not in token:
        return False, "Missing or malformed approval token."

    parts = token.split(".")
    if len(parts) != 2:
        return False, "Malformed approval token structure."

    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        _resolve_secret(secret), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception:
        return False, "Invalid approval token signature encoding."

    if not hmac.compare_digest(expected_sig, actual_sig):
        return False, "Invalid approval token signature."

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return False, "Invalid approval token payload."

    now = int(time.time())
    exp = payload.get("exp")
    if not isinstance(exp, int) or now > exp:
        return False, "Approval token has expired."

    if payload.get("tid") != thread_id:
        return False, "Approval token thread_id mismatch."
    if payload.get("did") != device_id:
        return False, "Approval token device_id mismatch."
    if payload.get("act") != action_type:
        return False, "Approval token action_type mismatch."

    expected_hash = canonical_params_hash(params)
    if not hmac.compare_digest(str(payload.get("ph", "")), expected_hash):
        return False, "Approval token parameters do not match approved payload."

    return True, "ok"
