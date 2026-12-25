"""CSV export handler for tickets and the audit log."""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, Iterable, List

from db import list_tickets, recent_audit

from .base import BaseHandler, HandlerError


class ExportHandler(BaseHandler):
    """Renders tickets or audit rows as CSV text."""

    name = "export"

    def run(self, action: str, payload: Dict[str, Any], actor: str) -> Any:
        """Dispatch an export action by name."""
        if action == "tickets":
            return self.export_tickets(payload)
        if action == "audit":
            return self.export_audit(payload)
        raise HandlerError(f"unknown export action: {action}")

    def export_tickets(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Export tickets, optionally filtered by status, as CSV."""
        rows = list_tickets(self.conn, payload.get("status"))
        text = self.to_csv(rows, ["id", "title", "status", "owner"])
        return {"format": "csv", "rows": len(rows), "text": text}

    def export_audit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Export the most recent audit rows as CSV."""
        rows = recent_audit(self.conn, int(payload.get("limit", 20)))
        text = self.to_csv(rows, ["id", "action", "actor", "at"])
        return {"format": "csv", "rows": len(rows), "text": text}

    def to_csv(self, rows: Iterable[Dict[str, Any]], columns: List[str]) -> str:
        """Serialise ``rows`` with the given columns into CSV text."""
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return buffer.getvalue()


def run_export_command(
    conn: Any, config: Dict[str, Any], action: str, payload: Dict[str, Any], actor: str
) -> Dict[str, Any]:
    """CLI entry point: build an ExportHandler and run one export action."""
    handler = ExportHandler(conn, config)
    if action == "tickets":
        result = handler.export_tickets(payload)
    elif action == "audit":
        result = handler.export_audit(payload)
    else:
        raise HandlerError(f"unknown export action: {action}")
    return {"handler": handler.name, "ok": True, "result": result}
