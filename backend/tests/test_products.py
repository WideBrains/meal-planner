"""Product scoring tests: every verdict line at its boundary, the protein-chips example, ingredient
list parsing, label pre-fill, and the checks on the LLM's red flags and explanation.

No network and no database: labels are built in code, the API call is replaced by a fake.
Decisions 0013 (rules), 0014 (label reading, explanation checks).
"""

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app import llm
from app.config import (
    BASE_MAX_INGREDIENTS,
    BASE_MAX_SAT_FAT_G,
    BASE_MAX_SODIUM_MG,
    BASE_MAX_SUGAR_G,
    REJECT_MAX_SAT_FAT_G,
    REJECT_MAX_SODIUM_MG,
    REJECT_MAX_SUGAR_G,
)
from app.products import (
    LabelIn,
    LabelRead,
    ProductNotes,
    check_product_notes,
    ingredient_count,
    ingredient_notes,
    judge,
    label_from_read,
    parse_json_reply,
    processing_markers,
)

SERVING_CAP = 250

# Illustrative protein-chips label (made-up but typical values, per 100 g): soy-based, seasoned,
# with maltodextrin and MSG. 30 g protein / 440 kcal = 6.8 g per 100 kcal; INR 60 for 60 g =
# INR 1000/kg = INR 33.33 per 10 g protein; a 30 g serving = 9 g protein, 132 kcal, INR 30.
CHIPS = dict(
    name="Protein chips, peri peri",
    kcal=440,
    protein_g=30,
    carbs_g=45,
    fat_g=15,
    fibre_g=4,
    sugar_g=3,
    sodium_mg=650,
    sat_fat_g=5,
    serving_g=30,
    price_inr=60,
    pack_g=60,
    ingredients_text=(
        "Ingredients: Soy protein isolate (40%), rice flour, corn grits, rice bran oil, "
        "seasoning (salt, maltodextrin, spices, onion powder), INS 621."
    ),
)

# A clean base product: plain firm tofu. 144 kcal, 15 g protein = 10.4 g per 100 kcal;
# INR 100 for 200 g = INR 500/kg = INR 33.33 per 10 g protein.
TOFU = dict(
    name="Firm tofu",
    kcal=144,
    protein_g=15,
    carbs_g=3,
    fat_g=8,
    fibre_g=1,
    sugar_g=0.5,
    sodium_mg=10,
    sat_fat_g=1.2,
    serving_g=100,
    price_inr=100,
    pack_g=200,
    ingredients_text="Soybeans, water, magnesium chloride (coagulant)",
)


def label(base=TOFU, **overrides) -> LabelIn:
    return LabelIn(**{**base, **overrides})


def verdict(base=TOFU, **overrides) -> str:
    return judge(label(base, **overrides), SERVING_CAP).verdict


# --- the example from the phase brief -----------------------------------------------------


def test_protein_chips_are_bridge_not_base():
    j = judge(label(CHIPS), SERVING_CAP)
    assert j.verdict == "bridge"
    # Not base: density, sodium and processing (maltodextrin + MSG).
    assert "protein 6.8 g per 100 kcal is below 8 g" in j.reasons
    assert "sodium 650 mg is above 240 mg" in j.reasons
    assert "processing markers: maltodextrin, 621" in j.reasons
    assert j.gap == (
        "protein: one 30 g serving adds 9 g protein for 132 kcal and ₹30, "
        "within the 250 kcal serving cap"
    )
    assert j.metrics.cost_per_10g_protein == 33.33
    assert j.metrics.price_inr_per_kg == 1000


def test_protein_chips_too_expensive_are_rejected():
    # Same chips at INR 90 for 60 g = INR 50 per 10 g protein.
    j = judge(label(CHIPS, price_inr=90), SERVING_CAP)
    assert j.verdict == "reject"
    assert j.reasons == ["₹50 per 10 g protein is above ₹40"]


def test_tofu_is_base():
    j = judge(label(TOFU), SERVING_CAP)
    assert (j.verdict, j.reasons, j.gap) == ("base", [], None)


# --- reject lines at their boundaries (exactly on the line passes) -------------------------


@pytest.mark.parametrize(
    "field,limit,fixed",
    [
        ("sugar_g", REJECT_MAX_SUGAR_G, {"carbs_g": 40}),
        ("sodium_mg", REJECT_MAX_SODIUM_MG, {}),
        ("sat_fat_g", REJECT_MAX_SAT_FAT_G, {"fat_g": 20, "kcal": 250}),
    ],
)
def test_reject_lines(field, limit, fixed):
    assert verdict(CHIPS, **fixed, **{field: limit}) == "bridge"
    assert verdict(CHIPS, **fixed, **{field: limit + 0.1}) == "reject"


