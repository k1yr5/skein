"""Shared exception types."""

from __future__ import annotations


class SkeinError(Exception):
    """Base error for user-facing failures."""


class QueryError(SkeinError):
    """A query could not be answered (missing symbol, ambiguous name, ...)."""
