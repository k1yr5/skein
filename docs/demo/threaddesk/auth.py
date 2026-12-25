"""Signed-token authentication and role checks for threaddesk.

Tokens are ``base64url(json).hex`` strings signed with HMAC-SHA256. The demo
secret is intentionally public: this module exists to give the graph real
call and import edges, not to secure a production service.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Iterable, Optional

SECRET = b"threaddesk-demo-secret"
TOKEN_TTL_SECONDS = 3600
ROLES = ("reader", "agent", "admin")


class AuthError(Exception):
    """Raised when a token is missing, malformed, expired or lacks a role."""


def _sign(body: bytes) -> str:
    """Return the hex HMAC-SHA256 signature for a token body."""
    return hmac.new(SECRET, body, hashlib.sha256).hexdigest()


def issue_token(user: str, role: str = "agent", ttl: int = TOKEN_TTL_SECONDS) -> str:
    """Create a signed token for ``user`` with ``role``, valid for ``ttl`` seconds."""
    if role not in ROLES:
        raise AuthError(f"unknown role: {role}")
    if not user:
        raise AuthError("user is required")
    payload = {"sub": user, "role": role, "exp": int(time.time()) + int(ttl)}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return body + "." + _sign(body.encode("ascii"))


def _decode_body(body: str) -> Dict[str, Any]:
    """Decode the base64url JSON body of a token."""
    padding = "=" * (-len(body) % 4)
    try:
        raw = base64.urlsafe_b64decode(body + padding)
        claims = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AuthError("malformed token body") from exc
    if not isinstance(claims, dict):
        raise AuthError("token body must be an object")
    return claims


def verify_token(token: str) -> Dict[str, Any]:
    """Validate signature and expiry of ``token`` and return its claims."""
    if not token or "." not in token:
        raise AuthError("malformed token")
    body, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(body.encode("ascii"))):
        raise AuthError("bad signature")
    claims = _decode_body(body)
    if int(claims.get("exp", 0)) < int(time.time()):
        raise AuthError("token expired")
    return claims


def require_role(token: str, allowed: Iterable[str]) -> Dict[str, Any]:
    """Verify ``token`` and require its role to be one of ``allowed``."""
    claims = verify_token(token)
    role = claims.get("role")
    if role not in set(allowed):
        raise AuthError(f"role {role!r} is not allowed here")
    return claims


def current_user(token: str) -> str:
    """Return the subject of a valid token, or ``"anonymous"`` when it is absent."""
    if not token:
        return "anonymous"
    claims = verify_token(token)
    return str(claims.get("sub") or "anonymous")


def has_role(claims: Optional[Dict[str, Any]], role: str) -> bool:
    """Return True when ``claims`` exist and carry ``role``."""
    return bool(claims) and claims.get("role") == role


def list_roles() -> list:
    """Return every role name that :func:`issue_token` accepts."""
    return list(ROLES)
