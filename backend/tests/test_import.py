"""Recipe import tests: source detection, JSON-LD and amount parsing, unit conversion,
servings, the copied-text check on LLM extraction, matching checks, the verdict and tweaks.

No network and no database: HTML is inline, the API call is replaced by a fake.
Decisions 0015 (extraction), 0016 (matching), 0017 (conversion, verdict, tweaks).
"""

import json
from types import SimpleNamespace

import pytest

from app import llm
from app.config import DENSITY_G_PER_ML, PIECE_GRAMS, PINCH_G, UNIT_ML
from app.importer import (
    Amount,
    ExtractedLine,
    ExtractedRecipe,
    ImportRefused,
    Match,
    MatchReply,
    check_extraction,
    check_matches,
    day_fit,
    detect_source,
    find_recipe,
    parse_amount,
    parse_line,
    parse_page,
    parse_servings,
    per_serving,
    phrase_key,
    recipe_from_jsonld,
    to_grams,
    tweak_for_day,
    youtube_id,
)
from app.solver import MealLimits, SolverIngredient, Totals, evaluate, tweak

# --- source detection ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,kind",
    [
        ("https://www.vegrecipesofindia.com/paneer-bhurji/", "blog"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "youtube"),
        ("https://m.youtube.com/shorts/dQw4w9WgXcQ", "youtube"),
        ("Paneer bhurji\n200 g paneer\n1 onion", "text"),
        ("check https://example.com later", "text"),
    ],
)
def test_detect_source(value, kind):
    assert detect_source(value) == kind


def test_instagram_link_is_refused():
    with pytest.raises(ImportRefused, match="paste the caption"):
        detect_source("https://www.instagram.com/reel/Cabc123/")


@pytest.mark.parametrize(
    "url,vid",
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/live/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/channel/UC123", None),
        ("https://www.youtube.com/watch?v=short", None),
    ],
)
def test_youtube_id(url, vid):
    assert youtube_id(url) == vid


# --- HTML and JSON-LD ------------------------------------------------------------------------


def page(jsonld: object, body: str = "<p>Hello</p>") -> str:
    return (
        "<html><head><title>Paneer Bhurji | Blog</title>"
        f'<script type="application/ld+json">{json.dumps(jsonld)}</script>'
        "<style>p{color:red}</style></head>"
        f"<body>{body}<script>var x = 1;</script></body></html>"
    )


RECIPE = {
    "@type": "Recipe",
    "name": "Paneer Bhurji",
    "recipeYield": ["2", "2 servings"],
    "recipeIngredient": ["200 g paneer, crumbled", "1 &amp; ½ tbsp ghee", "<b>1</b> onion"],
}


def test_jsonld_recipe_at_top_level():
    title, servings, lines = recipe_from_jsonld(find_recipe(parse_page(page(RECIPE)).jsonld))
    assert title == "Paneer Bhurji"
    assert servings == "2"
    assert lines == ["200 g paneer, crumbled", "1 & ½ tbsp ghee", "1 onion"]


def test_jsonld_recipe_inside_graph_with_type_list():
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebPage", "name": "x"},
            {**RECIPE, "@type": ["Recipe", "NewsArticle"]},
        ],
    }
    node = find_recipe(parse_page(page(graph)).jsonld)
    assert node["name"] == "Paneer Bhurji"


def test_first_recipe_wins_and_bad_json_is_skipped():
    html = '<script type="application/ld+json">{not json</script>' + page(
        [RECIPE, {**RECIPE, "name": "Related recipe"}]
    )
    assert find_recipe(parse_page(html).jsonld)["name"] == "Paneer Bhurji"


def test_no_recipe_gives_none_and_visible_text_skips_scripts():
    p = parse_page(page({"@type": "WebPage"}, "<h1>Bhurji</h1><p>200 g paneer</p>"))
    assert find_recipe(p.jsonld) is None
    assert p.title == "Paneer Bhurji | Blog"
    svg = parse_page("<title>Page</title><svg><title>Expand</title></svg>")
    assert svg.title == "Page"
    assert p.text == "Bhurji\n200 g paneer"
    assert "var x" not in p.text and "color" not in p.text


def test_numeric_yield_and_old_ingredients_key():
    _, servings, lines = recipe_from_jsonld(
        {"@type": "Recipe", "recipeYield": 4, "ingredients": "1 cup rice"}
    )
    assert servings == "4"
    assert lines == ["1 cup rice"]


