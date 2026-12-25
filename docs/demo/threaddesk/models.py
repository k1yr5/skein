"""Domain objects for threaddesk."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Ticket:
    """A support ticket as stored in the ``tickets`` table."""

    title: str
    status: str = "open"
    owner: str = ""
    tags: List[str] = field(default_factory=list)

    def summary(self) -> str:
        """Return a one-line human readable description of the ticket."""
        who = self.owner or "unassigned"
        return f"[{self.status}] {self.title} ({who})"

    def to_row(self) -> Dict[str, Any]:
        """Return the columns needed for an ``INSERT INTO tickets``."""
        return {"title": self.title, "status": self.status, "owner": self.owner}

    def with_status(self, status: str) -> "Ticket":
        """Return a copy of this ticket with a new status."""
        return Ticket(title=self.title, status=status, owner=self.owner, tags=list(self.tags))


@dataclass
class AuditEvent:
    """One row of the ``audit`` table."""

    action: str
    actor: str
    at: int = 0

    def describe(self) -> str:
        """Return a compact ``actor action`` label."""
        return f"{self.actor}:{self.action}"