def test_reject_on_low_protein_density():
    # Cheaper pack so cost stays under its line. 22 g at 440 kcal = 5.0 g / 100 kcal passes;
    # 21 g = 4.8 is below.
    assert verdict(CHIPS, protein_g=22, price_inr=30) == "bridge"
    j = judge(label(CHIPS, protein_g=21, price_inr=30), SERVING_CAP)
    assert j.verdict == "reject"
    assert j.reasons == ["protein 4.8 g per 100 kcal is below 5 g"]


def test_reject_cost_boundary():
    # 30 g protein: INR 40 per 10 g = INR 1200/kg = INR 72 per 60 g pack.
    assert verdict(CHIPS, price_inr=72) == "bridge"
    assert verdict(CHIPS, price_inr=72.1) == "reject"


def test_reject_lists_every_line_hit():
    j = judge(label(CHIPS, sugar_g=30, sodium_mg=1200), SERVING_CAP)
    assert j.reasons == ["sugar 30 g is above 22.5 g", "sodium 1200 mg is above 1000 mg"]


# --- base lines at their boundaries --------------------------------------------------------


@pytest.mark.parametrize(
    "field,limit,fixed",
    [
        ("sugar_g", BASE_MAX_SUGAR_G, {"carbs_g": 10}),
        ("sodium_mg", BASE_MAX_SODIUM_MG, {}),
        ("sat_fat_g", BASE_MAX_SAT_FAT_G, {}),
    ],
)
def test_base_lines(field, limit, fixed):
    assert verdict(**fixed, **{field: limit}) == "base"
    assert verdict(**fixed, **{field: limit + 0.1}) == "bridge"


def test_base_protein_density_line():
    # Cheaper pack so cost stays under its line. 144 kcal: 11.52 g protein = 8.0 g / 100 kcal
    # (base); 11.4 g = 7.9 (bridge).
    assert verdict(protein_g=11.52, price_inr=60) == "base"
    assert verdict(protein_g=11.4, price_inr=60) == "bridge"


def test_base_ingredient_count_line():
    five = "a, b, c, d, e"
    assert verdict(ingredients_text=five) == "base"
    j = judge(label(ingredients_text=five + ", f"), SERVING_CAP)
    assert j.verdict == "bridge"
    assert j.reasons == [f"6 ingredients, more than {BASE_MAX_INGREDIENTS}"]


def test_no_ingredient_list_cannot_be_base():
    j = judge(label(ingredients_text=""), SERVING_CAP)
    assert j.verdict == "bridge"
    assert j.reasons == ["no ingredient list, so processing can't be checked"]


def test_one_marker_stops_base():
    j = judge(label(ingredients_text="Soybeans, water, sucralose"), SERVING_CAP)
    assert j.reasons == ["processing markers: sucralose"]


# --- bridge test --------------------------------------------------------------------------


def test_bridge_serving_too_small_is_rejected():
    # 15 g serving of chips = 4.5 g protein < 5 g.
    j = judge(label(CHIPS, serving_g=15), SERVING_CAP)
    assert j.verdict == "reject"
    assert j.reasons[-1] == "one 15 g serving gives 4.5 g protein, less than 5 g"


def test_bridge_serving_over_cap_is_rejected():
    # 60 g serving = 264 kcal > 250.
    j = judge(label(CHIPS, serving_g=60), SERVING_CAP)
    assert j.verdict == "reject"
    assert j.reasons[-1] == "one 60 g serving is 264 kcal, above the 250 kcal serving cap"


def test_serving_cap_is_a_parameter():
    assert judge(label(CHIPS, serving_g=60), 300).verdict == "bridge"


def test_base_ignores_serving_checks():
    # Serving checks are only for a bridge: a base item is portioned by the solver.
    assert judge(label(TOFU, serving_g=200), 100).verdict == "base"


# --- input validation ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,message",
    [
        ({"sugar_g": 5}, "sugar 5 g is more than carbs 3 g"),
        ({"sat_fat_g": 9}, "saturated fat 9 g is more than fat 8 g"),
        ({"protein_g": 90, "carbs_g": 10, "fat_g": 8}, "more than 100 g per 100 g"),
        ({"serving_g": 300}, "serving 300 g is bigger than the pack 200 g"),
    ],
)
def test_impossible_labels_rejected(overrides, message):
    with pytest.raises(ValidationError, match=message):
        label(**overrides)


@pytest.mark.parametrize("field", ["kcal", "serving_g", "price_inr", "pack_g"])
def test_zero_not_allowed(field):
    with pytest.raises(ValidationError):
        label(**{field: 0})


# --- ingredient list parsing --------------------------------------------------------------


@pytest.mark.parametrize(
    "text,count",
    [
        ("", 0),
        ("Soybeans", 1),
        ("Ingredients: soybeans, water, salt.", 3),
        ("Spices (salt, chilli, cumin), oil", 2),
        ("a; b, c [d, e (f, g)], h", 4),
        ("a, , b,", 2),
        ("a (b, c", 1),  # unbalanced bracket: the rest counts as one item
    ],
)
def test_ingredient_count(text, count):
    assert ingredient_count(text) == count


