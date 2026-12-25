"""Handler registry and the command entry points re-exported for the CLI."""

from __future__ import annotations

from typing import Any, Dict, Type

from .admin import AdminHandler, run_admin_command
from .base import BaseHandler
from .export import ExportHandler, run_export_command
from .tickets import TicketHandler, run_ticket_command

HANDLERS: Dict[str, Type[BaseHandler]] = {
    "tickets": TicketHandler,
    "admin": AdminHandler,
    "export": ExportHandler,
}

__all__ = [
    "AdminHandler",
    "BaseHandler",
    "ExportHandler",
    "HANDLERS",
    "TicketHandler",
    "build_handlers",
    "handler_for",
    "run_admin_command",
    "run_export_command",
    "run_ticket_command",
]


def build_handlers(conn: Any, config: Dict[str, Any]) -> Dict[str, BaseHandler]:
    """Instantiate every registered handler with the shared connection."""
    return {name: cls(conn, config) for name, cls in HANDLERS.items()}


def handler_for(name: str, conn: Any, config: Dict[str, Any]) -> BaseHandler:
    """Build one handler by name, raising KeyError when it is unknown."""
    if name not in HANDLERS:
        raise KeyError(f"unknown handler: {name}")
    return HANDLERS[name](conn, config)
