"""Weekly menu tests: every rule from the Phase 4 brief, lock/swap, bridge suggestion and the
shopping list. Pure functions with hand-built recipes (no database), round numbers so the
expected values are easy to check by hand. Decision: docs/decisions/0011-weekly-menu-milp.md
"""

from datetime import date, timedelta

import pytest

from app.config import MEAL_TAGS
from app.menu import (
    BridgeItem,
    DailyLimits,
    MenuInfeasible,
    MenuRecipe,
    bridge_suggestions,
    check_menu,
    day_totals,
    main_protein,
    pick_bridge,
    plan_week,
    shopping_list,
    week_dates,
)

START = date(2026, 12, 7)  # a Monday
DAYS = week_dates(START)
LOOSE = DailyLimits(protein_min=0, kcal_max=10_000)
BIG_BUDGET = 100_000


def pool(per_meal=10, proteins=3, kcal=400, protein=25, cost=50):
    """`per_meal` recipes for each meal type, main proteins cycling over `proteins` ids."""
    out = []
    rid = 1
    for meal in MEAL_TAGS:
        for n in range(per_meal):
            out.append(
                MenuRecipe(
                    id=rid,
                    name=f"{meal}-{n}",
                    meal_type=meal,
                    kcal=kcal,
                    protein_g=protein,
                    cost_inr=cost,
                    main_protein=100 + n % proteins,
                    items=[(100 + n % proteins, 100), (200, 50)],
                )
            )
            rid += 1
    return out


def assert_rules(slots, recipes, history=None, limits=LOOSE, budget=BIG_BUDGET):
    assert len(slots) == 28
    assert check_menu(slots, recipes, history or {}, limits, budget) == []


# --- main protein -----------------------------------------------------------------------


def test_main_protein_is_most_protein_grams_not_most_weight():
    # 40 g soya (52/100 g) = 20.8 g protein beats 100 g paneer (18/100 g) = 18 g.
    items = [(1, "protein", 18, 100), (2, "protein", 52, 40), (3, "carb", 12, 200)]
    assert main_protein(items) == 2


def test_main_protein_none_without_protein_category():
    assert main_protein([(3, "carb", 12, 200), (9, "other", 80, 30)]) is None


# --- plan_week: the rules ---------------------------------------------------------------


def test_full_week_meets_every_rule():
    recipes = pool()
    slots = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=1)
    assert_rules(slots, recipes)
    for (_d, meal), rid in slots.items():
        assert next(r for r in recipes if r.id == rid).meal_type == meal


def test_no_recipe_repeats_within_the_week():
    recipes = pool(per_meal=7)  # exactly 7 per meal: every one must be used once
    slots = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=2)
    assert len(set(slots.values())) == 28


def test_history_within_14_days_excluded_older_allowed():
    recipes = pool(per_meal=8)
    # Recipe 1 (breakfast) eaten 13 days before Monday's start: still inside the window for
    # Monday (13 days apart) -> must not appear on Monday. Recipes 2..? eaten 20 days ago: fine.
    history = {(START - timedelta(days=13), "breakfast"): 1}
    for seed in range(5):
        slots = plan_week(recipes, START, history, LOOSE, BIG_BUDGET, seed=seed)
        assert slots[(START, "breakfast")] != 1
        assert_rules(slots, recipes, history)


def test_history_forces_all_others_when_window_covers_whole_week():
    recipes = pool(per_meal=8)
    # Used the day before the week: 1..7 days apart from every week day -> banned all week.
    history = {(START - timedelta(days=1), "breakfast"): 3}
    slots = plan_week(recipes, START, history, LOOSE, BIG_BUDGET, seed=0)
    assert 3 not in [rid for (_d, m), rid in slots.items() if m == "breakfast"]


def test_too_few_recipes_for_no_repeat_is_infeasible_and_named():
    recipes = pool(per_meal=6)  # 6 breakfasts for 7 days
    with pytest.raises(MenuInfeasible) as exc:
        plan_week(recipes, START, {}, LOOSE, BIG_BUDGET)
    assert any("repeats within 14 days" in r for r in exc.value.reasons)


