"""Meal solver: exact gram quantities for chosen ingredients within my meal limits, and a
candidate generator that samples ingredient combinations for a meal type.

Pure code, no LLM, no database: POST /solve in main.py loads ingredients and settings and calls
`generate_candidates`. Grams are whole numbers (integer program, solved by CBC through PuLP);
totals and cost are recomputed in Python from those grams and checked again against the limits.
Macros are per 100 g raw/dry (decision 0003).
Decisions: docs/decisions/0005-solver-objective.md (objective),
           docs/decisions/0006-solver-formulation.md (formulation, infeasibility, generator),
           docs/decisions/0007-ingredient-category.md (categories),
           docs/decisions/0017-unit-conversion-verdict-and-tweaks.md (tweak, Phase 6)
"""

import random
from collections import Counter
from collections.abc import Iterable
from typing import Literal

import pulp
from pydantic import BaseModel, Field, computed_field, model_validator

from app import units
from app.config import (
    COST_TIEBREAK_EPS,
    SOLVER_MAX_ATTEMPTS,
    TWEAK_MAX_FRACTION,
    TWEAK_MIN_FRACTION,
)

Objective = Literal["volume", "cost", "protein"]

NUTRIENTS = ("kcal", "protein_g", "carbs_g", "fat_g", "fibre_g")

# Each meal limit: (field on MealLimits, nutrient it limits, direction, unit for messages).
LIMITS = (
    ("kcal_max", "kcal", "max", "kcal"),
    ("protein_min", "protein_g", "min", "g protein"),
    ("fibre_min", "fibre_g", "min", "g fibre"),
    ("carbs_max", "carbs_g", "max", "g carbs"),
)

# Totals are sums of floats like 0.18 * 37; allow for float noise when re-checking limits so an
# exact boundary (protein exactly 30 g) is not reported as unmet.
_TOL = 1e-6


class SolverIngredient(BaseModel):
    """One ingredient as the solver sees it: values per 100 g plus the allowed gram range."""

    id: int
    name: str
    category: str = "other"
    role: str = "base"
    meal_tags: list[str] = []
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fibre_g: float
    price_inr_per_kg: float
    min_g: int = Field(ge=0)
    max_g: int = Field(ge=0)
    # A normal helping; the day planner stays near it (decision 0021). None = midpoint.
    usual_g: int | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.max_g < self.min_g:
            raise ValueError(f"{self.name}: max_g {self.max_g} is below min_g {self.min_g}")
        return self


class MealLimits(BaseModel):
    kcal_max: float = Field(gt=0)
    protein_min: float = Field(ge=0)
    fibre_min: float | None = Field(default=None, ge=0)
    carbs_max: float | None = Field(default=None, ge=0)


class Portion(BaseModel):
    id: int
    name: str
    category: str
    grams: int
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fibre_g: float
    cost_inr: float

    @computed_field
    @property
    def amount(self) -> str:
        return units.amount(self.name, self.grams)


class Totals(BaseModel):
    grams: int
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fibre_g: float
    cost_inr: float


class UnmetLimit(BaseModel):
    limit: str  # e.g. "protein_min"
    required: float
    closest: float  # the value in the closest-fitting solution
    gap: float  # how far off, always positive
    message: str


class SolveResult(BaseModel):
    """feasible=True: portions meet every limit. False: portions are the closest fit and
    `unmet` says which limits it misses and by how much."""

    feasible: bool
    portions: list[Portion]
    totals: Totals
    unmet: list[UnmetLimit] = []


class GenerateResult(BaseModel):
    limits: MealLimits
    objective: Objective
    candidates: list[SolveResult]
    tried: int  # combinations actually solved
    rejected: dict[str, int]  # unmet limit name -> how many rejected combinations missed it


def _active_limits(limits: MealLimits) -> list[tuple[str, str, str, str, float]]:
    return [(*spec, value) for spec in LIMITS if (value := getattr(limits, spec[0])) is not None]


def _amount(ingredients: list[SolverIngredient], grams: list, key: str):
    """Sum of a nutrient over all ingredients; works on numbers and on PuLP variables."""
    return pulp.lpSum(getattr(i, key) / 100 * g for i, g in zip(ingredients, grams, strict=True))


