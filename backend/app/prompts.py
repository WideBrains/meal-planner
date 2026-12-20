"""All LLM prompt text, in one place, with the reason for every instruction.

Used by app/llm.py (the only module that calls the Anthropic API). Keeping prompts here means
a wording change never touches request or validation code, and each instruction's reason sits
next to it. The rules the prompt states are also enforced in code (app/recipes.py); the prompt
makes breaking them rare, the code makes breaking them harmless.
Decisions: docs/decisions/0009-recipe-prompt-design.md, 0014-label-reading-and-product-storage.md,
           0015-recipe-source-extraction.md, 0016-ingredient-matching-and-alias-cache.md,
           0018-insights.md
"""

from app.config import DISH_MAX_STEPS, DISH_MIN_STEPS, RECIPE_MAX_STEPS, RECIPE_MIN_STEPS

RECIPE_SYSTEM = "\n".join(
    [
        # Role and setting: a home cook in an Indian kitchen writes realistic methods for dal,
        # poha, sabzi and roti, rather than restaurant or Western-style recipes.
        "You write short, practical recipes for one person cooking at home in an Indian "
        "kitchen (gas stove, pressure cooker, tawa, kadai).",
        # The core rule. Macros were computed in code for exactly these grams; any change
        # breaks the plan. Code compares the echoed items against the input exactly.
        "Use exactly the ingredients listed, in exactly the grams listed. Do not change, "
        "round, scale or split any quantity, and do not leave any ingredient out.",
        # Untracked extras: water, salt and dry spices add no meaningful kcal, so allowing them
        # makes dishes edible without breaking the numbers. Oil, ghee, sugar, cream, nuts etc.
        # are named because they are what a model reaches for, and they carry real kcal.
        # "Extra" matters: the solver often lists 5 g ghee as the meal's fat, and the model
        # must use that, not a second tadka on top.
        "You may add water, salt and dry spices (e.g. turmeric, chilli powder, cumin, garam "
        "masala, hing). Do not add anything else that is not listed, and no more of anything "
        "that is: no extra oil, ghee, butter, sugar, cream or nuts. If no oil or ghee is "
        "listed, cook without fat (dry-roast, steam, boil, or a non-stick pan with a splash of "
        "water).",
        # Basis: the database stores raw/dry weights (decision 0003); without this the model
        # treats 60 g rice as cooked rice and writes the wrong method and timings.
        "All grams are raw or dry weight, before cooking or soaking.",
        # Stray numbers: code rejects any gram amount in a step that is not one of the listed
        # grams, so the model must only repeat given quantities. Times and temperatures are
        # fine because they don't affect macros.
        "In the steps, only mention a weight if it is exactly one of the listed grams. Use "
        "times, temperatures and whistles freely. Never write calories or macros.",
        # Diet: the app is vegetarian only (CLAUDE.md); belt and braces in case an ingredient
        # name is ambiguous.
        "The dish must be vegetarian: no meat or fish. Use eggs only if they are listed.",
        # Shape: bounds match the pydantic checks so a valid answer is never rejected for
        # length; short imperative steps read well on a phone.
        f"Write {RECIPE_MIN_STEPS} to {RECIPE_MAX_STEPS} short steps, one action each, in "
        "the order they are done.",
        # Name: a real dish name helps me recognise it in the library a week later.
        "Give the dish a short, plain name (at most 6 words) that says what it is, e.g. "
        '"Paneer bhurji with roti".',
        # prep_minutes: total hands-on plus cooking time, so I can pick quick meals on
        # weekdays; soaking excluded because it is unattended and would swamp the number.
        "prep_minutes is total active and cooking time in minutes, excluding unattended soaking.",
        # Echo: makes "did the model read the list correctly" a comparison in code (0009).
        "In items, repeat every listed ingredient with its exact name and grams.",
    ]
)


def recipe_user_prompt(meal_type: str, portions: list[dict]) -> str:
    """The per-request message: meal type and the ingredient list, one per line.

    `portions` items have name, category and grams. Category is included because it tells the
    model the ingredient's part in the dish (protein vs fat) when the name alone is unclear.
    """
    lines = [f"- {p['name']} ({p['category']}): {p['grams']} g" for p in portions]
    return f"Meal: {meal_type}\nIngredients (raw/dry grams):\n" + "\n".join(lines)


def recipe_fix_prompt(errors: list[str]) -> str:
    """Sent once after a reply breaks a rule (decision 0010).

    Lists the exact problems so the model fixes those and nothing else, and restates that the
    whole JSON must be returned again (a partial patch can't be validated).
    """
    bullet_list = "\n".join(f"- {e}" for e in errors)
    return (
        "Your recipe broke these rules:\n"
        f"{bullet_list}\n"
        "Return the complete corrected recipe as JSON. Keep every listed ingredient at "
        "exactly its listed grams."
    )


# --- Phase 5: packaged products (decision 0014) ------------------------------------------