def test_same_main_protein_never_on_consecutive_days_in_a_meal_type():
    recipes = pool(per_meal=10, proteins=2)  # only 2 proteins: must alternate
    slots = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=3)
    by_id = {r.id: r for r in recipes}
    for meal in MEAL_TAGS:
        seq = [by_id[slots[(d, meal)]].main_protein for d in DAYS]
        assert all(a != b for a, b in zip(seq, seq[1:], strict=False)), (meal, seq)


def test_protein_rotation_checks_day_before_the_week():
    recipes = pool(per_meal=10, proteins=2)
    # Sunday before the week: lunch used a recipe with main protein 100 (lunch-0, id 11).
    history = {(START - timedelta(days=1), "lunch"): 11}
    slots = plan_week(recipes, START, history, LOOSE, BIG_BUDGET, seed=4)
    by_id = {r.id: r for r in recipes}
    assert by_id[slots[(START, "lunch")]].main_protein != 100


def test_single_protein_source_cannot_rotate():
    recipes = pool(per_meal=10, proteins=1)
    with pytest.raises(MenuInfeasible) as exc:
        plan_week(recipes, START, {}, LOOSE, BIG_BUDGET)
    assert any("consecutive days" in r for r in exc.value.reasons)


def test_recipe_without_protein_source_never_conflicts():
    recipes = pool(per_meal=10, proteins=1)
    for r in recipes:
        r.main_protein = None
    slots = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=0)
    assert_rules(slots, recipes)


def test_daily_kcal_cap_respected():
    recipes = pool(per_meal=10, kcal=400)
    for r in recipes:
        if r.meal_type == "dinner" and r.name.endswith(("-0", "-1", "-2")):
            r.kcal = 900  # three heavy dinners: 400 * 3 + 900 = 2100 > 1800
    limits = DailyLimits(protein_min=0, kcal_max=1800)
    slots = plan_week(recipes, START, {}, limits, BIG_BUDGET, seed=5)
    for t in day_totals(slots, {r.id: r for r in recipes}).values():
        assert t["kcal"] <= 1800
    assert_rules(slots, recipes, limits=limits)


def test_weekly_budget_respected_by_choosing_cheaper_recipes():
    recipes = pool(per_meal=10, cost=50)
    for r in recipes:
        if int(r.name.split("-")[1]) < 3:
            r.cost_inr = 500  # 3 expensive options per meal type
    budget = 28 * 50  # only affordable if every slot is a cheap one
    slots = plan_week(recipes, START, {}, LOOSE, budget, seed=6)
    assert sum(next(r for r in recipes if r.id == i).cost_inr for i in slots.values()) <= budget


def test_budget_too_small_names_the_budget():
    recipes = pool(per_meal=10, cost=50)
    with pytest.raises(MenuInfeasible) as exc:
        plan_week(recipes, START, {}, LOOSE, 28 * 50 - 1)
    assert exc.value.reasons == ["No menu fits all rules; it would fit without: the weekly budget"]


def test_protein_floor_prefers_high_protein_recipes():
    recipes = pool(per_meal=10, protein=20)
    for r in recipes:
        if r.meal_type == "lunch" and int(r.name.split("-")[1]) % 2 == 0:
            r.protein_g = 40  # 5 high-protein lunches, alternating proteins 100/102/101...
    limits = DailyLimits(protein_min=90, kcal_max=10_000)  # 3*20 + 40 = 100 >= 90 on 5 days
    slots = plan_week(recipes, START, {}, limits, BIG_BUDGET, seed=7)
    totals = day_totals(slots, {r.id: r for r in recipes})
    assert sum(1 for t in totals.values() if t["protein_g"] >= 90) == 5


def test_protein_shortfall_still_returns_a_menu():
    recipes = pool(per_meal=10, protein=20)  # 80 g a day, floor 100: short every day
    limits = DailyLimits(protein_min=100, kcal_max=10_000)
    slots = plan_week(recipes, START, {}, limits, BIG_BUDGET, seed=0)
    assert_rules(slots, recipes, limits=limits)


# --- lock and swap ----------------------------------------------------------------------