def _cost(ingredients: list[SolverIngredient], grams: list):
    # INR per kg -> INR per gram is / 1000.
    pairs = zip(ingredients, grams, strict=True)
    return pulp.lpSum(i.price_inr_per_kg / 1000 * g for i, g in pairs)


def _run(prob: pulp.LpProblem) -> bool:
    prob.solve(pulp.PULP_CBC_CMD(msg=False))
    return pulp.LpStatus[prob.status] == "Optimal"


def evaluate(ingredients: list[SolverIngredient], grams: list[int], limits: MealLimits):
    """Build portions and totals from whole grams in plain Python, then re-check every limit.

    The solver's own numbers are never reported: this is the code path that computes them
    (CLAUDE.md: numbers are computed in code), and the re-check is a guard against a solver or
    rounding surprise. Also used by app/recipes.py to recompute a saved recipe's totals, so a
    recipe and a solver candidate are always measured the same way.
    """
    portions = []
    for ing, g in zip(ingredients, grams, strict=True):
        values = {k: getattr(ing, k) * g / 100 for k in NUTRIENTS}
        cost = ing.price_inr_per_kg * g / 1000
        portions.append((ing, g, values, cost))
    raw = {k: sum(p[2][k] for p in portions) for k in NUTRIENTS}
    unmet = []
    for name, key, direction, unit, value in _active_limits(limits):
        gap = raw[key] - value if direction == "max" else value - raw[key]
        if gap > _TOL:
            bound = "cap" if direction == "max" else "need ≥"
            off = "over by" if direction == "max" else "short by"
            unmet.append(
                UnmetLimit(
                    limit=name,
                    required=value,
                    closest=round(raw[key], 1),
                    gap=round(gap, 1),
                    message=f"{name}: closest fit has {raw[key]:.1f} {unit}, "
                    f"{bound} {value:g} ({off} {gap:.1f})",
                )
            )
    return SolveResult(
        feasible=not unmet,
        portions=[
            Portion(
                id=ing.id,
                name=ing.name,
                category=ing.category,
                grams=g,
                cost_inr=round(cost, 2),
                **{k: round(v, 1) for k, v in values.items()},
            )
            for ing, g, values, cost in portions
        ],
        totals=Totals(
            grams=sum(grams),
            cost_inr=round(sum(p[3] for p in portions), 2),
            **{k: round(v, 1) for k, v in raw.items()},
        ),
        unmet=unmet,
    )


def solve(
    ingredients: list[SolverIngredient], limits: MealLimits, objective: Objective = "volume"
) -> SolveResult:
    """Whole-gram quantity for each ingredient within its [min_g, max_g] meeting every limit.

    Approach: integer program (one integer variable per ingredient, grams), linear limits on
    kcal / protein / fibre / carbs. Objective (decision 0005): `volume` maximises total grams
    minus a tiny cost tie-breaker; `cost` minimises INR; `protein` maximises protein grams (the
    linear stand-in for protein density under a kcal cap).

    Infeasible: re-solve an elastic copy where every meal limit gets a non-negative slack,
    minimising the sum of slack / limit (dividing makes kcal and grams comparable). The result
    then holds that closest fit, with `unmet` naming each limit it misses and by how much.
    Ingredient min/max grams are never relaxed: they define the dish.
    Rejected alternatives: continuous grams + rounding (can land 0.3 g under a floor); dropping
    one constraint at a time (more solves, no amounts, ambiguous when two limits conflict).
    Edge cases: min_g == max_g fixes that ingredient; an empty list raises ValueError.
    """
    if not ingredients:
        raise ValueError("No ingredients to solve")
    sense = pulp.LpMinimize if objective == "cost" else pulp.LpMaximize
    prob = pulp.LpProblem("meal", sense)
    grams = [
        pulp.LpVariable(f"g{n}", lowBound=i.min_g, upBound=i.max_g, cat="Integer")
        for n, i in enumerate(ingredients)
    ]
    cost = _cost(ingredients, grams)
    if objective == "cost":
        prob += cost
    elif objective == "protein":
        prob += _amount(ingredients, grams, "protein_g") - COST_TIEBREAK_EPS * cost
    else:
        prob += pulp.lpSum(grams) - COST_TIEBREAK_EPS * cost
    for name, key, direction, _unit, value in _active_limits(limits):
        amount = _amount(ingredients, grams, key)
        prob += (amount <= value) if direction == "max" else (amount >= value), name

    if not _run(prob):
        prob = pulp.LpProblem("meal_elastic", pulp.LpMinimize)
        slack_terms = []
        for name, key, direction, _unit, value in _active_limits(limits):
            s = pulp.LpVariable(f"slack_{name}", lowBound=0)
            amount = _amount(ingredients, grams, key)
            prob += (amount - s <= value) if direction == "max" else (amount + s >= value), name
            slack_terms.append(s / max(value, 1))
        prob += pulp.lpSum(slack_terms)
        if not _run(prob):  # can't happen: bounds alone are always satisfiable
            raise RuntimeError("Solver failed on the elastic model")
    return evaluate(ingredients, [round(g.value()) for g in grams], limits)


