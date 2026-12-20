"""Planner tests: daily limits, variety rules, eggs and Sundays, bridges, locks, ratings and the
product check. Uses the real seed foods and dish book (no database, no network), because whether
my targets are reachable depends on them.
Decision: docs/decisions/0022-dish-book-and-bridges.md
"""

import csv
from collections import Counter
from datetime import date, timedelta

import pytest

from app.config import (
    BRIDGE_PORTIONS,
    BUDGET_MIN_SHARE,
    BUDGET_TRIES,
    DAILY_PROTEIN_AIM,
    DEFAULT_SETTINGS,
    DISHES_CSV,
    MAIN_MEALS,
    MENU_BASE_MAX_DAYS,
    MENU_REPEAT_MIN_DAYS,
    SEED_CSV,
)
from app.menu import DailyLimits, MenuInfeasible, MenuRecipe, week_dates
from app.planner import (
    Bridge,
    DayPlan,
    Idea,
    Meal,
    Plan,
    bridge_for,
    fit_product,
    is_bean,
    is_bridge,
    is_egg,
    plan_days,
    plan_to_budget,
    portion_for,
    solve_day,
    unit_for,
)
from app.solver import SolverIngredient
from app.validation import parse_csv

START = date(2026, 12, 7)  # a Monday
DAYS = week_dates(START)
THURSDAY = DAYS[3]
MINE = DailyLimits(
    protein_min=DEFAULT_SETTINGS["daily_protein_min"], kcal_max=DEFAULT_SETTINGS["daily_kcal_max"]
)
BUDGET = DEFAULT_SETTINGS["daily_budget_inr"]


def food(id, name, category, kcal, protein, price=100, serving=None, **kw) -> SolverIngredient:
    low, usual, high = portion_for(name, category, kcal, protein, serving)
    values = {"role": "base", "meal_tags": list(MAIN_MEALS), "carbs_g": 0, "fat_g": 0, "fibre_g": 0}
    return SolverIngredient(
        id=id,
        name=name,
        category=category,
        kcal=kcal,
        protein_g=protein,
        price_inr_per_kg=price,
        min_g=low,
        usual_g=usual,
        max_g=high,
        **{**values, **kw},
    )


def load_foods() -> dict[str, SolverIngredient]:
    rows, errors = parse_csv(SEED_CSV.read_text(encoding="utf-8"))
    assert errors == []
    out = {}
    for n, r in enumerate(rows, start=1):
        low, usual, high = portion_for(r.name, r.category, r.kcal, r.protein_g)
        values = r.model_dump(exclude={"notes"})
        out[r.name] = SolverIngredient(id=n, min_g=low, usual_g=usual, max_g=high, **values)
    return out


def load_book(foods) -> list[Idea]:
    with DISHES_CSV.open(encoding="utf-8", newline="") as f:
        return [
            Idea(
                f"d{n}",
                r["name"],
                tuple(m.strip() for m in r["meal_types"].split(";")),
                tuple(foods[i.strip()] for i in r["ingredients"].split(";")),
            )
            for n, r in enumerate(csv.DictReader(f), start=1)
        ]


FOODS = load_foods()
BOOK = load_book(FOODS)
BRIDGES = [bridge_for(f) for f in FOODS.values() if f.role == "bridge" or f.name in BRIDGE_PORTIONS]
UNITS = {f.id: unit_for(f.name) for f in FOODS.values()}


def plan(days=DAYS, planned=None, book=BOOK, seed=1, **kw):
    args = {"bridges": BRIDGES, "units": UNITS, **kw}
    return plan_days(book, days, planned or {}, MINE, DAILY_PROTEIN_AIM, BUDGET, seed=seed, **args)


def total(day, per_100) -> float:
    """A day's total recomputed from its grams, not from what the planner reports."""
    out = sum(per_100(f) * g / 100 for f, g in day.bridges)
    for m in day.meals.values():
        out += sum(per_100(f) * g / 100 for f, g in zip(m.idea.ingredients, m.grams, strict=True))
    return out


