"""What has to be started the evening before a planned day: soaking, hanging curd, marinating.

Pure code, no LLM, no database: main.py passes a day's meals and bridges, the Plan page shows the
result the day before. The dish steps already say what is soaked; this module turns that into a
list with amounts. Decision: docs/decisions/0025-prep-swipes-and-theme.md
"""

import math
import re
from dataclasses import dataclass

from app.config import DAIRY_AND_EGG_WORDS, HOME_MADE, QUICK_SOAK, SOAK_LONG, SOAK_SHORT
from app.planner import is_bean
from app.units import amount

_SOAK = re.compile(r"\bsoak", re.IGNORECASE)
_OVERNIGHT = re.compile(r"\b(overnight|night before)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Dish:
    name: str
    steps: tuple[str, ...]
    items: tuple[tuple[str, str, int], ...]  # (food name, category, grams)


@dataclass(frozen=True)
class Task:
    title: str
    detail: str


def _short(name: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", name).lower()


def _quick(name: str) -> str | None:
    return next((note for word, note in QUICK_SOAK.items() if word in name.lower()), None)


def quick_note(dish: Dish) -> str | None:
    """A short soak done just before cooking (soya): a note on the meal, not an evening task."""
    if not any(_SOAK.search(s) for s in dish.steps):
        return None
    return next((note for name, _c, _g in dish.items if (note := _quick(name))), None)


def soaked_food(dish: Dish) -> tuple[str, int] | None:
    """The food of a dish that needs a long soak, with its grams; None if there is none.

    Approach: the steps say whether something is soaked; the food is the dish's pulse. Big beans
    count even if the steps forget to mention it. Rejected: a flag on each food, since moong
    needs soaking for a batter but not for soup, and foods I add later would need it set.
    """
    proteins = [
        (name, grams)
        for name, category, grams in dish.items
        if category == "protein"
        and not _quick(name)
        and not any(w in name.lower() for w in DAIRY_AND_EGG_WORDS)
    ]
    if beans := [p for p in proteins if is_bean(p[0])]:
        return beans[0]
    return proteins[0] if proteins and any(_SOAK.search(s) for s in dish.steps) else None


def night_before(dishes: list[Dish], bridges: list[tuple[str, int]]) -> list[Task]:
    """Everything to start the evening before, one task per food with the day's total grams."""
    soak: dict[str, list[tuple[str, int]]] = {}
    hang: dict[str, list[tuple[str, int]]] = {}
    other = []
    for dish in dishes:
        if found := soaked_food(dish):
            soak.setdefault(found[0], []).append((dish.name, found[1]))
        for name, _category, grams in dish.items:
            if name in HOME_MADE:
                hang.setdefault(name, []).append((dish.name, grams))
        # Anything else the steps want done overnight, such as a marinade: show the step itself.
        other += [
            Task(step, f"For {dish.name}")
            for step in dish.steps
            if _OVERNIGHT.search(step) and not _SOAK.search(step)
        ]
    for name, grams in bridges:
        if name in HOME_MADE:
            hang.setdefault(name, []).append(("your top up", grams))

    tasks = []
    for name, uses in soak.items():
        how = SOAK_LONG if is_bean(name) else SOAK_SHORT
        tasks.append(
            Task(
                f"Soak {amount(name, sum(g for _d, g in uses))} {_short(name)}",
                f"{how}. For {', '.join(d for d, _g in uses)}",
            )
        )
    for name, uses in hang.items():
        grams = sum(g for _d, g in uses)
        bought, ratio = HOME_MADE[name]
        milk = math.ceil(grams * ratio / 50) * 50
        tasks.append(
            Task(
                f"Hang curd to get {amount(name, grams)}",
                f"Use about {amount(bought, milk)} {_short(bought)}, already set as curd. "
                f"For {', '.join(d for d, _g in uses)}",
            )
        )
    return tasks + other
