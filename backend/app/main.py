"""FastAPI app: the HTTP surface the React frontend calls.

Phase 1: ingredient list, create, update, delete and CSV import. Validation and computed
columns live in app/validation.py so this file stays a thin HTTP layer.
Phase 2: POST /solve loads ingredients + settings and calls the solver (app/solver.py).
Phase 3: recipes. POST /recipes/draft re-checks a solver candidate against the database and
my limits, then asks the LLM (app/llm.py) for name and steps; POST /recipes saves a draft
after the same checks; GET /recipes and /recipes/{id} read the library.
Phase 4: weekly menu. /menu endpoints load recipes, history and settings, call app/menu.py
(planner, bridge suggestions, shopping list) and store the week in `menu_history`.
Phase 5: product judge. /products endpoints read a label photo (LLM), judge confirmed label
values in code (app/products.py) and save an accepted product as an ingredient.
Phase 6: recipe import. /import endpoints read a blog, YouTube video or pasted caption
(app/importer.py, app/llm.py), match ingredients (remembered in `ingredient_aliases`),
convert amounts to grams in code, and judge one serving against my limits and budget.
Phase 7: insights. /insights recomputes planned meals in a window (app/insights.py) and can
ask the LLM for a summary that may only repeat those numbers.
Dish book (0022): the week (Monday to Saturday) is planned by app/planner.py from the dish
book; /dishes lists and rates dishes, /ingredients/{id}/pref holds serving size and rating, and
/products/{id}/fit says what a product would replace. No route uses the per-meal columns.
Phase 8: deploy. Every route except /health needs the shared token (`_require_token`), CORS is
limited to CORS_ORIGINS, and the LLM routes share a rate limit (`_llm_rate_limit`).
Decisions: docs/decisions/0001-backend-stack-and-db.md,
           docs/decisions/0004-kcal-consistency-warning.md,
           docs/decisions/0006-solver-formulation.md,
           docs/decisions/0008-recipe-storage.md, 0010-llm-failure-handling.md,
           docs/decisions/0012-menu-history-and-daily-limits.md,
           docs/decisions/0021-daily-only-limits-whole-day-planner.md,
           docs/decisions/0022-dish-book-and-bridges.md,
           docs/decisions/0013-product-scoring-rules.md, 0014-label-reading-and-product-storage.md,
           docs/decisions/0015-recipe-source-extraction.md,
           0016-ingredient-matching-and-alias-cache.md, 0017-unit-conversion-verdict-and-tweaks.md,
           0018-insights.md, 0019-hosting-and-pwa.md, 0020-auth-cors-rate-limit.md
"""

import hmac
import math
import time
from collections import Counter, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, computed_field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import units
from app.config import (
    ANTHROPIC_API_KEY,
    APP_TOKEN,
    BRIDGE_MAX_G,
    BRIDGE_MAX_SERVING_KCAL,
    BRIDGE_MEAL,
    CORS_ORIGINS,
    DAILY_PROTEIN_AIM,
    DATABASE_URL,
    DISH_FOODS_PER_CALL,
    FIT_DAYS,
    IMPORT_MAX_LINES,
    IMPORT_MAX_SOURCE_CHARS,
    INSIGHTS_WEEKS,
    LABEL_IMAGE_MAX_BYTES,
    LLM_RATE_PER_DAY,
    LLM_RATE_PER_HOUR,
    MAIN_MEALS,
    MEAL_KCAL_SHARE,
    RATING_WEIGHT,
    SHOPPING_ROUND_G,
    SOLVER_DEFAULT_N,
    STATUS_WEEKS,
    WEEK_DAYS,
)
from app.db import SessionLocal, get_db, init_db
from app.importer import (
    Amount,
    DayFit,
    FetchFailed,
    ImportLine,
    ImportOut,
    ImportRefused,
    basis_warnings,
    cap_source,
    day_fit,
    detect_source,
    fetch_html,
    find_recipe,
    parse_amount,
    parse_line,
    parse_page,
    parse_servings,
    per_serving,
    phrase_key,
    recipe_from_jsonld,
    scoop_values,
    to_grams,
    tweak_for_day,
    youtube_details,
    youtube_id,
    youtube_transcript,
)
from app.insights import (
    InsightIngredient,
    InsightLimits,
    InsightsOut,
    build_insights,
    facts_json,
    summary_facts,
)
from app.insights import window as insights_window
from app.llm import (
    LLMFailed,
    LLMUnavailable,
    explain_product,
    extract_recipe,
    match_ingredients,
    read_label,
    summarize_insights,
    write_dishes,
    write_recipe,
)
from app.menu import (
    REPEAT_DAYS,
    BridgeItem,
    DailyLimits,
    MenuInfeasible,
    MenuRecipe,
    Slot,
    buy_instead,
    check_menu,
    day_totals,
    main_protein,
    pick_bridge,
    shopping_list,
    week_dates,
    week_start,
)
from app.models import (
    DishIdea,
    FavouriteDish,
    FoodPref,
    Ingredient,
    IngredientAlias,
    MenuHistory,
    PlannedDish,
    Recipe,
    RecipeItem,
    Settings,
)
from app.planner import (
    Bridge,
    DayPlan,
    Idea,
    Meal,
    Plan,
    bridge_for,
    fit_product,
    is_bridge,
    is_egg,
    meal_items,
    plan_days,
    plan_to_budget,
    portion_for,
    unit_for,
)
from app.prep import Dish, night_before, quick_note, soaked_food
from app.products import (
    Judgement,
    LabelIn,
    ProductNotes,
    ProductSave,
    ingredient_notes,
    judge,
    label_from_read,
)
from app.recipes import (
    CandidateIn,
    CandidateRejected,
    RecipeDraft,
    RecipeItemOut,
    RecipeOut,
    RecipeSave,
    RecipeSummary,
    RecipeText,
    step_gram_errors,
    verify_candidate,
)
from app.seed import rename_foods, upsert_ingredients
from app.solver import (
    GenerateResult,
    MealLimits,
    Objective,
    SolveResult,
    SolverIngredient,
    Totals,
    TweakResult,
    evaluate,
    generate_candidates,
)
from app.validation import IngredientIn, IngredientOut, MealTag, parse_csv, to_out


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # A deployed API without a token would be open to anyone who finds the URL. Checked here,
    # not in config.py, so the seed script can still run against Neon from the laptop.
    if not APP_TOKEN and not DATABASE_URL.startswith("sqlite"):
        raise RuntimeError("APP_TOKEN must be set when DATABASE_URL is not SQLite (decision 0020)")
    # Create tables on startup so a fresh checkout works before the seed has been run.
    init_db()
    with SessionLocal() as db:
        rename_foods(db)
        db.commit()
    yield


app = FastAPI(title="Meal Planner", lifespan=lifespan)


@app.middleware("http")
async def _require_token(request: Request, call_next):
    """Every request needs `Authorization: Bearer <APP_TOKEN>` (decision 0020).

    A middleware rather than a dependency so routes added later are covered without
    remembering to. Exempt: CORS preflight (browsers send it without credentials) and
    /health (Render polls it; it reveals nothing). Registered before CORSMiddleware, so CORS
    wraps it and a 401 still carries CORS headers the phone can read.
    """
    if APP_TOKEN and request.method != "OPTIONS" and request.url.path != "/health":
        sent = request.headers.get("authorization", "")
        # compare_digest: constant time, so response timing doesn't leak the token.
        if not hmac.compare_digest(sent.encode(), f"Bearer {APP_TOKEN}".encode()):
            return JSONResponse({"detail": "Missing or wrong app token"}, status_code=401)
    return await call_next(request)


# Added last = outermost: handles preflight and adds CORS headers to every response,
# including the 401s above. Only what the frontend actually sends is allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

# When this process started, for GET /status.
_STARTED = datetime.now(UTC)

# Start times of recent allowed LLM requests, oldest first; one process, one user (0020).
_llm_calls: deque[float] = deque()


def _llm_rate_limit() -> None:
    """Dependency on the LLM routes: at most LLM_RATE_PER_HOUR / LLM_RATE_PER_DAY requests.

    A sliding window over one in-memory deque. Counts requests, not API calls: a corrective
    retry is free here, and a judge whose explanation fails still counts. Refused requests
    aren't recorded, so hammering a 429 doesn't extend it. Resets when the process restarts;
    the Anthropic console spend limit is the hard cap. slowapi rejected (decision 0020).
    """
    now = time.monotonic()
    while _llm_calls and now - _llm_calls[0] >= 86400:
        _llm_calls.popleft()
    retry = None
    if len(_llm_calls) >= LLM_RATE_PER_DAY:
        # The oldest call in the day window must age out before another fits.
        retry = _llm_calls[-LLM_RATE_PER_DAY] + 86400 - now
    hour = [t for t in _llm_calls if now - t < 3600]
    if len(hour) >= LLM_RATE_PER_HOUR:
        retry = max(retry or 0, hour[-LLM_RATE_PER_HOUR] + 3600 - now)
    if retry is not None:
        raise HTTPException(
            429,
            "Too many AI requests; try again later",
            headers={"Retry-After": str(math.ceil(retry))},
        )
    _llm_calls.append(now)


