"""Weekly planner: picks three dishes a day from the dish book, sets the whole day's grams
together, and adds a bridge (whey, curd, a packaged snack) only when the meals fall short.

Pure code, no LLM, no database: main.py turns the dish book, food preferences and history into
`Idea` and `Meal` objects, calls `plan_days`, and stores the result. menu.py re-checks the
stored week. Two kinds of meal: planned dishes, whose grams may move to balance the day, and
`fixed` ones (locked meals, other days, recipes I saved myself), which keep their numbers.
Decision: docs/decisions/0022-dish-book-and-bridges.md (replaces most of 0021)
"""

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import pulp

from app.config import (
    BASE_MAX_KCAL,
    BASE_MAX_PROTEIN_G,
    BASE_PORTION_SHARES,
    BASE_REST_DAYS,
    BEAN_WORDS,
    BRIDGE_DEFAULT_SERVING_G,
    BRIDGE_MAX_SNACKS,
    BRIDGE_PORTIONS,
    BRIDGE_STEP_G,
    BUDGET_MIN_SHARE,
    BUDGET_TRIES,
    CATEGORY_PORTIONS,
    DENSE_PROTEIN_PER_100KCAL,
    EGG_FREE_WEEKDAY,
    EGG_WORDS,
    FIT_SOMETIMES_SHARE,
    FIT_YES_SHARE,
    MAIN_MEALS,
    MAX_SERVINGS_PER_DISH,
    MENU_BASE_MAX_DAYS,
    MENU_DAY_TRIES,
    MENU_REPEAT_MIN_DAYS,
    MENU_SOLVE_LIMIT_S,
    PLAN_STEP_G,
    PORTION_GRAMS,
    TWO_DENSE_SHARE,
    UNIT_GRAMS,
)
from app.menu import REPEAT_DAYS, DailyLimits, MenuInfeasible, MenuRecipe, Slot
from app.solver import SolverIngredient

# Saved totals are rounded to 0.1 per meal; staying this far inside the limits means rounded
# meals can't add up to a miss.
_MARGIN = 0.3
# Objective weights. Missing the floor outweighs everything; getting closer to the aim is worth
# moderate portion changes; bridges cost a little, so one appears only when it buys protein.
_FLOOR_WEIGHT = 1000
_AIM_WEIGHT = 0.5
_BRIDGE_WEIGHT = 0.5


# --- foods ----------------------------------------------------------------------------------


def is_egg(name: str) -> bool:
    return bool(set(re.findall(r"[a-z]+", name.lower())) & set(EGG_WORDS))


def is_bean(name: str) -> bool:
    return any(w in name.lower() for w in BEAN_WORDS)


def is_dense(i: SolverIngredient) -> bool:
    return i.kcal > 0 and i.protein_g / i.kcal * 100 >= DENSE_PROTEIN_PER_100KCAL


def portion_for(
    name: str, category: str, kcal: float, protein_g: float, serving_g: int | None = None
) -> tuple[int, int, int]:
    """(min, usual, max) grams of a food in one dish.

    Order: a serving size I entered (whole servings), the hand-set table, then for protein foods
    a helping worked out from the food's own numbers, so a new base needs nothing from me and no
    number from the LLM. Edge case: a protein food with no protein value uses the category range.
    """
    if serving_g:
        return serving_g, serving_g, serving_g * MAX_SERVINGS_PER_DISH
    if name in PORTION_GRAMS:
        return PORTION_GRAMS[name]
    if category != "protein" or protein_g <= 0 or kcal <= 0:
        return CATEGORY_PORTIONS[category]
    high = min(BASE_MAX_PROTEIN_G / protein_g, BASE_MAX_KCAL / kcal) * 100
    low, usual = (high * share for share in BASE_PORTION_SHARES)
    return tuple(max(PLAN_STEP_G, round(g / PLAN_STEP_G) * PLAN_STEP_G) for g in (low, usual, high))


def unit_for(name: str, serving_g: int | None = None) -> int:
    """Grams of the smallest amount the planner may add: a serving, one egg, or 5 g."""
    return serving_g or UNIT_GRAMS.get(name, PLAN_STEP_G)


# --- what the planner works with --------------------------------------------------------------