def _sort_key(objective: Objective):
    if objective == "cost":
        return lambda r: r.totals.cost_inr
    if objective == "protein":
        return lambda r: -r.totals.protein_g
    return lambda r: -r.totals.grams


def generate_candidates(
    ingredients: list[SolverIngredient],
    meal_type: str,
    limits: MealLimits,
    n: int,
    objective: Objective = "volume",
    exclude: Iterable[Iterable[int]] = (),
    seed: int | None = None,
    max_attempts: int = SOLVER_MAX_ATTEMPTS,
) -> GenerateResult:
    """Sample meals (1 protein, 1 carb, 2 vegetables, optional fat), solve each, keep feasible.

    Approach: random sampling with a seedable RNG until `n` feasible candidates or
    `max_attempts` draws. Enumerating every combination was rejected: lunch alone has tens of
    thousands (decision 0006).
    Pools: role `base` ingredients tagged for `meal_type`, by category; the fat may also be a
    `flavour` (oil, ghee), since those are the usual cooking fats.
    A combination is identified by its non-fat ingredient ids: adding or swapping the fat
    doesn't make a new meal. Combos in `exclude` (recent history; fat ids in them are ignored)
    and repeats within this run are skipped without solving.
    Edge cases: a missing pool (no carb tagged for the meal, < 2 vegetables) raises ValueError;
    if every combination is excluded, the result is empty after `max_attempts` draws.
    """
    by_id = {i.id: i for i in ingredients}

    def pool(category: str, roles: tuple[str, ...] = ("base",)) -> list[SolverIngredient]:
        return [
            i
            for i in ingredients
            if i.category == category and i.role in roles and meal_type in i.meal_tags
        ]

    proteins, carbs, vegetables = pool("protein"), pool("carb"), pool("vegetable")
    fats = pool("fat", ("base", "flavour"))
    needs = (("protein", proteins, 1), ("carb", carbs, 1), ("vegetable", vegetables, 2))
    for name, items, need in needs:
        if len(items) < need:
            raise ValueError(f"Need at least {need} base {name} ingredient(s) tagged {meal_type}")

    def key(ids: Iterable[int]) -> frozenset[int]:
        return frozenset(i for i in ids if i not in by_id or by_id[i].category != "fat")

    seen = {key(combo) for combo in exclude}
    rng = random.Random(seed)
    candidates: list[SolveResult] = []
    rejected: Counter[str] = Counter()
    tried = 0
    for _ in range(max_attempts):
        if len(candidates) >= n:
            break
        chosen = [rng.choice(proteins), rng.choice(carbs), *rng.sample(vegetables, 2)]
        if (fat := rng.choice([None, *fats])) is not None:
            chosen.append(fat)
        k = key(i.id for i in chosen)
        if k in seen:
            continue
        seen.add(k)
        tried += 1
        result = solve(chosen, limits, objective)
        if result.feasible:
            candidates.append(result)
        else:
            rejected.update(u.limit for u in result.unmet)
    return GenerateResult(
        limits=limits,
        objective=objective,
        candidates=sorted(candidates, key=_sort_key(objective)),
        tried=tried,
        rejected=dict(rejected),
    )


class TweakChange(BaseModel):
    id: int
    name: str
    from_g: int
    to_g: int