LlmLimited = [Depends(_llm_rate_limit)]

Db = Annotated[Session, Depends(get_db)]


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    found = db.scalar(select(Ingredient).where(Ingredient.name == name))
    return found is not None and found.id != exclude_id


def _get_or_404(db: Session, ingredient_id: int) -> Ingredient:
    ing = db.get(Ingredient, ingredient_id)
    if ing is None:
        raise HTTPException(404, "Ingredient not found")
    return ing


# HEAD too: uptime monitors may send it, and a 405 would read as "down" (decision 0032).
@app.api_route("/health", methods=["GET", "HEAD"])
def health() -> dict:
    return {"status": "ok"}


@app.get("/ingredients", response_model=list[IngredientOut])
def list_ingredients(db: Db):
    return [to_out(i) for i in db.scalars(select(Ingredient).order_by(Ingredient.name))]


@app.post("/ingredients", response_model=IngredientOut, status_code=201)
def create_ingredient(body: IngredientIn, db: Db):
    # Checked here rather than by catching IntegrityError so the message is readable.
    if _name_taken(db, body.name):
        raise HTTPException(409, f"An ingredient named '{body.name}' already exists")
    ing = Ingredient(**body.to_db_values())
    db.add(ing)
    db.commit()
    return to_out(ing)


@app.put("/ingredients/{ingredient_id}", response_model=IngredientOut)
def update_ingredient(ingredient_id: int, body: IngredientIn, db: Db):
    ing = _get_or_404(db, ingredient_id)
    if _name_taken(db, body.name, exclude_id=ingredient_id):
        raise HTTPException(409, f"An ingredient named '{body.name}' already exists")
    for k, v in body.to_db_values().items():
        setattr(ing, k, v)
    db.commit()
    return to_out(ing)


@app.delete("/ingredients/{ingredient_id}", status_code=204)
def delete_ingredient(ingredient_id: int, db: Db):
    ing = _get_or_404(db, ingredient_id)
    # Saved recipes reference ingredients by id (decision 0008); deleting one would break them.
    used = db.scalar(
        select(func.count(func.distinct(RecipeItem.recipe_id))).where(
            RecipeItem.ingredient_id == ingredient_id
        )
    )
    if used:
        raise HTTPException(409, f"'{ing.name}' is used by {used} saved recipe(s)")
    # Remembered import matches point at it (decision 0016); they'd match nothing now.
    for alias in db.scalars(select(IngredientAlias).where(IngredientAlias.ingredient_id == ing.id)):
        db.delete(alias)
    # Its dishes can't be cooked without it; its preferences mean nothing (decision 0022).
    for dish in db.scalars(select(DishIdea)).all():
        if ing.id in dish.ingredient_ids:
            for link in db.scalars(select(PlannedDish).where(PlannedDish.dish_id == dish.id)):
                db.delete(link)
            if (fav := db.get(FavouriteDish, dish.id)) is not None:
                db.delete(fav)
            db.flush()
            db.delete(dish)
    if (pref := db.get(FoodPref, ing.id)) is not None:
        db.delete(pref)
    db.flush()
    db.delete(ing)
    db.commit()
    return Response(status_code=204)


Rating = Literal[tuple(RATING_WEIGHT)]


class PrefBody(BaseModel):
    """My preferences for one food. serving_g null = no fixed serving."""

    serving_g: int | None = Field(default=None, ge=1, le=1000)
    rating: Rating = "normal"


@app.get("/ingredients/{ingredient_id}/pref", response_model=PrefBody)
def get_pref(ingredient_id: int, db: Db):
    _get_or_404(db, ingredient_id)
    pref = db.get(FoodPref, ingredient_id)
    return PrefBody(serving_g=pref.serving_g, rating=pref.rating) if pref else PrefBody()


@app.put("/ingredients/{ingredient_id}/pref", response_model=PrefBody)
def set_pref(ingredient_id: int, body: PrefBody, db: Db):
    _get_or_404(db, ingredient_id)
    pref = db.get(FoodPref, ingredient_id)
    if pref is None:
        db.add(pref := FoodPref(ingredient_id=ingredient_id))
    pref.serving_g, pref.rating = body.serving_g, body.rating
    db.commit()
    return body


@app.post("/ingredients/import")
async def import_ingredients(request: Request, db: Db) -> dict:
    """Upsert ingredients from CSV text in the request body (same columns as the seed file).

    The body is the raw CSV, not a multipart upload, so no python-multipart dependency is
    needed; the phone reads the file and sends its text. All-or-nothing: any invalid row
    returns 422 with every row's error and imports nothing. kcal warnings do not block.
    """
    try:
        text = (await request.body()).decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8 text") from None
    rows, errors = parse_csv(text)
    if errors:
        raise HTTPException(422, errors)
    if not rows:
        raise HTTPException(422, "CSV has no rows")
    inserted, updated = upsert_ingredients(db, rows)
    db.commit()
    by_name = {i.name: i for i in db.scalars(select(Ingredient))}
    warnings = [
        {"name": r.name, "warnings": w} for r in rows if (w := to_out(by_name[r.name]).warnings)
    ]
    return {"inserted": inserted, "updated": updated, "warnings": warnings}


class SolveRequest(BaseModel):
    """kcal_max left out (null) = the meal's usual share of my day (MEAL_KCAL_SHARE), a starting
    point rather than a rule; protein_min left out = no floor (decision 0021)."""

    meal_type: MealTag
    n: int = Field(default=SOLVER_DEFAULT_N, ge=1, le=20)
    objective: Objective = "volume"
    kcal_max: float | None = Field(default=None, gt=0)
    protein_min: float | None = Field(default=None, ge=0)
    fibre_min: float | None = Field(default=None, ge=0)
    carbs_max: float | None = Field(default=None, ge=0)
    # Recent history: ingredient-id combos not to suggest again (decision 0006).
    exclude: list[list[int]] = []
    # Fixed seed = same candidates every time (tests, debugging); null = fresh sample.
    seed: int | None = None


def _get_settings(db: Session) -> Settings:
    settings = db.scalar(select(Settings))
    if settings is None:
        raise HTTPException(409, "No settings row yet: run `python -m app.seed`")
    return settings


def _solver_ingredients(db: Session) -> list[SolverIngredient]:
    """Every ingredient as the solver and planner see it, with its gram range per dish."""
    servings = {p.ingredient_id: p.serving_g for p in db.scalars(select(FoodPref))}

    def portion(i: Ingredient) -> dict:
        low, usual, high = portion_for(i.name, i.category, i.kcal, i.protein_g, servings.get(i.id))
        return {"min_g": low, "usual_g": usual, "max_g": high}

    return [
        SolverIngredient(
            id=i.id,
            name=i.name,
            category=i.category,
            role=i.role,
            meal_tags=[t for t in i.meal_tags.split(";") if t],
            kcal=i.kcal,
            protein_g=i.protein_g,
            carbs_g=i.carbs_g,
            fat_g=i.fat_g,
            fibre_g=i.fibre_g,
            price_inr_per_kg=i.price_inr_per_kg,
            **portion(i),
        )
        for i in db.scalars(select(Ingredient))
    ]


