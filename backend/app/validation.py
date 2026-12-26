"""Ingredient validation: what the API accepts, the kcal warning, and the computed columns.

Used by the ingredient endpoints in main.py and by CSV import (the seed script and
POST /ingredients/import share parse_csv). Hard rules reject bad input; the kcal check only
warns, and never blocks saving.
Decision: docs/decisions/0004-kcal-consistency-warning.md
Macro basis (per 100 g raw/dry): docs/decisions/0003-ingredient-macro-basis.md
Category: docs/decisions/0007-ingredient-category.md
"""

import csv
import io
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, computed_field, field_validator

from app.config import (
    ATWATER_CARBS,
    ATWATER_FAT,
    ATWATER_PROTEIN,
    CATEGORIES,
    DISPLAY_UNITS,
    KCAL_TOLERANCE,
    MEAL_TAGS,
    ROLES,
)
from app.models import Ingredient

# Subscripting Literal with a tuple expands it, so the allowed values live only in config.py.
Role = Literal[ROLES]
Category = Literal[CATEGORIES]
MealTag = Literal[MEAL_TAGS]

CSV_COLUMNS = [
    "name",
    "role",
    "category",
    "meal_tags",
    "kcal",
    "protein_g",
    "carbs_g",
    "fat_g",
    "fibre_g",
    "price_inr_per_kg",
    "notes",
]


class IngredientIn(BaseModel):
    """What a client may send to create or update an ingredient. Numbers are per 100 g."""

    name: str = Field(min_length=1, max_length=120)
    role: Role
    category: Category
    meal_tags: list[MealTag] = []
    kcal: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    fibre_g: float = Field(ge=0)
    price_inr_per_kg: float = Field(ge=0)
    notes: str = ""

    @field_validator("name", "notes", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("meal_tags", mode="before")
    @classmethod
    def split_tags(cls, v):
        # The CSV stores "lunch;dinner"; the JSON API sends a list. Accept both.
        if isinstance(v, str):
            v = [t.strip() for t in v.split(";") if t.strip()]
        # Drop duplicates and keep the fixed meal order, so storage is stable.
        return [t for t in MEAL_TAGS if t in v] + [t for t in v if t not in MEAL_TAGS]

    def to_db_values(self) -> dict:
        return {**self.model_dump(), "meal_tags": ";".join(self.meal_tags)}


class IngredientOut(BaseModel):
    """An ingredient as the API returns it: stored values plus computed columns and warnings."""

    id: int
    name: str
    role: str
    category: str
    meal_tags: list[str]
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fibre_g: float
    price_inr_per_kg: float
    notes: str
    protein_per_100kcal: float | None
    cost_per_10g_protein: float | None
    warnings: list[str]

    @computed_field
    @property
    def per(self) -> str:
        """What the per-100 values are of: milk labels give them per 100 ml (decision 0027)."""
        return "100 ml" if DISPLAY_UNITS.get(self.name, ("g",))[0] == "ml" else "100 g"


def kcal_warnings(kcal: float, protein_g: float, carbs_g: float, fat_g: float) -> list[str]:
    """Warn when stated kcal disagrees with the Atwater estimate by more than KCAL_TOLERANCE.

    Approach: estimate = 4P + 4C + 9F, compared relative to the estimate (not to kcal) because the
    macros are the values the solver relies on most. Carbs are counted as written, without
    subtracting fibre: sources disagree on whether carbs include fibre, so high-fibre vegetables
    may warn (decision 0004 explains the trade-off).
    Edge cases: everything 0 (salt, water) is fine; kcal > 0 with no macros warns.
    """
    estimate = ATWATER_PROTEIN * protein_g + ATWATER_CARBS * carbs_g + ATWATER_FAT * fat_g
    if estimate == 0:
        return [] if kcal == 0 else [f"kcal is {kcal:g} but protein, carbs and fat are all 0"]
    diff = (kcal - estimate) / estimate
    if abs(diff) <= KCAL_TOLERANCE:
        return []
    direction = "above" if diff > 0 else "below"
    return [f"kcal {kcal:g} is {abs(diff):.0%} {direction} 4P+4C+9F = {estimate:.0f}"]


def protein_per_100kcal(kcal: float, protein_g: float) -> float | None:
    """Grams of protein per 100 kcal: how 'protein-dense' a food is. None when kcal is 0."""
    return round(protein_g / kcal * 100, 1) if kcal > 0 else None


def cost_per_10g_protein(price_inr_per_kg: float, protein_g: float) -> float | None:
    """INR to get 10 g of protein from this ingredient alone. None when it has no protein.

    10 g protein needs 1000 / protein_g grams of food at price_inr_per_kg / 1000 INR per gram,
    which simplifies to price_inr_per_kg / protein_g.
    """
    return round(price_inr_per_kg / protein_g, 2) if protein_g > 0 else None


def to_out(ing: Ingredient) -> IngredientOut:
    return IngredientOut(
        id=ing.id,
        name=ing.name,
        role=ing.role,
        category=ing.category,
        meal_tags=[t for t in ing.meal_tags.split(";") if t],
        kcal=ing.kcal,
        protein_g=ing.protein_g,
        carbs_g=ing.carbs_g,
        fat_g=ing.fat_g,
        fibre_g=ing.fibre_g,
        price_inr_per_kg=ing.price_inr_per_kg,
        notes=ing.notes,
        protein_per_100kcal=protein_per_100kcal(ing.kcal, ing.protein_g),
        cost_per_10g_protein=cost_per_10g_protein(ing.price_inr_per_kg, ing.protein_g),
        warnings=kcal_warnings(ing.kcal, ing.protein_g, ing.carbs_g, ing.fat_g),
    )


def format_errors(exc: ValidationError) -> str:
    """One readable line per pydantic error, e.g. 'protein_g: Input should be ... 0'."""
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"]
        for e in exc.errors()
    )


def parse_csv(text: str) -> tuple[list[IngredientIn], list[dict]]:
    """Parse CSV text with the seed file's columns. Returns (rows, errors).

    Every row is validated so the caller can import all-or-nothing: one bad row should not
    leave a half-imported database. Row numbers in errors count the header as row 1, matching
    what a spreadsheet shows. Extra columns are ignored; missing columns are one error.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))  # Excel adds a BOM
    missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        return [], [{"row": 1, "error": f"missing columns: {', '.join(missing)}"}]
    rows, errors = [], []
    for line, raw in enumerate(reader, start=2):
        # A blank number cell stays "" and fails validation: a missed value should surface,
        # not silently become 0.
        values = {c: (raw[c] or "").strip() for c in CSV_COLUMNS}
        try:
            rows.append(IngredientIn(**values))
        except ValidationError as exc:
            errors.append({"row": line, "name": values["name"], "error": format_errors(exc)})
    return rows, errors
