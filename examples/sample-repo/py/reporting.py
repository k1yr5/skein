"""Human-readable order summaries."""

from .core import price_order
from .util import format_money


def build_report(raw_sku: str, quantity: int, unit_cents: int) -> str:
    total = price_order(raw_sku, quantity, unit_cents)
    unit = format_money(unit_cents)
    return f"{quantity} x {normalize_display(raw_sku)} -> {total} (unit {unit})"


def normalize_display(raw_sku: str) -> str:
    return raw_sku.strip().upper().replace("_", "-")
