"""Administrative handler: token issuing, listing and purging closed tickets."""

from __future__ import annotations

from typing import Any, Dict, Iterable

from auth import AuthError, issue_token, list_roles, require_role
from db import list_tickets, purge_closed, recent_audit

from .base import BaseHandler, HandlerError


class AdminHandler(BaseHandler):
    """Handles ``issue``, ``purge``, ``list`` and ``audit`` admin actions."""

    name = "admin"

    def run(self, action: str, payload: Dict[str, Any], actor: str) -> Any:
        """Dispatch an admin action by name."""
        if action == "issue":
            return self.issue(payload)
        if action == "purge":
            return self.purge(payload, actor)
        if action == "list":
            self.authorize(payload.get("token", ""), ("admin",))
            return list_tickets(self.conn, payload.get("status"))
        if action == "audit":
            self.authorize(payload.get("token", ""), ("admin",))
            return recent_audit(self.conn, int(payload.get("limit", 20)))
        raise HandlerError(f"unknown admin action: {action}")

    def authorize(self, token: str, roles: Iterable[str]) -> Dict[str, Any]:
        """Require a valid token with one of ``roles``, or raise HandlerError."""
        try:
            return require_role(token, roles)
        except AuthError as exc:
            raise HandlerError(str(exc)) from exc

    def issue(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Issue a new token after checking that the caller is an admin."""
        claims = self.authorize(payload.get("token", ""), ("admin",))
        role = str(payload.get("role", "agent"))
        if role not in list_roles():
            raise HandlerError(f"unknown role: {role}")
        token = issue_token(str(payload.get("user", "")), role)
        return {"token": token, "issued_by": claims.get("sub")}

    def purge(self, payload: Dict[str, Any], actor: str) -> Dict[str, Any]:
        """Delete all closed tickets; only admins may call this."""
        self.authorize(payload.get("token", ""), ("admin",))
        removed = purge_closed(self.conn, actor)
        return {"purged": removed}


def run_admin_command(
    conn: Any, config: Dict[str, Any], action: str, payload: Dict[str, Any], actor: str
) -> Dict[str, Any]:
    """CLI entry point: build an AdminHandler and run one admin action."""
    handler = AdminHandler(conn, config)
    if action == "issue":
        result = handler.issue(payload)
    elif action == "purge":
        result = handler.purge(payload, actor)
    elif action in ("list", "audit"):
        handler.authorize(payload.get("token", ""), ("admin",))
        if action == "list":
            result = list_tickets(conn, payload.get("status"))
        else:
            result = recent_audit(conn, int(payload.get("limit", 20)))
    else:
        raise HandlerError(f"unknown admin action: {action}")
    return {"handler": handler.name, "ok": True, "result": result}