@app.post("/solve", response_model=GenerateResult)
def solve_meal(body: SolveRequest, db: Db):
    settings = _get_settings(db)
    limits = MealLimits(
        kcal_max=body.kcal_max or settings.daily_kcal_max * MEAL_KCAL_SHARE[body.meal_type],
        protein_min=body.protein_min or 0,
        fibre_min=body.fibre_min,
        carbs_max=body.carbs_max,
    )
    ingredients = _solver_ingredients(db)
    try:
        return generate_candidates(
            ingredients,
            body.meal_type,
            limits,
            body.n,
            body.objective,
            exclude=body.exclude,
            seed=body.seed,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


# --- recipes (Phase 3) --------------------------------------------------------------------


def _verify(db: Session, body: CandidateIn) -> SolveResult:
    """Recompute the candidate from the DB; it may use at most a whole day's kcal (422)."""
    settings = db.scalar(select(Settings))
    if settings is None:
        raise HTTPException(409, "No settings row yet: run `python -m app.seed`")
    limits = MealLimits(kcal_max=settings.daily_kcal_max, protein_min=0)
    ids = [i.id for i in body.items]
    by_id = {i.id: i for i in db.scalars(select(Ingredient).where(Ingredient.id.in_(ids)))}
    try:
        return verify_candidate(by_id, body.items, body.totals, limits)
    except CandidateRejected as exc:
        raise HTTPException(422, exc.errors) from None


def _recipe_out(r: Recipe) -> RecipeOut:
    return RecipeOut(
        id=r.id,
        meal_type=r.meal_type,
        servings=r.servings,
        name=r.name,
        steps=r.steps,
        prep_minutes=r.prep_minutes,
        items=[
            RecipeItemOut(
                id=it.ingredient_id,
                name=it.ingredient.name,
                category=it.ingredient.category,
                grams=it.grams,
            )
            for it in r.items
        ],
        totals=_recipe_totals(r),
        created_at=r.created_at,
    )


def _recipe_totals(r: Recipe) -> Totals:
    return Totals(
        grams=r.grams,
        kcal=r.kcal,
        protein_g=r.protein_g,
        carbs_g=r.carbs_g,
        fat_g=r.fat_g,
        fibre_g=r.fibre_g,
        cost_inr=r.cost_inr,
    )


@app.post("/recipes/draft", response_model=RecipeDraft, dependencies=LlmLimited)
def draft_recipe(body: CandidateIn, db: Db):
    """Name, steps and prep time for a solver candidate. Nothing is saved.

    Numbers are re-checked before the LLM is called, so a stale or over-limit candidate
    never costs an API call. 503: no API key. 502: the call failed or the reply broke the
    rules after one corrective retry (decision 0010).
    """
    result = _verify(db, body)
    try:
        text = write_recipe(body.meal_type, result.portions)
    except LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except LLMFailed as exc:
        raise HTTPException(502, exc.errors) from None
    return RecipeDraft(
        meal_type=body.meal_type,
        name=text.name,
        steps=text.steps,
        prep_minutes=text.prep_minutes,
        portions=result.portions,
        totals=result.totals,
    )


@app.post("/recipes", response_model=RecipeOut, status_code=201)
def save_recipe(body: RecipeSave, db: Db):
    """Save a draft. Everything is checked again: the draft came back from the phone."""
    result = _verify(db, body)
    try:
        text = RecipeText(name=body.name, steps=body.steps, prep_minutes=body.prep_minutes)
    except ValidationError as exc:
        raise HTTPException(422, [e["msg"] for e in exc.errors()]) from None
    errors = step_gram_errors(text.steps, {p.grams for p in result.portions})
    if errors:
        raise HTTPException(422, errors)
    t = result.totals
    recipe = Recipe(
        name=text.name,
        meal_type=body.meal_type,
        servings=1,
        steps=text.steps,
        prep_minutes=text.prep_minutes,
        grams=t.grams,
        kcal=t.kcal,
        protein_g=t.protein_g,
        carbs_g=t.carbs_g,
        fat_g=t.fat_g,
        fibre_g=t.fibre_g,
        cost_inr=t.cost_inr,
        items=[RecipeItem(ingredient_id=p.id, grams=p.grams) for p in result.portions],
    )
    db.add(recipe)
    db.commit()
    return _recipe_out(recipe)


@app.get("/recipes", response_model=list[RecipeSummary])
def list_recipes(db: Db, meal_type: MealTag | None = None):
    # Only recipes I saved: the weekly plan's copies of dishes live on the Menu and Dishes pages.
    planned = {p.recipe_id for p in db.scalars(select(PlannedDish))}
    query = select(Recipe).order_by(Recipe.created_at.desc())
    if meal_type is not None:
        query = query.where(Recipe.meal_type == meal_type)
    return [
        RecipeSummary(
            id=r.id,
            name=r.name,
            meal_type=r.meal_type,
            prep_minutes=r.prep_minutes,
            totals=_recipe_totals(r),
            foods=[it.ingredient.name for it in r.items],
        )
        for r in db.scalars(query)
        if r.steps and r.id not in planned
    ]


@app.get("/recipes/{recipe_id}", response_model=RecipeOut)
def get_recipe(recipe_id: int, db: Db):
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "Recipe not found")
    return _recipe_out(recipe)


# --- weekly menu (Phase 4, rebuilt in decision 0022) -----------------------------------------


class MenuRequest(BaseModel):
    """`start`: any day of the week to plan (moved to its Monday). `today`: the phone's date, so
    days already eaten aren't replanned; left out = plan all six days."""

    start: date
    today: date | None = None
    # Fixed seed = same menu every time (tests, debugging); null = fresh.
    seed: int | None = None


class SlotRequest(BaseModel):
    start: date
    date: date
    meal_type: Literal[MAIN_MEALS]


class LockRequest(SlotRequest):
    locked: bool


class SwapRequest(SlotRequest):
    seed: int | None = None
    # Undo: put back this dish ("d12") or saved recipe ("r7") instead of picking one.
    put: str | None = Field(default=None, pattern=r"^[dr]\d+$")
    today: date | None = None  # replacing today's meal skips dishes that needed a soak last night


class RateRequest(BaseModel):
    rating: Rating


class UseRequest(MenuRequest):
    ingredient_id: int


class MealItem(BaseModel):
    id: int
    name: str
    category: str
    grams: int

    @computed_field
    @property
    def amount(self) -> str:
        return units.amount(self.name, self.grams)


class MealOut(BaseModel):
    meal_type: str
    recipe_id: int
    name: str
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    cost_inr: float
    main_protein: str | None
    locked: bool
    dish_id: int | None  # None for a recipe I saved myself
    rating: str | None
    favourite: bool  # hearted on the Plan card; never true without a dish_id (0028)
    items: list[MealItem]  # so a page can show the main grams and link to each food
    note: str | None  # a short soak just before cooking (0025)


class BridgeOut(BaseModel):
    id: int
    name: str
    grams: int

    @computed_field
    @property
    def amount(self) -> str:
        return units.amount(self.name, self.grams)


class PrepOut(BaseModel):
    title: str
    detail: str


class DayOut(BaseModel):
    date: date
    meals: list[MealOut]  # breakfast, lunch, dinner
    bridges: list[BridgeOut]  # what tops the day up; already in the totals
    prep: list[PrepOut]  # to start the evening BEFORE this day (0025)
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    cost_inr: float
    protein_short_g: float  # below the floor; 0 when the day meets it


class MenuOut(BaseModel):
    start: date
    days: list[DayOut]  # only days that have meals; empty before the first generate
    daily_protein_min: float
    daily_protein_aim: float
    daily_kcal_max: float
    weekly_budget_inr: float
    cost_inr: float
    rule_errors: list[str]  # stored menu re-checked on read (recipes may have changed)
    notes: list[str] = []  # e.g. new dishes written, or why they couldn't be


class ShoppingItem(BaseModel):
    id: int
    name: str
    category: str
    grams_needed: int
    grams_to_buy: int
    cost_inr: float
    bridge: bool  # needed only for bridges

    @computed_field
    @property
    def amount_to_buy(self) -> str:
        return units.shop_amount(self.name, self.grams_to_buy)


class ShoppingOut(BaseModel):
    start: date
    step_g: int
    items: list[ShoppingItem]
    total_inr: float
    weekly_budget_inr: float
    over_budget: bool


def _limits(settings: Settings) -> tuple[DailyLimits, float]:
    limits = DailyLimits(protein_min=settings.daily_protein_min, kcal_max=settings.daily_kcal_max)
    return limits, WEEK_DAYS * settings.daily_budget_inr


def _menu_recipes(db: Session) -> list[MenuRecipe]:
    query = select(Recipe).options(selectinload(Recipe.items).selectinload(RecipeItem.ingredient))
    dish_of = {p.recipe_id: p.dish_id for p in db.scalars(select(PlannedDish))}
    return [
        MenuRecipe(
            id=r.id,
            name=r.name,
            meal_type=r.meal_type,
            kcal=r.kcal,
            protein_g=r.protein_g,
            cost_inr=r.cost_inr,
            main_protein=main_protein(
                [
                    (it.ingredient_id, it.ingredient.category, it.ingredient.protein_g, it.grams)
                    for it in r.items
                ]
            ),
            items=[(it.ingredient_id, it.grams) for it in r.items],
            dish_id=dish_of.get(r.id),
        )
        for r in db.scalars(query)
    ]


def _week_rows(db: Session, start: date) -> dict[Slot, MenuHistory]:
    end = start + timedelta(days=WEEK_DAYS - 1)
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(start, end)))
    return {(r.date, r.meal_type): r for r in rows}


def _history(db: Session, start: date) -> dict[Slot, int]:
    """History rows that can affect this week: within 13 days before or after it."""
    lo = start - timedelta(days=REPEAT_DAYS - 1)
    hi = start + timedelta(days=WEEK_DAYS - 1 + REPEAT_DAYS - 1)
    week = set(week_dates(start))
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(lo, hi)))
    return {(r.date, r.meal_type): r.recipe_id for r in rows if r.date not in week}


def _day_bridge(db: Session) -> list[BridgeItem]:
    """The scoop the Import page assumes, as a list (empty when I have no bridge item)."""
    item = pick_bridge(
        [
            BridgeItem(
                id=i.id,
                name=i.name,
                kcal=i.kcal,
                protein_g=i.protein_g,
                price_inr_per_kg=i.price_inr_per_kg,
            )
            for i in db.scalars(select(Ingredient).where(Ingredient.role == "bridge"))
        ]
    )
    return [item] if item else []


