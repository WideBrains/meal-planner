"""Packaged-product judge: label values in, verdict (base / bridge / reject) out, all in code.

Pure functions and pydantic models, no database and no network, so the scoring is unit
tested. main.py calls `judge` with the serving kcal cap from config; app/llm.py reads
label photos into `LabelRead` and writes red flags + an explanation, which are checked here
(`check_product_notes`) and never change the verdict. Thresholds: app/config.py.
Decisions: docs/decisions/0013-product-scoring-rules.md,
           docs/decisions/0014-label-reading-and-product-storage.md
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.config import (
    BASE_MAX_INGREDIENTS,
    BASE_MAX_SAT_FAT_G,
    BASE_MAX_SODIUM_MG,
    BASE_MAX_SUGAR_G,
    BASE_MIN_PROTEIN_PER_100KCAL,
    BRIDGE_MIN_SERVING_PROTEIN_G,
    PROCESSING_MARKERS,
    PRODUCT_EXPLANATION_MAX_CHARS,
    PRODUCT_MAX_RED_FLAGS,
    REJECT_COST_PER_10G_PROTEIN,
    REJECT_MAX_SAT_FAT_G,
    REJECT_MAX_SODIUM_MG,
    REJECT_MAX_SUGAR_G,
    REJECT_MIN_PROTEIN_PER_100KCAL,
    SODIUM_MG_PER_G_SALT,
)
from app.validation import Category, MealTag, cost_per_10g_protein, protein_per_100kcal

Verdict = Literal["base", "bridge", "reject"]

# --- input ----------------------------------------------------------------------------------


class LabelIn(BaseModel):
    """Confirmed label values. Nutrients per 100 g as printed; money in INR for the whole pack."""

    name: str = Field(min_length=1, max_length=120)
    # kcal > 0: protein per 100 kcal is the core metric and is undefined at 0.
    kcal: float = Field(gt=0)
    protein_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    # Many Indian labels omit fibre; 0 then, which only understates the product.
    fibre_g: float = Field(ge=0, default=0)
    sugar_g: float = Field(ge=0)
    sodium_mg: float = Field(ge=0)
    sat_fat_g: float = Field(ge=0)
    serving_g: float = Field(gt=0)
    price_inr: float = Field(gt=0)
    pack_g: float = Field(gt=0)
    ingredients_text: str = ""

    @field_validator("name", "ingredients_text", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def consistent(self):
        """Impossible combinations are almost always a misread or mistyped label."""
        errors = []
        if self.sugar_g > self.carbs_g:
            errors.append(f"sugar {self.sugar_g:g} g is more than carbs {self.carbs_g:g} g")
        if self.sat_fat_g > self.fat_g:
            errors.append(f"saturated fat {self.sat_fat_g:g} g is more than fat {self.fat_g:g} g")
        if self.protein_g + self.carbs_g + self.fat_g > 100:
            errors.append("protein + carbs + fat is more than 100 g per 100 g")
        if self.serving_g > self.pack_g:
            errors.append(f"serving {self.serving_g:g} g is bigger than the pack {self.pack_g:g} g")
        if errors:
            raise ValueError("; ".join(errors))
        return self


# --- output ---------------------------------------------------------------------------------


class Metrics(BaseModel):
    """Everything the verdict is based on, all computed here."""

    protein_per_100kcal: float
    price_inr_per_kg: float
    cost_per_10g_protein: float | None  # None when the product has no protein
    ingredient_count: int  # 0 = no ingredient list given
    markers: list[str]  # processing markers found in the ingredient text
    serving_kcal: float
    serving_protein_g: float
    serving_cost_inr: float


class Judgement(BaseModel):
    verdict: Verdict
    # Reject: every reject line hit. Bridge: why it isn't base. Base: empty.
    reasons: list[str]
    gap: str | None  # bridge only: which gap it closes and how
    metrics: Metrics


# --- scoring --------------------------------------------------------------------------------

_LIST_PREFIX_RE = re.compile(r"^\s*ingredients?\s*[:\-]\s*", re.IGNORECASE)


def ingredient_count(text: str) -> int:
    """Number of top-level ingredients in a label's ingredient list.

    Approach: split on commas and semicolons that are outside brackets, so
    "spices (salt, chilli, cumin)" counts as one ingredient, which is how labels group
    compound ingredients. A leading "Ingredients:" and a trailing full stop are ignored.
    Rejected: asking the LLM to count (a number from the LLM).
    Edge cases: empty text -> 0; unbalanced brackets are treated as closed at the end;
    "and" inside an item ("salt and pepper") is not split, which slightly undercounts.
    """
    text = _LIST_PREFIX_RE.sub("", text).strip().rstrip(".")
    parts, depth, current = [], 0, []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return sum(1 for p in parts if p.strip())


def processing_markers(text: str) -> list[str]:
    """Which `PROCESSING_MARKERS` appear in the ingredient text, as whole words, any case.

    Whole words so "621" doesn't match inside "16210" and "palm oil" doesn't need exact
    spacing beyond one space. Edge case: "E621" (EU style) doesn't match; Indian labels
    write "INS 621" or "(621)".
    """
    lowered = text.lower()
    return [m for m in PROCESSING_MARKERS if re.search(rf"\b{re.escape(m)}\b", lowered)]


def metrics(label: LabelIn) -> Metrics:
    price_per_kg = label.price_inr / label.pack_g * 1000
    per_g = label.serving_g / 100
    return Metrics(
        protein_per_100kcal=protein_per_100kcal(label.kcal, label.protein_g),
        price_inr_per_kg=round(price_per_kg, 2),
        cost_per_10g_protein=cost_per_10g_protein(price_per_kg, label.protein_g),
        ingredient_count=ingredient_count(label.ingredients_text),
        markers=processing_markers(label.ingredients_text),
        serving_kcal=round(label.kcal * per_g, 1),
        serving_protein_g=round(label.protein_g * per_g, 1),
        serving_cost_inr=round(label.price_inr * label.serving_g / label.pack_g, 2),
    )


def judge(label: LabelIn, serving_kcal_max: float) -> Judgement:
    """Base, bridge or reject, with the reason for every failed line (decision 0013).

    Approach: fixed rules, checked in order: reject lines; then base lines; then the bridge
    test (a serving gives >= BRIDGE_MIN_SERVING_PROTEIN_G protein within the serving kcal cap).
    The gap a bridge closes is always the daily protein floor: it's the only daily gap the
    settings define. Rejected: a weighted score (hides why, lets one good figure buy back a
    bad one); LLM flags in the verdict (not reproducible).
    Edge cases: no ingredient list -> can't be base (processing unknown); no protein -> the
    density line already rejects it, so cost isn't checked; values exactly on a line pass.
    """
    m = metrics(label)
    density = m.protein_per_100kcal

    reject = []
    if density < REJECT_MIN_PROTEIN_PER_100KCAL:
        reject.append(
            f"protein {density:g} g per 100 kcal is below {REJECT_MIN_PROTEIN_PER_100KCAL} g"
        )
    if label.sugar_g > REJECT_MAX_SUGAR_G:
        reject.append(f"sugar {label.sugar_g:g} g is above {REJECT_MAX_SUGAR_G:g} g")
    if label.sodium_mg > REJECT_MAX_SODIUM_MG:
        reject.append(f"sodium {label.sodium_mg:g} mg is above {REJECT_MAX_SODIUM_MG} mg")
    if label.sat_fat_g > REJECT_MAX_SAT_FAT_G:
        reject.append(f"saturated fat {label.sat_fat_g:g} g is above {REJECT_MAX_SAT_FAT_G} g")
    cost = m.cost_per_10g_protein
    if cost is not None and cost > REJECT_COST_PER_10G_PROTEIN:
        reject.append(f"₹{cost:g} per 10 g protein is above ₹{REJECT_COST_PER_10G_PROTEIN}")
    if reject:
        return Judgement(verdict="reject", reasons=reject, gap=None, metrics=m)

    not_base = []
    if density < BASE_MIN_PROTEIN_PER_100KCAL:
        not_base.append(
            f"protein {density:g} g per 100 kcal is below {BASE_MIN_PROTEIN_PER_100KCAL} g"
        )
    if label.sugar_g > BASE_MAX_SUGAR_G:
        not_base.append(f"sugar {label.sugar_g:g} g is above {BASE_MAX_SUGAR_G} g")
    if label.sodium_mg > BASE_MAX_SODIUM_MG:
        not_base.append(f"sodium {label.sodium_mg:g} mg is above {BASE_MAX_SODIUM_MG} mg")
    if label.sat_fat_g > BASE_MAX_SAT_FAT_G:
        not_base.append(f"saturated fat {label.sat_fat_g:g} g is above {BASE_MAX_SAT_FAT_G} g")
    if m.ingredient_count == 0:
        not_base.append("no ingredient list, so processing can't be checked")
    elif m.ingredient_count > BASE_MAX_INGREDIENTS:
        not_base.append(f"{m.ingredient_count} ingredients, more than {BASE_MAX_INGREDIENTS}")
    if m.markers:
        not_base.append("processing markers: " + ", ".join(m.markers))
    if not not_base:
        return Judgement(verdict="base", reasons=[], gap=None, metrics=m)

    no_bridge = []
    if m.serving_protein_g < BRIDGE_MIN_SERVING_PROTEIN_G:
        no_bridge.append(
            f"one {label.serving_g:g} g serving gives {m.serving_protein_g:g} g protein, "
            f"less than {BRIDGE_MIN_SERVING_PROTEIN_G} g"
        )
    if m.serving_kcal > serving_kcal_max:
        no_bridge.append(
            f"one {label.serving_g:g} g serving is {m.serving_kcal:g} kcal, "
            f"above the {serving_kcal_max:g} kcal serving cap"
        )
    if no_bridge:
        return Judgement(verdict="reject", reasons=not_base + no_bridge, gap=None, metrics=m)

    gap = (
        f"protein: one {label.serving_g:g} g serving adds {m.serving_protein_g:g} g protein "
        f"for {m.serving_kcal:g} kcal and ₹{m.serving_cost_inr:g}, "
        f"within the {serving_kcal_max:g} kcal serving cap"
    )
    return Judgement(verdict="bridge", reasons=not_base, gap=gap, metrics=m)


def ingredient_notes(label: LabelIn, j: Judgement) -> str:
    """The summary stored in the saved ingredient's `notes` (decision 0014: no new columns)."""
    parts = [
        f"Product judge: {j.verdict}" + (" (protein gap)" if j.verdict == "bridge" else "") + ".",
        f"Per 100 g: sugar {label.sugar_g:g} g, sodium {label.sodium_mg:g} mg, "
        f"sat fat {label.sat_fat_g:g} g.",
        f"Serving {label.serving_g:g} g; ₹{label.price_inr:g} per {label.pack_g:g} g pack.",
    ]
    # Labels often start the list with "Ingredients:"; drop it so the note doesn't repeat it.
    listed = _LIST_PREFIX_RE.sub("", label.ingredients_text).strip()
    if listed:
        parts.append(f"Ingredients: {listed}")
    return " ".join(parts)


