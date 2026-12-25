"""Formatting and tracing helpers."""

import re


def traced(fn):
    """A tiny pass-through decorator used to demonstrate references."""

    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)

    return wrapper


def normalize_sku(raw: str) -> str:
    """Uppercase a SKU and collapse punctuation into single dashes."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", raw.strip().upper())
    return cleaned.strip("-")


def format_money(cents: int) -> str:
    """Format integer cents as a dollar string."""
    return f"${cents / 100:.2f}"