@pytest.fixture(scope="module")
def weeks():
    """Four weeks in a row, each seeing the ones before: one dict of date -> DayPlan."""
    planned, out = {}, {}
    for w in range(4):
        days = week_dates(START + timedelta(days=7 * w))
        p = plan(days, planned, seed=w)
        out.update(p.days)
        planned.update({(d, m): x for d, day in p.days.items() for m, x in day.meals.items()})
    return out


# --- limits -------------------------------------------------------------------------------


def test_every_day_meets_my_limits(weeks):
    assert len(weeks) == 24
    for day in weeks.values():
        assert total(day, lambda f: f.kcal) <= MINE.kcal_max
        assert total(day, lambda f: f.protein_g) >= MINE.protein_min
        assert total(day, lambda f: f.price_inr_per_kg / 10) <= BUDGET
        assert day.short_g == 0


def test_grams_stay_in_range_and_eggs_come_whole(weeks):
    for day in weeks.values():
        for m in day.meals.values():
            for f, g in zip(m.idea.ingredients, m.grams, strict=True):
                assert f.min_g <= g <= f.max_g
                assert g % UNITS[f.id] == 0


def test_at_most_one_scoop_a_day(weeks):
    for day in weeks.values():
        assert sum(g for f, g in day.bridges if f.name == "Whey scoop") in (0, 36)


# --- variety ------------------------------------------------------------------------------


def test_no_sundays_and_no_eggs_on_thursdays(weeks):
    assert {d.weekday() for d in weeks} == {0, 1, 2, 3, 4, 5}
    eggs = [
        d
        for d, day in weeks.items()
        for m in day.meals.values()
        if any(is_egg(f.name) for f in m.idea.ingredients)
    ]
    assert eggs and all(d.weekday() != 3 for d in eggs)


def test_dishes_do_not_come_back_soon(weeks):
    seen = {}
    for d, day in sorted(weeks.items()):
        for m in day.meals.values():
            if m.idea.key in seen:
                assert (d - seen[m.idea.key]).days >= MENU_REPEAT_MIN_DAYS
            seen[m.idea.key] = d


def test_bases_differ_within_a_day_and_rotate(weeks):
    for d, day in weeks.items():
        bases = [m.idea.base.id for m in day.meals.values() if m.idea.base]
        assert len(bases) == len(set(bases))
        assert sum(is_bean(m.idea.base.name) for m in day.meals.values() if m.idea.base) <= 1
        after = weeks.get(d + timedelta(days=1))
        for slot, m in day.meals.items():
            if after and m.idea.base and after.meals[slot].idea.base:
                assert m.idea.base.id != after.meals[slot].idea.base.id
    for w in range(4):
        week = week_dates(START + timedelta(days=7 * w))
        used = Counter(
            m.idea.base.name for d in week for m in weeks[d].meals.values() if m.idea.base
        )
        assert max(used.values()) <= MENU_BASE_MAX_DAYS
        assert len(used) >= 5


def test_seed_repeats_and_changes_the_plan():
    def names(p):
        return [m.idea.name for day in p.days.values() for m in day.meals.values()]

    assert names(plan(seed=3)) == names(plan(seed=3))
    assert names(plan(seed=3)) != names(plan(seed=4))


# --- ratings, locks, swaps ----------------------------------------------------------------


def test_never_is_never_and_less_is_rarer():
    tofu = FOODS["Tofu (firm)"]

    def times(weight):
        book = [
            Idea(x.key, x.name, x.meals, x.ingredients, weight if tofu in x.ingredients else 1)
            for x in BOOK
        ]
        meals = [
            m
            for s in range(6)
            for d in plan(book=book, seed=s).days.values()
            for m in d.meals.values()
        ]
        return sum(tofu in m.idea.ingredients for m in meals)

    assert times(0) == 0
    assert 0 < times(0.3) < times(1)


