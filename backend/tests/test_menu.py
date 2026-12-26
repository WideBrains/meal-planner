"""Menu rule tests: every rule `check_menu` re-checks, week dates and the shopping list.
Pure functions with hand-built recipes (no database), round numbers so the expected values are
easy to check by hand. Building the week is tested in test_planner.py.
Decisions: docs/decisions/0012-menu-history-and-daily-limits.md,
           docs/decisions/0022-dish-book-and-bridges.md
"""

from datetime import date, timedelta

from app.config import MAIN_MEALS
from app.menu import (
    BridgeItem,
    DailyLimits,
    MenuRecipe,
    buy_instead,
    check_menu,
    day_totals,
    main_protein,
    pick_bridge,
    shopping_list,
    week_dates,
    week_start,
)
from app.prep import Dish, night_before, quick_note

START = date(2026, 12, 7)  # a Monday
DAYS = week_dates(START)
LOOSE = DailyLimits(protein_min=0, kcal_max=10_000)
BIG_BUDGET = 100_000


def pool(per_meal=10, proteins=3, kcal=400, protein=25, cost=50):
    """`per_meal` recipes for each meal type, main proteins cycling over `proteins` ids."""
    out = []
    rid = 1
    for meal in MAIN_MEALS:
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


# --- main protein -----------------------------------------------------------------------


def test_main_protein_is_most_protein_grams_not_most_weight():
    # 40 g soya (52/100 g) = 20.8 g protein beats 100 g paneer (18/100 g) = 18 g.
    items = [(1, "protein", 18, 100), (2, "protein", 52, 40), (3, "carb", 12, 200)]
    assert main_protein(items) == 2


def test_main_protein_none_without_protein_category():
    assert main_protein([(3, "carb", 12, 200), (9, "other", 80, 30)]) is None


# --- check_menu: each rule at its edge ---------------------------------------------------


def week_of(recipes):
    """A valid week: recipe n for day n of each meal type (proteins cycle, so they rotate)."""
    by_meal = {m: [r.id for r in recipes if r.meal_type == m] for m in MAIN_MEALS}
    return {(d, m): by_meal[m][n] for n, d in enumerate(DAYS) for m in MAIN_MEALS}


def test_valid_week_has_no_errors():
    recipes = pool()
    assert check_menu(week_of(recipes), recipes, {}, LOOSE, BIG_BUDGET) == []


def test_repeat_window_is_7_days():
    recipes = pool()
    slots = week_of(recipes)  # recipe 1 is Monday's breakfast
    for days_ago, broken in ((6, True), (7, False)):
        history = {(START - timedelta(days=days_ago), "breakfast"): 1}
        errors = check_menu(slots, recipes, history, LOOSE, BIG_BUDGET)
        assert any("repeats" in e for e in errors) is broken


def test_same_dish_counts_as_a_repeat_even_with_other_grams():
    recipes = pool()
    recipes[0].dish_id = recipes[1].dish_id = 5  # Monday's and Tuesday's breakfast
    errors = check_menu(week_of(recipes), recipes, {}, LOOSE, BIG_BUDGET)
    assert len(errors) == 1 and "repeats" in errors[0]


def test_bridges_may_repeat_every_day():
    recipes = pool()
    scoop = MenuRecipe(
        id=99, name="Whey", meal_type="snack", kcal=140, protein_g=25, cost_inr=90, items=[(7, 36)]
    )
    slots = week_of(recipes) | {(d, "snack"): 99 for d in DAYS}
    assert check_menu(slots, [*recipes, scoop], {}, LOOSE, BIG_BUDGET) == []


def test_eggs_only_flagged_on_thursday():
    recipes = pool()
    egg = 300
    for r in (recipes[2], recipes[3]):  # Wednesday's and Thursday's breakfast
        r.items = [(egg, 100)]
    errors = check_menu(week_of(recipes), recipes, {}, LOOSE, BIG_BUDGET, frozenset({egg}))
    assert len(errors) == 1 and errors[0].startswith("Thu") and "eggs" in errors[0]


def test_week_is_monday_to_saturday():
    assert [d.weekday() for d in DAYS] == [0, 1, 2, 3, 4, 5]
    assert week_start(DAYS[5]) == START  # Saturday still belongs to this week
    assert week_start(START + timedelta(days=6)) == START + timedelta(days=7)  # Sunday: the next


def test_protein_rotation_checks_day_before_the_week():
    recipes = pool()
    slots = week_of(recipes)  # Monday lunch: lunch-0, main protein 100
    history = {(START - timedelta(days=1), "lunch"): 20}  # lunch-9: also protein 100
    errors = check_menu(slots, recipes, history, LOOSE, BIG_BUDGET)
    assert len(errors) == 1 and "same main protein" in errors[0]


def test_daily_kcal_and_budget_exactly_at_the_limit_pass():
    recipes = pool(kcal=400, cost=50)
    slots = week_of(recipes)
    at = DailyLimits(protein_min=0, kcal_max=1200)
    assert check_menu(slots, recipes, {}, at, 18 * 50) == []
    under = DailyLimits(protein_min=0, kcal_max=1199)
    assert len(check_menu(slots, recipes, {}, under, 18 * 50 - 1)) == 7  # 6 days + budget


