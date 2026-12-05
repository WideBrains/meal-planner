"""The single config file: environment settings, thresholds, solver defaults, LLM model names.

CLAUDE.md requires every magic number and model name to live in one place, each with a
comment on why. Values are read from the environment (and backend/.env via python-dotenv).
Decisions: docs/decisions/0001-backend-stack-and-db.md; solver values: 0005, 0006, 0007;
LLM values: 0009, 0010; menu values: 0011, 0012; product judge: 0013, 0014;
recipe import: 0015, 0016, 0017; hosting: 0019; auth and rate limit: 0020
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

# Load backend/.env if present; real environment variables still win (override=False).
load_dotenv(BACKEND_DIR / ".env")

# Default SQLite path is absolute so the DB is the same file no matter which directory
# uvicorn or the seed script is started from.
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'meal_planner.db'}")
# Neon and Render hand out postgres:// or postgresql:// URLs, which SQLAlchemy maps to
# psycopg2. We ship psycopg 3 (decision 0019), so name its dialect; the URL can then be
# pasted from the provider unchanged.
for _prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_prefix) :]

CORS_ORIGINS = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
]

# Shared secret the frontend sends as "Authorization: Bearer <token>" (decision 0020).
# Unset = auth off, for local dev only; the server refuses to start without it on Postgres.
APP_TOKEN = os.getenv("APP_TOKEN", "")

SEED_CSV = REPO_ROOT / "data" / "ingredients_seed.csv"

# Allowed values for ingredient fields. Fixed lists, so they're validated, not stored in a table.
ROLES = ("base", "bridge", "flavour")
MEAL_TAGS = ("breakfast", "lunch", "dinner", "snack")
# What kind of food an ingredient is, used by the solver's candidate generator to build
# "1 protein + 1 carb + 2 vegetables + optional fat" meals (decision 0007).
CATEGORIES = ("protein", "carb", "vegetable", "fat", "other")

# kcal consistency warning (decision 0004).
# General Atwater factors in kcal per gram. They are what Indian and EU labels mostly use, so a
# typed-in label value should land close to them.
ATWATER_PROTEIN = 4
ATWATER_CARBS = 4
ATWATER_FAT = 9
# Warn when stated kcal is more than 15% away from the Atwater estimate. Typos (a missing digit,
# swapped fields) are usually far more than 15% off, while rounding on labels and fibre counted as
# carbs stay mostly inside it. Measured relative to the estimate; exactly 15% passes.
KCAL_TOLERANCE = 0.15

# Placeholder per-meal limits, written to the settings row only when it does not exist yet.
# They are rough starting points for a ~2000 kcal/day vegetarian plan; edit them to your real
# targets (a settings UI comes in a later phase). Seeding never overwrites them once set.
DEFAULT_SETTINGS = {
    "breakfast_kcal_max": 450,
    "breakfast_protein_min": 20,
    "lunch_kcal_max": 650,
    "lunch_protein_min": 30,
    "dinner_kcal_max": 600,
    "dinner_protein_min": 30,
    "snack_kcal_max": 250,
    "snack_protein_min": 10,
    # INR per day across all meals; a guess for home cooking in Pune, adjust to taste.
    # The weekly menu budget is 7 x this (decision 0012).
    "daily_budget_inr": 250,
    # Daily limits for the weekly menu (decision 0012). 100 g protein is ~1.4 g/kg for a
    # ~70 kg adult, deliberately above the 90 g sum of the meal floors so the menu has to
    # reach for higher-protein recipes or a bridge item. 1950 kcal = the sum of the meal caps.
    "daily_protein_min": 100,
    "daily_kcal_max": 1950,
}

# Solver (decisions 0005, 0006).
# Default (min_g, max_g) raw/dry grams for an ingredient the generator picks, by category.
# min_g makes the ingredient actually show up on the plate; max_g keeps portions realistic so the
# solver can't "solve" a meal with 400 g of spinach. Mins are low enough that the sum of minimums
# (30 + 20 + 2 x 50 + 5 = 155 g) stays well under every placeholder kcal cap.
CATEGORY_GRAMS = {
    # 30 g dry dal / soya or 30 g paneer is a small but real serving; 200 g paneer is a big one.
    "protein": (30, 200),
    # 20 g dry grain is ~1 small roti; 150 g dry rice (~450 g cooked) is the most I'd ever eat.
    "carb": (20, 150),
    # 50 g is a handful; 250 g of one vegetable is a large bowl.
    "vegetable": (50, 250),
    # 5 g = one teaspoon of oil; 20 g covers a spoon of peanut butter or a handful of nuts.
    "fat": (5, 20),
    # Garlic, ginger, whey are never sampled by the generator; bounds only for completeness.
    "other": (0, 30),
}
# How many feasible candidates POST /solve returns when the request doesn't say.
SOLVER_DEFAULT_N = 5
# Samples tried before giving up. Each costs one CBC run (two if infeasible, for the elastic
# explanation), ~10-30 ms each, so 120 caps a bad request at a few seconds.
SOLVER_MAX_ATTEMPTS = 120
# Weight of cost in the volume objective: grams - EPS * INR. Small enough never to trade a gram
# of food for money (a whole meal costs < INR 200, so the term is < 0.2 g), large enough to
# break ties between equal-volume solutions toward the cheaper one.
COST_TIEBREAK_EPS = 0.001

# LLM (decisions 0009, 0010). The API key is read from backend/.env, never sent to the frontend.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# Two models, by job (CLAUDE.md). Fast and cheap for reading messy text and matching names;
# stronger for label photos and for writing recipes (ideation). Phase 3 uses only the second.
MODEL_EXTRACTION = "claude-haiku-5-5"
MODEL_IDEATION = "claude-sonnet-5-5"
# Writing 4-8 short steps for ingredients that are already fixed needs little reasoning; low
# effort keeps the phone waiting seconds, not tens of seconds.
RECIPE_EFFORT = "low"
# Generous output cap: hitting it truncates the JSON and wastes the call. A recipe is ~500
# tokens; non-streaming requests stay well under SDK timeouts at this size.
RECIPE_MAX_TOKENS = 16000
# Seconds per API attempt. A low-effort recipe normally returns in 5-15 s; 60 s allows a slow
# day without leaving the phone spinning for the SDK's 10-minute default.
LLM_TIMEOUT_S = 60
# Corrective rounds after the model breaks a rule (changed grams, stray numbers, bad JSON).
# One fixes most slips; more just burns time and money on a model that isn't following.
LLM_FIX_RETRIES = 1

# Recipes (decision 0008).
# Totals sent back by the phone must match a fresh recompute from the database within this.
# Both sides round to 0.1 (macros) / 0.01 (INR) from the same formula, so any real difference
# (an ingredient edited since solving) is far bigger; 0.1 only absorbs rounding.
RECIPE_TOTALS_TOLERANCE = 0.1
# Bounds on what the LLM may return. 3-12 steps: fewer is not a method, more is not a weekday
# meal. Prep time 1-180 min: anything outside means the model misread the task.
RECIPE_MIN_STEPS = 3
RECIPE_MAX_STEPS = 12
RECIPE_MAX_PREP_MINUTES = 180

# Weekly menu (decisions 0011, 0012).
# Usable recipes per meal type before the solver tops the pool up. 7 fill a week exactly with
# no slack; 10 leaves room for the protein-rotation rule, the budget and a swap.
MENU_MIN_POOL = 10
# Main protein sources needed per meal type: with only one, "not the same protein on
# consecutive days" can't be met.
MENU_MIN_PROTEINS = 2
# Solver objective for topping the pool up: the daily floor sits above the sum of meal
# floors, so new meals should carry as much protein as their kcal cap allows.
MENU_GENERATE_OBJECTIVE = "protein"
# Cost of 1 g of daily protein shortfall in the menu objective. Variety adds at most 28
# random weights < 1 each, so 100 per gram means protein always wins over variety.
MENU_SHORTFALL_PENALTY = 100
# Objective cost of one bridge step (BRIDGE_ROUND_G grams) in the menu. Far below the
# shortfall penalty (5 g whey closes 4 g protein = 400), so a gap is always closed when it can
# be; about one variety weight, so a higher-protein recipe swap is preferred over a scoop.
MENU_BRIDGE_STEP_WEIGHT = 1
# Bridge suggestions are rounded up to 5 g: about what a kitchen scale or a scoop line shows,
# and never below what's needed.
BRIDGE_ROUND_G = 5
# Shopping list rounds each item's weekly grams up to this step: shops sell loose produce
# and packs roughly in 50 g steps, and rounding up means never running short.
SHOPPING_ROUND_G = 50

# Packaged-product judge (decisions 0013, 0014). All values per 100 g as printed on the label
# unless stated. Order: any REJECT line -> reject; all BASE lines -> base; else it must work as
# a bridge (one serving closes part of the protein gap inside the snack kcal cap) or it's rejected.
# Protein density. 8 g/100 kcal: tofu is ~10, soya ~15, Greek yogurt ~10; paneer (6.8) and dal
# (~7) fall just under, which is right for a *packaged* base: it should beat home staples.
BASE_MIN_PROTEIN_PER_100KCAL = 8
# Below 5 g/100 kcal, plain dal or oats already give more protein per kcal: no gap is closed.
REJECT_MIN_PROTEIN_PER_100KCAL = 5
# Total sugar (not added sugar: added isn't on every label). 5 g and 22.5 g are the UK
# front-of-pack "low" and "high" lines; plain dairy with only lactose sits around 5 g.
BASE_MAX_SUGAR_G = 5
REJECT_MAX_SUGAR_G = 22.5
# Sodium in mg. 240 mg (0.6 g salt) is half the UK "high" line: unseasoned dairy, tofu and
# soy products sit under it, anything seasoned sits above. Above 1000 mg (2.5 g salt) is
# pickle / tastemaker territory; a salted snack used as a bridge (~600-900 mg) still passes.
BASE_MAX_SODIUM_MG = 240
REJECT_MAX_SODIUM_MG = 1000
# Saturated fat. 5 g is the UK "high" line. 15 g leaves room for paneer-like dairy (~13 g)
# but catches palm-oil and hydrogenated-fat snacks and bars.
BASE_MAX_SAT_FAT_G = 5
REJECT_MAX_SAT_FAT_G = 15
# A base product has a short ingredient list: tofu is 3 (soybean, water, coagulant), plain
# yogurt 2-3, a clean protein bar 6+. 5 allows a spice or two without letting bars through.
BASE_MAX_INGREDIENTS = 5
# INR per 10 g protein from the product alone. About twice paneer (~INR 21) and four times
# whey (~INR 10): above it, "cheaply closes a gap" is no longer true for any role.
REJECT_COST_PER_10G_PROTEIN = 40
# A bridge serving must add at least this much protein, or it doesn't close a gap worth a
# packet: 5 g is half a scoop of whey and about what one extra meal-floor miss is.
BRIDGE_MIN_SERVING_PROTEIN_G = 5
# Markers of industrial processing, matched case-insensitively as whole words in the ingredient
# text. Any one means "not base". Sugars and starches that exist only in processed food,
# industrial fats, intense sweeteners, flavour enhancers (MSG 621, ribonucleotides 627/631/635)
# and added flavourings. Add terms when one slips through.
PROCESSING_MARKERS = (
    "maltodextrin",
    "glucose syrup",
    "invert sugar",
    "corn syrup",
    "dextrose",
    "hydrogenated",
    "interesterified",
    "palm oil",
    "palmolein",
    "sucralose",
    "aspartame",
    "acesulfame",
    "saccharin",
    "flavour enhancer",
    "flavor enhancer",
    "621",
    "627",
    "631",
    "635",
    "artificial flavour",
    "artificial flavor",
    "nature identical",
    "added flavour",
    "added flavor",
)
# Salt -> sodium: salt is NaCl, 39.3% sodium; labels and the UK FSA use the round factor 400.
SODIUM_MG_PER_G_SALT = 400
# Label photo (decision 0014). The phone shrinks to this long edge before upload; it is the
# size above which the API downscales anyway, so larger costs tokens without helping.
LABEL_IMAGE_MAX_EDGE_PX = 1568
# API limit per image is 5 MB; checked on the base64 string so a bad request fails fast.
LABEL_IMAGE_MAX_BYTES = 5 * 1024 * 1024
# Copying numbers off a label is perception, not reasoning; low effort keeps it to seconds.
LABEL_EFFORT = "low"
# A label reply is ~300 tokens; a large cap avoids a cut-off JSON on long ingredient lists.
LABEL_MAX_TOKENS = 4000
# Flags + a 2-4 sentence explanation is ~300 tokens.
PRODUCT_NOTES_MAX_TOKENS = 2000
# Explanation shown on a phone card: 600 characters is about four sentences.
PRODUCT_EXPLANATION_MAX_CHARS = 600
# More than 8 red flags is the model listing every ingredient, not flagging.
PRODUCT_MAX_RED_FLAGS = 8

# Recipe import (decisions 0015, 0016, 0017).
# Seconds to fetch a recipe page. Blogs answer in 1-3 s; 15 s covers a slow one without
# leaving the phone spinning.
IMPORT_FETCH_TIMEOUT_S = 15
# Bytes read from a page. Recipe blogs are 200 KB-1 MB of HTML with ads; 2 MB covers them and
# stops a huge or endless response.
IMPORT_MAX_PAGE_BYTES = 2_000_000
# Some blogs refuse requests without a browser-like user agent. Names the app honestly.
IMPORT_USER_AGENT = "Mozilla/5.0 (compatible; personal-meal-planner/0.1)"
# Characters of source text sent to the extraction model (pasted text is capped the same).
# 30 000 is ~8 000 tokens: a full blog post or a 20-minute transcript plus its description.
IMPORT_MAX_SOURCE_CHARS = 30_000
# Transcript languages to try, in order. Most recipe videos I'd import are English or Hindi.
TRANSCRIPT_LANGUAGES = ("en", "hi")
# More lines than this is a page listing several recipes, not one dish.
IMPORT_MAX_LINES = 40
# An extraction reply is ~40 tokens per line; 8000 leaves room for 40 lines and a retry.
EXTRACT_MAX_TOKENS = 8000
# A match reply is ~25 tokens per phrase.
MATCH_MAX_TOKENS = 4000

# Unit conversion (decision 0017). Volume units in ml. Cup = 240 ml, the US cup most recipe
# blogs (Indian ones included) write for; tsp and tbsp are the standard 5 and 15 ml.
UNIT_ML = {"ml": 1, "l": 1000, "tsp": 5, "tbsp": 15, "cup": 240}
# A pinch of salt or spice: ~1/16 tsp, about 0.3 g. Only matters if a tracked ingredient is
# measured in pinches.
PINCH_G = 0.3
# Density in g per ml, by ingredient name (as in the database), for cups and spoons. Values
# are kitchen averages for the form a recipe usually measures: dry grains and dals as is,
# vegetables chopped, paneer cubed. Source: common "1 cup = x g" conversion charts.
DENSITY_G_PER_ML = {
    "Wheat atta": 0.53,  # 1 cup ~ 128 g, spooned
    "Besan": 0.39,  # 1 cup ~ 94 g
    "Rice (white)": 0.85,  # 1 cup ~ 200 g
    "Brown rice": 0.8,
    "Quinoa": 0.72,  # 1 cup ~ 170 g
    "Rolled oats": 0.35,  # 1 cup ~ 85 g
    "Poha (flattened rice)": 0.3,  # thick poha, 1 cup ~ 70 g
    "Sooji (semolina)": 0.7,  # 1 cup ~ 170 g
    "Moong dal (dry)": 0.85,  # split dals, 1 cup ~ 200 g
    "Toor dal (dry)": 0.85,
    "Chana dal (dry)": 0.85,
    "Masoor dal (dry)": 0.85,
    "Rajma (dry)": 0.75,  # 1 cup ~ 180 g
    "Kabuli chana (dry)": 0.8,  # 1 cup ~ 190 g
    "Soya chunks (dry)": 0.2,  # light and airy, 1 cup ~ 50 g
    "Paneer (full fat)": 0.63,  # cubed, 1 cup ~ 150 g
    "Tofu (firm)": 0.63,  # cubed, as paneer
    "Curd (whole milk)": 1.03,
    "Milk (toned)": 1.03,
    "Peanuts": 0.6,  # 1 cup ~ 145 g
    "Peanut butter": 1.07,  # 1 tbsp ~ 16 g
    "Chia seeds": 0.68,  # 1 tbsp ~ 10 g
    "Almonds": 0.6,
    "Cooking oil": 0.92,
    "Ghee": 0.91,
    "Butter": 0.96,
    "Green peas": 0.6,  # 1 cup ~ 145 g
    "Sweet corn": 0.65,
    "Spinach": 0.13,  # raw, chopped, loosely packed: 1 cup ~ 30 g
    "Onion": 0.67,  # chopped, 1 cup ~ 160 g
    "Tomato": 0.76,  # chopped, 1 cup ~ 180 g
    "Capsicum": 0.6,
    "Carrot": 0.54,
    "Cabbage": 0.3,  # shredded
    "Cauliflower": 0.45,  # florets
    "Broccoli": 0.38,  # florets
    "Mushroom": 0.3,  # sliced
    "Bottle gourd": 0.5,
    "Cucumber": 0.55,
    "Potato": 0.63,  # cubed
    "Garlic": 0.57,  # minced, 1 tbsp ~ 8.5 g
    "Ginger": 0.4,  # grated, 1 tbsp ~ 6 g
    "Whey protein (generic)": 0.4,
}
# Fallback when an ingredient has no density entry (the result carries a warning). Dry
# proteins (dals) and grains sit around 0.7-0.85, chopped vegetables around 0.5, fats ~0.9.
CATEGORY_DENSITY_G_PER_ML = {
    "protein": 0.8,
    "carb": 0.7,
    "vegetable": 0.5,
    "fat": 0.9,
    "other": 0.5,
}
# Edible grams per counted unit, by ingredient name then unit ("piece" covers "2 onions").
# Medium size; no entry means I type the grams (no guess).
PIECE_GRAMS = {
    "Onion": {"piece": 110},
    "Tomato": {"piece": 100},
    "Potato": {"piece": 150},
    "Carrot": {"piece": 60},
    "Capsicum": {"piece": 120},
    "Cucumber": {"piece": 200},
    "Banana": {"piece": 100},  # peeled
    "Mushroom": {"piece": 15},
    "Cauliflower": {"piece": 600},  # a whole head, trimmed
    "Broccoli": {"piece": 300},
    "Cabbage": {"piece": 900},
    "Bottle gourd": {"piece": 700},
    "Garlic": {"clove": 4, "piece": 30},  # a "piece" of garlic is a whole bulb
    "Ginger": {"inch": 8, "piece": 8},
    "Whey protein (generic)": {"scoop": 30, "piece": 30},
    "Paneer (full fat)": {"slice": 25},
    "Tofu (firm)": {"slice": 25},
}
# Size words on a counted item ("1 large onion"). +-30-40 % is the usual spread around medium.
SIZE_FACTOR = {"small": 0.7, "medium": 1.0, "large": 1.4}
# Tweaks may move each ingredient between half and one and a half times the recipe's amount:
# beyond that it's a different dish, not a tweak.
TWEAK_MIN_FRACTION = 0.5
TWEAK_MAX_FRACTION = 1.5

# Insights (decision 0018).
# Window sizes the page offers, in weeks: the selected week, or the 4 weeks ending with it.
# One week is 7 meals per meal type, too few to rank ingredients; 4 is about a month of plans.
INSIGHTS_WEEKS = (1, 4)
# Rows per ranked list (most-used ingredients, cheapest protein sources): what fits on one
# phone card without scrolling inside it.
INSIGHTS_TOP_N = 5
# A protein source is an ingredient in these categories, or any bridge item (bridge items exist
# to add protein). Category, not a g/100 g cutoff: rice (~7 g) and wheat (~12 g) would pass a
# cutoff and, being cheap, top the "cheapest protein" list.
INSIGHTS_PROTEIN_CATEGORIES = ("protein",)
# Missed limits listed in the summary prompt; the rest are counted. Ten lines is enough for a
# paragraph to name a pattern; a bad month could otherwise send 100+ lines.
INSIGHTS_SUMMARY_MAX_MISSES = 10
# Summary shown on a phone card: 700 characters is about five sentences.
INSIGHTS_SUMMARY_MAX_CHARS = 700
# A five-sentence JSON reply is ~200 tokens; the cap avoids a cut-off reply.
INSIGHTS_SUMMARY_MAX_TOKENS = 1500

# Rate limit on the LLM endpoints (decision 0020). A cost cap if the token leaks or a bug
# loops, not security. One counter for the whole app: there is one user.
# 30/hour: a busy session (importing a few recipes, judging a shelf of products, a few drafts)
# is ~10-20 calls; 30 never gets in my way but stops a loop within minutes.
LLM_RATE_PER_HOUR = 30
# 150/day: about five busy sessions. Worst case ~150 Sonnet calls (label photos, recipes) is
# a few US dollars, an amount I'd notice but not mind; the Anthropic spend limit is the hard cap.
LLM_RATE_PER_DAY = 150