def test_locked_slots_are_kept():
    recipes = pool()
    locks = {(DAYS[2], "dinner"): 25, (DAYS[0], "breakfast"): 4}
    slots = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, locks=locks, seed=8)
    assert slots[(DAYS[2], "dinner")] == 25
    assert slots[(DAYS[0], "breakfast")] == 4
    assert_rules(slots, recipes)


def test_swap_changes_only_that_slot_and_never_picks_the_old_recipe():
    recipes = pool()
    first = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=9)
    slot = (DAYS[3], "lunch")
    locks = {s: r for s, r in first.items() if s != slot}
    for seed in range(5):
        second = plan_week(
            recipes, START, {}, LOOSE, BIG_BUDGET, locks, {slot: {first[slot]}}, seed=seed
        )
        assert second[slot] != first[slot]
        assert {s: r for s, r in second.items() if s != slot} == locks
        assert_rules(second, recipes)


def test_swap_with_no_alternative_is_infeasible():
    recipes = pool(per_meal=7)  # every lunch already used once in the week
    first = plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, seed=0)
    slot = (DAYS[0], "lunch")
    locks = {s: r for s, r in first.items() if s != slot}
    with pytest.raises(MenuInfeasible):
        plan_week(recipes, START, {}, LOOSE, BIG_BUDGET, locks, {slot: {first[slot]}})


# --- check_menu catches what the solver must never produce ------------------------------


def test_check_menu_reports_each_broken_rule():
    recipes = pool(per_meal=10, proteins=1, kcal=600, cost=100)
    first_of = {m: next(r.id for r in recipes if r.meal_type == m) for m in MEAL_TAGS}
    slots = {(d, m): first_of[m] for d in DAYS for m in MEAL_TAGS}  # same recipe all week
    errors = check_menu(slots, recipes, {}, DailyLimits(protein_min=0, kcal_max=2000), 1000)
    text = " | ".join(errors)
    assert "repeats" in text
    assert "same main protein" in text
    assert "kcal, cap 2000" in text
    assert "budget INR 1000" in text


# --- bridge suggestion ------------------------------------------------------------------

WHEY = BridgeItem(id=50, name="Whey", kcal=400, protein_g=80, price_inr_per_kg=2200)
SOYA_MILK = BridgeItem(id=51, name="Soya milk", kcal=40, protein_g=3.5, price_inr_per_kg=150)


def test_bridge_grams_round_up_to_step():
    # 11 g short / 0.8 g per g = 13.75 g -> 15 g; 15 g whey = 12 g protein, 60 kcal, INR 33.
    out = bridge_suggestions({DAYS[0]: 11}, {DAYS[0]: 1500}, 1950, 500, [WHEY], 5)
    s = out[DAYS[0]]
    assert (s.grams, s.protein_g, s.kcal, s.cost_inr) == (15, 12.0, 60.0, 33.0)


def test_bridge_exact_multiple_not_rounded_further():
    out = bridge_suggestions({DAYS[0]: 8}, {DAYS[0]: 0}, 1950, 500, [WHEY], 5)
    assert out[DAYS[0]].grams == 10


def test_bridge_picks_cheapest_per_gram_of_protein():
    # Whey: 2200/80 = 27.5 INR per g-protein-per-100g; soya milk: 150/3.5 = 42.9. Whey wins.
    out = bridge_suggestions({DAYS[0]: 10}, {DAYS[0]: 0}, 1950, 500, [SOYA_MILK, WHEY], 5)
    assert out[DAYS[0]].id == WHEY.id


def test_bridge_respects_kcal_room():
    # 10 g short: whey 15 g = 60 kcal; only 50 kcal room left -> nothing fits.
    out = bridge_suggestions({DAYS[0]: 10}, {DAYS[0]: 1900}, 1950, 500, [WHEY], 5)
    assert out[DAYS[0]] is None


def test_bridge_budget_shared_across_days():
    # Each day needs 15 g whey = INR 33; room for one only.
    short = {DAYS[0]: 10, DAYS[1]: 10}
    out = bridge_suggestions(short, {}, 1950, 40, [WHEY], 5)
    assert out[DAYS[0]] is not None
    assert out[DAYS[1]] is None