@dataclass(frozen=True)
class Idea:
    """A dish-book entry, or (with `fixed`) a recipe I saved whose steps name exact grams.
    `weight` combines my rating of the dish and of its foods; 0 = never."""

    key: str  # "d12" for dish 12, "r7" for saved recipe 7
    name: str
    meals: tuple[str, ...]
    ingredients: tuple[SolverIngredient, ...]
    weight: float = 1.0
    fixed: MenuRecipe | None = None

    @property
    def base(self) -> SolverIngredient | None:
        """The protein food giving the most protein at a usual helping; None if there is none."""
        proteins = [i for i in self.ingredients if i.category == "protein"]
        return max(
            proteins, key=lambda i: (i.protein_g * (i.usual_g or i.max_g), -i.id), default=None
        )


@dataclass(frozen=True)
class Meal:
    """One planned meal. `fixed` keeps its numbers; otherwise the planner sets `grams`."""

    idea: Idea
    grams: tuple[int, ...] = ()
    fixed: MenuRecipe | None = None


@dataclass(frozen=True)
class Bridge:
    """Something that may top up a day: between min and max grams, in steps."""

    food: SolverIngredient
    min_g: int
    max_g: int
    step_g: int
    snack: bool = False  # a packaged product: limited to BRIDGE_MAX_SNACKS a day
    weight: float = 1.0


@dataclass(frozen=True)
class DayPlan:
    meals: dict[str, Meal]
    bridges: tuple[tuple[SolverIngredient, int], ...]
    short_g: float  # protein still missing below the floor
    protein_g: float
    kcal: float


@dataclass
class Plan:
    days: dict[date, DayPlan] = field(default_factory=dict)


def is_bridge(food: SolverIngredient) -> bool:
    """Tops a day up instead of going into dishes: whey and other `bridge` foods, hung curd, and
    anything tagged only as a snack (a clean protein bar is judged `base`, but isn't a meal)."""
    snack_only = not set(food.meal_tags) & set(MAIN_MEALS)
    return (
        food.role == "bridge"
        or food.name in BRIDGE_PORTIONS
        or (food.role == "base" and snack_only)
    )


def bridge_for(food: SolverIngredient, serving_g: int | None = None, weight: float = 1.0) -> Bridge:
    if food.name in BRIDGE_PORTIONS:
        low, high = BRIDGE_PORTIONS[food.name]
        return Bridge(food, low, high, BRIDGE_STEP_G if high > low else high, weight=weight)
    g = serving_g or BRIDGE_DEFAULT_SERVING_G
    return Bridge(food, g, g, g, snack=True, weight=weight)


# --- one day's grams ----------------------------------------------------------------------------