def test_markers_are_whole_words_any_case():
    assert processing_markers("MALTODEXTRIN, Palm Oil, INS 621") == [
        "maltodextrin",
        "palm oil",
        "621",
    ]
    assert processing_markers("batch 16210, dextrosebar") == []


def test_ingredient_notes_summary():
    j = judge(label(CHIPS), SERVING_CAP)
    notes = ingredient_notes(label(CHIPS), j)
    assert notes.startswith(
        "Product judge: bridge (protein gap). Per 100 g: sugar 3 g, sodium 650 mg, sat fat 5 g. "
        "Serving 30 g; ₹60 per 60 g pack. Ingredients: Soy protein isolate"
    )


# --- label photo pre-fill -----------------------------------------------------------------


def test_salt_converted_to_sodium_in_code():
    values = label_from_read(LabelRead(salt_g=1.5))
    assert values["sodium_mg"] == 600
    assert "salt_g" not in values


def test_printed_sodium_wins_over_salt():
    assert label_from_read(LabelRead(sodium_mg=500, salt_g=1.5))["sodium_mg"] == 500


def test_unreadable_values_stay_empty():
    values = label_from_read(LabelRead(kcal=440))
    assert values["kcal"] == 440 and values["protein_g"] is None


def test_negative_read_value_rejected():
    read, errors = parse_json_reply(json.dumps({"kcal": -5}), LabelRead)
    assert read is None and errors[0].startswith("kcal:")


# --- checks on the LLM's flags and explanation --------------------------------------------


def notes(flags=(("maltodextrin", "added starch"),), explanation="A seasoned snack.") -> dict:
    return {
        "red_flags": [{"term": t, "reason": r} for t, r in flags],
        "explanation": explanation,
    }


def test_flag_must_be_in_ingredient_list():
    n = ProductNotes(**notes(flags=[("maltodextrin", "x"), ("gelatin", "not veg")]))
    assert check_product_notes(n, CHIPS["ingredients_text"]) == [
        "red flag 'gelatin' does not appear in the ingredient list"
    ]


def test_flag_match_ignores_case():
    n = ProductNotes(**notes(flags=[("Rice Bran Oil", "x")]))
    assert check_product_notes(n, CHIPS["ingredients_text"]) == []


def test_explanation_may_not_contain_digits():
    n = ProductNotes(**notes(explanation="Gives 9 g protein."))
    assert check_product_notes(n, CHIPS["ingredients_text"]) == [
        "explanation contains a number; write it without any digits"
    ]


def test_too_many_flags_rejected():
    parsed, errors = parse_json_reply(json.dumps(notes(flags=[("salt", "x")] * 9)), ProductNotes)
    assert parsed is None and errors[0].startswith("red_flags:")


# --- retry handling with a fake API call --------------------------------------------------


def fake_api(monkeypatch, replies: list[str]) -> list:
    """Replace the API call with one that returns `replies` in order; returns the call log."""
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "test-key")
    calls = []

    def _call(_client, messages, **kwargs):
        calls.append((messages, kwargs))
        text = SimpleNamespace(type="text", text=replies[len(calls) - 1])
        return SimpleNamespace(stop_reason="end_turn", content=[text])

    monkeypatch.setattr(llm, "_call", _call)
    return calls


def test_explain_retries_once_then_succeeds(monkeypatch):
    calls = fake_api(
        monkeypatch, [json.dumps(notes(explanation="Adds 9 g protein.")), json.dumps(notes())]
    )
    result = llm.explain_product(CHIPS, "bridge", [], None)
    assert result.explanation == "A seasoned snack."
    assert len(calls) == 2
    assert calls[0][1]["model"] == llm.MODEL_EXTRACTION
    assert "digits" in calls[1][0][-1]["content"]


def test_explain_gives_up_after_one_retry(monkeypatch):
    bad = json.dumps(notes(flags=[("gelatin", "x")]))
    fake_api(monkeypatch, [bad, bad])
    with pytest.raises(llm.LLMFailed, match="gelatin"):
        llm.explain_product(CHIPS, "bridge", [], None)


def test_read_label_uses_vision_model(monkeypatch):
    calls = fake_api(monkeypatch, [json.dumps({"kcal": 440, "salt_g": 1.5})])
    read = llm.read_label("aGVsbG8=", "image/jpeg")
    assert read.kcal == 440
    assert calls[0][0][0]["content"][0]["type"] == "image"
    assert calls[0][1]["model"] == llm.MODEL_IDEATION


def test_no_key_is_unavailable(monkeypatch):
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "")
    with pytest.raises(llm.LLMUnavailable):
        llm.explain_product(CHIPS, "bridge", [], None)
