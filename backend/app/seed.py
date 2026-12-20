"""Load data/ingredients_seed.csv and data/dishes_seed.csv into the database.
Run: `python -m app.seed` from backend/. `python -m app.seed --limits` also resets my daily
limits to the values in config.py.

Idempotent: rows are upserted by ingredient name, so re-running never duplicates and
picks up any edits made to the CSV. Also creates the settings row with placeholder limits
if it does not exist (never overwrites limits already set). Rows are validated with the same
rules as the API (app/validation.py); one bad row stops the whole seed.
Decisions: docs/decisions/0001-backend-stack-and-db.md,
           docs/decisions/0003-ingredient-macro-basis.md,
           docs/decisions/0004-kcal-consistency-warning.md,
           docs/decisions/0022-dish-book-and-bridges.md
"""

import csv
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DEFAULT_SETTINGS, DISHES_CSV, SEED_CSV
from app.db import SessionLocal, init_db
from app.models import DishIdea, FoodPref, Ingredient, RecipeItem, Settings
from app.validation import IngredientIn, parse_csv

# Foods I dropped. Removed from databases seeded earlier, or rated "never" if an old recipe
# still uses them.
RETIRED_FOODS = ("Whey protein (generic)", "High-protein atta (MillD)")
# old name -> (new name, price): foods renamed after databases were already seeded.
RENAMED_FOODS = {"SuperYou protein": ("Whey scoop", 0.0)}  # I get it for free


def upsert_ingredients(db: Session, rows: list[IngredientIn]) -> tuple[int, int]:
    """Insert or update each row by name. Returns (inserted, updated). Does not commit.

    Matching on name rather than wiping and reloading keeps ingredient ids stable, which
    later phases need because recipes will reference ingredients by id. Shared by the seed
    script and POST /ingredients/import. If a name appears twice, the later row wins.
    """
    existing = {i.name: i for i in db.scalars(select(Ingredient))}
    inserted = updated = 0
    for row in rows:
        values = row.to_db_values()
        if (ing := existing.get(values["name"])) is not None:
            for k, v in values.items():
                setattr(ing, k, v)
            updated += 1
        else:
            ing = existing[values["name"]] = Ingredient(**values)
            db.add(ing)
            inserted += 1
    return inserted, updated


def seed_ingredients(db: Session, csv_path: Path) -> tuple[int, int]:
    """Validate the whole CSV, then upsert it. Raises ValueError listing bad rows."""
    rows, errors = parse_csv(csv_path.read_text(encoding="utf-8"))
    if errors:
        lines = "\n".join(f"  row {e['row']}: {e['error']}" for e in errors)
        raise ValueError(f"{csv_path} has invalid rows, nothing imported:\n{lines}")
    return upsert_ingredients(db, rows)


def rename_foods(db: Session) -> None:
    """Give renamed foods their new name and price, keeping their id, ratings and menus.

    Runs at startup and before seeding, so a database seeded earlier never ends up with both
    names. Planned meals store their cost, so the price change is taken off them too.
    """
    for old, (new, price) in RENAMED_FOODS.items():
        food = db.scalar(select(Ingredient).where(Ingredient.name == old))
        if food is None or db.scalar(select(Ingredient).where(Ingredient.name == new)):
            continue
        for item in db.scalars(select(RecipeItem).where(RecipeItem.ingredient_id == food.id)):
            change = (price - food.price_inr_per_kg) * item.grams / 1000
            item.recipe.cost_inr = max(0.0, round(item.recipe.cost_inr + change, 2))
        food.name, food.price_inr_per_kg = new, price


def retire_foods(db: Session) -> None:
    for ing in db.scalars(select(Ingredient).where(Ingredient.name.in_(RETIRED_FOODS))).all():
        pref = db.get(FoodPref, ing.id)
        if db.scalar(select(RecipeItem).where(RecipeItem.ingredient_id == ing.id)) is not None:
            if pref is None:
                db.add(pref := FoodPref(ingredient_id=ing.id))
            pref.rating, pref.dishes_done = "never", True
            continue
        if pref is not None:
            db.delete(pref)
            db.flush()
        db.delete(ing)


def seed_dishes(db: Session, csv_path: Path, seeded_foods: set[str]) -> int:
    """Add or update the starting dishes by name; my ratings are kept. Returns how many are new.

    Every seeded food is marked as covered, so the LLM only writes dishes for foods I add.
    """
    ids = {i.name: i.id for i in db.scalars(select(Ingredient))}
    existing = {d.name: d for d in db.scalars(select(DishIdea))}
    new = 0
    with csv_path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            foods = row["ingredients"].split(";")
            if unknown := [x for x in foods if x not in ids]:
                raise ValueError(f"{csv_path}: {row['name']} uses unknown {', '.join(unknown)}")
            dish = existing.get(row["name"])
            if dish is None:
                db.add(dish := DishIdea(name=row["name"], rating="normal"))
                new += 1
            dish.meal_types = row["meal_types"]
            dish.ingredient_ids = [ids[x] for x in foods]
            dish.steps = row["steps"].split(" | ")
    for name in seeded_foods:
        pref = db.get(FoodPref, ids[name])
        if pref is None:
            db.add(pref := FoodPref(ingredient_id=ids[name], rating="normal"))
        pref.dishes_done = True
    return new


def seed_settings(db: Session, reset: bool = False) -> bool:
    """Create the single settings row if missing; with `reset`, set it back to config.py's
    limits. Returns True if it was written."""
    row = db.scalar(select(Settings))
    if row is not None and not reset:
        return False
    if row is None:
        db.add(Settings(**DEFAULT_SETTINGS))
    else:
        for k, v in DEFAULT_SETTINGS.items():
            setattr(row, k, v)
    return True


def main() -> None:
    init_db()
    with SessionLocal() as db:
        rename_foods(db)
        db.flush()
        inserted, updated = seed_ingredients(db, SEED_CSV)
        db.flush()
        retire_foods(db)
        rows, _errors = parse_csv(SEED_CSV.read_text(encoding="utf-8"))
        dishes = seed_dishes(db, DISHES_CSV, {r.name for r in rows})
        written = seed_settings(db, reset="--limits" in sys.argv)
        db.commit()
        s = db.scalar(select(Settings))
        limits = f"{s.daily_kcal_max:g} kcal, {s.daily_protein_min:g} g, INR {s.daily_budget_inr:g}"
        total = db.scalar(select(func.count()).select_from(Ingredient))
    print(f"Ingredients: {inserted} inserted, {updated} updated, {total} total.")
    print(f"Dishes: {dishes} new.")
    note = "set" if written else "kept as is (add --limits to reset them)"
    print(f"Daily limits {note}: {limits}.")


if __name__ == "__main__":
    main()
