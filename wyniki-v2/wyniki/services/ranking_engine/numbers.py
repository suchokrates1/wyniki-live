"""Points without float noise. Whole values stay int so a ranking file stays readable."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse_points(value: Any) -> Decimal | None:
    """A points number with at most two decimals, or None when the value is not that."""
    if is_bool(value) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    try:
        number = Decimal(value) if isinstance(value, int) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if number < 0:
        return None
    if number != number.quantize(Decimal("0.01")):
        return None
    return number


def add_points(left: Decimal, right: Decimal) -> Decimal:
    return left + right


def emit_points(value: Decimal) -> int | float:
    """JSON-ready points: int when whole, otherwise a two-decimal float."""
    if value == value.to_integral_value():
        return int(value)
    return float(value)