class _Kitchen:
    """Everything the planner needs, loaded once per request: foods, my preferences, the dish
    book as `Idea`s, bridges, and stored recipes as `Meal`s."""

    def __init__(self, db: Session):
        self.foods = {i.id: i for i in _solver_ingredients(db)}
        prefs = {p.ingredient_id: p for p in db.scalars(select(FoodPref))}
        self.serving = {i: p.serving_g for i, p in prefs.items() if p.serving_g}
        weight = {i: RATING_WEIGHT[p.rating] for i, p in prefs.items()}
        self.units = {i: unit_for(f.name, self.serving.get(i)) for i, f in self.foods.items()}
        self.dishes = {d.id: d for d in db.scalars(select(DishIdea))}
        self.ideas = {}
        for d in self.dishes.values():
            rating = RATING_WEIGHT[d.rating]
            # One disliked food makes the whole dish that unlikely.
            foods = min(weight.get(i, 1.0) for i in d.ingredient_ids)
            self.ideas[d.id] = Idea(
                key=f"d{d.id}",
                name=d.name,
                meals=tuple(d.meal_types.split(";")),
                ingredients=tuple(self.foods[i] for i in d.ingredient_ids),
                weight=0.0 if 0 in (rating, foods) else rating * foods,
            )
        self.recipes = {r.id: r for r in _menu_recipes(db)}
        planned = {i for i, r in self.recipes.items() if r.dish_id is not None}
        self.saved = {
            r.id
            for r in db.scalars(select(Recipe))
            if r.steps and r.id not in planned and r.meal_type in MAIN_MEALS
        }
        self.bridges = [
            bridge_for(f, self.serving.get(i), weight.get(i, 1.0))
            for i, f in self.foods.items()
            if is_bridge(f) and weight.get(i, 1.0) > 0
        ]

    def idea_of(self, recipe_id: int) -> Idea:
        r = self.recipes[recipe_id]
        if r.dish_id in self.ideas:
            return self.ideas[r.dish_id]
        foods = tuple(self.foods[i] for i, _g in r.items)
        return Idea(f"r{r.id}", r.name, (r.meal_type,), foods, fixed=r)

    def fixed(self, recipe_id: int) -> Meal:
        return Meal(self.idea_of(recipe_id), fixed=self.recipes[recipe_id])

    def flexible(self, recipe_id: int) -> Meal:
        """Same dish, grams free. A recipe I saved stays fixed: its steps name its grams."""
        idea = self.idea_of(recipe_id)
        return Meal(idea, fixed=idea.fixed)

    def items(self, row: MenuHistory) -> list[tuple[int, int]]:
        """(food id, grams) of a stored meal or bridge."""
        return list(self.recipes[row.recipe_id].items)

    def book(self) -> list[Idea]:
        return [*self.ideas.values(), *(self.idea_of(i) for i in sorted(self.saved))]


def _store_recipe(
    db: Session, meal_type: str, name: str, steps: list[str], foods: list, grams: list[int]
) -> Recipe:
    """A planned dish or bridge as a Recipe, its totals computed by the same code as any meal."""
    result = evaluate(foods, grams, MealLimits(kcal_max=1e9, protein_min=0))
    recipe = Recipe(
        name=name[:200],
        meal_type=meal_type,
        servings=1,
        steps=steps,
        prep_minutes=0,
        **result.totals.model_dump(),
        items=[RecipeItem(ingredient_id=p.id, grams=p.grams) for p in result.portions],
    )
    db.add(recipe)
    db.flush()
    return recipe


def _store_day(
    db: Session, kitchen: _Kitchen, rows: dict[Slot, MenuHistory], d: date, day: DayPlan
) -> None:
    """Write one planned day over whatever was there; locks are kept."""
    for meal_type, meal in day.meals.items():
        if meal.fixed is not None:
            recipe_id = meal.fixed.id
        else:
            dish = kitchen.dishes[int(meal.idea.key[1:])]
            recipe = _store_recipe(
                db, meal_type, dish.name, dish.steps, list(meal.idea.ingredients), list(meal.grams)
            )
            db.add(PlannedDish(recipe_id=recipe.id, dish_id=dish.id))
            recipe_id = recipe.id
        if (row := rows.get((d, meal_type))) is not None:
            row.recipe_id = recipe_id  # updated in place: the (date, meal_type) row is unique
        else:
            db.add(MenuHistory(date=d, meal_type=meal_type, recipe_id=recipe_id, locked=False))
    row = rows.get((d, BRIDGE_MEAL))
    if not day.bridges:
        if row is not None:
            db.delete(row)
        return
    foods, grams = zip(*day.bridges, strict=True)
    recipe = _store_recipe(
        db, BRIDGE_MEAL, " + ".join(f.name for f in foods), [], list(foods), list(grams)
    )
    if row is not None:
        row.recipe_id, row.locked = recipe.id, False
    else:
        db.add(MenuHistory(date=d, meal_type=BRIDGE_MEAL, recipe_id=recipe.id, locked=False))


def _shopper(db: Session) -> Callable[[list[tuple[int, int]]], list[dict]]:
    """Turns (food id, grams) into shopping rows: what I buy instead of home-made foods, rounded
    up, with cost. The planner and the Shop page share it, so they agree on the total."""
    ings = {i.id: (i.name, i.price_inr_per_kg) for i in db.scalars(select(Ingredient))}
    names = {i: name for i, (name, _p) in ings.items()}
    prefs = db.scalars(select(FoodPref).where(FoodPref.serving_g.is_not(None)))
    servings = {p.ingredient_id: p.serving_g for p in prefs}
    return lambda entries: shopping_list(
        buy_instead(entries, names), ings, SHOPPING_ROUND_G, servings
    )


def _plan_and_store(
    db: Session,
    kitchen: _Kitchen,
    start: date,
    days: list[date],
    held: dict[Slot, Meal],
    banned: frozenset[str] = frozenset(),
    must: int | None = None,
    seed: int | None = None,
) -> None:
    settings = _get_settings(db)
    limits, weekly_budget = _limits(settings)
    history = {
        slot: kitchen.fixed(rid)
        for slot, rid in _history(db, start).items()
        if slot[1] != BRIDGE_MEAL
    }
    rows = _week_rows(db, start)
    staying = [i for (d, _m), r in rows.items() if d not in days for i in kitchen.items(r)]
    to_buy = _shopper(db)

    def plan_at(daily_budget: float, attempt: int) -> Plan:
        return plan_days(
            kitchen.book(),
            days,
            {**history, **held},
            limits,
            DAILY_PROTEIN_AIM,
            daily_budget,
            kitchen.bridges,
            kitchen.units,
            banned,
            must,
            # Another draw each time: the same dishes on less money would mostly lose protein.
            None if seed is None else seed + 1000 * attempt,
        )

    def shop_cost(plan: Plan) -> float:
        planned = [
            item
            for day in plan.days.values()
            for item in [
                *(i for m in day.meals.values() for i in meal_items(m)),
                *((f.id, g) for f, g in day.bridges),
            ]
        ]
        return sum(row["cost_inr"] for row in to_buy(staying + planned))

    try:
        plan = plan_to_budget(plan_at, shop_cost, settings.daily_budget_inr, weekly_budget)
    except MenuInfeasible as exc:
        raise HTTPException(422, exc.reasons) from None
    for d, day in plan.days.items():
        _store_day(db, kitchen, rows, d, day)
    db.flush()
    _drop_unused(db)
    db.commit()


def _drop_unused(db: Session) -> None:
    """Every plan saves new recipes. Delete planned ones no week uses any more, so the Recipes
    page isn't buried; recipes I saved (steps, no link to a dish) are never touched."""
    in_use = set(db.scalars(select(MenuHistory.recipe_id)))
    links = {p.recipe_id: p for p in db.scalars(select(PlannedDish))}
    unused = [
        r
        for r in db.scalars(select(Recipe)).all()
        if r.id not in in_use and (r.id in links or not r.steps)
    ]
    for r in unused:
        if r.id in links:
            db.delete(links[r.id])
    db.flush()
    for r in unused:
        db.delete(r)


def _write_new_dishes(db: Session) -> list[str]:
    """Ask the LLM for dishes for foods I added since the last plan: one call, only when there
    are any (decision 0022). Returns notes for the page; a failure never blocks planning."""
    foods = list(db.scalars(select(Ingredient).order_by(Ingredient.id)))
    prefs = {p.ingredient_id: p for p in db.scalars(select(FoodPref))}
    new = [
        i
        for i in foods
        if i.role == "base"
        and set(i.meal_tags.split(";")) & set(MAIN_MEALS)  # snack-only foods are bridges
        and (i.id not in prefs or not prefs[i.id].dishes_done)
        and (i.id not in prefs or prefs[i.id].rating != "never")
    ][:DISH_FOODS_PER_CALL]
    if not new:
        return []
    names = ", ".join(i.name for i in new)
    listed = [
        {"id": i.id, "name": i.name, "category": i.category}
        for i in foods
        if i.role != "bridge" and (i.id not in prefs or prefs[i.id].rating != "never")
    ]
    try:
        _llm_rate_limit()
        taken = list(db.scalars(select(DishIdea.name)))
        dishes = write_dishes([x for x in listed if x["id"] in {i.id for i in new}], listed, taken)
    except HTTPException as exc:
        return [f"No dishes yet for {names}: {exc.detail}"]
    except LLMUnavailable as exc:
        return [f"No dishes yet for {names}: {exc}"]
    except LLMFailed as exc:
        return [f"No dishes yet for {names}: {'; '.join(exc.errors)}"]
    for d in dishes:
        meals = ";".join(m for m in MAIN_MEALS if m in d.meal_types)
        db.add(
            DishIdea(name=d.name, meal_types=meals, ingredient_ids=d.ingredient_ids, steps=d.steps)
        )
    for i in new:
        if i.id in prefs:
            prefs[i.id].dishes_done = True
        else:
            db.add(FoodPref(ingredient_id=i.id, rating="normal", dishes_done=True))
    db.commit()
    return [f"Wrote {len(dishes)} new dishes for {names}"]