def test_locked_meal_keeps_its_grams():
    first = plan().days[DAYS[0]]
    m = first.meals["lunch"]
    saved = MenuRecipe(
        id=7, name=m.idea.name, meal_type="lunch", kcal=500, protein_g=40, cost_inr=80
    )
    locked = Meal(m.idea, fixed=saved)
    again = plan([DAYS[0]], {(DAYS[0], "lunch"): locked}, seed=9).days[DAYS[0]]
    assert again.meals["lunch"] is locked
    assert again.short_g == 0


def test_swap_bans_the_old_dish_and_keeps_the_others():
    first = plan().days[DAYS[0]]
    old = first.meals["dinner"].idea
    kept = {(DAYS[0], m): Meal(first.meals[m].idea) for m in ("breakfast", "lunch")}
    new = plan([DAYS[0]], kept, banned=frozenset({old.key}), seed=2).days[DAYS[0]]
    assert new.meals["dinner"].idea.key != old.key
    for m in ("breakfast", "lunch"):
        assert new.meals[m].idea.key == first.meals[m].idea.key


def test_undo_plans_the_day_with_the_dishes_it_had():
    first = plan().days[DAYS[0]]
    back = {(DAYS[0], m): Meal(x.idea) for m, x in first.meals.items()}
    again = plan([DAYS[0]], back, seed=5).days[DAYS[0]]
    assert {m: x.idea.key for m, x in again.meals.items()} == {
        m: x.idea.key for m, x in first.meals.items()
    }
    assert again.short_g == 0


def test_a_day_that_cannot_be_planned_says_why():
    with pytest.raises(MenuInfeasible, match="not enough dishes"):
        plan(book=BOOK[:2])
    with pytest.raises(MenuInfeasible, match="kcal cap and budget"):
        plan_days(BOOK, DAYS, {}, MINE, 150, 20, BRIDGES, UNITS, seed=1)


# --- weekly budget, priced like the shopping list (0024) ------------------------------------


def fake_plan(short=0.0) -> Plan:
    return Plan({d: DayPlan({}, (), short, 130 - short, 1600) for d in DAYS})


def test_budget_tightens_until_the_shopping_fits():
    asked = []

    def plan_at(budget, _attempt):
        asked.append(budget)
        return fake_plan()

    costs = iter([1740, 1692, 1680])
    plan_to_budget(plan_at, lambda _p: next(costs), 280, 1680)
    assert asked == [280, 270, 268]  # lowered by the overshoot per day; exactly on budget passes


def test_budget_never_costs_protein_and_never_leaves_me_without_a_menu():
    good, missing = fake_plan(), fake_plan(short=3)
    plans = {0: good}
    cost = {id(good): 1700, id(missing): 1500}
    got = plan_to_budget(lambda _b, n: plans.get(n, missing), lambda p: cost[id(p)], 280, 1680)
    assert got is good  # over budget but reaches the floor

    def too_tight(_budget, attempt):
        if attempt:
            raise MenuInfeasible(["nothing fits"])
        return good

    assert plan_to_budget(too_tight, lambda _p: 1700, 280, 1680) is good


def test_cheap_week_short_of_protein_is_drawn_again():
    plans = [fake_plan(short=0.1), fake_plan()]
    assert plan_to_budget(lambda _b, n: plans[n], lambda _p: 1500, 280, 1680) is plans[1]


def test_budget_has_a_lower_limit():
    asked = []
    plan_to_budget(lambda b, _n: asked.append(b) or fake_plan(), lambda _p: 9999, 280, 1680)
    assert min(asked) == 280 * BUDGET_MIN_SHARE
    assert len(asked) == BUDGET_TRIES


# --- bridges ------------------------------------------------------------------------------


def day_of(*foods):
    return {
        m: Meal(Idea(f"d{n}", f.name, (m,), (f,)))
        for n, (m, f) in enumerate(zip(MAIN_MEALS, foods, strict=True))
    }


