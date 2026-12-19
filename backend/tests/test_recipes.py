"""Recipe parsing tests: LLM reply validation, quantity checks, recompute, retry handling.

No network and no database: LLM replies are hand-written JSON strings, ingredients are plain
objects, and the API call in app/llm.py is replaced by a fake. Decisions 0009, 0010.
"""

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app import llm
from app.dishes import DishReply, check_dishes
from app.recipes import (
    CandidateRejected,
    ItemIn,
    check_recipe_text,
    parse_recipe_reply,
    recompute,
    step_gram_errors,
    verify_candidate,
)
from app.solver import MealLimits


def row(id, name, category, kcal, protein, carbs=0.0, fat=0.0, fibre=0.0, price=100.0):
    """Stand-in for an Ingredient row (only the columns recompute reads)."""
    return SimpleNamespace(
        id=id,
        name=name,
        category=category,
        kcal=kcal,
        protein_g=protein,
        carbs_g=carbs,
        fat_g=fat,
        fibre_g=fibre,
        price_inr_per_kg=price,
    )


DB = {
    1: row(1, "Paneer", "protein", kcal=265, protein=18, carbs=1.2, fat=21, price=400),
    2: row(2, "Atta", "carb", kcal=340, protein=12, carbs=70, fat=2, fibre=11, price=45),
    3: row(3, "Spinach", "vegetable", kcal=23, protein=2.9, carbs=3.6, fibre=2.2, price=60),
}
ITEMS = [ItemIn(id=1, grams=100), ItemIn(id=2, grams=60), ItemIn(id=3, grams=150)]
LIMITS = MealLimits(kcal_max=650, protein_min=25)
PORTIONS = recompute(DB, ITEMS, LIMITS).portions


def reply(**overrides) -> str:
    data = {
        "name": "Palak paneer with roti",
        "steps": [
            "Knead 60 g atta with water into a soft dough and rest it.",
            "Blanch the spinach, then blend it smooth.",
            "Simmer the spinach purée with cumin and salt; add 100 g paneer cubes.",
            "Roll and cook rotis on a hot tawa.",
        ],
        "prep_minutes": 30,
        "items": [
            {"name": "Paneer", "grams": 100},
            {"name": "Atta", "grams": 60},
            {"name": "Spinach", "grams": 150},
        ],
    }
    data.update(overrides)
    return json.dumps(data)


def check(raw: str) -> list[str]:
    text, errors = parse_recipe_reply(raw)
    return errors if text is None else check_recipe_text(text, PORTIONS)


# --- parsing and quantity checks -----------------------------------------------------------


def test_valid_reply_passes():
    assert check(reply()) == []


def test_names_match_case_insensitively():
    items = [
        {"name": "paneer ", "grams": 100},
        {"name": "ATTA", "grams": 60},
        {"name": "spinach", "grams": 150},
    ]
    assert check(reply(items=items)) == []


def test_changed_grams_rejected():
    items = [
        {"name": "Paneer", "grams": 120},
        {"name": "Atta", "grams": 60},
        {"name": "Spinach", "grams": 150},
    ]
    errors = check(reply(items=items))
    assert errors == ["items has Paneer at 120 g; it must be 100 g"]


def test_missing_ingredient_rejected():
    items = [{"name": "Paneer", "grams": 100}, {"name": "Atta", "grams": 60}]
    assert check(reply(items=items)) == ["items is missing Spinach (150 g)"]


def test_extra_ingredient_rejected():
    items = [
        {"name": "Paneer", "grams": 100},
        {"name": "Atta", "grams": 60},
        {"name": "Spinach", "grams": 150},
        {"name": "Ghee", "grams": 5},
    ]
    assert check(reply(items=items)) == ["items has 'Ghee', which is not a listed ingredient"]


def test_duplicate_item_rejected():
    items = [
        {"name": "Paneer", "grams": 100},
        {"name": "Paneer", "grams": 100},
        {"name": "Atta", "grams": 60},
        {"name": "Spinach", "grams": 150},
    ]
    assert check(reply(items=items)) == ["items lists 'Paneer' more than once"]


def test_stray_gram_amount_in_step_rejected():
    steps = ["Knead 40g atta.", "Cook spinach.", "Add paneer.", "Serve."]
    assert check(reply(steps=steps)) == ["step 1 mentions 40g, which is not a listed quantity"]


@pytest.mark.parametrize("text", ["Add 100 grams paneer", "Add 100 gm paneer", "add 60g atta"])
def test_listed_gram_amounts_in_steps_allowed(text):
    assert step_gram_errors([text], {100, 60}) == []


@pytest.mark.parametrize("text", ["Add 2 garlic cloves", "Boil 1 kg water", "Cook 5 min"])
def test_non_gram_numbers_ignored(text):
    assert step_gram_errors([text], {100}) == []


def test_decimal_grams_rejected():
    assert step_gram_errors(["Add 12.5 g"], {12}) == [
        "step 1 mentions 12.5 g, which is not a listed quantity"
    ]


def test_invalid_json_rejected():
    errors = check('{"name": "x", "steps": [')
    assert len(errors) == 1 and errors[0].startswith("reply is not valid JSON")


@pytest.mark.parametrize(
    "overrides, where",
    [
        ({"steps": ["Only one step."]}, "steps"),
        ({"prep_minutes": 0}, "prep_minutes"),
        ({"name": "   "}, "name"),
        ({"steps": ["Mix.", " ", "Serve."]}, "steps"),
    ],
)
def test_schema_violations_rejected(overrides, where):
    errors = check(reply(**overrides))
    assert errors and errors[0].startswith(where)


