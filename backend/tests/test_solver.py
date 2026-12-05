"""Solver tests: feasible, infeasible and boundary cases, objectives, candidate generator.

Pure functions with hand-built ingredients (no database), so the numbers are easy to check by
hand. Values are per 100 g, like the real data (decision 0003).
"""

import pytest

from app.solver import MealLimits, SolverIngredient, generate_candidates, solve


def ing(id, name, kcal, protein, carbs=0.0, fat=0.0, fibre=0.0, price=100.0, lo=0, hi=200, **kw):
    return SolverIngredient(
        id=id,
        name=name,
        kcal=kcal,
        protein_g=protein,
        carbs_g=carbs,
        fat_g=fat,
        fibre_g=fibre,
        price_inr_per_kg=price,
        min_g=lo,
        max_g=hi,
        **kw,
    )


# 10 g protein / 100 kcal per 100 g: easy arithmetic.
PROTEIN = ing(1, "Protein", kcal=100, protein=10, fibre=2, price=300)
# 0 protein, 200 kcal, 40 g carbs per 100 g.
CARB = ing(2, "Carb", kcal=200, protein=0, carbs=40, fibre=1, price=50)
# Low kcal vegetable, cheap.
VEG = ing(3, "Veg", kcal=20, protein=1, carbs=4, fibre=3, price=40)


def assert_within(result, limits):
    t = result.totals
    assert t.kcal <= limits.kcal_max + 1e-6
    assert t.protein_g >= limits.protein_min - 1e-6
    if limits.fibre_min is not None:
        assert t.fibre_g >= limits.fibre_min - 1e-6
    if limits.carbs_max is not None:
        assert t.carbs_g <= limits.carbs_max + 1e-6


# --- feasible ------------------------------------------------------------------------------


def test_feasible_meets_limits_and_bounds_with_whole_grams():
    ings = [PROTEIN, CARB, VEG]
    limits = MealLimits(kcal_max=500, protein_min=20, fibre_min=5, carbs_max=80)
    r = solve(ings, limits)
    assert r.feasible and r.unmet == []
    assert_within(r, limits)
    for p, i in zip(r.portions, ings, strict=True):
        assert isinstance(p.grams, int)
        assert i.min_g <= p.grams <= i.max_g


def test_totals_and_cost_are_recomputed_from_grams():
    r = solve([PROTEIN, CARB, VEG], MealLimits(kcal_max=500, protein_min=20))
    grams = {p.name: p.grams for p in r.portions}
    kcal = grams["Protein"] * 1.0 + grams["Carb"] * 2.0 + grams["Veg"] * 0.2
    cost = grams["Protein"] * 0.3 + grams["Carb"] * 0.05 + grams["Veg"] * 0.04
    assert r.totals.kcal == pytest.approx(kcal, abs=0.05)
    assert r.totals.cost_inr == pytest.approx(cost, abs=0.005)
    assert r.totals.grams == sum(grams.values())


def test_volume_objective_fills_with_low_kcal_food_first():
    # Veg is maxed (200 g) because it adds the most grams per kcal.
    r = solve([PROTEIN, CARB, VEG], MealLimits(kcal_max=500, protein_min=20))
    assert {p.name: p.grams for p in r.portions}["Veg"] == 200


def test_cost_objective_is_cheaper_and_smaller_than_volume():
    ings, limits = [PROTEIN, CARB, VEG], MealLimits(kcal_max=500, protein_min=20)
    cheap, big = solve(ings, limits, "cost"), solve(ings, limits, "volume")
    assert cheap.feasible and big.feasible
    assert cheap.totals.cost_inr <= big.totals.cost_inr
    assert big.totals.grams >= cheap.totals.grams


def test_protein_objective_maximises_protein():
    ings, limits = [PROTEIN, CARB, VEG], MealLimits(kcal_max=500, protein_min=20)
    best = solve(ings, limits, "protein")
    assert best.totals.protein_g >= solve(ings, limits, "volume").totals.protein_g
    assert best.totals.protein_g >= solve(ings, limits, "cost").totals.protein_g