# --- amounts ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line,quantity,unit,name",
    [
        ("200 g paneer, crumbled", 200, "g", "paneer"),
        ("200g paneer", 200, "g", "paneer"),
        ("Paneer – 200 grams", 200, "g", "paneer"),
        ("1½ cups toor dal", 1.5, "cup", "toor dal"),
        ("1 1/2 tbsp ghee", 1.5, "tbsp", "ghee"),
        ("½ tsp turmeric powder", 0.5, "tsp", "turmeric powder"),
        ("1/4 cup milk", 0.25, "cup", "milk"),
        ("2 onions, finely chopped", 2, None, "onions"),
        ("2 medium tomatoes", 2, "medium", "tomatoes"),
        ("1 large potato", 1, "large", "potato"),
        ("3 cloves garlic", 3, "clove", "garlic"),
        ("1 inch ginger", 1, "inch", "ginger"),
        ("1-2 green chillies", 1.5, None, "green chillies"),
        ("2 to 3 tbsp oil", 2.5, "tbsp", "oil"),
        ("a pinch of hing", 1, "pinch", "hing"),
        ("half cup curd", 0.5, "cup", "curd"),
        ("two onions", 2, None, "onions"),
        ("1 cup (200 g) paneer", 200, "g", "paneer"),
        ("1 cup (240 ml) milk", 240, "ml", "milk"),
        ("1 kg potatoes", 1, "kg", "potatoes"),
        ("1 tbsp. oil", 1, "tbsp", "oil"),
        ("Salt to taste", None, None, "salt to taste"),
        ("1 lemon", 1, None, "lemon"),
        ("add a little oil", None, None, "add a little oil"),
        ("1 medium onion ((½ cup chopped finely))", 0.5, "cup", "onion"),
        ("200 grams paneer (crumbled (or 4 cups milk)", 200, "g", "paneer"),
    ],
)
def test_parse_line(line, quantity, unit, name):
    amount, got_name = parse_line(line)
    assert amount.quantity == (pytest.approx(quantity) if quantity is not None else None)
    assert amount.unit == unit
    assert got_name == name


def test_range_is_flagged():
    assert parse_amount("1-2 tsp")[0].is_range
    assert not parse_amount("2 tsp")[0].is_range


def test_empty_amount():
    assert parse_amount(None)[0].quantity is None
    assert parse_amount("to taste")[0].quantity is None


@pytest.mark.parametrize(
    "text,servings",
    [
        ("4", 4),
        ("Serves 4", 4),
        ("4-5 servings", 4),
        ("two people", 2),
        ("makes 12 rotis", 12),
        ("500 g", None),
        ("2026", None),
        ("a few", None),
        (None, None),
    ],
)
def test_parse_servings(text, servings):
    assert parse_servings(text) == servings


# --- unit conversion -------------------------------------------------------------------------


def test_mass_and_pinch_need_no_ingredient():
    assert to_grams(Amount(quantity=200, unit="g"), None, None) == (200, [])
    assert to_grams(Amount(quantity=0.25, unit="kg"), None, None) == (250, [])
    assert to_grams(Amount(quantity=2, unit="pinch"), None, None) == (round(2 * PINCH_G, 1), [])


def test_volume_uses_ingredient_density():
    grams, warnings = to_grams(Amount(quantity=1, unit="cup"), "Rice (white)", "carb")
    assert grams == round(UNIT_ML["cup"] * DENSITY_G_PER_ML["Rice (white)"], 1)
    assert warnings == []
    grams, _ = to_grams(Amount(quantity=2, unit="tbsp"), "Ghee", "fat")
    assert grams == round(2 * UNIT_ML["tbsp"] * DENSITY_G_PER_ML["Ghee"], 1)


def test_volume_without_density_uses_category_and_warns():
    grams, warnings = to_grams(Amount(quantity=1, unit="cup"), "Mystery flour", "carb")
    assert grams == round(240 * 0.7, 1)
    assert "assumed 0.7 g/ml" in warnings[0]


def test_volume_needs_a_matched_ingredient():
    grams, warnings = to_grams(Amount(quantity=1, unit="cup"), None, None)
    assert grams is None and "match an ingredient" in warnings[0]


def test_pieces_sizes_and_cloves():
    assert to_grams(Amount(quantity=2, unit=None), "Onion", "vegetable")[0] == 2 * 110
    assert to_grams(Amount(quantity=1, unit="large"), "Onion", "vegetable")[0] == round(110 * 1.4)
    assert to_grams(Amount(quantity=3, unit="clove"), "Garlic", "other")[0] == 3 * 4


def test_piece_without_weight_is_left_for_me():
    grams, warnings = to_grams(Amount(quantity=2, unit=None), "Rice (white)", "carb")
    assert grams is None and "enter grams" in warnings[0]


def test_no_amount_is_left_for_me():
    grams, warnings = to_grams(Amount(), "Onion", "vegetable")
    assert grams is None and "no amount" in warnings[0]


