"""The one module that calls the Anthropic API.

Phase 3: `write_recipe` turns a solved ingredient list (exact grams) into a name, steps and
prep time. The model only writes words; every reply is parsed with pydantic and checked by
app/recipes.py (same ingredients, same grams, no stray gram amounts) before it is returned.
Model names, effort, timeouts and retry counts come from app/config.py; prompt text from
app/prompts.py. The API key stays on the backend (backend/.env), never in the frontend.
Phase 5: `read_label` copies values off a label photo (vision); `explain_product` writes red
flags and an explanation for a verdict already computed in code (app/products.py).
Phase 6: `extract_recipe` copies ingredient lines out of recipe text (amounts as text, parsed
in app/importer.py) and `match_ingredients` maps names to my ingredient ids.
Phase 7: `summarize_insights` rewords computed insights; it may only repeat their numbers.
Dish book: `write_dishes` writes dishes for foods I add (checked by app/dishes.py).
Decisions: docs/decisions/0009-recipe-prompt-design.md, 0010-llm-failure-handling.md,
           0014-label-reading-and-product-storage.md,
           0015-recipe-source-extraction.md, 0016-ingredient-matching-and-alias-cache.md,
           0018-insights.md, 0022-dish-book-and-bridges.md
"""

import anthropic

from app.config import (
    ANTHROPIC_API_KEY,
    DISH_EFFORT,
    DISH_MAX_TOKENS,
    DISH_TIMEOUT_S,
    DISHES_PER_FOOD,
    EXTRACT_MAX_TOKENS,
    INSIGHTS_SUMMARY_MAX_TOKENS,
    LABEL_EFFORT,
    LABEL_MAX_TOKENS,
    LLM_FIX_RETRIES,
    LLM_TIMEOUT_S,
    MATCH_MAX_TOKENS,
    MODEL_EXTRACTION,
    MODEL_IDEATION,
    PRODUCT_NOTES_MAX_TOKENS,
    RECIPE_EFFORT,
    RECIPE_MAX_TOKENS,
)
from app.dishes import DishReply, DishText, check_dishes
from app.importer import (
    ExtractedRecipe,
    Match,
    MatchReply,
    check_extraction,
    check_matches,
)
from app.insights import SummaryReply, check_summary
from app.products import (
    LabelRead,
    ProductNotes,
    check_product_notes,
    parse_json_reply,
)
from app.prompts import (
    DISH_SYSTEM,
    EXTRACT_SYSTEM,
    INSIGHTS_SYSTEM,
    LABEL_SYSTEM,
    LABEL_USER,
    MATCH_SYSTEM,
    PRODUCT_SYSTEM,
    RECIPE_SYSTEM,
    dishes_user_prompt,
    extract_user_prompt,
    insights_user_prompt,
    match_user_prompt,
    product_fix_prompt,
    product_user_prompt,
    recipe_fix_prompt,
    recipe_user_prompt,
)
from app.recipes import RecipeText, check_recipe_text, parse_recipe_reply
from app.solver import Portion

# Structured-output schema. The API guarantees the reply parses and has these fields; length
# limits and the quantity rules are checked afterwards by pydantic and recipes.py, because a
# JSON schema can't say "grams must equal the input".
RECIPE_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "steps": {"type": "array", "items": {"type": "string"}},
        "prep_minutes": {"type": "integer"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "grams": {"type": "integer"}},
                "required": ["name", "grams"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["name", "steps", "prep_minutes", "items"],
    "additionalProperties": False,
}


class LLMUnavailable(Exception):
    """Not configured (no API key). HTTP 503: nothing to retry until it's set."""


