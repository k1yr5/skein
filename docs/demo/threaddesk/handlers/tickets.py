"""Ticket CRUD handler and the CLI entry points that drive it."""

from __future__ import annotations

from typing import Any, Dict

from db import fetch_ticket, insert_ticket, list_tickets, update_status
from models import Ticket

from .base import BaseHandler, HandlerError


class TicketHandler(BaseHandler):
    """Handles ``create``, ``mark_closed``, ``show`` and ``list`` ticket actions."""

    name = "tickets"

    def run(self, action: str, payload: Dict[str, Any], actor: str) -> Any:
        """Dispatch a ticket action by name."""
        if action == "create":
            return self.create_ticket(payload, actor)
        if action == "close":
            return self.mark_closed(payload, actor)
        if action == "show":
            return self.show_ticket(payload)
        if action == "list":
            return self.list_tickets(payload)
        raise HandlerError(f"unknown ticket action: {action}")

    def create_ticket(self, payload: Dict[str, Any], actor: str) -> Dict[str, Any]:
        """Create a ticket from the payload and return its id and summary."""
        ticket = self.build_ticket(payload)
        ticket_id = insert_ticket(self.conn, ticket.to_row(), actor)
        return {"id": ticket_id, "summary": ticket.summary()}

    def build_ticket(self, payload: Dict[str, Any]) -> Ticket:
        """Build a :class:`Ticket` from untrusted request data."""
        title = str(payload.get("title", "")).strip()
        if not title:
            raise HandlerError("title is required")
        return Ticket(title=title, owner=str(payload.get("owner", "")).strip())

    def mark_closed(self, payload: Dict[str, Any], actor: str) -> Any:
        """Close a ticket by id and return the updated row."""
        ticket_id = int(payload.get("id", 0))
        update_status(self.conn, ticket_id, "closed", actor)
        return fetch_ticket(self.conn, ticket_id)

    def show_ticket(self, payload: Dict[str, Any]) -> Any:
        """Return a single ticket, or raise when it does not exist."""
        ticket = fetch_ticket(self.conn, int(payload.get("id", 0)))
        if ticket is None:
            raise HandlerError("ticket not found")
        return ticket

    def list_tickets(self, payload: Dict[str, Any]) -> Any:
        """List tickets, optionally filtered by status."""
        return list_tickets(self.conn, payload.get("status"))


def run_ticket_command(
    conn: Any, config: Dict[str, Any], action: str, payload: Dict[str, Any], actor: str
) -> Dict[str, Any]:
    """CLI entry point: build a TicketHandler and run one ticket action."""
    handler = TicketHandler(conn, config)
    if action == "create":
        result = handler.create_ticket(payload, actor)
    elif action == "close":
        result = handler.mark_closed(payload, actor)
    elif action == "show":
        result = handler.show_ticket(payload)
    elif action == "list":
        result = handler.list_tickets(payload)
    else:
        raise HandlerError(f"unknown ticket action: {action}")
    return {"handler": handler.name, "ok": True, "result": result}