def test_conversion_tables_name_real_ingredients():
    """A typo in a table key would silently fall back to the category density."""
    import csv

    from app.config import SEED_CSV

    with open(SEED_CSV, newline="") as f:
        names = {row["name"] for row in csv.DictReader(f)}
    assert set(DENSITY_G_PER_ML) <= names
    assert set(PIECE_GRAMS) <= names


# --- LLM extraction check --------------------------------------------------------------------

SOURCE = "Paneer bhurji. Serves 2. Paneer 200 grams, 1½ tbsp ghee, salt as needed."


def extracted(**over):
    data = {
        "title": "Paneer bhurji",
        "servings_text": "Serves 2",
        "ingredients": [
            {"name": "paneer", "amount_text": "200 grams"},
            {"name": "ghee", "amount_text": "1½ tbsp"},
            {"name": "salt", "amount_text": None},
        ],
    }
    return {**data, **over}


def test_copied_amounts_pass():
    assert check_extraction(ExtractedRecipe(**extracted()), SOURCE) == []


def test_case_spacing_and_fractions_dont_matter():
    ext = ExtractedRecipe(
        ingredients=[ExtractedLine(name="ghee", amount_text="1 1/2  TBSP")], servings_text=None
    )
    assert check_extraction(ext, SOURCE) == []


def test_invented_or_converted_amount_fails():
    ext = ExtractedRecipe(
        **extracted(
            ingredients=[
                {"name": "paneer", "amount_text": "200 g"},
                {"name": "ghee", "amount_text": "22 g"},
            ],
            servings_text="2 servings",
        )
    )
    errors = check_extraction(ext, SOURCE)
    assert len(errors) == 3
    assert "200 g" in errors[0] and "22 g" in errors[1] and "servings_text" in errors[2]


def test_no_ingredients_fails():
    assert check_extraction(ExtractedRecipe(ingredients=[]), SOURCE) == ["no ingredients found"]


# --- matching check --------------------------------------------------------------------------


def test_matches_must_answer_every_phrase_once_with_real_ids():
    phrases = ["paneer", "jeera"]
    ok = MatchReply(
        matches=[
            Match(phrase="paneer", ingredient_id=1, confidence="high"),
            Match(phrase="jeera", ingredient_id=None, confidence="high"),
        ]
    )
    assert check_matches(ok, phrases, {1, 2}) == []
    bad = MatchReply(
        matches=[
            Match(phrase="paneer", ingredient_id=9, confidence="high"),
            Match(phrase="cumin", ingredient_id=None, confidence="low"),
        ]
    )
    errors = check_matches(bad, phrases, {1, 2})
    assert any("'jeera' must be answered" in e for e in errors)
    assert any("'cumin' was not asked" in e for e in errors)
    assert any("ingredient_id 9" in e for e in errors)


def test_phrase_key():
    assert phrase_key("  Toor   DAL ") == "toor dal"


# --- fake API: retry handling ----------------------------------------------------------------


def fake_api(monkeypatch, replies: list[str]) -> list:
    calls = []
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "test-key")

    def _call(client, messages, **kwargs):
        calls.append({"messages": list(messages), **kwargs})
        text = SimpleNamespace(type="text", text=replies[len(calls) - 1])
        return SimpleNamespace(stop_reason="end_turn", content=[text])

    monkeypatch.setattr(llm, "_call", _call)
    return calls


def test_extract_retries_once_on_invented_amount(monkeypatch):
    bad = extracted(ingredients=[{"name": "ghee", "amount_text": "22 g"}])
    calls = fake_api(monkeypatch, [json.dumps(bad), json.dumps(extracted())])
    ext = llm.extract_recipe("pasted text", SOURCE)
    assert len(ext.ingredients) == 3
    assert len(calls) == 2
    assert calls[0]["model"] == "claude-haiku-5-5"
    assert "22 g" in calls[1]["messages"][-1]["content"]


def test_extract_gives_up_after_one_retry(monkeypatch):
    bad = json.dumps(extracted(servings_text="4 people"))
    fake_api(monkeypatch, [bad, bad])
    with pytest.raises(llm.LLMFailed, match="read the ingredients"):
        llm.extract_recipe("pasted text", SOURCE)


def test_match_returns_checked_matches(monkeypatch):
    reply = {"matches": [{"phrase": "pyaaz", "ingredient_id": 7, "confidence": "high"}]}
    fake_api(monkeypatch, [json.dumps(reply)])
    got = llm.match_ingredients(["pyaaz"], [{"id": 7, "name": "Onion", "category": "vegetable"}])
    assert got[0].ingredient_id == 7


# --- verdict ---------------------------------------------------------------------------------

# My day: 1650 kcal, 130 g, INR 280, one scoop of 140 kcal, 27 g, INR 90.
DAY = (1650, 130, 280)
SCOOP = (140, 27, 90)


