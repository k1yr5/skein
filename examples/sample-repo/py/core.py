"""Order validation and pricing pipeline."""

from .models import Order
from .util import normalize_sku, traced


class ValidationError(Exception):
    """Raised when an order payload cannot be priced."""


@traced
def validate_order(raw_sku: str, quantity: int, unit_cents: int) -> Order:
    sku = normalize_sku(raw_sku)
    if not sku:
        raise ValidationError("sku is required")
    if quantity <= 0:
        raise ValidationError("quantity must be positive")
    return Order(sku, quantity, unit_cents)


@traced
def price_order(raw_sku: str, quantity: int, unit_cents: int) -> str:
    order = validate_order(raw_sku, quantity, unit_cents)
    return order.total()