def solve_day(
    meals: dict[str, Meal],
    limits: DailyLimits,
    aim: float,
    budget: float,
    bridges: list[Bridge],
    units: dict[int, int] | None = None,
    must: int | None = None,
    rng: random.Random | None = None,
) -> DayPlan | None:
    """Grams for every flexible food of one day, plus bridges. None if cap or budget can't hold.

    Approach: one small integer program. Hard: kcal cap, budget, each food's range and unit (5 g,
    one egg, one serving), one packaged snack. Soft, in order: reach the protein floor, get near
    the aim, stay near usual portions, use few bridges. `must` is a bridge food id that has to be
    used. Rejected: fixing grams per dish and topping up afterwards, which misses days that a
    little more tofu would have saved.
    """
    units = units or {}
    prob = pulp.LpProblem("day", pulp.LpMinimize)
    kcal = protein = cost = pulp.LpAffineExpression()
    changes, rows = [], {}
    for n, (slot, meal) in enumerate(meals.items()):
        if meal.fixed is not None:
            kcal = kcal + meal.fixed.kcal
            protein = protein + meal.fixed.protein_g
            cost = cost + meal.fixed.cost_inr
            continue
        row = []
        for k, i in enumerate(meal.idea.ingredients):
            unit = units.get(i.id, PLAN_STEP_G)
            steps = pulp.LpVariable(
                f"g{n}_{k}", math.ceil(i.min_g / unit), max(i.max_g // unit, 1), cat="Integer"
            )
            grams = unit * steps
            usual = i.usual_g or (i.min_g + i.max_g) / 2
            change = pulp.LpVariable(f"d{n}_{k}", lowBound=0)
            prob += change >= (grams - usual) / max(usual, 1)
            prob += change >= (usual - grams) / max(usual, 1)
            changes.append(change)
            kcal = kcal + i.kcal / 100 * grams
            protein = protein + i.protein_g / 100 * grams
            cost = cost + i.price_inr_per_kg / 1000 * grams
            row.append((steps, unit))
        rows[slot] = row
    used, snacks, bridge_vars = [], [], []
    for n, b in enumerate(bridges):
        on = pulp.LpVariable(f"b{n}", cat="Binary")
        steps = pulp.LpVariable(f"s{n}", 0, b.max_g // b.step_g, cat="Integer")
        prob += steps <= (b.max_g // b.step_g) * on
        prob += steps >= math.ceil(b.min_g / b.step_g) * on
        grams = b.step_g * steps
        kcal = kcal + b.food.kcal / 100 * grams
        protein = protein + b.food.protein_g / 100 * grams
        cost = cost + b.food.price_inr_per_kg / 1000 * grams
        # A little noise so equally good snacks take turns; my ratings tilt it.
        noise = rng.random() if rng else 0
        used.append((_BRIDGE_WEIGHT + noise / max(b.weight, 0.1) * _BRIDGE_WEIGHT) * on)
        if b.snack:
            snacks.append(on)
        if b.food.id == must:
            prob += on == 1
        bridge_vars.append((b, steps))
    if snacks:
        prob += pulp.lpSum(snacks) <= BRIDGE_MAX_SNACKS
    below_floor = pulp.LpVariable("floor", lowBound=0)
    below_aim = pulp.LpVariable("aim", lowBound=0)
    prob += kcal <= limits.kcal_max - _MARGIN
    prob += cost <= budget - _MARGIN
    prob += protein + below_floor >= limits.protein_min + _MARGIN
    prob += protein + below_aim >= max(aim, limits.protein_min)
    prob += (
        _FLOOR_WEIGHT * below_floor
        + _AIM_WEIGHT * below_aim
        + pulp.lpSum(changes)
        + pulp.lpSum(used)
    )
    prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=MENU_SOLVE_LIMIT_S, threads=1))
    if pulp.LpStatus[prob.status] != "Optimal" or below_floor.value() is None:
        return None
    solved = {
        slot: meal
        if meal.fixed is not None
        else replace(meal, grams=tuple(round(v.value()) * unit for v, unit in rows[slot]))
        for slot, meal in meals.items()
    }
    total = pulp.value(protein)
    short = max(0.0, limits.protein_min - total)
    if below_floor.value() > 1e-6:
        # Inside the margin still counts as short: 130.1 g can be saved as 129.9 g once each
        # meal is rounded.
        short = max(short, 0.1)
    return DayPlan(
        meals=solved,
        bridges=tuple(
            (b.food, round(v.value()) * b.step_g) for b, v in bridge_vars if round(v.value()) > 0
        ),
        short_g=round(short, 1),
        protein_g=total,
        kcal=pulp.value(kcal),
    )


# --- choosing dishes ------------------------------------------------------------------------------


def _choices(
    book: list[Idea],
    slot: Slot,
    planned: dict[Slot, Idea],
    today: dict[str, Idea],
    banned: frozenset[str],
    repeat_days: int,
) -> list[Idea]:
    """Dishes that may go in `slot`: every variety rule in one place."""
    d, meal = slot
    if d.weekday() == EGG_FREE_WEEKDAY:
        book = [x for x in book if not any(is_egg(i.name) for i in x.ingredients)]
    recent = {x.key for (d2, _m), x in planned.items() if abs((d2 - d).days) < repeat_days}
    bases_today = {x.base.id for x in today.values() if x.base}
    bean_today = any(x.base and is_bean(x.base.name) for x in today.values())
    neighbours = {
        planned[s].base.id
        for s in ((d - timedelta(days=1), meal), (d + timedelta(days=1), meal))
        if s in planned and planned[s].base
    }
    week = d - timedelta(days=d.weekday())
    days_used: dict[int, set[date]] = {}
    for (d2, _m), x in planned.items():
        if x.base and week <= d2 < week + timedelta(days=7) and d2 != d:
            days_used.setdefault(x.base.id, set()).add(d2)
    out = []
    for x in book:
        if meal not in x.meals or x.weight <= 0 or x.key in banned or x.key in recent:
            continue
        if any(x.key == t.key for t in today.values()):
            continue
        if b := x.base:
            if b.id in bases_today or b.id in neighbours:
                continue
            if bean_today and is_bean(b.name):
                continue
            if len(days_used.get(b.id, ())) >= MENU_BASE_MAX_DAYS:
                continue
        out.append(x)
    return out


def _pick(rng: random.Random, choices: list[Idea], d: date, planned: dict[Slot, Idea]) -> Idea:
    """Weighted random choice. A base's dishes share one base's chance, so a base with many
    dishes isn't eaten more often; the longer since it was last eaten, the likelier its turn."""
    per_base: dict[int | None, int] = {}
    for x in choices:
        per_base[x.base.id if x.base else None] = per_base.get(x.base.id if x.base else None, 0) + 1
    gaps: dict[int, int] = {}
    for (d2, _m), x in planned.items():
        if x.base:
            gap = abs((d - d2).days)
            gaps[x.base.id] = min(gap, gaps.get(x.base.id, gap))

    def weight(x: Idea) -> float:
        base = x.base.id if x.base else None
        rest = min(gaps.get(base, BASE_REST_DAYS), BASE_REST_DAYS)
        return x.weight * (rest + 0.5) ** 2 / per_base[base]

    return rng.choices(choices, [weight(x) for x in choices])[0]


def _draw(
    rng: random.Random,
    book: list[Idea],
    d: date,
    held: dict[str, Idea],
    planned: dict[Slot, Idea],
    banned: frozenset[str],
    must: int | None,
) -> dict[str, Idea] | None:
    """Three dishes for one day, or None when a meal has nothing left to choose from."""
    today = dict(held)
    free = [m for m in MAIN_MEALS if m not in held]
    rng.shuffle(free)
    dense_wanted = 2 if rng.random() < TWO_DENSE_SHARE else 1
    for n, meal in enumerate(free):
        choices: list[Idea] = []
        for window in (REPEAT_DAYS, MENU_REPEAT_MIN_DAYS):
            choices = _choices(book, (d, meal), planned, today, banned, window)
            if choices:
                break
        if not choices:
            return None
        if must is not None and not any(
            i.id == must for x in today.values() for i in x.ingredients
        ):
            # A product to include: use it in the first free meal that has a dish for it.
            with_it = [x for x in choices if any(i.id == must for i in x.ingredients)]
            if with_it:
                choices = with_it
            elif n == len(free) - 1:
                return None
        have = sum(1 for x in today.values() if x.base and is_dense(x.base))
        if dense_wanted - have >= len(free) - n:
            choices = [x for x in choices if x.base and is_dense(x.base)] or choices
        today[meal] = _pick(rng, choices, d, planned)
    return {m: today[m] for m in MAIN_MEALS}


def plan_days(
    book: list[Idea],
    days: list[date],
    planned: dict[Slot, Meal],
    limits: DailyLimits,
    aim: float,
    budget: float,
    bridges: list[Bridge],
    units: dict[int, int] | None = None,
    banned: frozenset[str] = frozenset(),
    must: int | None = None,
    seed: int | None = None,
) -> Plan:
    """Plan `days`, keeping every meal already in `planned` (history, other days, locked meals).

    Approach: per day, draw three dishes under the variety rules, let `solve_day` set the grams,
    and stop at the first draw that reaches the floor; otherwise keep the closest of
    MENU_DAY_TRIES. Days are planned in order, each seeing the ones before it.
    Rejected: one program for the whole week (too slow, 0021) and mixing random ingredients
    (meals nobody would cook, 0022).
    Raises MenuInfeasible when a day has no dishes left or nothing fits its cap and budget.
    """
    rng = random.Random(seed)
    known = {s: m.idea for s, m in planned.items()}
    plan = Plan()
    for d in days:
        held = {m: planned[d, m] for m in MAIN_MEALS if (d, m) in planned}
        others = {s: x for s, x in known.items() if s[0] != d}
        allowed = [
            b for b in bridges if not (d.weekday() == EGG_FREE_WEEKDAY and is_egg(b.food.name))
        ]
        must_bridge = must if any(b.food.id == must for b in allowed) else None
        best, drawn = None, False
        # With every dish already chosen (undo, all locked) another draw would be the same day.
        for _ in range(MENU_DAY_TRIES if len(held) < len(MAIN_MEALS) else 1):
            ideas = _draw(
                rng,
                book,
                d,
                {m: x.idea for m, x in held.items()},
                others,
                banned,
                None if must_bridge else must,
            )
            if ideas is None:
                continue
            drawn = True
            meals = {m: held.get(m) or Meal(ideas[m], fixed=ideas[m].fixed) for m in MAIN_MEALS}
            day = solve_day(meals, limits, aim, budget, allowed, units, must_bridge, rng)
            if day is None:
                continue
            if best is None or day.short_g < best.short_g:
                best = day
            if best.short_g == 0:
                break
        if best is None:
            why = (
                "no three dishes fit the daily kcal cap and budget"
                if drawn
                else "not enough dishes left: bring some back on the Dishes page or add ingredients"
            )
            raise MenuInfeasible([f"{d:%a %d %b}: {why}"])
        plan.days[d] = best
        known.update({(d, m): x.idea for m, x in best.meals.items()})
    return plan


def meal_items(meal: Meal) -> list[tuple[int, int]]:
    """(food id, grams) of a planned meal."""
    if meal.fixed is not None:
        return list(meal.fixed.items)
    return [(i.id, g) for i, g in zip(meal.idea.ingredients, meal.grams, strict=True)]


def plan_to_budget(
    plan_at: Callable[[float, int], Plan],
    shop_cost: Callable[[Plan], float],
    daily_budget: float,
    weekly_budget: float,
) -> Plan:
    """A plan whose shopping, rounded up to what shops sell, costs at most the weekly budget.

    Approach (decision 0024): plan, price the whole week's shopping list, and if it is over, plan
    again with the daily budget lowered by the overshoot per day. `plan_at(budget, attempt)` plans;
    `shop_cost` prices the plan plus the days that stay. Protein comes first: a plan that misses
    the floor never replaces one that reaches it. If no try gets under, the closest one is
    returned (the Shop page shows it as over) rather than leaving me without a menu.
    Rejected: purchases as whole-week integer variables, since days are planned one at a time.
    """
    best, best_key, budget = None, None, daily_budget
    for attempt in range(BUDGET_TRIES):
        try:
            plan = plan_at(budget, attempt)
        except MenuInfeasible:
            if best is None:
                raise
            break  # too tight to plan at all: keep what we have
        over = max(0.0, shop_cost(plan) - weekly_budget)
        key = (round(sum(d.short_g for d in plan.days.values()), 1), over)
        if best_key is None or key < best_key:
            best, best_key = plan, key
        if key == (0, 0):
            break
        # Under budget but short of protein: same budget, another draw.
        budget = max(budget - over / len(plan.days), daily_budget * BUDGET_MIN_SHARE)
    return best


# --- does a product fit my day? ----------------------------------------------------------


@dataclass(frozen=True)
class ProductFit:
    verdict: str  # fits | sometimes | no
    share: float  # of the days tried that still met my limits
    replaces: str | None  # the meal it takes over; None = it is a bridge, added to the day
    before: DayPlan | None  # one example day without it, and the same day with it
    after: DayPlan | None


def fit_product(
    product: SolverIngredient,
    as_bridge: Bridge | None,
    book: list[Idea],
    days: list[date],
    limits: DailyLimits,
    aim: float,
    budget: float,
    bridges: list[Bridge],
    units: dict[int, int],
    seed: int = 0,
) -> ProductFit:
    """Can a day absorb this product, and what makes way for it?

    Approach: plan `days` independently at random, then re-solve each with the product forced
    in: as a bridge, or in place of the meal it is tagged for. Grams and the other bridges move
    to make room, so comparing one day before and after shows what it replaces. Rejected: a
    protein-per-kcal threshold, which can't say what to change. Edge case: a product that
    already has dishes is still tried on its own, so the answer doesn't depend on the LLM.
    """
    rng = random.Random(seed)
    meal = next((m for m in MAIN_MEALS if m in product.meal_tags), MAIN_MEALS[0])
    alone = Meal(Idea("product", product.name, (meal,), (product,)))
    worked, tried, example = 0, 0, None
    for n, d in enumerate(days):
        try:
            day = plan_days(book, [d], {}, limits, aim, budget, bridges, units, seed=seed + n)
        except MenuInfeasible:
            continue
        before = day.days[d]
        tried += 1
        if as_bridge is not None:
            others = [b for b in bridges if b.food.id != product.id]
            after = solve_day(
                before.meals, limits, aim, budget, [*others, as_bridge], units, product.id, rng
            )
        else:
            meals = {**before.meals, meal: alone}
            after = solve_day(meals, limits, aim, budget, bridges, units, None, rng)
        if after is not None and after.short_g == 0:
            worked += 1
            example = example or (before, after)
    share = worked / tried if tried else 0.0
    verdict = "no"
    if share >= FIT_YES_SHARE:
        verdict = "fits"
    elif share >= FIT_SOMETIMES_SHARE:
        verdict = "sometimes"
    before, after = example or (None, None)
    return ProductFit(verdict, share, None if as_bridge else meal, before, after)
