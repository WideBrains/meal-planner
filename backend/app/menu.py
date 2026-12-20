"""Menu rules and sums: re-check a stored week, day totals, and the shopping list.

Pure code, no LLM, no database. app/planner.py builds the week; this module checks the result
independently and does the sums main.py shows about a stored week. Rules checked here:
- no dish comes back within MENU_REPEAT_MIN_DAYS (the planner aims for REPEAT_DAYS);
- the same main protein source never in the same meal on consecutive days;
- no eggs on Thursdays;
- each day stays under the daily kcal cap; the week stays under the weekly budget.
Recipe numbers are the saved snapshot (decision 0008).
Decisions: docs/decisions/0012-menu-history-and-daily-limits.md,
           docs/decisions/0022-dish-book-and-bridges.md
"""

import math
from datetime import date, timedelta

from pydantic import BaseModel

from app.config import (
    BRIDGE_MEAL,
    EGG_FREE_WEEKDAY,
    HOME_MADE,
    MEAL_TAGS,
    MENU_REPEAT_MIN_DAYS,
    WEEK_DAYS,
)

# The no-repeat window the planner aims for: a dish on day d may come back from d + 14.
REPEAT_DAYS = 14
_TOL = 1e-6  # float noise when re-checking sums of recipe values

Slot = tuple[date, str]  # (date, meal_type)


class MenuRecipe(BaseModel):
    """What the planner needs to know about a saved recipe (per serving)."""

    id: int
    name: str
    meal_type: str
    kcal: float
    protein_g: float
    cost_inr: float
    main_protein: int | None = None  # ingredient id; None = no protein-category ingredient
    items: list[tuple[int, int]] = []  # (ingredient_id, grams)
    # The dish-book entry it came from: the planner saves a new recipe whenever grams change, so
    # recipe ids alone would miss a repeat (0022).
    dish_id: int | None = None


class DailyLimits(BaseModel):
    protein_min: float
    kcal_max: float


class BridgeItem(BaseModel):
    """A `bridge` role ingredient as the suggestion needs it (values per 100 g)."""

    id: int
    name: str
    kcal: float
    protein_g: float
    price_inr_per_kg: float


class MenuInfeasible(Exception):
    """No menu satisfies the hard rules. `reasons` says which rule(s) block it."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def week_start(d: date) -> date:
    """The Monday of the week to plan for `d`. Sunday isn't planned, so it means the next week."""
    return d + timedelta(days=1) if d.weekday() == 6 else d - timedelta(days=d.weekday())


def week_dates(start: date) -> list[date]:
    """Monday to Saturday, given the Monday."""
    return [start + timedelta(days=i) for i in range(WEEK_DAYS)]


def main_protein(items: list[tuple[int, str, float, int]]) -> int | None:
    """Main protein source of a recipe: the `protein`-category ingredient giving the most
    protein grams. `items` = (ingredient_id, category, protein per 100 g, grams).

    By grams contributed, not by weight: 40 g soya (21 g protein) is the main source over 50 g
    paneer (9 g). Ties go to the lower id so the answer is stable. Whey and other `bridge`
    items are category `other`, so they never count as a main source.
    """
    best = None
    for ing_id, category, protein_per_100, grams in items:
        if category != "protein":
            continue
        key = (protein_per_100 * grams / 100, -ing_id)
        if best is None or key > best[0]:
            best = (key, ing_id)
    return best[1] if best else None


def same_dish(a: MenuRecipe, b: MenuRecipe) -> bool:
    return a.id == b.id or (a.dish_id is not None and a.dish_id == b.dish_id)


def day_totals(slots: dict[Slot, int], by_id: dict[int, MenuRecipe]) -> dict[date, dict]:
    """kcal, protein and cost per day, summed in plain Python from recipe values."""
    out: dict[date, dict] = {}
    for (d, _meal), rid in slots.items():
        t = out.setdefault(d, {"kcal": 0.0, "protein_g": 0.0, "cost_inr": 0.0})
        r = by_id[rid]
        t["kcal"] += r.kcal
        t["protein_g"] += r.protein_g
        t["cost_inr"] += r.cost_inr
    return out


