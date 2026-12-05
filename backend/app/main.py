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
Phase 8: deploy. Every route except /health needs the shared token (`_require_token`), CORS is
limited to CORS_ORIGINS, and the LLM routes share a rate limit (`_llm_rate_limit`).
Decisions: docs/decisions/0001-backend-stack-and-db.md,
           docs/decisions/0004-kcal-consistency-warning.md,
           docs/decisions/0006-solver-formulation.md,
           docs/decisions/0008-recipe-storage.md, 0010-llm-failure-handling.md,
           docs/decisions/0011-weekly-menu-milp.md, 0012-menu-history-and-daily-limits.md,
           docs/decisions/0013-product-scoring-rules.md, 0014-label-reading-and-product-storage.md,
           docs/decisions/0015-recipe-source-extraction.md,
           0016-ingredient-matching-and-alias-cache.md, 0017-unit-conversion-verdict-and-tweaks.md,
           0018-insights.md, 0019-hosting-and-pwa.md, 0020-auth-cors-rate-limit.md
"""

import hmac
import math
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import (
    APP_TOKEN,
    BRIDGE_ROUND_G,
    CATEGORY_GRAMS,
    CORS_ORIGINS,
    DATABASE_URL,
    IMPORT_MAX_LINES,
    IMPORT_MAX_SOURCE_CHARS,
    INSIGHTS_WEEKS,
    LABEL_IMAGE_MAX_BYTES,
    LLM_RATE_PER_DAY,
    LLM_RATE_PER_HOUR,
    MEAL_TAGS,
    MENU_GENERATE_OBJECTIVE,
    MENU_MIN_POOL,
    MENU_MIN_PROTEINS,
    SHOPPING_ROUND_G,
    SOLVER_DEFAULT_N,
)
from app.db import get_db, init_db
from app.importer import (
    Amount,
    FetchFailed,
    ImportLine,
    ImportOut,
    ImportRefused,
    MealFit,
    basis_warnings,
    cap_source,
    detect_source,
    fetch_html,
    find_recipe,
    meal_budget,
    meal_fit,
    parse_amount,
    parse_line,
    parse_page,
    parse_servings,
    per_serving,
    phrase_key,
    recipe_from_jsonld,
    to_grams,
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
    write_recipe,
)
from app.menu import (
    REPEAT_DAYS,
    BridgeItem,
    BridgeSuggestion,
    DailyLimits,
    MenuInfeasible,
    MenuRecipe,
    Slot,
    bridge_suggestions,
    check_menu,
    day_totals,
    main_protein,
    pick_bridge,
    plan_week,
    shopping_list,
    week_dates,
)
from app.models import (
    Ingredient,
    IngredientAlias,
    MenuHistory,
    Recipe,
    RecipeItem,
    Settings,
)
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
from app.seed import upsert_ingredients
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
    tweak,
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


@app.get("/health")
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
    db.delete(ing)
    db.commit()
    return Response(status_code=204)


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
    """Limits left out (null) come from my settings row for that meal type."""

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
    """Every ingredient as the solver sees it, gram bounds from the category defaults."""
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
            min_g=CATEGORY_GRAMS[i.category][0],
            max_g=CATEGORY_GRAMS[i.category][1],
        )
        for i in db.scalars(select(Ingredient))
    ]


@app.post("/solve", response_model=GenerateResult)
def solve_meal(body: SolveRequest, db: Db):
    settings = _get_settings(db)
    limits = MealLimits(
        kcal_max=body.kcal_max or getattr(settings, f"{body.meal_type}_kcal_max"),
        protein_min=body.protein_min
        if body.protein_min is not None
        else getattr(settings, f"{body.meal_type}_protein_min"),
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
    """Recompute the candidate from the DB and check it against my current settings (422)."""
    settings = db.scalar(select(Settings))
    if settings is None:
        raise HTTPException(409, "No settings row yet: run `python -m app.seed`")
    limits = MealLimits(
        kcal_max=getattr(settings, f"{body.meal_type}_kcal_max"),
        protein_min=getattr(settings, f"{body.meal_type}_protein_min"),
    )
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
        )
        for r in db.scalars(query)
    ]


@app.get("/recipes/{recipe_id}", response_model=RecipeOut)
def get_recipe(recipe_id: int, db: Db):
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "Recipe not found")
    return _recipe_out(recipe)


# --- weekly menu (Phase 4) ----------------------------------------------------------------


class MenuRequest(BaseModel):
    start: date
    # Fixed seed = same menu every time (debugging); null = fresh random variety.
    seed: int | None = None


class SlotRequest(BaseModel):
    start: date
    date: date
    meal_type: MealTag


class LockRequest(SlotRequest):
    locked: bool


class SwapRequest(SlotRequest):
    seed: int | None = None


class MealOut(BaseModel):
    meal_type: str
    recipe_id: int
    name: str
    kcal: float
    protein_g: float
    cost_inr: float
    main_protein: str | None
    locked: bool
    has_steps: bool


class DayOut(BaseModel):
    date: date
    meals: list[MealOut]
    kcal: float
    protein_g: float
    cost_inr: float
    protein_short_g: float  # 0 when the day meets the floor
    bridge: BridgeSuggestion | None = None
    bridge_note: str | None = None  # why no bridge was suggested for a short day


class MenuOut(BaseModel):
    start: date
    days: list[DayOut]  # only days that have meals; empty before the first generate
    daily_protein_min: float
    daily_kcal_max: float
    weekly_budget_inr: float
    cost_inr: float  # meals + suggested bridge items
    rule_errors: list[str]  # stored menu re-checked on read (recipes may have changed)


class ShoppingItem(BaseModel):
    id: int
    name: str
    grams_needed: int
    grams_to_buy: int
    cost_inr: float
    bridge: bool  # appears only because of a bridge suggestion


class ShoppingOut(BaseModel):
    start: date
    step_g: int
    items: list[ShoppingItem]
    total_inr: float
    weekly_budget_inr: float
    over_budget: bool


def _limits(settings: Settings) -> tuple[DailyLimits, float]:
    limits = DailyLimits(protein_min=settings.daily_protein_min, kcal_max=settings.daily_kcal_max)
    return limits, 7 * settings.daily_budget_inr


def _menu_recipes(db: Session) -> list[MenuRecipe]:
    query = select(Recipe).options(selectinload(Recipe.items).selectinload(RecipeItem.ingredient))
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
        )
        for r in db.scalars(query)
    ]


def _week_rows(db: Session, start: date) -> dict[Slot, MenuHistory]:
    end = start + timedelta(days=6)
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(start, end)))
    return {(r.date, r.meal_type): r for r in rows}


def _history(db: Session, start: date) -> dict[Slot, int]:
    """History rows that can affect this week: within 13 days before or after it."""
    lo = start - timedelta(days=REPEAT_DAYS - 1)
    hi = start + timedelta(days=6 + REPEAT_DAYS - 1)
    week = set(week_dates(start))
    rows = db.scalars(select(MenuHistory).where(MenuHistory.date.between(lo, hi)))
    return {(r.date, r.meal_type): r.recipe_id for r in rows if r.date not in week}


def _top_up_pool(
    db: Session, settings: Settings, recipes: list[MenuRecipe], history: dict[Slot, int]
) -> list[MenuRecipe]:
    """Generate and save solver meals for any meal type whose usable pool is too small.

    Usable = not in the surrounding history (14-day rule). Too small = fewer than
    MENU_MIN_POOL, or fewer than MENU_MIN_PROTEINS main proteins. New recipes have a
    code-built name and no steps (decision 0012). A meal type the generator can't serve
    (no carb tagged for it, say) is left as is; the planner then says which slot is empty.
    """
    used = set(history.values())
    ingredients = None
    added = False
    for meal in MEAL_TAGS:
        of_type = [r for r in recipes if r.meal_type == meal]
        usable = [r for r in of_type if r.id not in used]
        proteins = {r.main_protein for r in usable if r.main_protein is not None}
        need = MENU_MIN_POOL - len(usable)
        if need <= 0 and len(proteins) >= MENU_MIN_PROTEINS:
            continue
        ingredients = ingredients or _solver_ingredients(db)
        limits = MealLimits(
            kcal_max=getattr(settings, f"{meal}_kcal_max"),
            protein_min=getattr(settings, f"{meal}_protein_min"),
        )
        try:
            result = generate_candidates(
                ingredients,
                meal,
                limits,
                max(need, MENU_MIN_PROTEINS),
                MENU_GENERATE_OBJECTIVE,
                exclude=[[i for i, _g in r.items] for r in of_type],
            )
        except ValueError:
            continue
        for c in result.candidates:
            t = c.totals
            db.add(
                Recipe(
                    name=", ".join(p.name for p in c.portions),
                    meal_type=meal,
                    servings=1,
                    steps=[],
                    prep_minutes=0,
                    grams=t.grams,
                    kcal=t.kcal,
                    protein_g=t.protein_g,
                    carbs_g=t.carbs_g,
                    fat_g=t.fat_g,
                    fibre_g=t.fibre_g,
                    cost_inr=t.cost_inr,
                    items=[RecipeItem(ingredient_id=p.id, grams=p.grams) for p in c.portions],
                )
            )
            added = True
    if not added:
        return recipes
    db.flush()
    return _menu_recipes(db)


def _bridge_items(db: Session) -> list[BridgeItem]:
    return [
        BridgeItem(
            id=i.id,
            name=i.name,
            kcal=i.kcal,
            protein_g=i.protein_g,
            price_inr_per_kg=i.price_inr_per_kg,
        )
        for i in db.scalars(select(Ingredient).where(Ingredient.role == "bridge"))
    ]


def _plan(db: Session, start: date, recipes, history, locks, banned, seed) -> dict[Slot, int]:
    limits, budget = _limits(_get_settings(db))
    bridge = pick_bridge(_bridge_items(db))
    try:
        return plan_week(
            recipes, start, history, limits, budget, locks, banned, seed, bridge, BRIDGE_ROUND_G
        )
    except MenuInfeasible as exc:
        # Keep any recipes the pool top-up just generated: they're valid and help next time.
        db.commit()
        raise HTTPException(422, exc.reasons) from None


def _week_menu(db: Session, start: date):
    """Shared by the menu and shopping endpoints: slots, recipes, bridges, all from code."""
    settings = _get_settings(db)
    limits, budget = _limits(settings)
    rows = _week_rows(db, start)
    recipes = _menu_recipes(db)
    by_id = {r.id: r for r in recipes}
    slots = {slot: row.recipe_id for slot, row in rows.items()}
    errors = check_menu(slots, recipes, _history(db, start), limits, budget) if slots else []
    totals = day_totals(slots, by_id)
    menu_cost = sum(by_id[rid].cost_inr for rid in slots.values() if rid in by_id)
    shortfalls = {d: limits.protein_min - t["protein_g"] for d, t in totals.items()}
    bridges = bridge_suggestions(
        shortfalls,
        {d: t["kcal"] for d, t in totals.items()},
        limits.kcal_max,
        budget - menu_cost,
        _bridge_items(db),
        BRIDGE_ROUND_G,
    )
    return settings, limits, budget, rows, by_id, totals, shortfalls, bridges, errors, menu_cost


def _menu_out(db: Session, start: date) -> MenuOut:
    _s, limits, budget, rows, by_id, totals, shortfalls, bridges, errors, menu_cost = _week_menu(
        db, start
    )
    names = {i.id: i.name for i in db.scalars(select(Ingredient))}
    days = []
    for d in sorted(totals):
        meals = []
        for meal in MEAL_TAGS:
            row = rows.get((d, meal))
            if row is None or row.recipe_id not in by_id:
                continue
            r = by_id[row.recipe_id]
            meals.append(
                MealOut(
                    meal_type=meal,
                    recipe_id=r.id,
                    name=r.name,
                    kcal=r.kcal,
                    protein_g=r.protein_g,
                    cost_inr=r.cost_inr,
                    main_protein=names.get(r.main_protein),
                    locked=row.locked,
                    has_steps=bool(row.recipe.steps),
                )
            )
        t = totals[d]
        short = max(0.0, round(shortfalls[d], 1))
        bridge = bridges.get(d)
        days.append(
            DayOut(
                date=d,
                meals=meals,
                kcal=round(t["kcal"], 1),
                protein_g=round(t["protein_g"], 1),
                cost_inr=round(t["cost_inr"], 2),
                protein_short_g=short,
                bridge=bridge,
                bridge_note="No bridge item fits this day's kcal or the week's budget"
                if short > 0 and bridge is None
                else None,
            )
        )
    bridge_cost = sum(b.cost_inr for b in bridges.values() if b is not None)
    return MenuOut(
        start=start,
        days=days,
        daily_protein_min=limits.protein_min,
        daily_kcal_max=limits.kcal_max,
        weekly_budget_inr=budget,
        cost_inr=round(menu_cost + bridge_cost, 2),
        rule_errors=errors,
    )


@app.get("/menu", response_model=MenuOut)
def get_menu(start: date, db: Db):
    return _menu_out(db, start)


@app.post("/menu/generate", response_model=MenuOut)
def generate_menu(body: MenuRequest, db: Db):
    """Plan the week from `start`, keeping locked slots; tops up the recipe pool first.

    422 with the blocking rule(s) if no menu satisfies them (decision 0011).
    """
    settings = _get_settings(db)
    history = _history(db, body.start)
    recipes = _top_up_pool(db, settings, _menu_recipes(db), history)
    rows = _week_rows(db, body.start)
    locks = {slot: row.recipe_id for slot, row in rows.items() if row.locked}
    slots = _plan(db, body.start, recipes, history, locks, {}, body.seed)
    for (d, meal), rid in slots.items():
        if (row := rows.get((d, meal))) is not None:
            row.recipe_id = rid  # updated in place: the (date, meal_type) row is unique
        else:
            db.add(MenuHistory(date=d, meal_type=meal, recipe_id=rid, locked=False))
    db.commit()
    return _menu_out(db, body.start)


def _week_row(db: Session, body: SlotRequest) -> tuple[dict[Slot, MenuHistory], MenuHistory]:
    if body.date not in week_dates(body.start):
        raise HTTPException(422, "date is not in the week starting at start")
    rows = _week_rows(db, body.start)
    row = rows.get((body.date, body.meal_type))
    if row is None:
        raise HTTPException(404, "No meal planned in that slot: generate the week first")
    return rows, row


@app.post("/menu/lock", response_model=MenuOut)
def lock_slot(body: LockRequest, db: Db):
    _rows, row = _week_row(db, body)
    row.locked = body.locked
    db.commit()
    return _menu_out(db, body.start)


@app.post("/menu/swap", response_model=MenuOut)
def swap_slot(body: SwapRequest, db: Db):
    """Replace one meal: every other slot of the week is held fixed, the current recipe is
    banned from this slot, and all rules are re-solved for the week."""
    rows, row = _week_row(db, body)
    if row.locked:
        raise HTTPException(409, "This meal is locked: unlock it to swap")
    if len(rows) < 7 * len(MEAL_TAGS):
        raise HTTPException(409, "The week isn't complete: generate it first")
    settings = _get_settings(db)
    history = _history(db, body.start)
    recipes = _top_up_pool(db, settings, _menu_recipes(db), history)
    slot = (body.date, body.meal_type)
    locks = {s: r.recipe_id for s, r in rows.items() if s != slot}
    slots = _plan(db, body.start, recipes, history, locks, {slot: {row.recipe_id}}, body.seed)
    row.recipe_id = slots[slot]
    db.commit()
    return _menu_out(db, body.start)


@app.get("/menu/shopping", response_model=ShoppingOut)
def get_shopping(start: date, db: Db):
    """Grams per ingredient for the week (meals + suggested bridges), rounded up, with cost."""
    _s, _l, budget, rows, by_id, _t, _sh, bridges, _e, _c = _week_menu(db, start)
    meal_entries = [
        item
        for row in rows.values()
        if row.recipe_id in by_id
        for item in by_id[row.recipe_id].items
    ]
    bridge_entries = [(b.id, b.grams) for b in bridges.values() if b is not None]
    ids = {i for i, _g in meal_entries + bridge_entries}
    ings = {
        i.id: (i.name, i.price_inr_per_kg)
        for i in db.scalars(select(Ingredient).where(Ingredient.id.in_(ids)))
    }
    meal_ids = {i for i, _g in meal_entries}
    items = [
        ShoppingItem(**row, bridge=row["id"] not in meal_ids)
        for row in shopping_list(meal_entries + bridge_entries, ings, SHOPPING_ROUND_G)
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
    j = judge(body, _get_settings(db).snack_kcal_max)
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

    Judged again here with the current settings: the verdict on the phone may be stale or
    edited. A reject is refused (422); a duplicate name is 409.
    """
    label = body.label
    j = judge(label, _get_settings(db).snack_kcal_max)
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
    db.commit()
    return to_out(ing)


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
    meal_type: MealTag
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
    fits: list[MealFit]  # all four meal types
    tweak: TweakResult | None  # for the chosen meal type, only when it doesn't fit