class LLMFailed(Exception):
    """The call failed or the reply broke the rules after the corrective retry. HTTP 502."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _call(
    client: anthropic.Anthropic,
    messages: list,
    model: str = MODEL_IDEATION,
    system: str = RECIPE_SYSTEM,
    schema: dict = RECIPE_SCHEMA,
    max_tokens: int = RECIPE_MAX_TOKENS,
    effort: str | None = RECIPE_EFFORT,
) -> anthropic.types.Message:
    """One API request, with SDK errors turned into readable LLMFailed messages.

    The SDK already retries connection errors, timeouts, 429 and 5xx twice with backoff
    (decision 0010), so anything that reaches here has failed for real. Defaults are the
    recipe call; the product calls pass their own model, prompt and schema. effort=None
    leaves it out (the extraction model is fast enough without tuning it).
    """
    output_config: dict = {"format": {"type": "json_schema", "schema": schema}}
    if effort is not None:
        output_config["effort"] = effort
    try:
        return client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config=output_config,
        )
    except anthropic.AuthenticationError:
        raise LLMFailed(["The Anthropic API key was rejected; check backend/.env"]) from None
    except anthropic.RateLimitError:
        raise LLMFailed(["Anthropic API rate limit hit; try again in a minute"]) from None
    except anthropic.APIStatusError as exc:
        raise LLMFailed([f"Anthropic API error {exc.status_code}: {exc.message}"]) from None
    except anthropic.APIConnectionError:
        # Includes APITimeoutError (a subclass).
        raise LLMFailed(["Could not reach the Anthropic API (network or timeout)"]) from None


def write_recipe(meal_type: str, portions: list[Portion]) -> RecipeText:
    """Ask the model for name, steps and prep time for exactly these portions.

    Approach: structured output (JSON schema), then pydantic + rule checks; on a rule break,
    send the reply back with the exact errors for up to LLM_FIX_RETRIES corrective rounds.
    Rejected: forced tool calls (Sonnet 5.5 returns 400 for forced tool_choice); repairing the
    reply in code (would hide the model changing quantities). See decisions 0009, 0010.
    Edge cases: refusal and max_tokens stop reasons fail at once (a retry won't change them).
    """
    if not ANTHROPIC_API_KEY:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set in backend/.env")
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=LLM_TIMEOUT_S)
    listed = [{"name": p.name, "category": p.category, "grams": p.grams} for p in portions]
    messages: list = [{"role": "user", "content": recipe_user_prompt(meal_type, listed)}]
    errors: list[str] = []
    for _ in range(1 + LLM_FIX_RETRIES):
        resp = _call(client, messages)
        if resp.stop_reason == "refusal":
            raise LLMFailed(["The model declined to write this recipe"])
        if resp.stop_reason == "max_tokens":
            raise LLMFailed(["The model's reply was cut off (max_tokens)"])
        raw = next((b.text for b in resp.content if b.type == "text"), "")
        text, errors = parse_recipe_reply(raw)
        if text is not None:
            errors = check_recipe_text(text, portions)
            if not errors:
                return text
        # Send the full reply back unchanged (thinking blocks included), then the errors.
        messages += [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": recipe_fix_prompt(errors)},
        ]
    raise LLMFailed(["The model still broke the recipe rules after being told how:", *errors])


# --- Phase 5: packaged products (decision 0014) ------------------------------------------

_NUM = {"type": ["number", "null"]}
LABEL_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": ["string", "null"]},
        **{
            k: _NUM
            for k in (
                "kcal",
                "protein_g",
                "carbs_g",
                "fat_g",
                "fibre_g",
                "sugar_g",
                "sodium_mg",
                "salt_g",
                "sat_fat_g",
                "serving_g",
                "pack_g",
                "price_inr",
            )
        },
        "ingredients_text": {"type": ["string", "null"]},
    },
    "additionalProperties": False,
}
LABEL_SCHEMA["required"] = list(LABEL_SCHEMA["properties"])

NOTES_SCHEMA = {
    "type": "object",
    "properties": {
        "red_flags": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"term": {"type": "string"}, "reason": {"type": "string"}},
                "required": ["term", "reason"],
                "additionalProperties": False,
            },
        },
        "explanation": {"type": "string"},
    },
    "required": ["red_flags", "explanation"],
    "additionalProperties": False,
}


def _client() -> anthropic.Anthropic:
    if not ANTHROPIC_API_KEY:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set in backend/.env")
    return anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=LLM_TIMEOUT_S)


def _stop_errors(resp: anthropic.types.Message, what: str) -> None:
    if resp.stop_reason == "refusal":
        raise LLMFailed([f"The model declined to {what}"])
    if resp.stop_reason == "max_tokens":
        raise LLMFailed(["The model's reply was cut off (max_tokens)"])


def read_label(image_b64: str, media_type: str) -> LabelRead:
    """Copy label values off a photo (vision model). Nothing is scored or saved here.

    Approach: structured output with every field nullable; the model copies the per 100 g
    column and leaves unreadable values null, so I fill them in on the confirm form.
    Rejected: asking it to convert per-serving values (an LLM computing numbers, 0014).
    Edge cases: a schema/pydantic failure gets one corrective round (decision 0010); a
    negative number fails pydantic and is sent back the same way.
    """
    client = _client()
    image = {"type": "base64", "media_type": media_type, "data": image_b64}
    messages: list = [
        {
            "role": "user",
            "content": [{"type": "image", "source": image}, {"type": "text", "text": LABEL_USER}],
        }
    ]
    errors: list[str] = []
    for _ in range(1 + LLM_FIX_RETRIES):
        resp = _call(
            client,
            messages,
            model=MODEL_IDEATION,
            system=LABEL_SYSTEM,
            schema=LABEL_SCHEMA,
            max_tokens=LABEL_MAX_TOKENS,
            effort=LABEL_EFFORT,
        )
        _stop_errors(resp, "read this label")
        raw = next((b.text for b in resp.content if b.type == "text"), "")
        read, errors = parse_json_reply(raw, LabelRead)
        if read is not None:
            return read
        messages += [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": product_fix_prompt(errors)},
        ]
    raise LLMFailed(["The model could not return valid label values:", *errors])


def explain_product(label: dict, verdict: str, reasons: list[str], gap: str | None) -> ProductNotes:
    """Red flags from the ingredient list and a short explanation of a code-made verdict.

    Approach: extraction model, structured output, then `check_product_notes` (every flag
    term is in the ingredient text; no digits in the explanation) with one corrective round.
    The caller treats any failure as "no explanation": the verdict never depends on this.
    """
    client = _client()
    messages: list = [
        {"role": "user", "content": product_user_prompt(label, verdict, reasons, gap)}
    ]
    errors: list[str] = []
    for _ in range(1 + LLM_FIX_RETRIES):
        resp = _call(
            client,
            messages,
            model=MODEL_EXTRACTION,
            system=PRODUCT_SYSTEM,
            schema=NOTES_SCHEMA,
            max_tokens=PRODUCT_NOTES_MAX_TOKENS,
            effort=None,
        )
        _stop_errors(resp, "explain this product")
        raw = next((b.text for b in resp.content if b.type == "text"), "")
        notes, errors = parse_json_reply(raw, ProductNotes)
        if notes is not None:
            errors = check_product_notes(notes, label["ingredients_text"])
            if not errors:
                return notes
        messages += [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": product_fix_prompt(errors)},
        ]
    raise LLMFailed(["The model still broke the explanation rules:", *errors])


# --- Phase 6: recipe import (decisions 0015, 0016) ----------------------------------------

_STR = {"type": ["string", "null"]}
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": _STR,
        "servings_text": _STR,
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "amount_text": _STR},
                "required": ["name", "amount_text"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "servings_text", "ingredients"],
    "additionalProperties": False,
}

MATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "matches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "phrase": {"type": "string"},
                    "ingredient_id": {"type": ["integer", "null"]},
                    "confidence": {"type": "string", "enum": ["high", "low"]},
                },
                "required": ["phrase", "ingredient_id", "confidence"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["matches"],
    "additionalProperties": False,
}


def _ask(
    messages: list,
    system: str,
    schema: dict,
    max_tokens: int,
    what: str,
    parse,
    check,
    model: str = MODEL_EXTRACTION,
    effort: str | None = None,
    timeout: float = LLM_TIMEOUT_S,
    retries: int = 2,  # the SDK's own default, for network errors
):
    """The shared loop: call, parse with pydantic, check, one corrective round (0010)."""
    client = _client().with_options(timeout=timeout, max_retries=retries)
    errors: list[str] = []
    for _ in range(1 + LLM_FIX_RETRIES):
        resp = _call(
            client,
            messages,
            model=model,
            system=system,
            schema=schema,
            max_tokens=max_tokens,
            effort=effort,
        )
        _stop_errors(resp, what)
        raw = next((b.text for b in resp.content if b.type == "text"), "")
        value, errors = parse(raw)
        if value is not None:
            errors = check(value)
            if not errors:
                return value
        messages += [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": product_fix_prompt(errors)},
        ]
    raise LLMFailed([f"The model could not {what} within the rules:", *errors])


def extract_recipe(source: str, text: str) -> ExtractedRecipe:
    """Ingredient names and copied amount phrases from recipe text (decision 0015).

    Approach: extraction model, structured output, then `check_extraction`: every
    amount_text and servings_text must appear in `text`, so no amount can be invented.
    Rejected: asking for numeric quantities (an LLM producing numbers).
    Edge cases: no ingredients found counts as a rule break (one retry, then 502).
    """
    messages: list = [{"role": "user", "content": extract_user_prompt(source, text)}]
    return _ask(
        messages,
        EXTRACT_SYSTEM,
        EXTRACT_SCHEMA,
        EXTRACT_MAX_TOKENS,
        "read the ingredients",
        lambda raw: parse_json_reply(raw, ExtractedRecipe),
        lambda ext: check_extraction(ext, text),
    )


def match_ingredients(phrases: list[str], ingredients: list[dict]) -> list[Match]:
    """Each phrase -> one of my ingredient ids or null, with high/low confidence (0016).

    `ingredients` items have id, name and category. Checked by `check_matches`: every
    phrase answered once, every id real. The caller saves high matches as aliases.
    """
    messages: list = [{"role": "user", "content": match_user_prompt(phrases, ingredients)}]
    valid = {i["id"] for i in ingredients}
    reply = _ask(
        messages,
        MATCH_SYSTEM,
        MATCH_SCHEMA,
        MATCH_MAX_TOKENS,
        "match the ingredients",
        lambda raw: parse_json_reply(raw, MatchReply),
        lambda r: check_matches(r, phrases, valid),
    )
    return reply.matches


# --- Phase 7: insights summary (decision 0018) --------------------------------------------

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}


def summarize_insights(facts_json: str) -> str:
    """A short summary of insights computed in code (app/insights.py).

    Approach: extraction model, structured output, then `check_summary`: every number in the
    text must be a number in the prompt, so nothing new can appear. One corrective round.
    The caller shows a failure in place of the summary; the numbers never depend on this.
    """
    prompt = insights_user_prompt(facts_json)
    reply = _ask(
        [{"role": "user", "content": prompt}],
        INSIGHTS_SYSTEM,
        SUMMARY_SCHEMA,
        INSIGHTS_SUMMARY_MAX_TOKENS,
        "summarise the insights",
        lambda raw: parse_json_reply(raw, SummaryReply),
        lambda r: check_summary(r, prompt),
    )
    return reply.summary


# --- dish book (decision 0022) ------------------------------------------------------------

DISHES_SCHEMA = {
    "type": "object",
    "properties": {
        "dishes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "meal_types": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["breakfast", "lunch", "dinner"]},
                    },
                    "ingredient_ids": {"type": "array", "items": {"type": "integer"}},
                    "steps": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["name", "meal_types", "ingredient_ids", "steps"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["dishes"],
    "additionalProperties": False,
}


def write_dishes(new: list[dict], foods: list[dict], taken: list[str]) -> list[DishText]:
    """Dishes for foods I just added, from my own food list; no amounts (decision 0022).

    Approach: ideation model, one call for all new foods, structured output, then
    `check_dishes` with one corrective round. `foods` items have id, name and category.
    Rejected: asking for a dish each time a menu is planned (cost, waiting, and a menu that
    fails when the API does).
    """
    valid = {i["id"] for i in foods}
    reply = _ask(
        [{"role": "user", "content": dishes_user_prompt(new, foods, taken, DISHES_PER_FOOD)}],
        DISH_SYSTEM,
        DISHES_SCHEMA,
        DISH_MAX_TOKENS,
        "write dishes",
        lambda raw: parse_json_reply(raw, DishReply),
        lambda r: check_dishes(r, {i["id"] for i in new}, valid, set(taken)),
        model=MODEL_IDEATION,
        effort=DISH_EFFORT,
        timeout=DISH_TIMEOUT_S,
        retries=0,
    )
    return reply.dishes