def test_pick_bridge_cheapest_per_protein_ignores_zero_protein():
    zero = BridgeItem(id=52, name="Water", kcal=0, protein_g=0, price_inr_per_kg=1)
    assert pick_bridge([SOYA_MILK, zero, WHEY]).id == WHEY.id
    assert pick_bridge([zero]) is None


def test_planner_leaves_kcal_room_for_the_bridge():
    # Two kinds of recipe per meal: "full" (500 kcal, 25 g P) fills the 2000 kcal cap exactly;
    # "light" (450 kcal, 24 g P) leaves 200 kcal. Floor 110: recipes alone give <= 100 g, so
    # whey is needed every day: 15 g (12 g P, 60 kcal) only fits on a day with a light meal.
    recipes = pool(per_meal=14, kcal=500, protein=25, cost=10)
    for r in recipes:
        if int(r.name.split("-")[1]) % 2:
            r.kcal, r.protein_g = 450, 24
    limits = DailyLimits(protein_min=110, kcal_max=2000)
    slots = plan_week(recipes, START, {}, limits, BIG_BUDGET, seed=0, bridge=WHEY)
    by_id = {r.id: r for r in recipes}
    totals = day_totals(slots, by_id)
    short = {d: 110 - t["protein_g"] for d, t in totals.items()}
    out = bridge_suggestions(
        short, {d: t["kcal"] for d, t in totals.items()}, 2000, BIG_BUDGET, [WHEY], 5
    )
    assert all(out[d] is not None for d in DAYS)
    # Without the bridge in the plan, nothing stops a 2000 kcal day with no room: here every
    # day is full and short, which is what the bridge term in the program prevents.
    full = [r for r in recipes if r.kcal == 500]
    slots = plan_week(full, START, {}, limits, BIG_BUDGET, seed=0)
    t = day_totals(slots, by_id)
    out = bridge_suggestions(
        {d: 110 - v["protein_g"] for d, v in t.items()},
        {d: v["kcal"] for d, v in t.items()},
        2000,
        BIG_BUDGET,
        [WHEY],
        5,
    )
    assert all(v is None for v in out.values())


def test_bridge_counts_against_the_weekly_budget():
    recipes = pool(per_meal=10, protein=20, cost=10)  # 80 g a day; floor 92 -> 15 g whey/day
    limits = DailyLimits(protein_min=92, kcal_max=10_000)
    # Budget: meals 280 + room for whey on 3 days only (15 g = INR 33).
    slots = plan_week(recipes, START, {}, limits, 280 + 3 * 33, seed=0, bridge=WHEY)
    assert_rules(slots, recipes, limits=limits, budget=280 + 3 * 33)


def test_no_bridge_entry_for_days_meeting_the_floor():
    out = bridge_suggestions({DAYS[0]: 0, DAYS[1]: -5}, {}, 1950, 500, [WHEY], 5)
    assert out == {}


# --- shopping list ----------------------------------------------------------------------


def test_shopping_sums_across_week_and_rounds_up():
    ings = {1: ("Paneer", 400), 2: ("Rice", 60), 3: ("Spinach", 40)}
    entries = [(1, 30), (1, 19), (2, 50), (3, 26), (3, 25)]  # 49 g, 50 g, 51 g
    rows = {r["name"]: r for r in shopping_list(entries, ings, 50)}
    assert rows["Paneer"]["grams_needed"] == 49
    assert rows["Paneer"]["grams_to_buy"] == 50
    assert rows["Rice"]["grams_to_buy"] == 50
    assert rows["Spinach"]["grams_to_buy"] == 100
    # Cost is for what I buy: 50 g paneer at INR 400/kg = INR 20; 100 g spinach = INR 4.
    assert rows["Paneer"]["cost_inr"] == 20.0
    assert rows["Spinach"]["cost_inr"] == 4.0


def test_shopping_step_is_configurable_and_sorted_by_name():
    ings = {1: ("b", 100), 2: ("A", 100)}
    rows = shopping_list([(1, 120), (2, 10)], ings, 100)
    assert [r["name"] for r in rows] == ["A", "b"]
    assert [r["grams_to_buy"] for r in rows] == [100, 200]