@app.post("/import/check", response_model=CheckOut)
def import_check(body: CheckRequest, db: Db):
    """Per-serving macros and cost from the database, fit for each meal, tweaks (0017).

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
    caps = {m: getattr(settings, f"{m}_kcal_max") for m in MEAL_TAGS}
    fits = [
        meal_fit(
            serving,
            m,
            caps[m],
            getattr(settings, f"{m}_protein_min"),
            meal_budget(settings.daily_budget_inr, caps, m),
        )
        for m in MEAL_TAGS
    ]
    one = [round(totals_g[i] / body.servings) for i in ids]
    chosen = next(f for f in fits if f.meal_type == body.meal_type)
    tweak_result = None
    if not chosen.fits:
        tweak_result = tweak(
            ingredients,
            one,
            MealLimits(kcal_max=chosen.kcal_max, protein_min=chosen.protein_min),
            max_cost=chosen.budget_inr,
        )
    return CheckOut(
        lines=checked,
        missing=missing,
        per_serving=serving,
        per_serving_grams=dict(zip(ids, one, strict=True)),
        fits=fits,
        tweak=tweak_result,
    )


# --- Phase 7: insights (decision 0018) ----------------------------------------------------


def _insights(db: Session, start: date, weeks: int) -> InsightsOut:
    """Load planned meals in the window, recipe items, ingredients and limits; compute in code."""
    if weeks not in INSIGHTS_WEEKS:
        raise HTTPException(422, f"weeks must be one of {', '.join(map(str, INSIGHTS_WEEKS))}")
    s = _get_settings(db)
    first, last = insights_window(start, weeks)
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
        meal={m: (getattr(s, f"{m}_kcal_max"), getattr(s, f"{m}_protein_min")) for m in MEAL_TAGS},
        daily_kcal_max=s.daily_kcal_max,
        daily_protein_min=s.daily_protein_min,
        daily_budget_inr=s.daily_budget_inr,
    )
    planned = [(r.date, r.meal_type, r.recipe_id) for r in rows]
    return build_insights(planned, items, ingredients, limits, _bridge_items(db), start, weeks)


@app.get("/insights", response_model=InsightsOut)
def get_insights(start: date, db: Db, weeks: int = 1):
    """Per meal type stats and missed limits for the week from `start` (weeks=1) or the 4
    weeks ending with it (weeks=4). Nothing stored; recomputed on every read."""
    return _insights(db, start, weeks)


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
