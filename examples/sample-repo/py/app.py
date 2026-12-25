"""Entry point for the sample order pipeline."""

from .core import price_order
from .reporting import build_report


def main() -> str:
    summary = build_report(" sku_42 ", 2, 1999)
    total = price_order(" sku_42 ", 2, 1999)
    return f"{summary} | total={total}"


if __name__ == "__main__":
    main()
