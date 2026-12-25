"""Request middleware: bearer-token extraction and lightweight timing."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Tuple

from auth import AuthError, verify_token

BEARER_PREFIX = "Bearer "


def bearer_token(headers: Dict[str, str]) -> str:
    """Return the token part of an ``Authorization: Bearer ...`` header."""
    raw = headers.get("Authorization") or headers.get("authorization") or ""
    if not raw.startswith(BEARER_PREFIX):
        raise AuthError("missing bearer token")
    return raw[len(BEARER_PREFIX):].strip()


def authenticate(headers: Dict[str, str]) -> Dict[str, Any]:
    """Extract and verify the bearer token in ``headers``, returning its claims."""
    token = bearer_token(headers)
    return verify_token(token)


def timed(label: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Tuple[Any, float]:
    """Call ``func`` and return ``(result, elapsed_milliseconds)``."""
    started = time.perf_counter()
    result = func(*args, **kwargs)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return result, round(elapsed_ms, 3)
