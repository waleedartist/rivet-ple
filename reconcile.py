"""Reusable quantity and bond checks. Decimal strings in, decimal values out."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from estimate import amount


def ceil_step(value, step=1):
    value, step = amount(value), amount(step)
    if not step:
        raise ValueError("Expected positive rounding increment")
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def extension(quantity, rate):
    return (amount(quantity) * amount(rate)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def grade_run(upstream, downstream, percent):
    fall = amount(upstream) - amount(downstream)
    slope = amount(percent)
    if min(fall, slope) <= 0:
        raise ValueError("Positive fall and percent slope required")
    return fall * 100 / slope


def depth_takeoff(structures, included):
    """Each rim is measured to its own controlling invert. No shared depth credit."""
    details = {}
    for key, rim, invert in structures:
        if key in details:
            raise ValueError("Duplicate structure")
        depth = amount(rim) - amount(invert)
        if depth <= 0:
            raise ValueError("Invert must be below rim")
        details[key] = (depth, max(Decimal(0), depth - amount(included)))
    if not details:
        raise ValueError("Empty structure schedule")
    return details


def reconcile(lines, original_section, original_construction, fixed, increment):
    """Replace one section while retaining all unrelated costs and fixed allowances."""
    original, construction = amount(original_section), amount(original_construction)
    if not lines or construction < original:
        raise ValueError("Invalid subtotal or empty ledger")
    old, new, delta, seen = Decimal(0), Decimal(0), Decimal(0), set()
    for key, previous, revised in lines:
        if key in seen or not key:
            raise ValueError("A unique line ID is required")
        seen.add(key)
        before, after = amount(previous), amount(revised)
        old += before
        new += after
        delta += after - before
    if old != original or original + delta != new:
        raise ValueError("Section ledger does not reconcile")
    allowances = sum(map(amount, fixed), Decimal(0))
    total = construction - original + new + allowances
    return dict(original=old, revised=new, change=delta, construction=construction+delta,
                fixed=allowances, unrounded=total, bond=ceil_step(total, increment))