def _menu_out(db: Session, start: date, notes: list[str] | None = None) -> MenuOut:
    limits, budget = _limits(_get_settings(db))
    rows = _week_rows(db, start)
    recipes = _menu_recipes(db)
    by_id = {r.id: r for r in recipes}
    slots = {slot: row.recipe_id for slot, row in rows.items()}
    names = {i.id: i.name for i in db.scalars(select(Ingredient))}
    categories = {i.id: i.category for i in db.scalars(select(Ingredient))}
    ratings = {d.id: d.rating for d in db.scalars(select(DishIdea))}
    favourites = set(db.scalars(select(FavouriteDish.dish_id)))
    eggs = frozenset(i for i, name in names.items() if is_egg(name))
    errors = check_menu(slots, recipes, _history(db, start), limits, budget, eggs) if slots else []
    stored = {r.id: r for r in db.scalars(select(Recipe).where(Recipe.id.in_(set(slots.values()))))}
    days = []
    for d, t in sorted(day_totals(slots, by_id).items()):
        meals, dishes = [], []
        for meal in MAIN_MEALS:
            if (row := rows.get((d, meal))) is None:
                continue
            r = by_id[row.recipe_id]
            foods = tuple((names[i], categories[i], g) for i, g in r.items)
            dishes.append(Dish(r.name, tuple(stored[r.id].steps), foods))
            meals.append(
                MealOut(
                    meal_type=meal,
                    recipe_id=r.id,
                    name=r.name,
                    kcal=r.kcal,
                    protein_g=r.protein_g,
                    carbs_g=stored[r.id].carbs_g,
                    fat_g=stored[r.id].fat_g,
                    cost_inr=r.cost_inr,
                    main_protein=names.get(r.main_protein),
                    locked=row.locked,
                    dish_id=r.dish_id,
                    rating=ratings.get(r.dish_id),
                    favourite=r.dish_id in favourites,
                    items=[
                        MealItem(id=i, name=names[i], category=categories[i], grams=g)
                        for i, g in r.items
                    ],
                    note=quick_note(dishes[-1]),
                )
            )
        bridge = rows.get((d, BRIDGE_MEAL))
        items = by_id[bridge.recipe_id].items if bridge else []
        eaten = [stored[rid] for (d2, _m), rid in slots.items() if d2 == d]
        days.append(
            DayOut(
                date=d,
                meals=meals,
                bridges=[BridgeOut(id=i, name=names[i], grams=g) for i, g in items],
                prep=[
                    PrepOut(**asdict(task))
                    for task in night_before(dishes, [(names[i], g) for i, g in items])
                ],
                kcal=round(t["kcal"], 1),
                protein_g=round(t["protein_g"], 1),
                carbs_g=round(sum(r.carbs_g for r in eaten), 1),
                fat_g=round(sum(r.fat_g for r in eaten), 1),
                cost_inr=round(t["cost_inr"], 2),
                protein_short_g=max(0.0, round(limits.protein_min - t["protein_g"], 1)),
            )
        )
    return MenuOut(
        start=start,
        days=days,
        daily_protein_min=limits.protein_min,
        daily_protein_aim=DAILY_PROTEIN_AIM,
        daily_kcal_max=limits.kcal_max,
        weekly_budget_inr=budget,
        cost_inr=round(sum(by_id[rid].cost_inr for rid in slots.values()), 2),
        rule_errors=errors,
        notes=notes or [],
    )


@app.get("/menu", response_model=MenuOut)
def get_menu(start: date, db: Db):
    return _menu_out(db, week_start(start))


def _days_to_plan(start: date, today: date | None) -> list[date]:
    """The week's days from today on: what I already ate stays as it was."""
    days = [d for d in week_dates(start) if today is None or d >= today]
    if not days:
        raise HTTPException(422, "This week is over: pick a later one")
    return days


def _held(kitchen: _Kitchen, rows: dict[Slot, MenuHistory], days: list[date]) -> dict[Slot, Meal]:
    """Meals a new plan must keep: locked ones, and everything on days not being planned."""
    return {
        slot: kitchen.fixed(row.recipe_id)
        for slot, row in rows.items()
        if slot[1] != BRIDGE_MEAL and (row.locked or slot[0] not in days)
    }


@app.post("/menu/generate", response_model=MenuOut)
def generate_menu(body: MenuRequest, db: Db):
    """Plan Monday to Saturday, keeping locked meals and days already past.

    If I added ingredients since the last plan, the LLM first writes dishes for them; when that
    fails the week is planned from the existing book and `notes` says why. 422 with the reason
    if a day can't be planned.
    """
    start = week_start(body.start)
    days = _days_to_plan(start, body.today)
    notes = _write_new_dishes(db)
    kitchen = _Kitchen(db)
    held = _held(kitchen, _week_rows(db, start), days)
    _plan_and_store(db, kitchen, start, days, held, seed=body.seed)
    return _menu_out(db, start, notes)


@app.post("/menu/use", response_model=MenuOut)
def use_this_week(body: UseRequest, db: Db):
    """Put a product into this week: replans one day, from today on, so that it contains it.

    Tries days in order until one fits. A food without dishes gets them written first.
    """
    start = week_start(body.start)
    food = _get_or_404(db, body.ingredient_id)
    kitchen = _Kitchen(db)
    notes = []
    if not is_bridge(kitchen.foods[food.id]) and not any(
        food.id in d.ingredient_ids for d in kitchen.dishes.values()
    ):
        notes = _write_new_dishes(db)  # just added: I asked for it now, so don't wait
        kitchen = _Kitchen(db)
        if not any(food.id in d.ingredient_ids for d in kitchen.dishes.values()):
            raise HTTPException(409, "; ".join(notes) or f"No dishes use {food.name}")
    rows = _week_rows(db, start)
    planned = [d for d in _days_to_plan(start, body.today) if (d, MAIN_MEALS[0]) in rows]
    if not planned:
        raise HTTPException(409, "No menu for this week yet: generate it first")
    for d in planned:
        try:
            _plan_and_store(
                db,
                kitchen,
                start,
                [d],
                _held(kitchen, rows, [d]),
                must=body.ingredient_id,
                seed=body.seed,
            )
        except HTTPException:
            continue
        return _menu_out(db, start, [*notes, f"{food.name} is in {d:%A}'s plan"])
    raise HTTPException(422, f"No day left this week can fit {food.name}")


def _week_row(db: Session, body: SlotRequest) -> tuple[dict[Slot, MenuHistory], MenuHistory]:
    start = week_start(body.start)
    if body.date not in week_dates(start):
        raise HTTPException(422, "date is not in the week starting at start")
    rows = _week_rows(db, start)
    row = rows.get((body.date, body.meal_type))
    if row is None:
        raise HTTPException(404, "No meal planned in that slot: generate the week first")
    return rows, row


@app.post("/menu/lock", response_model=MenuOut)
def lock_slot(body: LockRequest, db: Db):
    _rows, row = _week_row(db, body)
    row.locked = body.locked
    db.commit()
    return _menu_out(db, week_start(body.start))


@app.post("/menu/swap", response_model=MenuOut)
def swap_slot(body: SwapRequest, db: Db):
    """Replace one meal, or with `put` bring a dish back (undo). The day's other meals keep their
    dishes, but unlocked ones may move in grams, and the bridge may change, so the day still
    works; other days don't change."""
    rows, row = _week_row(db, body)
    if row.locked:
        raise HTTPException(409, "This meal is locked: unlock it to swap")
    if any((body.date, m) not in rows for m in MAIN_MEALS):
        raise HTTPException(409, "This day isn't complete: generate the week first")
    kitchen = _Kitchen(db)
    slot = (body.date, body.meal_type)
    held = {
        s: kitchen.fixed(r.recipe_id)
        if r.locked or s[0] != body.date
        else kitchen.flexible(r.recipe_id)
        for s, r in rows.items()
        if s != slot and s[1] != BRIDGE_MEAL
    }
    banned = {kitchen.idea_of(row.recipe_id).key}
    if body.put is not None:
        idea = next((x for x in kitchen.book() if x.key == body.put), None)
        if idea is None:
            raise HTTPException(404, "That dish is no longer in your kitchen")
        held[slot] = Meal(idea, fixed=idea.fixed)
    elif body.today == body.date:
        # Too late to soak anything for today.
        for dish_id, dish in kitchen.dishes.items():
            foods = [kitchen.foods[i] for i in dish.ingredient_ids]
            items = tuple((f.name, f.category, 0) for f in foods)
            if soaked_food(Dish(dish.name, tuple(dish.steps), items)):
                banned.add(f"d{dish_id}")
    start = week_start(body.start)
    _plan_and_store(db, kitchen, start, [body.date], held, frozenset(banned), seed=body.seed)
    return _menu_out(db, start)


