"""Weekly menu: pick a saved recipe for every (day, meal) under my rules, suggest bridge items
for protein gaps, and sum the week into a shopping list.

Pure code, no LLM, no database: main.py loads recipes, history and settings, calls these
functions and stores the result in `menu_history`. Rules (all checked here, in code):
- no recipe repeats within 14 days (history included, both directions);
- the same main protein source never in the same meal type on consecutive days;
- each day stays under the daily kcal cap; the week stays under the weekly budget;
- each day meets the daily protein floor, or the shortfall is reported so a bridge item
  (`bridge_suggestions`) can close it.
Recipe numbers are the saved snapshot (decision 0008).
Decisions: docs/decisions/0011-weekly-menu-milp.md,
           docs/decisions/0012-menu-history-and-daily-limits.md
"""

import math
import random
from datetime import date, timedelta

import pulp
from pydantic import BaseModel

from app.config import MEAL_TAGS, MENU_BRIDGE_STEP_WEIGHT, MENU_SHORTFALL_PENALTY

# The no-repeat window: a recipe used on day d may be used again from d + 14.
REPEAT_DAYS = 14
WEEK_DAYS = 7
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


class BridgeSuggestion(BaseModel):
    id: int
    name: str
    grams: int
    protein_g: float
    kcal: float
    cost_inr: float


