"""Order data model."""

from .util import format_money


class BaseEntity:
    """Shared identity behaviour for model objects."""

    def label(self) -> str:
        return self.__class__.__name__


class Order(BaseEntity):
    """A priced line item."""

    def __init__(self, sku: str, quantity: int, unit_cents: int) -> None:
        self.sku = sku
        self.quantity = quantity
        self.unit_cents = unit_cents

    def subtotal_cents(self) -> int:
        return self.quantity * self.unit_cents

    def total(self) -> str:
        return format_money(self.subtotal_cents())