# --- what the LLM returns -------------------------------------------------------------------


class LabelRead(BaseModel):
    """Values the vision model copied off a label photo. Null = not printed / not readable.

    The model copies; it never converts. If only salt is printed, `salt_g` is set and
    `label_from_read` converts it to sodium in code.
    """

    name: str | None = None
    kcal: float | None = Field(default=None, ge=0)
    protein_g: float | None = Field(default=None, ge=0)
    carbs_g: float | None = Field(default=None, ge=0)
    fat_g: float | None = Field(default=None, ge=0)
    fibre_g: float | None = Field(default=None, ge=0)
    sugar_g: float | None = Field(default=None, ge=0)
    sodium_mg: float | None = Field(default=None, ge=0)
    salt_g: float | None = Field(default=None, ge=0)
    sat_fat_g: float | None = Field(default=None, ge=0)
    serving_g: float | None = Field(default=None, ge=0)
    pack_g: float | None = Field(default=None, ge=0)
    price_inr: float | None = Field(default=None, ge=0)
    ingredients_text: str | None = None


def label_from_read(read: LabelRead) -> dict:
    """Pre-fill values for the confirm form. Only conversion: salt -> sodium, in code."""
    values = read.model_dump(exclude={"salt_g"})
    if values["sodium_mg"] is None and read.salt_g is not None:
        values["sodium_mg"] = round(read.salt_g * SODIUM_MG_PER_G_SALT, 1)
    return values