# --- infeasible: which limit can't be met --------------------------------------------------


def test_infeasible_protein_reports_shortfall():
    # Max protein possible: 200 g * 10% + 200 g * 1% = 22 g.
    r = solve([PROTEIN, VEG], MealLimits(kcal_max=1000, protein_min=30))
    assert not r.feasible
    assert [u.limit for u in r.unmet] == ["protein_min"]
    assert r.unmet[0].closest == pytest.approx(22)
    assert r.unmet[0].gap == pytest.approx(8)
    assert "short by 8.0" in r.unmet[0].message


def test_infeasible_kcal_when_minimum_grams_exceed_cap():
    # The carb's minimum 150 g alone is 300 kcal.
    carb = ing(2, "Carb", kcal=200, protein=0, carbs=40, lo=150, hi=200)
    r = solve([PROTEIN, carb], MealLimits(kcal_max=250, protein_min=0))
    assert not r.feasible
    assert [u.limit for u in r.unmet] == ["kcal_max"]
    assert r.unmet[0].gap == pytest.approx(50)
    assert {p.name: p.grams for p in r.portions}["Carb"] == 150  # bounds never relaxed


def test_infeasible_fibre_min():
    # Max fibre: 200*2% + 200*1% = 6 g.
    r = solve([PROTEIN, CARB], MealLimits(kcal_max=2000, protein_min=0, fibre_min=10))
    assert [u.limit for u in r.unmet] == ["fibre_min"]
    assert r.unmet[0].gap == pytest.approx(4)


def test_infeasible_carbs_max():
    carb = ing(2, "Carb", kcal=200, protein=0, carbs=40, lo=100, hi=200)  # >= 40 g carbs
    r = solve([PROTEIN, carb], MealLimits(kcal_max=2000, protein_min=0, carbs_max=30))
    assert [u.limit for u in r.unmet] == ["carbs_max"]
    assert r.unmet[0].gap == pytest.approx(10)


def test_conflicting_kcal_and_protein_reports_at_least_one():
    # 30 g protein needs 300 kcal of PROTEIN; cap is 200.
    r = solve([PROTEIN], MealLimits(kcal_max=200, protein_min=30))
    assert not r.feasible
    assert {u.limit for u in r.unmet} <= {"kcal_max", "protein_min"}
    assert r.unmet


def test_empty_ingredient_list_raises():
    with pytest.raises(ValueError):
        solve([], MealLimits(kcal_max=500, protein_min=0))


# --- boundaries ----------------------------------------------------------------------------


def test_protein_exactly_reachable_only_at_max_grams():
    # 200 g * 10% + 200 g * 1% = 22 g exactly.
    r = solve([PROTEIN, VEG], MealLimits(kcal_max=1000, protein_min=22))
    assert r.feasible
    assert [p.grams for p in r.portions] == [200, 200]


def test_kcal_exactly_at_cap_is_feasible():
    fixed = ing(1, "Fixed", kcal=100, protein=10, lo=150, hi=150)
    r = solve([fixed], MealLimits(kcal_max=150, protein_min=15))
    assert r.feasible
    assert r.totals.kcal == 150 and r.totals.protein_g == 15


def test_one_kcal_over_cap_is_infeasible():
    fixed = ing(1, "Fixed", kcal=100, protein=10, lo=151, hi=151)
    r = solve([fixed], MealLimits(kcal_max=150, protein_min=0))
    assert not r.feasible and r.unmet[0].gap == pytest.approx(1)


def test_min_equals_max_fixes_grams():
    fixed = ing(3, "Veg", kcal=20, protein=1, lo=80, hi=80)
    r = solve([PROTEIN, fixed], MealLimits(kcal_max=500, protein_min=10))
    assert {p.name: p.grams for p in r.portions}["Veg"] == 80


def test_max_below_min_is_rejected():
    with pytest.raises(ValueError):
        ing(9, "Bad", kcal=1, protein=0, lo=50, hi=10)


# --- candidate generator -------------------------------------------------------------------