@app.get("/menu/shopping", response_model=ShoppingOut)
def get_shopping(start: date, db: Db):
    """Grams per ingredient for the week, rounded up, with cost. Hung curd is listed as the
    milk it takes."""
    start = week_start(start)
    _limit, budget = _limits(_get_settings(db))
    rows = _week_rows(db, start)
    by_id = {r.id: r for r in _menu_recipes(db)}
    to_buy = _shopper(db)
    categories = {i.id: i.category for i in db.scalars(select(Ingredient))}
    entries: dict[bool, list[tuple[int, int]]] = {True: [], False: []}
    for (_d, meal), row in rows.items():
        entries[meal == BRIDGE_MEAL] += by_id[row.recipe_id].items
    meal_ids = {row["id"] for row in to_buy(entries[False])}
    items = [
        ShoppingItem(**row, category=categories[row["id"]], bridge=row["id"] not in meal_ids)
        for row in to_buy(entries[False] + entries[True])
    ]
    total = round(sum(i.cost_inr for i in items), 2)
    return ShoppingOut(
        start=start,
        step_g=SHOPPING_ROUND_G,
        items=items,
        total_inr=total,
        weekly_budget_inr=budget,
        over_budget=total > budget,
    )


# --- dish book (decision 0022) ------------------------------------------------------------


class DishOut(BaseModel):
    id: int
    name: str
    meal_types: list[str]
    base: str | None  # the food that gives the dish its colour on the pages (0023)
    ingredients: list[str]
    steps: list[str]
    rating: str
    favourite: bool


class FavouriteRequest(BaseModel):
    favourite: bool


@app.get("/dishes", response_model=list[DishOut])
def list_dishes(db: Db):
    names = {i.id: i.name for i in db.scalars(select(Ingredient))}
    ideas = _Kitchen(db).ideas
    favourites = set(db.scalars(select(FavouriteDish.dish_id)))
    return [
        DishOut(
            id=d.id,
            name=d.name,
            meal_types=d.meal_types.split(";"),
            base=b.name if (b := ideas[d.id].base) else None,
            ingredients=[names[i] for i in d.ingredient_ids if i in names],
            steps=d.steps,
            rating=d.rating,
            favourite=d.id in favourites,
        )
        for d in db.scalars(select(DishIdea).order_by(DishIdea.name))
    ]


@app.put("/dishes/{dish_id}/rating", status_code=204)
def rate_dish(dish_id: int, body: RateRequest, db: Db):
    """More, less or never, from the next plan on. The meal page swaps a "never" dish out of
    the current week itself."""
    dish = db.get(DishIdea, dish_id)
    if dish is None:
        raise HTTPException(404, "Dish not found")
    dish.rating = body.rating
    db.commit()
    return Response(status_code=204)


@app.put("/dishes/{dish_id}/favourite", status_code=204)
def favourite_dish(dish_id: int, body: FavouriteRequest, db: Db):
    """Heart or un-heart a dish (decision 0028). Setting what is already set is fine, so a
    double tap on a slow phone can't fail."""
    if db.get(DishIdea, dish_id) is None:
        raise HTTPException(404, "Dish not found")
    mark = db.get(FavouriteDish, dish_id)
    if body.favourite and mark is None:
        db.add(FavouriteDish(dish_id=dish_id))
    elif not body.favourite and mark is not None:
        db.delete(mark)
    db.commit()
    return Response(status_code=204)


# --- Phase 5: packaged products (decisions 0013, 0014) ------------------------------------


class LabelPhoto(BaseModel):
    # Base64 JSON rather than multipart: no python-multipart dependency (decision 0014).
    image_base64: str = Field(min_length=1, max_length=LABEL_IMAGE_MAX_BYTES)
    media_type: Literal["image/jpeg", "image/png", "image/webp"] = "image/jpeg"


class JudgeOut(BaseModel):
    judgement: Judgement
    notes: ProductNotes | None  # None when the LLM was unavailable or failed
    notes_error: str | None  # why there is no explanation, shown under the verdict


@app.post("/products/read-label", dependencies=LlmLimited)
def read_label_photo(body: LabelPhoto) -> dict:
    """Label photo -> pre-fill values for the confirm form. Nothing is scored or saved.

    503: no API key. 502: the call failed or the reply didn't validate after one retry.
    """
    try:
        read = read_label(body.image_base64, body.media_type)
    except LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except LLMFailed as exc:
        raise HTTPException(502, exc.errors) from None
    return label_from_read(read)


@app.post("/products/judge", response_model=JudgeOut, dependencies=LlmLimited)
def judge_product(body: LabelIn, db: Db):
    """Verdict in code; then the LLM's red flags and explanation, which never change it.

    An LLM failure is not an HTTP error here: the verdict and reasons are what matter, so
    they're returned with `notes_error` instead of an explanation.
    """
    j = judge(body, BRIDGE_MAX_SERVING_KCAL)
    notes, notes_error = None, None
    try:
        notes = explain_product(body.model_dump(), j.verdict, j.reasons, j.gap)
    except LLMUnavailable as exc:
        notes_error = str(exc)
    except LLMFailed as exc:
        notes_error = "; ".join(exc.errors)
    return JudgeOut(judgement=j, notes=notes, notes_error=notes_error)


@app.post("/products/save", response_model=IngredientOut, status_code=201)
def save_product(body: ProductSave, db: Db):
    """Save an accepted product as an ingredient, role = verdict.

    Judged again here: the verdict on the phone may be stale or
    edited. A reject is refused (422); a duplicate name is 409.
    """
    label = body.label
    j = judge(label, BRIDGE_MAX_SERVING_KCAL)
    if j.verdict == "reject":
        raise HTTPException(422, ["Rejected products are not saved:", *j.reasons])
    if _name_taken(db, label.name):
        raise HTTPException(409, f"An ingredient named '{label.name}' already exists")
    ing_in = IngredientIn(
        name=label.name,
        role=j.verdict,
        category=body.category,
        meal_tags=body.meal_tags,
        kcal=label.kcal,
        protein_g=label.protein_g,
        carbs_g=label.carbs_g,
        fat_g=label.fat_g,
        fibre_g=label.fibre_g,
        price_inr_per_kg=j.metrics.price_inr_per_kg,
        notes=ingredient_notes(label, j),
    )
    ing = Ingredient(**ing_in.to_db_values())
    db.add(ing)
    db.flush()
    # Whole servings only. A base still needs dishes; a bridge is eaten on its own.
    db.add(FoodPref(ingredient_id=ing.id, serving_g=max(1, round(label.serving_g))))
    db.commit()
    return to_out(ing)


class FitDay(BaseModel):
    """One example day, as lines of text with grams."""

    meals: list[str]
    bridges: list[str]
    kcal: float
    protein_g: float


class FitOut(BaseModel):
    name: str
    serving_g: int
    serving_kcal: float
    serving_protein_g: float
    verdict: str  # fits | sometimes | no
    share_pct: int
    replaces: str | None  # a meal; null = it tops the day up as a bridge
    before: FitDay | None
    after: FitDay | None


def _fit_day(day: DayPlan | None) -> FitDay | None:
    if day is None:
        return None
    meals = []
    for slot, m in day.meals.items():
        grams = m.grams or [g for _i, g in m.fixed.items]
        parts = zip(m.idea.ingredients, grams, strict=True)
        # The vegetables hardly change; naming them all would bury what does.
        shown = [(i, g) for i, g in parts if i.category in ("protein", "carb") or len(grams) == 1]
        main = ", ".join(f"{i.name} {g} g" for i, g in shown)
        meals.append(f"{slot}: {m.idea.name} ({main})")
    return FitDay(
        meals=meals,
        bridges=[f"{f.name} {g} g" for f, g in day.bridges],
        kcal=round(day.kcal),
        protein_g=round(day.protein_g),
    )