class TweakResult(BaseModel):
    """feasible=True: `result` meets every limit and the budget. False: the closest fit
    within the tweak bounds, with `result.unmet` saying what it still misses."""

    feasible: bool
    changes: list[TweakChange]  # only ingredients whose grams changed
    result: SolveResult


def tweak(
    ingredients: list[SolverIngredient],
    grams: list[int],
    limits: MealLimits,
    max_cost: float | None = None,
) -> TweakResult:
    """Smallest change to an existing recipe's grams that makes it fit (decision 0017).

    Approach: integer grams g_i within [TWEAK_MIN_FRACTION, TWEAK_MAX_FRACTION] x the recipe's
    g0_i; minimise sum |g_i - g0_i| / g0_i (each |.| as a variable d_i >= +-(g_i - g0_i)), so a
    5 g change to 10 g of oil counts as much as 50 g to 100 g of rice. Constraints: the meal
    limits plus cost <= max_cost. Infeasible: the elastic copy (as `solve`) minimises limit
    slack instead, with the change as a small tie-breaker, and the result says what's missed.
    Rejected: `solve` with the volume objective (pushes everything to a bound, not a tweak).
    Edge cases: g0 = 0 stays 0; the min/max_g on the ingredients are ignored (the recipe's
    own amounts define the dish here).
    """
    if not ingredients:
        raise ValueError("No ingredients to tweak")
    lows = [int(-(-g * TWEAK_MIN_FRACTION // 1)) for g in grams]  # ceil
    highs = [int(g * TWEAK_MAX_FRACTION) for g in grams]
    g_vars = [
        pulp.LpVariable(f"g{n}", lowBound=lo, upBound=hi, cat="Integer")
        for n, (lo, hi) in enumerate(zip(lows, highs, strict=True))
    ]
    d_vars = [pulp.LpVariable(f"d{n}", lowBound=0) for n in range(len(grams))]
    change = pulp.lpSum(d / max(g0, 1) for d, g0 in zip(d_vars, grams, strict=True))

    def build(elastic: bool) -> pulp.LpProblem:
        prob = pulp.LpProblem("tweak_elastic" if elastic else "tweak", pulp.LpMinimize)
        slack_terms = []
        specs = [(n, k, d, v) for n, k, d, _u, v in _active_limits(limits)]
        for name, key, direction, value in specs:
            amount = _amount(ingredients, g_vars, key)
            s = pulp.LpVariable(f"slack_{name}", lowBound=0) if elastic else 0
            if direction == "max":
                prob += amount - s <= value, name
            else:
                prob += amount + s >= value, name
            if elastic:
                slack_terms.append(s / max(value, 1))
        if max_cost is not None:
            s = pulp.LpVariable("slack_cost", lowBound=0) if elastic else 0
            prob += _cost(ingredients, g_vars) - s <= max_cost, "cost_max"
            if elastic:
                slack_terms.append(s / max(max_cost, 1))
        for g, d, g0 in zip(g_vars, d_vars, grams, strict=True):
            prob += d >= g - g0
            prob += d >= g0 - g
        # Elastic: missing a limit always costs more than changing amounts (weights << 1).
        prob += pulp.lpSum(slack_terms) * 1000 + change if elastic else change
        return prob

    feasible = _run(build(elastic=False))
    if not feasible and not _run(build(elastic=True)):
        raise RuntimeError("Solver failed on the elastic tweak model")
    new = [round(g.value()) for g in g_vars]
    result = evaluate(ingredients, new, limits)
    cost = result.totals.cost_inr
    if max_cost is not None and cost > max_cost + 0.005:
        result.unmet.append(
            UnmetLimit(
                limit="cost_max",
                required=max_cost,
                closest=cost,
                gap=round(cost - max_cost, 2),
                message=f"cost_max: closest fit costs ₹{cost:.2f}, budget ₹{max_cost:g} "
                f"(over by ₹{cost - max_cost:.2f})",
            )
        )
        result.feasible = False
    changes = [
        TweakChange(id=i.id, name=i.name, from_g=g0, to_g=g1)
        for i, g0, g1 in zip(ingredients, grams, new, strict=True)
        if g0 != g1
    ]
    return TweakResult(feasible=result.feasible, changes=changes, result=result)
