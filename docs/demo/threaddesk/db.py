"""SQLite persistence helpers for threaddesk.

All writes funnel through :func:`run_sql` so every mutation is committed and
audited in one place.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    owner TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    at INTEGER NOT NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    """Open the SQLite database at ``path`` and make sure the schema exists."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def run_sql(conn: sqlite3.Connection, sql: str, params: Tuple[Any, ...] = ()) -> sqlite3.Cursor:
    """Run one writing statement, commit it and return the cursor."""
    cursor = conn.execute(sql, params)
    conn.commit()
    return cursor


def write_audit(conn: sqlite3.Connection, action: str, actor: str) -> None:
    """Append an audit row recording that ``actor`` performed ``action``."""
    run_sql(
        conn,
        "INSERT INTO audit(action, actor, at) VALUES (?, ?, ?)",
        (action, actor, int(time.time())),
    )


def insert_ticket(conn: sqlite3.Connection, ticket: Dict[str, Any], actor: str = "system") -> int:
    """Insert a ticket, record an audit entry and return the new ticket id."""
    cursor = run_sql(
        conn,
        "INSERT INTO tickets(title, status, owner) VALUES (?, ?, ?)",
        (str(ticket.get("title", "")), str(ticket.get("status", "open")), str(ticket.get("owner", ""))),
    )
    write_audit(conn, "ticket.created", actor)
    return int(cursor.lastrowid)


def update_status(conn: sqlite3.Connection, ticket_id: int, status: str, actor: str) -> None:
    """Change the status of one ticket and record the change in the audit log."""
    run_sql(conn, "UPDATE tickets SET status = ? WHERE id = ?", (status, int(ticket_id)))
    write_audit(conn, f"ticket.{status}", actor)


def purge_closed(conn: sqlite3.Connection, actor: str) -> int:
    """Delete every closed ticket and return how many rows were removed."""
    cursor = run_sql(conn, "DELETE FROM tickets WHERE status = ?", ("closed",))
    write_audit(conn, "tickets.purged", actor)
    return int(cursor.rowcount)


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    """Convert one SQLite row into a plain dictionary."""
    return {
        "id": row["id"],
        "title": row["title"],
        "status": row["status"],
        "owner": row["owner"],
    }


def fetch_ticket(conn: sqlite3.Connection, ticket_id: int) -> Optional[Dict[str, Any]]:
    """Return one ticket as a dict, or ``None`` when it does not exist."""
    row = conn.execute(
        "SELECT id, title, status, owner FROM tickets WHERE id = ?", (int(ticket_id),)
    ).fetchone()
    if row is None:
        return None
    return _row_to_dict(row)


def list_tickets(conn: sqlite3.Connection, status: Optional[str] = None) -> List[Dict[str, Any]]:
    """List tickets, optionally filtered by ``status``, newest first."""
    if status:
        rows = conn.execute(
            "SELECT id, title, status, owner FROM tickets WHERE status = ? ORDER BY id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, title, status, owner FROM tickets ORDER BY id DESC"
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def recent_audit(conn: sqlite3.Connection, limit: int = 20) -> List[Dict[str, Any]]:
    """Return the most recent audit rows, newest first."""
    rows = conn.execute(
        "SELECT id, action, actor, at FROM audit ORDER BY id DESC LIMIT ?", (int(limit),)
    ).fetchall()
    return [
        {"id": row["id"], "action": row["action"], "actor": row["actor"], "at": row["at"]}
        for row in rows
    ]