@app.get("/products/{ingredient_id}/fit", response_model=FitOut)
def product_fit(ingredient_id: int, db: Db):
    """Does this food fit my day, and what does it replace? All in code (decision 0022)."""
    _get_or_404(db, ingredient_id)
    settings = _get_settings(db)
    limits, _b = _limits(settings)
    kitchen = _Kitchen(db)
    food = kitchen.foods[ingredient_id]
    bridge: Bridge | None = None
    if is_bridge(food):
        bridge = bridge_for(food, kitchen.serving.get(ingredient_id))
    # Mondays to Saturdays from now on; only the weekday matters (eggs), not the stored menu.
    first = week_start(datetime.now(UTC).date())
    days = [first + timedelta(days=7 * (n // WEEK_DAYS) + n % WEEK_DAYS) for n in range(FIT_DAYS)]
    fit = fit_product(
        food,
        bridge,
        kitchen.book(),
        days,
        limits,
        DAILY_PROTEIN_AIM,
        settings.daily_budget_inr,
        kitchen.bridges,
        kitchen.units,
    )
    serving = bridge.min_g if bridge else food.usual_g
    return FitOut(
        name=food.name,
        serving_g=serving,
        serving_kcal=round(food.kcal * serving / 100),
        serving_protein_g=round(food.protein_g * serving / 100, 1),
        verdict=fit.verdict,
        share_pct=round(100 * fit.share),
        replaces=fit.replaces,
        before=_fit_day(fit.before),
        after=_fit_day(fit.after),
    )


# --- Phase 6: recipe import (decisions 0015, 0016, 0017) ----------------------------------


class ImportRequest(BaseModel):
    # A blog or YouTube URL, or pasted recipe text (e.g. an Instagram caption).
    source: str = Field(min_length=1, max_length=IMPORT_MAX_SOURCE_CHARS)


# One line before matching: (text shown, name to match, parsed amount).
RawLine = tuple[str, str, Amount]


def _llm_lines(kind: str, text: str) -> tuple[str | None, str | None, list[RawLine]]:
    """LLM extraction (copied amount phrases), then amounts parsed in code (0015)."""
    try:
        ext = extract_recipe(kind, cap_source(text))
    except LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except LLMFailed as exc:
        raise HTTPException(502, exc.errors) from None
    # The model sometimes keeps a prep note ("onion, sliced"); cut it as for JSON-LD lines.
    lines = [
        (
            f"{x.name}: {x.amount_text or '(no amount)'}",
            x.name.split(",")[0].strip() or x.name,
            parse_amount(x.amount_text)[0],
        )
        for x in ext.ingredients
    ]
    return ext.title, ext.servings_text, lines


def _read_source(value: str):
    """(source kind, title, servings text, lines, warnings) for a URL or pasted text."""
    try:
        source = detect_source(value)
    except ImportRefused as exc:
        raise HTTPException(422, str(exc)) from None
    warnings: list[str] = []
    url = value.strip()
    if source == "text":
        title, servings_text, lines = _llm_lines("pasted text", value)
        return source, title or "", servings_text, lines, warnings
    if source == "blog":
        try:
            page = parse_page(fetch_html(url))
        except FetchFailed as exc:
            raise HTTPException(502, f"{exc}: paste the recipe text instead") from None
        node = find_recipe(page.jsonld)
        if node is not None:
            title, servings_text, texts = recipe_from_jsonld(node)
            if texts:
                lines = []
                for t in texts:
                    amount, name = parse_line(t)
                    lines.append((t, name or t, amount))
                return source, title or page.title, servings_text, lines, warnings
        warnings.append("No recipe data on the page: ingredients were read by the LLM")
        title, servings_text, lines = _llm_lines("blog page", f"{page.title}\n{page.text}")
        return source, title or page.title, servings_text, lines, warnings
    vid = youtube_id(url)
    try:
        title, description = youtube_details(vid)
    except FetchFailed:
        title, description = "", None
    transcript = youtube_transcript(vid)
    if not description and not transcript:
        raise HTTPException(
            502, "Couldn't read the video's description or transcript: paste the ingredients"
        )
    if not description:
        warnings.append("Couldn't read the description: ingredients come from the transcript")
    if not transcript:
        warnings.append("No transcript available: ingredients come from the description")
    parts = [f"Description:\n{description}" if description else "", ""]
    parts[1] = f"Transcript:\n{transcript}" if transcript else ""
    found_title, servings_text, lines = _llm_lines(
        "YouTube video description and transcript", "\n\n".join(p for p in parts if p)
    )
    return source, title or found_title or "", servings_text, lines, warnings


def _match_names(db: Session, names: list[str]):
    """phrase key -> (ingredient or None, status, how matched), and why the LLM didn't run.

    Exact name, then a saved alias, then the LLM for the rest (decision 0016). High-confidence
    LLM matches are saved as aliases at once; low ones wait for my confirmation.
    """
    ings = list(db.scalars(select(Ingredient)))
    by_key = {phrase_key(i.name): i for i in ings}
    by_id = {i.id: i for i in ings}
    aliases = {a.phrase: a for a in db.scalars(select(IngredientAlias))}
    result: dict[str, tuple[Ingredient | None, str, str | None]] = {}
    todo = []
    for k in dict.fromkeys(phrase_key(n) for n in names):
        if k in by_key:
            result[k] = (by_key[k], "matched", "exact")
        elif k in aliases and aliases[k].ingredient_id is None:
            result[k] = (None, "ignored", "saved")
        elif k in aliases and aliases[k].ingredient_id in by_id:
            result[k] = (by_id[aliases[k].ingredient_id], "matched", "saved")
        else:
            todo.append(k)
    match_error = None
    if todo:
        listed = [{"id": i.id, "name": i.name, "category": i.category} for i in ings]
        try:
            matches = match_ingredients(todo, listed)
        except (LLMUnavailable, LLMFailed) as exc:
            match_error = "; ".join(exc.errors) if isinstance(exc, LLMFailed) else str(exc)
            matches = []
        for m in matches:
            ing = by_id.get(m.ingredient_id) if m.ingredient_id is not None else None
            if ing is None:
                result[m.phrase] = (None, "unknown", None)
            elif m.confidence == "high":
                result[m.phrase] = (ing, "matched", "llm")
                _save_alias(db, m.phrase, ing.id)
            else:
                result[m.phrase] = (ing, "confirm", "llm")
        for k in todo:
            result.setdefault(k, (None, "unknown", None))
        db.commit()
    return result, match_error


def _save_alias(db: Session, phrase: str, ingredient_id: int | None) -> None:
    key = phrase_key(phrase)
    alias = db.scalar(select(IngredientAlias).where(IngredientAlias.phrase == key))
    if alias is None:
        db.add(IngredientAlias(phrase=key, ingredient_id=ingredient_id))
    else:
        alias.ingredient_id = ingredient_id


@app.post("/import/extract", response_model=ImportOut, dependencies=LlmLimited)
def import_extract(body: ImportRequest, db: Db):
    """Recipe URL or text -> ingredient lines matched to my ingredients, grams in code.

    Nothing about the recipe is saved; only alias rows (high-confidence matches) are.
    422: Instagram link or nothing usable. 502: fetch or LLM failure. 503: no API key.
    A matching failure is not an error: the lines come back unmatched with `match_error`.
    """
    source, title, servings_text, raw, warnings = _read_source(body.source)
    raw = raw[:IMPORT_MAX_LINES]
    if not raw:
        raise HTTPException(422, "No ingredients found")
    matched, match_error = _match_names(db, [name for _, name, _ in raw])
    lines = []
    for text, name, amount in raw:
        ing, status, how = matched[phrase_key(name)]
        grams, notes = (
            (None, [])
            if status == "ignored"
            else to_grams(amount, ing.name if ing else None, ing.category if ing else None)
        )
        if amount.is_range:
            notes.append("a range: used the midpoint")
        lines.append(
            ImportLine(
                text=text,
                name=name,
                quantity=amount.quantity,
                unit=amount.unit,
                ingredient_id=ing.id if ing else None,
                ingredient_name=ing.name if ing else None,
                status=status,
                match=how,
                grams=grams,
                warnings=notes + basis_warnings(text),
            )
        )
    servings = parse_servings(servings_text)
    note = None if servings else "not stated: assumed 1, change it if needed"
    return ImportOut(
        source=source,
        title=title or "Imported recipe",
        servings=servings or 1,
        servings_note=note,
        lines=lines,
        warnings=warnings,
        match_error=match_error,
    )


class AliasRequest(BaseModel):
    phrase: str = Field(min_length=1, max_length=120)
    ingredient_id: int | None  # null = ignore this phrase from now on


@app.post("/import/alias", status_code=204)
def import_alias(body: AliasRequest, db: Db):
    """Remember my choice for a phrase: an ingredient, or ignore (decision 0016)."""
    if body.ingredient_id is not None:
        _get_or_404(db, body.ingredient_id)
    _save_alias(db, body.phrase, body.ingredient_id)
    db.commit()
    return Response(status_code=204)


class CheckLine(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    ingredient_id: int | None = None
    quantity: float | None = Field(default=None, ge=0)
    unit: str | None = None
    # Typed by me; wins over the conversion. Whole recipe, raw/dry grams.
    grams: float | None = Field(default=None, ge=0, le=20000)
    ignored: bool = False


class CheckRequest(BaseModel):
    servings: int = Field(ge=1, le=50)
    lines: list[CheckLine] = Field(min_length=1, max_length=IMPORT_MAX_LINES)


class CheckedLine(BaseModel):
    name: str
    ingredient_id: int | None
    grams: float | None  # whole recipe; None = left out of the totals
    warnings: list[str]


class CheckOut(BaseModel):
    lines: list[CheckedLine]
    missing: list[str]  # lines left out (no ingredient or no grams): verdict incomplete
    per_serving: Totals
    per_serving_grams: dict[int, int]  # ingredient id -> grams in one serving
    fit: DayFit  # can the rest of a day still reach my totals?
    tweak: TweakResult | None  # only when it doesn't fit


@app.post("/import/check", response_model=CheckOut)
def import_check(body: CheckRequest, db: Db):
    """Per-serving macros and cost from the database, fit within my day, tweaks (0017, 0021).

    Grams come from my typed value or the conversion tables, never from the LLM. Lines with
    the same ingredient (oil for tadka and for frying) are added together.
    """
    settings = _get_settings(db)
    by_id = {i.id: i for i in _solver_ingredients(db)}
    checked, missing = [], []
    totals_g: dict[int, float] = {}
    for line in body.lines:
        if line.ignored:
            continue
        ing = by_id.get(line.ingredient_id) if line.ingredient_id is not None else None
        if ing is None:
            missing.append(f"{line.name}: no ingredient chosen")
            checked.append(CheckedLine(name=line.name, ingredient_id=None, grams=None, warnings=[]))
            continue
        grams, notes = line.grams, []
        if grams is None:
            amount = Amount(quantity=line.quantity, unit=line.unit)
            grams, notes = to_grams(amount, ing.name, ing.category)
        if grams is None:
            missing.append(f"{line.name}: no grams")
        else:
            totals_g[ing.id] = totals_g.get(ing.id, 0) + grams
        checked.append(
            CheckedLine(name=line.name, ingredient_id=ing.id, grams=grams, warnings=notes)
        )
    if not totals_g:
        raise HTTPException(422, "No line has an ingredient and grams yet")

    ids = list(totals_g)
    ingredients = [by_id[i] for i in ids]
    # Whole recipe through the same code path as solver meals; huge cap = no limit check here.
    whole = evaluate(
        ingredients, [round(totals_g[i]) for i in ids], MealLimits(kcal_max=1e9, protein_min=0)
    )
    serving = per_serving(whole.totals, body.servings)
    scoop = scoop_values(_day_bridge(db), BRIDGE_MAX_G)
    day = (settings.daily_kcal_max, settings.daily_protein_min, settings.daily_budget_inr)
    fit = day_fit(serving, *day, scoop)
    one = [round(totals_g[i] / body.servings) for i in ids]
    tweak_result = None if fit.fits else tweak_for_day(ingredients, one, *day, scoop)
    return CheckOut(
        lines=checked,
        missing=missing,
        per_serving=serving,
        per_serving_grams=dict(zip(ids, one, strict=True)),
        fit=fit,
        tweak=tweak_result,
    )


# --- Phase 7: insights (decision 0018) ----------------------------------------------------


def _insights(db: Session, start: date, weeks: int) -> InsightsOut:
    """Load planned meals in the window, recipe items, ingredients and limits; compute in code."""
    if weeks not in INSIGHTS_WEEKS:
        raise HTTPException(422, f"weeks must be one of {', '.join(map(str, INSIGHTS_WEEKS))}")
    s = _get_settings(db)
    first, last = insights_window(week_start(start), weeks)
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(first, last))).all()
    items: dict[int, list[tuple[int, int]]] = {}
    recipe_ids = {r.recipe_id for r in rows}
    for it in db.scalars(select(RecipeItem).where(RecipeItem.recipe_id.in_(recipe_ids))):
        items.setdefault(it.recipe_id, []).append((it.ingredient_id, it.grams))
    ingredients = {
        i.id: InsightIngredient(
            id=i.id,
            name=i.name,
            role=i.role,
            category=i.category,
            meal_tags=tuple(t for t in i.meal_tags.split(";") if t),
            kcal=i.kcal,
            protein_g=i.protein_g,
            price_inr_per_kg=i.price_inr_per_kg,
        )
        for i in db.scalars(select(Ingredient))
    }
    limits = InsightLimits(
        daily_kcal_max=s.daily_kcal_max,
        daily_protein_min=s.daily_protein_min,
        daily_budget_inr=s.daily_budget_inr,
    )
    planned = [(r.date, r.meal_type, r.recipe_id) for r in rows]
    return build_insights(planned, items, ingredients, limits, week_start(start), weeks)


@app.get("/insights", response_model=InsightsOut)
def get_insights(start: date, db: Db, weeks: int = 1):
    """Per meal type stats and missed limits for the week from `start` (weeks=1) or the 4
    weeks ending with it (weeks=4). Nothing stored; recomputed on every read."""
    return _insights(db, start, weeks)


class FoodNote(BaseModel):
    id: int
    name: str
    why: str


class StatusOut(BaseModel):
    """The Settings page (0026): is everything working, and how the plans are doing."""

    started: datetime
    database: str  # "sqlite" | "postgresql"
    claude_ready: bool
    claude_calls: int  # in the last 24 hours, since this process started
    claude_calls_max: int
    this_week: bool  # planned?
    next_week: bool
    foods: int
    foods_to_check: list[FoodNote]
    foods_without_dishes: list[str]
    dishes: int
    dishes_removed: int
    daily_kcal_max: float
    daily_protein_min: float
    # The STATUS_WEEKS weeks ending with this one:
    days: int
    days_on_target: int
    avg_kcal: float | None
    avg_protein_g: float | None
    different_dishes: int
    most_planned: list[tuple[str, int]]


def _why_check(ing: Ingredient) -> str | None:
    if ing.notes and "PLACEHOLDER" in ing.notes:
        return "has estimated values"
    # Vegetables always look off: much of their carbs is fibre, which gives fewer calories.
    if ing.category != "vegetable" and to_out(ing).warnings:
        return "calories and macros don't add up"
    return None


@app.get("/status", response_model=StatusOut)
def get_status(start: date, db: Db):
    """Health and totals for the Settings page. Read-only; calls no outside service."""
    start = week_start(start)
    limits, _budget = _limits(_get_settings(db))
    first = start - timedelta(weeks=STATUS_WEEKS - 1)
    end = start + timedelta(days=WEEK_DAYS - 1)
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(first, end))).all()
    recipes = {r.id: r for r in _menu_recipes(db)}
    totals = day_totals({(r.date, r.meal_type): r.recipe_id for r in rows}, recipes).values()
    names = Counter(recipes[r.recipe_id].name for r in rows if r.meal_type != BRIDGE_MEAL)
    foods = db.scalars(select(Ingredient).order_by(Ingredient.name)).all()
    prefs = {p.ingredient_id: p for p in db.scalars(select(FoodPref))}
    ratings = list(db.scalars(select(DishIdea.rating)))
    now = time.monotonic()
    return StatusOut(
        started=_STARTED,
        database=db.get_bind().dialect.name,
        claude_ready=bool(ANTHROPIC_API_KEY),
        claude_calls=sum(now - t < 86400 for t in _llm_calls),
        claude_calls_max=LLM_RATE_PER_DAY,
        this_week=bool(_week_rows(db, start)),
        next_week=bool(_week_rows(db, start + timedelta(weeks=1))),
        foods=len(foods),
        foods_to_check=[
            FoodNote(id=f.id, name=f.name, why=why) for f in foods if (why := _why_check(f))
        ],
        foods_without_dishes=[
            f.name
            for f in foods
            if f.role == "base" and not (f.id in prefs and prefs[f.id].dishes_done)
        ],
        dishes=sum(r != "never" for r in ratings),
        dishes_removed=ratings.count("never"),
        daily_kcal_max=limits.kcal_max,
        daily_protein_min=limits.protein_min,
        days=len(totals),
        days_on_target=sum(
            t["protein_g"] >= limits.protein_min - 0.05 and t["kcal"] <= limits.kcal_max + 0.05
            for t in totals
        ),
        avg_kcal=round(sum(t["kcal"] for t in totals) / len(totals)) if totals else None,
        avg_protein_g=round(sum(t["protein_g"] for t in totals) / len(totals)) if totals else None,
        different_dishes=len(names),
        most_planned=[(n, c) for n, c in names.most_common(3) if c > 1],
    )


class SummaryRequest(BaseModel):
    start: date
    weeks: int = 1


class SummaryOut(BaseModel):
    summary: str | None
    error: str | None  # why there is no summary; the numbers on the page are unaffected


@app.post("/insights/summary", response_model=SummaryOut, dependencies=LlmLimited)
def insights_summary(body: SummaryRequest, db: Db):
    """Recompute the insights here (never trust numbers from the phone), then ask for a summary.

    422 when nothing is planned in the window. An LLM failure is returned as `error`, as on
    the product judge: the computed insights are what matter.
    """
    out = _insights(db, body.start, body.weeks)
    if out.planned_meals == 0:
        raise HTTPException(422, "Nothing is planned in this window")
    try:
        return SummaryOut(summary=summarize_insights(facts_json(summary_facts(out))), error=None)
    except LLMUnavailable as exc:
        return SummaryOut(summary=None, error=str(exc))
    except LLMFailed as exc:
        return SummaryOut(summary=None, error="; ".join(exc.errors))
