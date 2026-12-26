"""SQLAlchemy models: ingredients, settings, recipes and their items.

Ingredient columns mirror data/ingredients_seed.csv one-to-one so the seed and the later
CSV import endpoint stay trivial. Macros are per 100 g of the stated basis (raw/dry weight
unless notes say otherwise): docs/decisions/0003-ingredient-macro-basis.md
Storage approach: docs/decisions/0001-backend-stack-and-db.md
Category column: docs/decisions/0007-ingredient-category.md
Recipes: docs/decisions/0008-recipe-storage.md
Menu history, daily limits: docs/decisions/0012-menu-history-and-daily-limits.md
Ingredient aliases (recipe import): docs/decisions/0016-ingredient-matching-and-alias-cache.md
Dish book, food preferences: docs/decisions/0022-dish-book-and-bridges.md
"""

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Unique because it is the natural key the seed upserts on.
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(10))  # base | bridge | flavour
    # protein | carb | vegetable | fat | other: what the solver's generator samples by (0007).
    category: Mapped[str] = mapped_column(String(10))
    # Kept as the CSV's ";"-separated string; four fixed tags don't justify a join table.
    meal_tags: Mapped[str] = mapped_column(String(60), default="")
    kcal: Mapped[float] = mapped_column(Float)
    protein_g: Mapped[float] = mapped_column(Float)
    carbs_g: Mapped[float] = mapped_column(Float)
    fat_g: Mapped[float] = mapped_column(Float)
    fibre_g: Mapped[float] = mapped_column(Float)
    price_inr_per_kg: Mapped[float] = mapped_column(Float)
    notes: Mapped[str] = mapped_column(Text, default="")


class Settings(Base):
    """Single-row table of my limits. Columns (not key/value) so types are enforced."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    breakfast_kcal_max: Mapped[float] = mapped_column(Float)
    breakfast_protein_min: Mapped[float] = mapped_column(Float)
    lunch_kcal_max: Mapped[float] = mapped_column(Float)
    lunch_protein_min: Mapped[float] = mapped_column(Float)
    dinner_kcal_max: Mapped[float] = mapped_column(Float)
    dinner_protein_min: Mapped[float] = mapped_column(Float)
    snack_kcal_max: Mapped[float] = mapped_column(Float)
    snack_protein_min: Mapped[float] = mapped_column(Float)
    daily_budget_inr: Mapped[float] = mapped_column(Float)
    # Weekly menu rules (decision 0012); the per-meal limits above still bind each recipe.
    daily_protein_min: Mapped[float] = mapped_column(Float)
    daily_kcal_max: Mapped[float] = mapped_column(Float)


class Recipe(Base):
    """A saved meal: solver grams plus LLM-written name and steps (decision 0008).

    Totals and cost are a snapshot computed in code at save time (per serving), so the
    library shows what was checked against my limits when I saved it.
    """

    __tablename__ = "recipes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    meal_type: Mapped[str] = mapped_column(String(10))  # breakfast | lunch | dinner | snack
    # Always 1 for solver recipes: the solver's grams are one portion.
    servings: Mapped[int] = mapped_column(Integer, default=1)
    # Ordered list of strings; always read and written whole, so no steps table.
    steps: Mapped[list] = mapped_column(JSON)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    grams: Mapped[int] = mapped_column(Integer)
    kcal: Mapped[float] = mapped_column(Float)
    protein_g: Mapped[float] = mapped_column(Float)
    carbs_g: Mapped[float] = mapped_column(Float)
    fat_g: Mapped[float] = mapped_column(Float)
    fibre_g: Mapped[float] = mapped_column(Float)
    cost_inr: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    items: Mapped[list["RecipeItem"]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan", order_by="RecipeItem.id"
    )


class RecipeItem(Base):
    """One ingredient of a recipe. Rows (not JSON) so Phase 4 can sum a shopping list and an
    ingredient used by a recipe can't be deleted (decision 0008)."""

    __tablename__ = "recipe_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), index=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), index=True)
    grams: Mapped[int] = mapped_column(Integer)  # raw/dry, per serving
    recipe: Mapped[Recipe] = relationship(back_populates="items")
    ingredient: Mapped[Ingredient] = relationship()


class MenuHistory(Base):
    """One planned meal: the current week and the history are the same rows (decision 0012).

    The 14-day no-repeat rule and the protein-rotation rule read these rows; regenerating a
    week replaces only its unlocked rows.
    """

    __tablename__ = "menu_history"
    __table_args__ = (UniqueConstraint("date", "meal_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    meal_type: Mapped[str] = mapped_column(String(10))
    # Foreign key so a recipe that's in the history can't silently disappear.
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), index=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    recipe: Mapped[Recipe] = relationship()


class IngredientAlias(Base):
    """A remembered match from an imported ingredient phrase to one of my ingredients.

    ingredient_id null means "ignore this phrase" (e.g. a spice I don't track). The phrase is
    normalised (case, spacing) before storing and lookup (decision 0016).
    """

    __tablename__ = "ingredient_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phrase: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    ingredient_id: Mapped[int | None] = mapped_column(ForeignKey("ingredients.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DishIdea(Base):
    """One dish of the dish book: which foods and how to cook them, no grams (decision 0022).

    The planner sets the grams for each day and saves the result as a Recipe. Ingredient ids are
    JSON: always read and written whole. `rating` is mine: more | normal | less | never.
    """

    __tablename__ = "dish_ideas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    meal_types: Mapped[str] = mapped_column(String(40))  # ";"-separated
    ingredient_ids: Mapped[list] = mapped_column(JSON)
    steps: Mapped[list] = mapped_column(JSON)
    rating: Mapped[str] = mapped_column(String(10), default="normal")


class PlannedDish(Base):
    """Which dish a planned recipe came from. A table, not a column on `recipes`, because there
    are no migrations (0001): existing databases only need the new tables."""

    __tablename__ = "planned_dishes"

    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    dish_id: Mapped[int] = mapped_column(ForeignKey("dish_ideas.id"), index=True)


class FavouriteDish(Base):
    """A dish I hearted (decision 0028). Only a mark for me: the planner doesn't read it, so it
    never changes how often a dish comes up. A table rather than a column on `dish_ideas`
    because there are no migrations (0001)."""

    __tablename__ = "favourite_dishes"

    dish_id: Mapped[int] = mapped_column(ForeignKey("dish_ideas.id"), primary_key=True)


class FoodPref(Base):
    """What I decided about an ingredient, beyond its nutrition (decision 0022).

    No row = normal rating, no fixed serving, and dishes still to be written for it.
    """

    __tablename__ = "food_prefs"

    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"), primary_key=True)
    # Grams of one serving on the pack; the planner then uses whole servings only.
    serving_g: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rating: Mapped[str] = mapped_column(String(10), default="normal")
    # True once the dish book covers it, so the LLM is asked once per food.
    dishes_done: Mapped[bool] = mapped_column(Boolean, default=False)