def serving(kcal=600.0, protein=30.0, cost=80.0) -> Totals:
    return Totals(
        grams=400, kcal=kcal, protein_g=protein, carbs_g=60, fat_g=20, fibre_g=8, cost_inr=cost
    )


def test_fit_at_exact_boundaries():
    # 460 kcal leaves 1650 - 140 - 460 = 1050 kcal, worth 84 g at 8 g per 100 kcal; the food
    # must bring 130 - 27 = 103 g, so the serving needs 19 g. Budget share: half of 280.
    fit = day_fit(serving(460, 19, 140), *DAY, SCOOP)
    assert fit.fits and (fit.rest_kcal, fit.rest_protein_g) == (1050, 84)


def test_small_low_protein_snack_still_fits():
    assert day_fit(serving(120, 1, 10), *DAY, SCOOP).fits  # needs 103 - 111 < 0 g


def test_each_limit_reports_its_problem():
    fit = day_fit(serving(460, 18.9, 140.01), *DAY, SCOOP)
    assert not fit.fits and len(fit.problems) == 2
    assert "short by 0.1 g" in fit.problems[0]
    assert "₹" in fit.problems[1]
    assert "whole day" in day_fit(serving(1550, 200, 10), *DAY, SCOOP).problems[0]


def test_tweak_for_day_shrinks_a_serving_that_grams_alone_cannot_fix():
    # 100 g paneer + 100 g rice: 615 kcal, 25 g; at that size it would need 31.4 g.
    t = tweak_for_day([PANEER, RICE], [100, 100], *DAY, SCOOP)
    assert t.result.totals.kcal < 615
    assert t.feasible == day_fit(t.result.totals, *DAY, SCOOP).fits


def test_tweak_for_day_makes_a_near_miss_fit():
    soya = ing(4, "Soya", 345, 52, 140, "protein")  # INR 140/kg, 52 g protein
    before = evaluate([soya, RICE], [20, 120], MealLimits(kcal_max=1e9, protein_min=0)).totals
    assert not day_fit(before, *DAY, SCOOP).fits
    t = tweak_for_day([soya, RICE], [20, 120], *DAY, SCOOP)
    assert t.feasible and day_fit(t.result.totals, *DAY, SCOOP).fits


def test_per_serving_divides_totals():
    s = per_serving(serving(1200, 60, 160), 2)
    assert (s.kcal, s.protein_g, s.cost_inr, s.grams) == (600, 30, 80, 200)


# --- tweak -----------------------------------------------------------------------------------


def ing(id_, name, kcal, protein, price, category="other"):
    return SolverIngredient(
        id=id_,
        name=name,
        category=category,
        kcal=kcal,
        protein_g=protein,
        carbs_g=0,
        fat_g=0,
        fibre_g=0,
        price_inr_per_kg=price,
        min_g=0,
        max_g=1000,
    )


PANEER = ing(1, "Paneer", 265, 18, 400, "protein")
RICE = ing(2, "Rice", 350, 7, 60, "carb")
OIL = ing(3, "Oil", 900, 0, 150, "fat")


def test_tweak_fits_with_small_changes():
    grams = [100, 120, 20]  # 265 + 420 + 180 = 865 kcal, 26.4 g protein
    limits = MealLimits(kcal_max=650, protein_min=25)
    before = evaluate([PANEER, RICE, OIL], grams, limits)
    assert not before.feasible
    t = tweak([PANEER, RICE, OIL], grams, limits)
    assert t.feasible
    assert t.result.totals.kcal <= 650 and t.result.totals.protein_g >= 25
    for c in t.changes:  # every change within 50-150 %
        assert 0.5 * c.from_g <= c.to_g <= 1.5 * c.from_g


def test_tweak_respects_budget():
    grams = [100, 100]  # paneer INR 40 + rice INR 6
    t = tweak([PANEER, RICE], grams, MealLimits(kcal_max=1000, protein_min=0), max_cost=30)
    assert t.feasible
    assert t.result.totals.cost_inr <= 30


def test_tweak_infeasible_reports_what_is_missed():
    # Halving everything still leaves 1000 kcal at most -> over a 400 cap.
    grams = [400, 200]
    t = tweak([PANEER, RICE], grams, MealLimits(kcal_max=400, protein_min=0), max_cost=10)
    assert not t.feasible
    assert {u.limit for u in t.result.unmet} == {"kcal_max", "cost_max"}
    assert [c.to_g for c in t.changes] == [200, 100]  # as far as the bounds allow


def test_tweak_that_already_fits_changes_nothing():
    t = tweak([PANEER, RICE], [100, 50], MealLimits(kcal_max=650, protein_min=10))
    assert t.feasible and t.changes == []