class RedFlag(BaseModel):
    term: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=200)


class ProductNotes(BaseModel):
    """Words only: red flags from the ingredient list and an explanation of the verdict."""

    red_flags: list[RedFlag] = Field(max_length=PRODUCT_MAX_RED_FLAGS)
    explanation: str = Field(min_length=1, max_length=PRODUCT_EXPLANATION_MAX_CHARS)


def parse_json_reply(raw: str, model: type[BaseModel]) -> tuple[BaseModel | None, list[str]]:
    """JSON text -> `model`, or (None, readable errors). Never raises on bad input."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"reply is not valid JSON ({exc.msg})"]
    try:
        return model.model_validate(data), []
    except ValidationError as exc:
        return None, [
            f"{'.'.join(str(p) for p in e['loc']) or 'reply'}: {e['msg']}" for e in exc.errors()
        ]


def check_product_notes(notes: ProductNotes, ingredients_text: str) -> list[str]:
    """Rules the schema can't express (decision 0014).

    - Every red-flag term must appear in the ingredient text (case-insensitive), so the model
      can't flag an ingredient the product doesn't have.
    - The explanation contains no digits: every number shown comes from code, so the model
      can't state a figure that disagrees with the computed one.
    """
    errors = []
    text = ingredients_text.lower()
    for f in notes.red_flags:
        if f.term.strip().lower() not in text:
            errors.append(f"red flag '{f.term}' does not appear in the ingredient list")
    if re.search(r"\d", notes.explanation):
        errors.append("explanation contains a number; write it without any digits")
    return errors


class ProductSave(BaseModel):
    """Save request: the confirmed label plus what the form chooses for the ingredient row."""

    label: LabelIn
    category: Category
    meal_tags: list[MealTag] = []