def check_menu(
    slots: dict[Slot, int],
    recipes: list[MenuRecipe],
    history: dict[Slot, int],
    limits: DailyLimits,
    weekly_budget: float,
    egg_ids: frozenset[int] = frozenset(),
) -> list[str]:
    """Every hard rule, checked independently of the solver. Returns readable violations.

    The protein floor is not here: a short day is allowed and reported as a shortfall.
    Used when a stored menu is read (recipes or my limits may have changed since planning).
    """
    by_id = {r.id: r for r in recipes}
    errors = []
    missing = [rid for rid in slots.values() if rid not in by_id]
    if missing:
        return [f"recipe {rid} no longer exists" for rid in missing]
    everything = {**history, **slots}
    for (d, meal), rid in slots.items():
        r = by_id[rid]
        if r.meal_type != meal:
            errors.append(f"{d:%a %d %b} {meal}: {r.name} is a {r.meal_type} recipe")
        if d.weekday() == EGG_FREE_WEEKDAY and any(i in egg_ids for i, _g in r.items):
            errors.append(f"{d:%a %d %b}: {r.name} has eggs")
        # Bridges repeat by design: the same scoop of whey most days.
        if meal == BRIDGE_MEAL:
            continue
        for (d2, meal2), rid2 in everything.items():
            if (d2, meal2) == (d, meal):
                continue
            gap = (d2 - d).days
            # Count each pair once: only look forward (later date, or same date + later meal).
            forward = gap > 0 or (gap == 0 and MEAL_TAGS.index(meal2) > MEAL_TAGS.index(meal))
            other = by_id.get(rid2)
            same = rid2 == rid or (other is not None and same_dish(r, other))
            if same and abs(gap) < MENU_REPEAT_MIN_DAYS and (forward or (d2, meal2) in history):
                errors.append(f"{r.name} repeats on {d:%a %d %b} and {d2:%a %d %b}")
            if (
                meal2 == meal
                and abs(gap) == 1
                and (gap == 1 or (d2, meal2) in history)
                and r.main_protein is not None
                and other is not None
                and other.main_protein == r.main_protein
            ):
                errors.append(
                    f"{meal}: same main protein on {min(d, d2):%a %d %b} and the next day"
                )
    for d, t in sorted(day_totals(slots, by_id).items()):
        if t["kcal"] > limits.kcal_max + _TOL:
            errors.append(f"{d:%a %d %b}: {t['kcal']:.0f} kcal, cap {limits.kcal_max:g}")
    cost = sum(by_id[rid].cost_inr for rid in slots.values())
    if cost > weekly_budget + _TOL:
        errors.append(f"The week costs ₹{cost:.0f}, over your ₹{weekly_budget:.0f} budget")
    return errors


def pick_bridge(bridges: list[BridgeItem]) -> BridgeItem | None:
    """The scoop the Import page assumes a day already has: most protein per kcal, then
    cheapest, because calories are what run out first (decision 0021).
    None if there is no bridge item with protein."""
    usable = [b for b in bridges if b.protein_g > 0]
    return min(
        usable,
        key=lambda b: (b.kcal / b.protein_g, b.price_inr_per_kg / b.protein_g, b.id),
        default=None,
    )


def buy_instead(entries: list[tuple[int, int]], names: dict[int, str]) -> list[tuple[int, int]]:
    """Swap foods I make at home for what I buy: hung curd becomes the milk it takes
    (HOME_MADE). Left as is when the bought food isn't in my ingredients."""
    ids = {name: i for i, name in names.items()}
    out = []
    for ing_id, g in entries:
        bought, ratio = HOME_MADE.get(names.get(ing_id, ""), (None, 1))
        out.append((ids[bought], math.ceil(g * ratio)) if bought in ids else (ing_id, g))
    return out


def shopping_list(
    entries: list[tuple[int, int]],
    ingredients: dict[int, tuple[str, float]],
    step_g: int,
    servings: dict[int, int] | None = None,
) -> list[dict]:
    """Sum grams per ingredient across the week and round each total UP to `step_g`.

    `entries` = (ingredient_id, grams) for every recipe item of every slot plus bridge items;
    `ingredients` = id -> (name, INR per kg). Cost is for the rounded amount: that is what I
    pay at the shop. `servings` = id -> grams of one pack serving: those round to
    whole servings. Sorted by name. Ingredients summing to 0 g are left out.
    """
    grams: dict[int, int] = {}
    for ing_id, g in entries:
        grams[ing_id] = grams.get(ing_id, 0) + g
    rows = []
    for ing_id, needed in grams.items():
        if needed <= 0:
            continue
        name, price = ingredients[ing_id]
        step = (servings or {}).get(ing_id, step_g)
        buy = math.ceil(needed / step) * step
        rows.append(
            {
                "id": ing_id,
                "name": name,
                "grams_needed": needed,
                "grams_to_buy": buy,
                "cost_inr": round(price * buy / 1000, 2),
            }
        )
    return sorted(rows, key=lambda r: r["name"].lower())
