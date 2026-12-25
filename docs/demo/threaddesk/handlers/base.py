"""Shared request lifecycle for every threaddesk handler."""

from __future__ import annotations

from typing import Any, Dict

from db import write_audit


class HandlerError(Exception):
    """Raised when a handler rejects a request."""


class BaseHandler:
    """Template for handler subclasses: validate, run, audit.

    Subclasses override :meth:`run` and usually add their own helpers. The
    public entry point is always :meth:`handle`.
    """

    name = "base"

    def __init__(self, conn: Any, config: Dict[str, Any]) -> None:
        self.conn = conn
        self.config = config

    def handle(self, action: str, payload: Dict[str, Any], actor: str) -> Dict[str, Any]:
        """Validate the payload, run the action and wrap the result."""
        self.validate(action, payload)
        result = self.run(action, payload, actor)
        self.audit(action, actor)
        return {"handler": self.name, "ok": True, "result": result}

    def validate(self, action: str, payload: Dict[str, Any]) -> None:
        """Reject requests that are missing an action or a mapping payload."""
        if not action:
            raise HandlerError("action is required")
        if not isinstance(payload, dict):
            raise HandlerError("payload must be an object")

    def run(self, action: str, payload: Dict[str, Any], actor: str) -> Any:
        """Execute one action; subclasses must override this method."""
        raise NotImplementedError(f"{self.name} does not implement {action}")

    def audit(self, action: str, actor: str) -> None:
        """Record that this handler served ``action`` for ``actor``."""
        write_audit(self.conn, f"{self.name}.{action}", actor)