TOFU, SOYA, PANEER = (FOODS[n] for n in ("Tofu (firm)", "Soya chunks (dry)", "Low-fat paneer"))


def test_no_bridge_when_meals_reach_the_aim():
    low = DailyLimits(protein_min=60, kcal_max=1650)
    day = solve_day(day_of(TOFU, SOYA, PANEER), low, 60, 1000, BRIDGES, UNITS)
    assert day.bridges == () and day.protein_g >= 60


def test_bridge_fills_a_gap_and_the_rest_is_reported():
    rice = FOODS["Rice (white)"]
    day = solve_day(day_of(rice, rice, rice), MINE, 150, 1000, BRIDGES, UNITS)
    assert {f.name for f, _g in day.bridges} == {"Whey scoop", "Hung curd (home-made)"}
    assert day.short_g == pytest.approx(MINE.protein_min - day.protein_g, abs=0.06)
    assert day.short_g > 0


def test_at_most_one_packaged_snack_in_whole_servings():
    bars = [
        bridge_for(food(900 + n, f"Bar {n}", "other", 350, 33, serving=60), 60) for n in range(3)
    ]
    rice = FOODS["Rice (white)"]
    day = solve_day(day_of(rice, rice, rice), MINE, 150, 1000, bars, UNITS)
    assert [g for _f, g in day.bridges] == [60]


# --- portions for foods I add ---------------------------------------------------------------


def test_portion_for_a_new_protein_food_comes_from_its_numbers():
    # 30 g protein at most: tempeh (20 g, 190 kcal per 100 g) gives at most 150 g.
    low, usual, high = portion_for("Tempeh", "protein", 190, 20)
    assert high == 150 and 0 < low < usual < high


def test_snack_only_foods_are_bridges():
    bar = food(901, "Protein bar", "other", 350, 33, meal_tags=["snack"])
    assert is_bridge(bar) and is_bridge(FOODS["Whey scoop"])
    assert not is_bridge(TOFU) and not is_bridge(FOODS["Cooking oil"])


def test_portion_for_a_serving_is_whole_servings():
    low, usual, high = portion_for("Protein bar", "other", 350, 33, 60)
    assert low == usual == 60 and high % 60 == 0
    assert unit_for("Protein bar", 60) == 60


# --- product check ------------------------------------------------------------------------


def fit(product, bridge: Bridge | None):
    return fit_product(product, bridge, BOOK, DAYS, MINE, DAILY_PROTEIN_AIM, BUDGET, BRIDGES, UNITS)


def test_protein_bar_fits_and_the_example_day_contains_it():
    bar = food(901, "Protein bar", "other", 350, 33, 800, serving=60, role="bridge")
    out = fit(bar, bridge_for(bar, 60))
    assert out.verdict == "fits" and out.replaces is None
    assert bar not in [f for f, _g in out.before.bridges]
    assert (bar, 60) in out.after.bridges
    assert out.after.kcal <= MINE.kcal_max and out.after.short_g == 0


def test_a_big_sweet_snack_does_not_fit():
    cake = food(902, "Cake slice", "other", 450, 4, 800, serving=200, role="bridge")
    out = fit(cake, bridge_for(cake, 200))
    assert out.verdict == "no" and out.after is None


def test_a_base_product_replaces_the_meal_it_is_tagged_for():
    drink = food(903, "Protein drink", "protein", 60, 10, 200, serving=250, meal_tags=["breakfast"])
    out = fit(drink, None)
    assert out.replaces == "breakfast"


def test_must_puts_the_product_in_the_day():
    day = plan([DAYS[0]], must=FOODS["Eggs"].id).days[DAYS[0]]
    assert any(is_egg(f.name) for m in day.meals.values() for f in m.idea.ingredients)
    with pytest.raises(MenuInfeasible):
        plan([THURSDAY], must=FOODS["Eggs"].id)
