"""Amounts as I'd say them in the kitchen: "250 ml", "2 eggs", "1½ tsp", "1 scoop".

Display only. The planner, limits, prices and shopping sums all stay in grams; the API sends this
text next to the grams it already sends, so the pages never convert anything themselves and the
prep notes use the same words. Decision: docs/decisions/0027-units-and-panels.md
"""

from app.config import DISPLAY_UNITS, SHOP_UNITS

# Counted units that take an "s" for more than one; ml, tsp and tbsp don't.
_PLURAL = {"egg", "scoop", "clove"}
_HALF = "½"


def _weight(grams: float, unit: str) -> str:
    """g below 1000, then kg (or ml, then L) with up to two decimals: "3.35 L"."""
    big = {"g": "kg", "ml": "L"}[unit]
    if grams >= 1000:
        return f"{round(grams / 1000, 2):g} {big}"
    return f"{round(grams)} {unit}"


def _spoons(n: float) -> str:
    """Nearest half spoon, at least half: 0.5 -> "½", 1.5 -> "1½"."""
    halves = max(1, round(n * 2))
    whole, half = divmod(halves, 2)
    return f"{whole or ''}{_HALF if half else ''}"


def format_amount(grams: float, unit: str, unit_g: float) -> str:
    """Grams in one unit. Counts round to whole ones, at least 1, since you can't use 0 eggs.

    Edge case: an amount of 0 g (an ingredient listed but not used) shows as "0 g" whatever the
    unit, rather than "1 egg".
    """
    if grams <= 0:
        return "0 g"
    if unit in ("g", "ml"):
        return _weight(grams / unit_g, unit)
    n = grams / unit_g
    if unit in ("tsp", "tbsp"):
        return f"{_spoons(n)} {unit}"
    count = max(1, round(n))
    return f"{count} {unit}{'s' if count > 1 and unit in _PLURAL else ''}"


def amount(name: str, grams: float) -> str:
    """How much of a food goes in a meal."""
    unit, unit_g = DISPLAY_UNITS.get(name, ("g", 1.0))
    return format_amount(grams, unit, unit_g)


def shop_amount(name: str, grams: float) -> str:
    """How much of a food to buy."""
    unit, unit_g = SHOP_UNITS.get(name, ("g", 1.0))
    return format_amount(grams, unit, unit_g)