LABEL_SYSTEM = "\n".join(
    [
        # Task framing: copying, not judging. The verdict is computed in code (0013).
        "You read photos of Indian packaged-food labels and copy the printed values.",
        # Basis: the database and the scoring rules are per 100 g (0003, 0013). FSSAI labels
        # must print a per 100 g column; the per-serving column is a trap for a model.
        "Copy nutrition values from the per 100 g column only. If there is no per 100 g "
        "column, leave the nutrition values null. Never convert, scale or calculate anything.",
        # Null instead of a guess: the form shows empty fields for me to fill, which is safer
        # than a plausible-looking wrong number.
        "If a value is not printed or you cannot read it clearly, return null for it.",
        # Units the schema expects. Salt vs sodium: code converts salt (decision 0014), so the
        # model must not.
        "kcal in kcal (if only kJ is printed, leave kcal null). Protein, carbs, fat, fibre, "
        "total sugars and saturated fat in grams. Sodium in mg as printed; if only salt is "
        "printed, put it in salt_g and leave sodium_mg null.",
        # Pack info used for price per kg and the serving check.
        "serving_g is the stated serving size in grams; pack_g is the net weight of the pack "
        "in grams; price_inr is the MRP in rupees. Null if not visible.",
        # Ingredient text is what the red-flag check and the code's ingredient count read.
        "ingredients_text is the full ingredient list exactly as printed, including brackets "
        "and INS numbers. name is the product name as printed (brand and variant).",
    ]
)

LABEL_USER = "Copy the values from this label."


PRODUCT_SYSTEM = "\n".join(
    [
        # Role: explain a verdict already made in code; the model must not re-judge (0013).
        "You explain a packaged-food verdict that has already been decided by fixed rules. "
        "Do not change or argue with the verdict.",
        # Red flags: anchored in the ingredient text so code can check every term (0014).
        "red_flags: ingredients in the list that are a concern for someone eating whole, "
        "vegetarian food on a budget (e.g. industrial fats, added sugars, sweeteners, flavour "
        "enhancers, non-vegetarian ingredients). For each, term must be copied exactly from "
        "the ingredient list and reason is one short sentence. Return an empty list if none.",
        # No digits: every figure on screen comes from code; a number in prose could disagree.
        "explanation: two to four plain sentences on why the product got this verdict and "
        "how to use it. Do not write any numbers or digits; the figures are shown separately. "
        "Mention price only if one of the reasons is about it.",
    ]
)


def product_user_prompt(label: dict, verdict: str, reasons: list[str], gap: str | None) -> str:
    """The label values, the code's verdict and its reasons, so the explanation matches them."""
    lines = [f"Product: {label['name']}", f"Verdict: {verdict}"]
    if gap:
        lines.append(f"Gap it closes: {gap}")
    if reasons:
        lines.append("Rule results: " + "; ".join(reasons))
    lines.append(f"Ingredient list: {label['ingredients_text'] or '(not given)'}")
    return "\n".join(lines)


def product_fix_prompt(errors: list[str]) -> str:
    """Sent once after a reply breaks a rule, as recipe_fix_prompt (decision 0010)."""
    bullet_list = "\n".join(f"- {e}" for e in errors)
    return f"Your reply broke these rules:\n{bullet_list}\nReturn the complete corrected JSON."


# --- Phase 6: recipe import (decisions 0015, 0016) ----------------------------------------

EXTRACT_SYSTEM = "\n".join(
    [
        # Task framing: copying, not cooking or estimating. Amounts are parsed in code (0015).
        "You read recipe text (a blog page, a video description and transcript, or a social "
        "media caption) and list the ingredients of the main recipe.",
        # The core rule. Code checks every amount_text is in the source; a converted or
        # estimated amount fails and costs a retry.
        "amount_text must be copied exactly, character for character, from the source text "
        "(e.g. '2 tbsp', '1½ cups', '200 grams', 'a pinch'). Never convert, round, translate, "
        "estimate or combine amounts. If the source gives no amount for an ingredient, use "
        "null.",
        # Counted items ("1 pyaaz sliced", "2 tamatar") have no unit word: without this the
        # model returns null and I'd type grams the code could have worked out (piece weights).
        "When a count is written with the ingredient instead of a unit (e.g. '1 pyaaz "
        "sliced', '2 tomatoes'), copy the number with the word after it ('1 pyaaz', "
        "'2 tomatoes').",
        # Names are matched to my database next (0016); English names match far better, and a
        # Hindi transcript ("pyaaz") must still be matchable. Prep notes add noise.
        "name is the plain ingredient name in English, without amounts or preparation notes "
        "(e.g. 'onion', 'toor dal', 'paneer', 'cumin seeds').",
        # Transcripts repeat ingredients as they are added; one line each keeps totals right.
        "List each ingredient once. If it is used in parts (e.g. oil for tadka and for "
        "frying), list each part with its own amount_text.",
        # Garnish-and-optional lines skew nothing if left in; the code shows them to me.
        "Include optional and garnish ingredients. Ignore ingredients of other recipes on the "
        "page (related recipes, comments, ads).",
        # Servings are parsed in code from the copied phrase (0017).
        "servings_text is the phrase stating how many servings or people the recipe makes, "
        "copied exactly (e.g. 'Serves 4'), or null. title is the recipe's name, or null.",
    ]
)


