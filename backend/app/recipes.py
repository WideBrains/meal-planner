"""Recipe rules: what the LLM must return, the checks on it, and recomputing a candidate's numbers.

Pure functions, no database session and no network, so they can be unit tested. main.py loads
ingredients and settings and calls these; app/llm.py calls the parse/check functions on every
model reply. Every number on a recipe comes from `recompute` (via solver.evaluate), never from
the LLM or from the phone.
Decisions: docs/decisions/0008-recipe-storage.md, 0009-recipe-prompt-design.md,
           0010-llm-failure-handling.md
"""

import json
import re
from datetime import datetime

from pydantic import BaseModel, Field, ValidationError, computed_field, field_validator

from app import units
from app.config import (
    RECIPE_MAX_PREP_MINUTES,
    RECIPE_MAX_STEPS,
    RECIPE_MIN_STEPS,
    RECIPE_TOTALS_TOLERANCE,
)
from app.solver import MealLimits, Portion, SolveResult, SolverIngredient, Totals, evaluate
from app.validation import MealTag

# --- what the LLM returns (validated after the API's own schema check) ---------------------


class RecipeItemText(BaseModel):
    name: str
    grams: int


class RecipeText(BaseModel):
    """The only things the LLM writes. `items` is an echo of the input, checked, then dropped."""

    name: str = Field(min_length=1, max_length=80)
    steps: list[str] = Field(min_length=RECIPE_MIN_STEPS, max_length=RECIPE_MAX_STEPS)
    prep_minutes: int = Field(ge=1, le=RECIPE_MAX_PREP_MINUTES)
    items: list[RecipeItemText] = []

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name is blank")
        return v.strip()

    @field_validator("steps")
    @classmethod
    def strip_steps(cls, v: list[str]) -> list[str]:
        if any(not s.strip() for s in v):
            raise ValueError("a step is blank")
        return [s.strip() for s in v]


# A number followed by a gram unit: "60 g", "60g", "60 gm", "60 grams". `\b` stops "2 garlic"
# from matching; kg and mg don't match because the letter before g isn't allowed.
_GRAMS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:g|gm|gms|gram|grams)\b", re.IGNORECASE)


