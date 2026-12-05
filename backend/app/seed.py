"""Load data/ingredients_seed.csv into the database. Run: `python -m app.seed` from backend/.

Idempotent: rows are upserted by ingredient name, so re-running never duplicates and
picks up any edits made to the CSV. Also creates the settings row with placeholder limits
if it does not exist (never overwrites limits already set). Rows are validated with the same
rules as the API (app/validation.py); one bad row stops the whole seed.
Decisions: docs/decisions/0001-backend-stack-and-db.md,
           docs/decisions/0003-ingredient-macro-basis.md,
           docs/decisions/0004-kcal-consistency-warning.md
"""

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DEFAULT_SETTINGS, SEED_CSV
from app.db import SessionLocal, init_db
from app.models import Ingredient, Settings
from app.validation import IngredientIn, parse_csv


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


def seed_settings(db: Session) -> bool:
    """Create the single settings row if missing. Returns True if created."""
    if db.scalar(select(Settings)) is not None:
        return False
    db.add(Settings(**DEFAULT_SETTINGS))
    return True


def main() -> None:
    init_db()
    with SessionLocal() as db:
        inserted, updated = seed_ingredients(db, SEED_CSV)
        created = seed_settings(db)
        db.commit()
        total = db.scalar(select(func.count()).select_from(Ingredient))
    print(f"Ingredients: {inserted} inserted, {updated} updated, {total} total.")
    print("Settings: created with placeholder limits." if created else "Settings: kept as is.")


if __name__ == "__main__":
    main()
