"""Verify one linear-foot cost item against a continuous run on a US station grid."""
from decimal import Decimal, ROUND_CEILING
import re


def amount(value):
    text = str(value)
    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,6})?", text):
        raise ValueError("Expected a nonnegative decimal number without separators")
    return Decimal(text)


def station(text):
    major, offset = text.split("+")
    if not major.isdigit() or amount(offset) >= 100:
        raise ValueError("Expected 100-foot stationing, e.g. 3+25.50")
    return 100 * amount(major) + amount(offset)


def check_line(lengths, start, end, unit, price, carried):
    """Round the total once. Require exact station agreement before pricing."""
    if unit != "LF":
        raise ValueError("Expected linear feet (LF) for length and unit price")
    parts = [amount(s.strip()) for s in lengths.split(",")]
    if min(parts) <= 0:
        raise ValueError("Each reach must have positive length")
    length = sum(parts)
    span = station(end) - station(start)
    if span != length:
        raise ValueError(f"Reconcile schedule {length} LF with station span {span} LF")
    quantity = length.to_integral_value(rounding=ROUND_CEILING)
    cost = quantity * amount(price)
    return {"length_ft": str(length), "span_ft": str(span), "quantity_lf": str(quantity),
            "cost": str(cost), "difference": str(cost - amount(carried))}