def parse_recipe_reply(raw: str) -> tuple[RecipeText | None, list[str]]:
    """JSON text -> RecipeText, or (None, readable errors). Never raises on bad input."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"reply is not valid JSON ({exc.msg})"]
    try:
        return RecipeText.model_validate(data), []
    except ValidationError as exc:
        errors = []
        for e in exc.errors():
            where = ".".join(str(p) for p in e["loc"]) or "reply"
            errors.append(f"{where}: {e['msg']}")
        return None, errors


def step_gram_errors(steps: list[str], allowed: set[int]) -> list[str]:
    """Every gram amount written in a step must be one of the recipe's own grams.

    Approach: regex for "<number> g|gm|grams". A step saying "add 40 g oats" when the plan has
    60 g would make the cooked dish differ from the computed macros. Rejected: stripping
    numbers from steps (hides the error, decision 0010).
    Edge cases: decimals ("12.5 g") never equal a whole-gram input, so they are rejected;
    quantities in words ("half the onion") are not caught; the item echo is the defence there.
    """
    errors = []
    for n, step in enumerate(steps, start=1):
        for m in _GRAMS_RE.finditer(step):
            value = float(m.group(1))
            if not value.is_integer() or int(value) not in allowed:
                errors.append(f"step {n} mentions {m.group(0)}, which is not a listed quantity")
    return errors


def check_recipe_text(text: RecipeText, portions: list[Portion]) -> list[str]:
    """Compare the model's echo with the input: same ingredients, same grams, nothing extra.

    Names are matched case-insensitively and trimmed, because "Paneer" vs "paneer" is not a
    quantity change. Returns [] when the text is acceptable.
    """
    want = {p.name.strip().casefold(): p for p in portions}
    errors = []
    seen = set()
    for item in text.items:
        key = item.name.strip().casefold()
        if key in seen:
            errors.append(f"items lists '{item.name}' more than once")
            continue
        seen.add(key)
        if key not in want:
            errors.append(f"items has '{item.name}', which is not a listed ingredient")
        elif item.grams != want[key].grams:
            errors.append(
                f"items has {item.name} at {item.grams} g; it must be {want[key].grams} g"
            )
    for key, p in want.items():
        if key not in seen:
            errors.append(f"items is missing {p.name} ({p.grams} g)")
    errors += step_gram_errors(text.steps, {p.grams for p in portions})
    return errors


# --- recomputing a candidate from the database ---------------------------------------------


class ItemIn(BaseModel):
    id: int
    grams: int = Field(gt=0)


class CandidateIn(BaseModel):
    """A solver candidate as the phone sends it back: ids, grams and the totals it showed."""

    meal_type: MealTag
    items: list[ItemIn] = Field(min_length=1)
    totals: Totals


class RecipeSave(CandidateIn):
    """A draft the user chose to keep. Numbers are recomputed again; text is re-checked."""

    name: str = Field(min_length=1, max_length=80)
    steps: list[str] = Field(min_length=RECIPE_MIN_STEPS, max_length=RECIPE_MAX_STEPS)
    prep_minutes: int = Field(ge=1, le=RECIPE_MAX_PREP_MINUTES)


class RecipeDraft(BaseModel):
    meal_type: MealTag
    servings: int = 1
    name: str
    steps: list[str]
    prep_minutes: int
    portions: list[Portion]
    totals: Totals


class RecipeItemOut(BaseModel):
    id: int  # ingredient id
    name: str
    category: str
    grams: int

    @computed_field
    @property
    def amount(self) -> str:
        return units.amount(self.name, self.grams)


class RecipeOut(BaseModel):
    """A saved recipe. Totals are the snapshot taken when it was saved (decision 0008)."""

    id: int
    meal_type: str
    servings: int
    name: str
    steps: list[str]
    prep_minutes: int
    items: list[RecipeItemOut]
    totals: Totals
    created_at: datetime


class RecipeSummary(BaseModel):
    id: int
    name: str
    meal_type: str
    prep_minutes: int
    totals: Totals
    foods: list[str]  # ingredient names, for the "has this food" filter (0028)


class CandidateRejected(Exception):
    """The candidate can't become a recipe; `errors` are readable reasons (HTTP 422)."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def recompute(by_id: dict, items: list[ItemIn], limits: MealLimits) -> SolveResult:
    """Totals, cost and limit check for these ids and grams, from current ingredient values.

    `by_id` maps id -> an object with the Ingredient columns (the ORM row in the app, a plain
    object in tests). Uses solver.evaluate so a recipe is measured exactly like a candidate.
    Raises CandidateRejected for unknown or repeated ids.
    """
    ids = [i.id for i in items]
    if len(set(ids)) != len(ids):
        raise CandidateRejected(["an ingredient appears more than once"])
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise CandidateRejected([f"unknown ingredient id(s): {missing}"])
    ings = []
    for item in items:
        row = by_id[item.id]
        ings.append(
            SolverIngredient(
                id=row.id,
                name=row.name,
                category=row.category,
                kcal=row.kcal,
                protein_g=row.protein_g,
                carbs_g=row.carbs_g,
                fat_g=row.fat_g,
                fibre_g=row.fibre_g,
                price_inr_per_kg=row.price_inr_per_kg,
                # Bounds are not used by evaluate; the grams are already fixed.
                min_g=item.grams,
                max_g=item.grams,
            )
        )
    return evaluate(ings, [i.grams for i in items], limits)


def verify_candidate(
    by_id: dict, items: list[ItemIn], sent: Totals, limits: MealLimits
) -> SolveResult:
    """Recompute from the database, then reject if the numbers moved or a limit is missed.

    The phone's totals are not trusted, only compared: a difference means an ingredient was
    edited (or deleted and re-added) since solving, so the macros on screen are stale.
    The limit check uses my current settings, which may have changed since the solve.
    """
    result = recompute(by_id, items, limits)
    diffs = [
        f"{k}: shown {getattr(sent, k)}, database gives {getattr(result.totals, k)}"
        for k in Totals.model_fields
        if abs(getattr(sent, k) - getattr(result.totals, k)) > RECIPE_TOTALS_TOLERANCE
    ]
    if diffs:
        raise CandidateRejected(["Ingredients changed since this was solved; solve again.", *diffs])
    if not result.feasible:
        raise CandidateRejected([u.message for u in result.unmet])
    return result