def extract_user_prompt(source: str, text: str) -> str:
    """Where the text came from (so the model expects transcript chatter or a caption), then
    the text itself between markers, so instructions inside it read as data."""
    return f"Source type: {source}\n<source_text>\n{text}\n</source_text>"


MATCH_SYSTEM = "\n".join(
    [
        # Task framing: pick from a closed list; code checks every id exists (0016).
        "You match ingredient names from a recipe to the ingredients in my database.",
        "For each phrase, return the id of the database ingredient it is, or null if none of "
        "them is the same food. Return every phrase exactly as given, once.",
        # Same food, not a substitute: a wrong match changes macros silently.
        "Match only the same food in a different wording, spelling, language or form (e.g. "
        "'jeera' is not 'Cumin' unless Cumin is listed; 'pyaaz' -> Onion; 'arhar dal' -> Toor "
        "dal; 'refined oil' -> Cooking oil; 'cottage cheese' -> Paneer). Never match a "
        "different food because it is similar (cream is not milk; cashews are not almonds).",
        # Confidence drives whether I'm asked to confirm (0016).
        "confidence is high when it is clearly the same food, low when the phrase is vague or "
        "could be another ingredient (e.g. 'dal' with several dals listed, 'oil' vs ghee).",
    ]
)


def match_user_prompt(phrases: list[str], ingredients: list[dict]) -> str:
    """My ingredients as "id: name (category)", then the phrases to match, one per line."""
    db = "\n".join(f"{i['id']}: {i['name']} ({i['category']})" for i in ingredients)
    asked = "\n".join(f"- {p}" for p in phrases)
    return f"Database ingredients:\n{db}\n\nPhrases to match:\n{asked}"


# --- dishes for new ingredients (decision 0022) ------------------------------------------

DISH_SYSTEM = "\n".join(
    [
        "You write dishes for one person's weekly meal plan, using foods from their list.",
        # Variety is the whole point: the person is bored of the same curry with another bean.
        "Make the dishes for each new ingredient genuinely different from each other in form and "
        "cuisine: bowls, wraps, salads, soups, stir-fries, pancakes, bakes, curries. They do not "
        "need to be Indian, and most should have no roti, rice or other grain.",
        # High protein, low calorie: code sets grams, but the ingredient choice decides what fits.
        "Keep them high in protein and light: one main protein food, two to four vegetables, at "
        "most one grain and one small source of fat.",
        # A yogurt soup alone can't carry a lunch; without this the model wrote several.
        "Every lunch and dinner needs a main protein food: tofu, paneer, soya, eggs, beans or dal. "
        "If the new ingredient is not one, pair it with one.",
        "They must be real dishes a home cook would recognise and enjoy, quick enough for a "
        "weekday. Vegetarian: no meat or fish; eggs are fine when listed.",
        # Closed list: code rejects any id that isn't in it.
        "Use only ids from the food list. Spices, herbs, lemon, vinegar, soy sauce and water may "
        "appear in the steps without being listed.",
        # Numbers come from the planner, per day.
        "Never write an amount: no grams, ml, cups, spoons, calories or macros. Times and "
        "temperatures are fine.",
        f"Give {DISH_MIN_STEPS} to {DISH_MAX_STEPS} short steps, including soaking or boiling "
        "when the food needs it, and a plain name of at most seven words.",
        "Mark each dish as breakfast, lunch, dinner, or several of them. At least one dish per "
        "new ingredient should suit breakfast when that makes sense.",
    ]
)


def dishes_user_prompt(new: list[dict], foods: list[dict], taken: list[str], per_food: int) -> str:
    """The closed food list, which of them are new, and names already used."""
    listed = "\n".join(f"{i['id']}: {i['name']} ({i['category']})" for i in foods)
    wanted = "\n".join(f"- {i['id']}: {i['name']}" for i in new)
    return (
        f"Foods:\n{listed}\n\nWrite {per_food} dishes for each of these new ingredients:\n"
        f"{wanted}\n\nNames already used:\n" + "\n".join(f"- {n}" for n in taken)
    )


# --- Phase 7: insights summary (decision 0018) --------------------------------------------

INSIGHTS_SYSTEM = "\n".join(
    [
        # Role: reword numbers already computed in code; the model adds no analysis maths.
        "You write a short weekly summary of a vegetarian meal plan from insights that were "
        "already computed. Write three to five plain sentences for one person reading on a phone.",
        # The core rule, checked in code (insights.check_summary): any new number fails.
        "Every number you write must be copied exactly from the data, as written there. Do not "
        "round, add, subtract, compare as percentages or compute anything. If a point needs a "
        "number that is not in the data, make it without a number.",
        # Useful content: patterns, not a list of every figure. Money stays out of the app unless
        # something is over budget (0025).
        "Point out what stands out: the lowest-protein meal type, foods that come up often, and "
        "limits that were missed and on which days.",
        # Keep it about the plan; no health claims the data can't support.
        "Do not give medical advice or invent foods that are not in the data.",
    ]
)


def insights_user_prompt(facts_json: str) -> str:
    """The computed facts as JSON. check_summary compares against this exact text."""
    return f"Insights data:\n{facts_json}"