# --- recompute and candidate verification -------------------------------------------------


def test_recompute_uses_database_values():
    totals = recompute(DB, ITEMS, LIMITS).totals
    # Paneer 100 g = 265 kcal, atta 60 g = 204 kcal, spinach 150 g = 34.5 kcal.
    assert totals.kcal == pytest.approx(503.5)
    assert totals.protein_g == 29.6  # 18 + 7.2 + 4.35, rounded to 0.1
    assert totals.cost_inr == pytest.approx(40 + 2.7 + 9)
    assert totals.grams == 310


def test_verify_accepts_matching_totals():
    sent = recompute(DB, ITEMS, LIMITS).totals
    assert verify_candidate(DB, ITEMS, sent, LIMITS).feasible


def test_verify_rejects_changed_ingredient():
    sent = recompute(DB, ITEMS, LIMITS).totals
    edited = {**DB, 1: row(1, "Paneer", "protein", kcal=300, protein=18, fat=25, price=400)}
    with pytest.raises(CandidateRejected) as exc:
        verify_candidate(edited, ITEMS, sent, LIMITS)
    assert exc.value.errors[0].startswith("Ingredients changed")
    assert any(e.startswith("kcal:") for e in exc.value.errors)


def test_verify_rejects_over_limit():
    tight = MealLimits(kcal_max=400, protein_min=25)
    sent = recompute(DB, ITEMS, tight).totals
    with pytest.raises(CandidateRejected) as exc:
        verify_candidate(DB, ITEMS, sent, tight)
    assert exc.value.errors[0].startswith("kcal_max")


@pytest.mark.parametrize(
    "items, message",
    [
        ([ItemIn(id=1, grams=100), ItemIn(id=1, grams=50)], "more than once"),
        ([ItemIn(id=99, grams=100)], "unknown ingredient"),
    ],
)
def test_recompute_rejects_bad_ids(items, message):
    with pytest.raises(CandidateRejected) as exc:
        recompute(DB, items, LIMITS)
    assert message in exc.value.errors[0]


# --- write_recipe retry handling (fake API) ----------------------------------------------


def fake_response(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


@pytest.fixture
def fake_api(monkeypatch):
    """Replace the API call with a queue of canned replies; record what was sent."""
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "test-key")
    calls = []
    queue = []

    def _call(_client, messages):
        calls.append(list(messages))
        return queue.pop(0)

    monkeypatch.setattr(llm, "_call", _call)
    return queue, calls


def test_write_recipe_returns_valid_reply(fake_api):
    queue, calls = fake_api
    queue.append(fake_response(reply()))
    text = llm.write_recipe("lunch", PORTIONS)
    assert text.name == "Palak paneer with roti"
    assert len(calls) == 1
    assert "Paneer (protein): 100 g" in calls[0][0]["content"]


def test_write_recipe_retries_once_with_errors(fake_api):
    queue, calls = fake_api
    bad = reply(items=[{"name": "Paneer", "grams": 100}, {"name": "Atta", "grams": 60}])
    queue += [fake_response(bad), fake_response(reply())]
    text = llm.write_recipe("lunch", PORTIONS)
    assert text.prep_minutes == 30
    assert len(calls) == 2
    fix = calls[1][-1]["content"]
    assert "items is missing Spinach (150 g)" in fix


def test_write_recipe_fails_after_second_bad_reply(fake_api):
    queue, _ = fake_api
    bad = reply(steps=["Add 999 g paneer.", "Cook.", "Serve."])
    queue += [fake_response(bad), fake_response(bad)]
    with pytest.raises(llm.LLMFailed) as exc:
        llm.write_recipe("lunch", PORTIONS)
    assert any("999 g" in e for e in exc.value.errors)


def test_write_recipe_refusal_not_retried(fake_api):
    queue, calls = fake_api
    queue.append(fake_response("", stop_reason="refusal"))
    with pytest.raises(llm.LLMFailed):
        llm.write_recipe("lunch", PORTIONS)
    assert len(calls) == 1


def test_write_recipe_without_key(monkeypatch):
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "")
    with pytest.raises(llm.LLMUnavailable):
        llm.write_recipe("lunch", PORTIONS)


# --- dishes written for a new food (decision 0022) ----------------------------------------


def _dish(**kw):
    base = {
        "name": "Tempeh stir-fry",
        "meal_types": ["lunch"],
        "ingredient_ids": [1, 2],
        "steps": ["Fry the tempeh for 5 minutes.", "Add the peppers."],
    }
    return {**base, **kw}


def _dish_errors(*dishes):
    reply = DishReply.model_validate({"dishes": list(dishes)})
    return check_dishes(reply, {1}, {1, 2, 3}, {"Old dish"})


def test_good_dish_passes_and_times_are_not_amounts():
    assert _dish_errors(_dish(steps=["Bake at 200C for 20 minutes.", "Serve."])) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": "old DISH"}, "already used"),
        ({"ingredient_ids": [1, 99]}, "unknown ingredient ids [99]"),
        ({"ingredient_ids": [2, 3]}, "uses none of the new"),
        ({"steps": ["Fry 100 g tempeh.", "Serve."]}, "remove every amount"),
        ({"steps": ["Add 2 tbsp oil.", "Serve."]}, "remove every amount"),
    ],
)
def test_bad_dishes_are_refused(change, message):
    assert any(message in e for e in _dish_errors(_dish(**change)))


def test_dish_shape_is_validated():
    for change in ({"steps": ["Eat."]}, {"meal_types": ["snack"]}, {"meal_types": []}):
        with pytest.raises(ValidationError):
            DishReply.model_validate({"dishes": [_dish(**change)]})