class MenuInfeasible(Exception):
    """No menu satisfies the hard rules. `reasons` says which rule(s) block it."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def week_dates(start: date) -> list[date]:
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


def _blocked_by_history(
    recipe: MenuRecipe,
    d: date,
    meal: str,
    history: dict[Slot, int],
    by_id: dict,
    relax: frozenset[str] = frozenset(),
) -> bool:
    """True if `recipe` can't go in slot (d, meal) because of a history row outside the week:
    used within 14 days, or same main protein in this meal type on the neighbouring day."""
    for (h_date, h_meal), h_id in history.items():
        gap = abs((h_date - d).days)
        if "no_repeat" not in relax and h_id == recipe.id and gap < REPEAT_DAYS:
            return True
        other = by_id.get(h_id)
        if (
            "protein_rotation" not in relax
            and h_meal == meal
            and gap == 1
            and recipe.main_protein is not None
            and other is not None
            and other.main_protein == recipe.main_protein
        ):
            return True
    return False


def _solve_week(
    recipes: list[MenuRecipe],
    start: date,
    history: dict[Slot, int],
    locks: dict[Slot, int],
    banned: dict[Slot, set[int]],
    limits: DailyLimits,
    weekly_budget: float,
    seed: int | None,
    bridge: BridgeItem | None,
    bridge_round_g: int,
    relax: frozenset[str] = frozenset(),
) -> dict[Slot, int] | None:
    """Build and solve the week's integer program. Returns slot -> recipe id, or None if the
    hard rules (minus the groups in `relax`) can't all hold.

    With a `bridge` item, each day also gets a whole number of `bridge_round_g` steps of it,
    counted in that day's protein and kcal and in the week's cost. Only the recipes are
    returned: the bridge grams shown to me are recomputed by `bridge_suggestions`.
    """
    by_id = {r.id: r for r in recipes}
    days = week_dates(start)
    rng = random.Random(seed)
    prob = pulp.LpProblem("week", pulp.LpMinimize)
    x: dict[tuple[date, str, int], pulp.LpVariable] = {}
    for d in days:
        for meal in MEAL_TAGS:
            slot = (d, meal)
            if slot in locks:
                options = [by_id[locks[slot]]]
            else:
                options = [
                    r
                    for r in recipes
                    if r.meal_type == meal
                    and r.id not in banned.get(slot, set())
                    and not _blocked_by_history(r, d, meal, history, by_id, relax)
                ]
            if not options:
                return None
            for r in options:
                x[d, meal, r.id] = pulp.LpVariable(f"x_{d:%m%d}_{meal}_{r.id}", cat="Binary")
            prob += pulp.lpSum(x[d, meal, r.id] for r in options) == 1, f"one_{d:%m%d}_{meal}"

    if "no_repeat" not in relax:
        for r in recipes:
            uses = [v for (_d, _m, rid), v in x.items() if rid == r.id]
            if len(uses) > 1:
                prob += pulp.lpSum(uses) <= 1, f"once_{r.id}"

    if "protein_rotation" not in relax:
        proteins = {r.main_protein for r in recipes if r.main_protein is not None}
        for meal in MEAL_TAGS:
            for d0, d1 in zip(days, days[1:], strict=False):
                for p in proteins:
                    pair = [
                        v
                        for (d, m, rid), v in x.items()
                        if m == meal and d in (d0, d1) and by_id[rid].main_protein == p
                    ]
                    if len(pair) > 1:
                        prob += pulp.lpSum(pair) <= 1, f"rot_{meal}_{d0:%m%d}_{p}"

    shortfall = {}
    steps = {}  # bridge steps per day
    for d in days:
        day_vars = [(by_id[rid], v) for (dd, _m, rid), v in x.items() if dd == d]
        kcal = pulp.lpSum(r.kcal * v for r, v in day_vars)
        protein = pulp.lpSum(r.protein_g * v for r, v in day_vars)
        if bridge is not None:
            steps[d] = pulp.LpVariable(f"bridge_{d:%m%d}", lowBound=0, cat="Integer")
            kcal += bridge.kcal / 100 * bridge_round_g * steps[d]
            protein += bridge.protein_g / 100 * bridge_round_g * steps[d]
        if "daily_kcal_max" not in relax:
            prob += kcal <= limits.kcal_max, f"kcal_{d:%m%d}"
        shortfall[d] = pulp.LpVariable(f"short_{d:%m%d}", lowBound=0)
        prob += protein + shortfall[d] >= limits.protein_min, f"protein_{d:%m%d}"

    if "weekly_budget" not in relax:
        cost = pulp.lpSum(by_id[rid].cost_inr * v for (_d, _m, rid), v in x.items())
        if bridge is not None:
            cost += bridge.price_inr_per_kg / 1000 * bridge_round_g * pulp.lpSum(steps.values())
        prob += cost <= weekly_budget, "budget"

    # Variety: a random weight per choice picks among equally good menus. Sorted keys so the
    # same seed gives the same menu regardless of dict build order.
    variety = pulp.lpSum(rng.random() * x[k] for k in sorted(x))
    prob += (
        MENU_SHORTFALL_PENALTY * pulp.lpSum(shortfall.values())
        + MENU_BRIDGE_STEP_WEIGHT * pulp.lpSum(steps.values())
        + variety
    )

    prob.solve(pulp.PULP_CBC_CMD(msg=False))
    if pulp.LpStatus[prob.status] != "Optimal":
        return None
    return {(d, m): rid for (d, m, rid), v in x.items() if v.value() > 0.5}


# Rule groups the diagnosis relaxes one at a time, with the message shown when relaxing that
# group alone makes a menu possible.
_RULES = {
    "daily_kcal_max": "the daily kcal cap",
    "weekly_budget": "the weekly budget",
    "protein_rotation": "no same main protein in a meal type on consecutive days",
    "no_repeat": "no recipe repeats within 14 days",
}


def plan_week(
    recipes: list[MenuRecipe],
    start: date,
    history: dict[Slot, int],
    limits: DailyLimits,
    weekly_budget: float,
    locks: dict[Slot, int] | None = None,
    banned: dict[Slot, set[int]] | None = None,
    seed: int | None = None,
    bridge: BridgeItem | None = None,
    bridge_round_g: int = 5,
) -> dict[Slot, int]:
    """Recipe id for each of the 28 slots of the week starting `start`.

    Approach: one integer program (decision 0011): binary x[day, meal, recipe]; one recipe
    per slot; each recipe at most once; per meal type and adjacent days, at most one slot per
    main protein; daily kcal <= cap; week cost <= budget; daily protein + shortfall >= floor,
    shortfall heavily penalised, plus small random weights for variety.
    `bridge` (from `pick_bridge`): when given, the program may add it in `bridge_round_g`
    steps per day, inside the kcal cap and the budget, so it keeps room for the bridge item
    instead of filling every day to the cap with recipes. Each step has a small cost in the
    objective, so recipes close the protein gap first when they can.
    `history`: slot -> recipe id for dates OUTSIDE this week (before and after); used for the
    14-day rule and the protein rotation across the week's edges.
    `locks`: slots fixed to a recipe (lock, and every other slot during a swap).
    `banned`: recipes not allowed in a slot (the current recipe during a swap).
    Rejected alternative: greedy fill with backtracking (can't see the weekly budget).
    Edge cases: a slot with no eligible recipe, or hard rules that conflict, raise
    MenuInfeasible naming the rule(s) whose relaxation alone would allow a menu. The result is
    re-checked by `check_menu` in plain Python before it is returned.
    """
    locks, banned = locks or {}, banned or {}
    by_id = {r.id: r for r in recipes}
    unknown = [rid for rid in locks.values() if rid not in by_id]
    if unknown:
        raise MenuInfeasible([f"locked recipe {rid} no longer exists" for rid in unknown])
    args = (
        recipes,
        start,
        history,
        locks,
        banned,
        limits,
        weekly_budget,
        seed,
        bridge,
        bridge_round_g,
    )
    slots = _solve_week(*args)
    if slots is None:
        raise MenuInfeasible(_diagnose(args))
    errors = check_menu(slots, recipes, history, limits, weekly_budget)
    if errors:  # can't happen unless the model above is wrong; never return a bad menu
        raise RuntimeError(f"Menu solver broke a rule: {errors}")
    return slots


def _diagnose(args) -> list[str]:
    recipes, start, history, locks, banned, *_ = args
    by_id = {r.id: r for r in recipes}
    empty = [
        f"no {meal} recipe is usable on {d:%a %d %b}"
        for d in week_dates(start)
        for meal in MEAL_TAGS
        if (d, meal) not in locks
        and not any(
            r.meal_type == meal and r.id not in banned.get((d, meal), set()) for r in by_id.values()
        )
    ]
    if empty:
        return empty
    fixes = [msg for rule, msg in _RULES.items() if _solve_week(*args, frozenset({rule}))]
    if fixes:
        return [f"No menu fits all rules; it would fit without: {f}" for f in fixes]
    return ["No menu fits: more than one rule blocks it (add or generate more recipes)"]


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
) -> list[str]:
    """Every hard rule, checked independently of the solver. Returns readable violations.

    The protein floor is not here: a short day is allowed and reported as a shortfall.
    Used after every solve and when a stored menu is read (recipes may have changed since).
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
        for (d2, meal2), rid2 in everything.items():
            if (d2, meal2) == (d, meal):
                continue
            gap = (d2 - d).days
            # Count each pair once: only look forward (later date, or same date + later meal).
            forward = gap > 0 or (gap == 0 and MEAL_TAGS.index(meal2) > MEAL_TAGS.index(meal))
            if rid2 == rid and abs(gap) < REPEAT_DAYS and (forward or (d2, meal2) in history):
                errors.append(f"{r.name} repeats on {d:%a %d %b} and {d2:%a %d %b}")
            other = by_id.get(rid2)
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
        errors.append(f"week costs INR {cost:.2f}, budget INR {weekly_budget:g}")
    return errors


def pick_bridge(bridges: list[BridgeItem]) -> BridgeItem | None:
    """The bridge item the planner reserves room for: cheapest per gram of protein, the same
    preference `bridge_suggestions` uses. None if there is no bridge item with protein."""
    usable = [b for b in bridges if b.protein_g > 0]
    return min(usable, key=lambda b: (b.price_inr_per_kg / b.protein_g, b.id), default=None)


def bridge_suggestions(
    shortfalls: dict[date, float],
    day_kcal: dict[date, float],
    kcal_max: float,
    budget_room: float,
    bridges: list[BridgeItem],
    round_g: int,
) -> dict[date, BridgeSuggestion | None]:
    """For each day short on protein: the cheapest bridge item (per gram of protein) that closes
    the gap and still fits the day's kcal cap and the week's remaining budget.

    grams = shortfall / protein per gram, rounded UP to `round_g` (never under the gap).
    Days are handled in date order and each suggestion's cost comes out of `budget_room`, so
    two short days can't both spend the same rupees. None = no bridge item fits that day.
    Edge cases: bridge items with 0 protein are skipped; a shortfall <= 0 gets no entry.
    """
    out: dict[date, BridgeSuggestion | None] = {}
    usable = [b for b in bridges if b.protein_g > 0]
    for d in sorted(shortfalls):
        gap = shortfalls[d]
        if gap <= _TOL:
            continue
        options = []
        for b in usable:
            grams = math.ceil(gap / (b.protein_g / 100) / round_g - _TOL) * round_g
            kcal = b.kcal * grams / 100
            cost = b.price_inr_per_kg * grams / 1000
            if day_kcal.get(d, 0) + kcal <= kcal_max + _TOL and cost <= budget_room + _TOL:
                per_protein = b.price_inr_per_kg / b.protein_g
                options.append((per_protein, cost, b.id, b, grams, kcal))
        if not options:
            out[d] = None
            continue
        _pp, cost, _id, b, grams, kcal = min(options)
        budget_room -= cost
        out[d] = BridgeSuggestion(
            id=b.id,
            name=b.name,
            grams=grams,
            protein_g=round(b.protein_g * grams / 100, 1),
            kcal=round(kcal, 1),
            cost_inr=round(cost, 2),
        )
    return out


def shopping_list(
    entries: list[tuple[int, int]], ingredients: dict[int, tuple[str, float]], step_g: int
) -> list[dict]:
    """Sum grams per ingredient across the week and round each total UP to `step_g`.

    `entries` = (ingredient_id, grams) for every recipe item of every slot plus bridge items;
    `ingredients` = id -> (name, INR per kg). Cost is for the rounded amount: that is what I
    pay at the shop. Sorted by name. Ingredients summing to 0 g are left out.
    """
    grams: dict[int, int] = {}
    for ing_id, g in entries:
        grams[ing_id] = grams.get(ing_id, 0) + g
    rows = []
    for ing_id, needed in grams.items():
        if needed <= 0:
            continue
        name, price = ingredients[ing_id]
        buy = math.ceil(needed / step_g) * step_g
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