def pool():
    """Lunch pool: 2 proteins, 2 carbs, 3 vegetables, 1 fat; plus decoys that must never
    appear (wrong meal tag, bridge role, 'other' category)."""
    lunch, both = ["lunch"], ["lunch", "dinner"]
    g = {"protein": (30, 200), "carb": (20, 150), "vegetable": (50, 250), "fat": (5, 20)}

    def mk(id, name, cat, kcal, protein, carbs, fat, role="base", tags=lunch):
        lo, hi = g.get(cat, (0, 30))
        return ing(id, name, kcal, protein, carbs, fat, fibre=2, lo=lo, hi=hi,
                   category=cat, role=role, meal_tags=tags)  # fmt: skip

    return [
        mk(1, "Paneer", "protein", 265, 18, 1, 21),
        mk(2, "Dal", "protein", 347, 24, 63, 1, tags=both),
        mk(3, "Rice", "carb", 360, 7, 79, 0.5),
        mk(4, "Atta", "carb", 340, 12, 71, 2),
        mk(5, "Spinach", "vegetable", 23, 3, 4, 0.4),
        mk(6, "Tomato", "vegetable", 18, 1, 4, 0.2),
        mk(7, "Cabbage", "vegetable", 25, 1, 6, 0.1),
        mk(8, "Oil", "fat", 900, 0, 0, 100, role="flavour"),
        mk(20, "Breakfast-only oats", "carb", 389, 13, 66, 7, tags=["breakfast"]),
        mk(21, "Whey", "protein", 400, 80, 6, 6, role="bridge"),
        mk(22, "Garlic", "other", 149, 6, 33, 0.5),
    ]


LUNCH = MealLimits(kcal_max=650, protein_min=25)


def test_generator_returns_feasible_candidates_from_the_right_pool():
    res = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=1)
    assert 1 <= len(res.candidates) <= 3
    for c in res.candidates:
        assert c.feasible
        assert_within(c, LUNCH)
        ids = [p.id for p in c.portions]
        assert not {20, 21, 22} & set(ids)
        cats = [p.category for p in c.portions]
        assert cats[:4] == ["protein", "carb", "vegetable", "vegetable"]
        assert cats[4:] in ([], ["fat"])
        assert len(set(ids)) == len(ids)


def test_generator_candidates_are_distinct_combos():
    res = generate_candidates(pool(), "lunch", LUNCH, n=10, seed=2)
    keys = [frozenset(p.id for p in c.portions if p.category != "fat") for c in res.candidates]
    assert len(keys) == len(set(keys))


def test_generator_is_deterministic_with_seed():
    a = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=7)
    b = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=7)
    assert a.model_dump() == b.model_dump()


def test_generator_skips_excluded_combos_ignoring_fat():
    first = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=3)
    # Exclude with the fat id included: the key ignores it.
    exclude = [[p.id for p in c.portions] + [8] for c in first.candidates]
    again = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=3, exclude=exclude)
    old = {frozenset(i for i in e if i != 8) for e in exclude}
    for c in again.candidates:
        assert frozenset(p.id for p in c.portions if p.category != "fat") not in old


def test_generator_all_excluded_returns_nothing():
    # Every lunch combo: 2 proteins x 2 carbs x 3 vegetable pairs = 12.
    every = [[p, c, *v] for p in (1, 2) for c in (3, 4) for v in ((5, 6), (5, 7), (6, 7))]
    res = generate_candidates(pool(), "lunch", LUNCH, n=3, seed=1, exclude=every)
    assert res.candidates == [] and res.tried == 0


def test_generator_reports_why_combos_were_rejected():
    impossible = MealLimits(kcal_max=650, protein_min=500)
    res = generate_candidates(pool(), "lunch", impossible, n=3, seed=1, max_attempts=10)
    assert res.candidates == []
    assert res.tried > 0
    assert res.rejected.get("protein_min") == res.tried


def test_generator_missing_pool_raises():
    with pytest.raises(ValueError, match="carb"):
        generate_candidates(pool(), "dinner", LUNCH, n=3, seed=1)  # only Dal is tagged dinner