def test_day_totals_sum_the_meals():
    recipes = pool(kcal=400, protein=25, cost=50)
    t = day_totals(week_of(recipes), {r.id: r for r in recipes})
    assert t[START] == {"kcal": 1200, "protein_g": 75, "cost_inr": 150}


# --- check_menu catches what the solver must never produce ------------------------------


def test_check_menu_reports_each_broken_rule():
    recipes = pool(per_meal=10, proteins=1, kcal=600, cost=100)
    first_of = {m: next(r.id for r in recipes if r.meal_type == m) for m in MAIN_MEALS}
    slots = {(d, m): first_of[m] for d in DAYS for m in MAIN_MEALS}  # same recipe all week
    errors = check_menu(slots, recipes, {}, DailyLimits(protein_min=0, kcal_max=1700), 1000)
    text = " | ".join(errors)
    assert "repeats" in text
    assert "same main protein" in text
    assert "kcal, cap 1700" in text
    assert "₹1000 budget" in text


# --- the Import page's scoop ------------------------------------------------------------------

WHEY = BridgeItem(id=50, name="Whey", kcal=400, protein_g=80, price_inr_per_kg=2200)
SOYA_MILK = BridgeItem(id=51, name="Soya milk", kcal=40, protein_g=3.5, price_inr_per_kg=150)


def test_pick_bridge_most_protein_per_kcal_ignores_zero_protein():
    zero = BridgeItem(id=52, name="Water", kcal=0, protein_g=0, price_inr_per_kg=1)
    # Cheap chips: 25 g protein for 440 kcal. Cheaper per gram than whey, but too many kcal.
    chips = BridgeItem(id=53, name="Chips", kcal=440, protein_g=25, price_inr_per_kg=300)
    assert pick_bridge([chips, SOYA_MILK, zero, WHEY]).id == WHEY.id
    assert pick_bridge([zero]) is None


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


def test_shopping_buys_milk_for_hung_curd_and_whole_servings():
    names = {1: "Milk (low fat)", 2: "Hung curd (home-made)", 3: "Protein bar"}
    entries = buy_instead([(1, 100), (2, 200), (3, 60)], names)
    assert entries == [(1, 100), (1, 500), (3, 60)]
    ings = {1: ("Milk", 65), 3: ("Bar", 1000)}
    rows = {r["name"]: r["grams_to_buy"] for r in shopping_list(entries, ings, 50, {3: 60})}
    assert rows == {"Milk": 600, "Bar": 60}
    # Without milk in my foods there is nothing to swap to.
    assert buy_instead([(2, 200)], {2: "Hung curd (home-made)"}) == [(2, 200)]


# --- evening-before jobs (0025) --------------------------------------------------------------

CHILLA = Dish(
    "Moong chilla", ("Soak the dal, then grind it.",), (("Moong dal (dry)", "protein", 60),)
)
SOUP = Dish("Moong soup", ("Boil the dal until soft.",), (("Moong dal (dry)", "protein", 50),))


def test_prep_soaks_dal_only_when_the_dish_does():
    [task] = night_before([CHILLA, SOUP], [])
    assert task.title == "Soak 60 g moong dal"
    assert task.detail == "At least 4 hours, overnight is fine. For Moong chilla"


def test_prep_always_soaks_big_beans_and_adds_up_the_day():
    rajma = (("Rajma (dry)", "protein", 70), ("Green beans", "vegetable", 80))
    [task] = night_before([Dish("A", ("Cook.",), rajma), Dish("B", ("Cook.",), rajma)], [])
    assert task.title == "Soak 140 g rajma"
    assert "8 hours" in task.detail and task.detail.endswith("For A, B")


def test_prep_hangs_curd_for_dishes_and_top_up_together():
    raita = Dish("Raita", ("Mix.",), (("Hung curd (home-made)", "protein", 100),))
    [task] = night_before([raita], [("Hung curd (home-made)", 200), ("Whey scoop", 36)])
    assert task.title == "Hang curd to get 300 g"
    assert "750 ml milk" in task.detail


def test_soya_is_a_note_on_the_meal_not_an_evening_job():
    items = (("Eggs", "protein", 100), ("Soya chunks (dry)", "protein", 50))
    stir_fry = Dish("Stir-fry", ("Soak and squeeze the soya chunks.",), items)
    assert night_before([stir_fry], []) == []
    assert "15 minutes" in quick_note(stir_fry)
    assert quick_note(SOUP) is None


def test_prep_shows_other_overnight_steps_as_written():
    tofu = Dish("Tofu tikka", ("Marinate the tofu overnight.",), (("Tofu (firm)", "protein", 200),))
    assert [t.title for t in night_before([tofu], [])] == ["Marinate the tofu overnight."]


def test_amounts_use_kitchen_units_but_shop_by_weight_or_volume():
    """Display units (decision 0027): counts whole, spoons in halves, milk in ml and L."""
    from app.units import amount, shop_amount

    assert amount("Milk (low fat)", 250) == "250 ml"
    assert shop_amount("Milk (low fat)", 3350) == "3.35 L"
    assert amount("Eggs", 100) == "2 eggs"
    assert amount("Whey scoop", 36) == "1 scoop"
    assert amount("Cooking oil", 7) == "1½ tsp"
    assert shop_amount("Cooking oil", 92) == "100 ml"
    assert shop_amount("Ghee", 10) == "10 g"
    assert amount("Paneer (full fat)", 1500) == "1.5 kg"
