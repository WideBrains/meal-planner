"""The single config file: environment settings, thresholds, solver defaults, LLM model names.

CLAUDE.md requires every magic number and model name to live in one place, each with a
comment on why. Values are read from the environment (and backend/.env via python-dotenv).
Decisions: docs/decisions/0001-backend-stack-and-db.md; solver values: 0005, 0006, 0007;
LLM values: 0009, 0010; menu values: 0012, 0021, 0022; product judge: 0013, 0014;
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
# The starting dish book (decision 0022). New ingredients get dishes written by the LLM.
DISHES_CSV = REPO_ROOT / "data" / "dishes_seed.csv"

# Allowed values for ingredient fields. Fixed lists, so they're validated, not stored in a table.
ROLES = ("base", "bridge", "flavour")
MEAL_TAGS = ("breakfast", "lunch", "dinner", "snack")
# The meals the weekly menu plans. A "snack" row in the menu is the day's bridge: whey, curd or a
# packaged product, added only when the three meals fall short (decision 0022).
MAIN_MEALS = ("breakfast", "lunch", "dinner")
BRIDGE_MEAL = "snack"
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

# My limits, written to the settings row only when it does not exist yet. Seeding never
# overwrites them once set; change them in the database (there is no settings page).
DEFAULT_SETTINGS = {
    # Per-meal columns are no longer used (decision 0021: only daily totals matter). They stay
    # in the table because there are no migrations (0001); these values change nothing.
    **{f"{m}_kcal_max": 1650 for m in MEAL_TAGS},
    **{f"{m}_protein_min": 0 for m in MEAL_TAGS},
    # INR per day, whey included. At 250 some test days missed the protein floor; at 280 none did
    # (decision 0022). The weekly menu budget is 6 x this.
    "daily_budget_inr": 280,
    # Least protein a day may have, and the most kcal (decision 0022). The planner aims higher,
    # at DAILY_PROTEIN_AIM.
    "daily_protein_min": 130,
    "daily_kcal_max": 1650,
}
# What each day aims for above the floor. Not a settings column: there are no migrations (0001).
DAILY_PROTEIN_AIM = 150

# Solver (decisions 0005, 0006).
# How many feasible candidates POST /solve returns when the request doesn't say.
SOLVER_DEFAULT_N = 5
# Samples tried before giving up. Each costs one CBC run (two if infeasible, for the elastic
# explanation), ~10-30 ms each, so 120 caps a bad request at a few seconds.
SOLVER_MAX_ATTEMPTS = 120
# Weight of cost in the volume objective: grams - EPS * INR. Small enough never to trade a gram
# of food for money (a whole meal costs < INR 200, so the term is < 0.2 g), large enough to
# break ties between equal-volume solutions toward the cheaper one.
COST_TIEBREAK_EPS = 0.001

# The Settings page sums up this many weeks: enough to see a trend, short enough to be current.
STATUS_WEEKS = 4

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

# Writing dishes for new ingredients (decision 0022).
# Dishes asked for per new food: enough that its turn is a surprise, few enough to read.
DISHES_PER_FOOD = 6
# New foods covered in one call; the rest wait for the next plan. Keeps the reply short enough to
# arrive within DISH_TIMEOUT_S.
DISH_FOODS_PER_CALL = 5
DISH_EFFORT = "low"
# 30 dishes are ~6 000 tokens; generous so the JSON is never cut off.
DISH_MAX_TOKENS = 16000
# Longer than LLM_TIMEOUT_S: five foods are 30 dishes (one food took 8 s). Not retried: the week is
# planned without them and they're asked for again next time, so a long wait buys nothing.
DISH_TIMEOUT_S = 90
DISH_MIN_STEPS = 2
DISH_MAX_STEPS = 6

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

# Weekly menu (decisions 0012, 0021, 0022).
# (min, usual, max) raw/dry grams of a food in one dish: the planner stays as close to "usual"
# as the day's totals allow. Foods not listed use `planner.portion_for`.
PORTION_GRAMS = {
    "Paneer (full fat)": (50, 80, 120),
    "Low-fat paneer": (80, 120, 180),
    # More than 70 g dry in one dish is a chore to finish.
    "Soya chunks (dry)": (30, 50, 70),
    # One pack is 200 g; under 100 g it disappears in the dish.
    "Tofu (firm)": (100, 160, 250),
    # Dry dal, beans, besan: 80 g is already a very large bowl once cooked. Allowing 100 g gave
    # days with 200 g of dry pulses (decision 0022).
    "Moong dal (dry)": (40, 60, 80),
    "Toor dal (dry)": (40, 60, 80),
    "Chana dal (dry)": (40, 60, 80),
    "Masoor dal (dry)": (40, 60, 80),
    "Rajma (dry)": (40, 60, 80),
    "Kabuli chana (dry)": (40, 60, 80),
    "Besan": (40, 55, 80),
    # Two to four whole eggs.
    "Eggs": (100, 150, 200),
    "Hung curd (home-made)": (30, 50, 100),
    "Curd (whole milk)": (50, 100, 200),
    "Milk (toned)": (100, 200, 300),
    "Milk (low fat)": (100, 200, 300),
    # Grains are a side here, not the meal: one roti or a small bowl is enough.
    "Wheat atta": (30, 50, 80),
    "Rice (white)": (30, 45, 70),
    "Brown rice": (30, 45, 70),
    "Quinoa": (30, 40, 60),
    "Rolled oats": (20, 30, 50),
    "Muesli (Yogabar)": (30, 50, 60),
    "Poha (flattened rice)": (30, 40, 60),
    "Sooji (semolina)": (20, 35, 50),
    "Potato": (60, 100, 150),
    "Banana": (50, 100, 120),
    "Green peas": (30, 50, 80),
    "Sweet corn": (30, 50, 80),
    "Onion": (30, 50, 80),
    "Carrot": (40, 60, 100),
    "Capsicum": (40, 70, 120),
    "Peanuts": (5, 10, 15),
    "Peanut butter": (10, 15, 20),
    # A teaspoon, two at most.
    "Cooking oil": (5, 5, 10),
    "Garlic": (5, 5, 5),
    "Ginger": (5, 5, 5),
}
CATEGORY_PORTIONS = {
    # Only for protein foods with no protein or kcal value; see BASE_MAX_PROTEIN_G.
    "protein": (30, 60, 150),
    "carb": (30, 50, 80),
    # A handful, a normal helping, a large bowl.
    "vegetable": (60, 100, 150),
    # Nuts, seeds, oil: a teaspoon to a heaped spoon; calorie-dense, so kept small.
    "fat": (5, 10, 15),
    "other": (5, 5, 30),
}
# Portion of a protein food I add later, worked out from its own numbers: the largest helping
# gives this much protein or this many kcal, whichever comes first. Lands near the hand-set
# portions above (soya 58 g, tofu 200 g, dal about 85 g).
BASE_MAX_PROTEIN_G = 30
BASE_MAX_KCAL = 300
# Smallest and usual helping as shares of that largest one.
BASE_PORTION_SHARES = (0.5, 0.75)
# The planner weighs food in 5 g steps: what a kitchen scale shows without fuss.
PLAN_STEP_G = 5
# Foods that come in whole units: grams of one.
UNIT_GRAMS = {"Eggs": 50}
# How an amount is shown, by food name: (unit, grams in one unit). Display only: every sum,
# limit and price still works in grams (decision 0027). Foods not listed show g / kg, because
# I weigh them. Spoon and clove weights are kitchen averages; correct them here.
#   ml:   milk labels give values per 100 ml and count 1 ml as 1 g; shown as L from 1000 ml.
#   egg / scoop / clove: whole counts; an egg is 50 g without shell (as UNIT_GRAMS), a scoop is
#         my whey scoop (36 g), a garlic clove about 4 g.
#   tsp / tbsp: halves; a teaspoon of oil is about 4.5 g, of ghee about 5 g; a tablespoon of
#         peanut butter about 16 g, of chia seeds about 12 g.
DISPLAY_UNITS = {
    "Milk (toned)": ("ml", 1.0),
    "Milk (low fat)": ("ml", 1.0),
    "Eggs": ("egg", 50.0),
    "Whey scoop": ("scoop", 36.0),
    "Cooking oil": ("tsp", 4.5),
    "Ghee": ("tsp", 5.0),
    "Peanut butter": ("tbsp", 16.0),
    "Chia seeds": ("tbsp", 12.0),
    "Garlic": ("clove", 4.0),
}
# The shopping list differs where a food is bought another way: oil by the bottle (ml; oil is
# about 0.92 g per ml), and ghee, peanut butter, chia and garlic by weight.
SHOP_UNITS = {
    "Milk (toned)": ("ml", 1.0),
    "Milk (low fat)": ("ml", 1.0),
    "Eggs": ("egg", 50.0),
    "Whey scoop": ("scoop", 36.0),
    "Cooking oil": ("ml", 0.92),
}
# Whole servings of a packaged product one dish may use.
MAX_SERVINGS_PER_DISH = 2
# Foods I make from something I buy: (what to buy, grams of it per gram made). 1 litre of milk
# gives about 400 g of hung curd (estimate; weigh a batch). Used by the shopping list.
HOME_MADE = {"Hung curd (home-made)": ("Milk (low fat)", 2.5)}

# Evening-before jobs (decision 0025). Big beans stay hard without a long soak; split dals only need
# one when a dish grinds them to a batter, and a few hours is enough.
SOAK_LONG = "Overnight, 8 hours or more"
SOAK_SHORT = "At least 4 hours, overnight is fine"
# Soaked just before cooking: a note on the meal instead of an evening job.
QUICK_SOAK = {"soya chunks": "Soak the soya in hot water 15 minutes before"}
# Protein foods that are never what a step means by "soak".
DAIRY_AND_EGG_WORDS = ("egg", "paneer", "curd", "milk", "yogurt", "cheese")

# Bridges: what may top up a day, as (min, max) grams a day. Other `bridge` foods use one serving.
# One scoop of whey a day at most (my choice): 36 g = one scoop of my whey. Curd: 250 g is a big
# bowl and already takes over half a litre of milk.
BRIDGE_PORTIONS = {"Whey scoop": (36, 36), "Hung curd (home-made)": (100, 250)}
# Curd is weighed in these steps; whey and packaged products are whole servings.
BRIDGE_STEP_G = 25
# Serving of a bridge product whose serving size I haven't entered: a typical small pack.
BRIDGE_DEFAULT_SERVING_G = 30
# Packaged snacks a day, besides whey and curd.
BRIDGE_MAX_SNACKS = 1
# Import page: the scoop it assumes a day already contains.
BRIDGE_MAX_G = 36

# No eggs on Thursdays (date.weekday(): Monday = 0). Matched as whole words, so "eggplant" is fine.
EGG_WORDS = ("egg", "eggs")
EGG_FREE_WEEKDAY = 3
# Days planned from Monday: Monday to Saturday, never Sunday.
WEEK_DAYS = 6
# Big beans are heavy: at most one dish of them a day. Matched anywhere in the name.
BEAN_WORDS = ("rajma", "chana (dry)", "bean", "chickpea", "lobia")
# A base is "dense" from this many grams of protein per 100 kcal: soya (15), low-fat paneer (15)
# and tofu (10) are; eggs (9) and dal (7) aren't. Every day needs at least one.
DENSE_PROTEIN_PER_100KCAL = 9.5
# Share of days that use two dense bases instead of one. Two raises protein and cuts the amount
# of dal; always using two would mean soya, tofu and paneer on four days each.
TWO_DENSE_SHARE = 0.6
# One base (soya, eggs, a dal) on at most this many of the six days.
MENU_BASE_MAX_DAYS = 4
# A dish normally comes back after REPEAT_DAYS (14). If removed dishes leave too few, it may come
# back after this many, never sooner.
MENU_REPEAT_MIN_DAYS = 7
# Draws of three dishes per day before settling for the closest day found.
MENU_DAY_TRIES = 12
# CBC seconds per day. Days normally solve in well under 0.1 s; this only stops a rare slow one
# from hanging the phone on Render's small CPU.
MENU_SOLVE_LIMIT_S = 5
# Days since a base was last eaten count up to this; longer makes no difference to its turn.
BASE_REST_DAYS = 5
# My ratings, as how likely a dish or food is to be drawn. "never" leaves the mix.
RATING_WEIGHT = {"more": 2.5, "normal": 1.0, "less": 0.3, "never": 0.0}
# Product check: random days it is tried on, and the share that must work for "fits" and
# "sometimes". 10 days keeps it to a few seconds on Render.
FIT_DAYS = 10
FIT_YES_SHARE = 0.8
FIT_SOMETIMES_SHARE = 0.3
# Solver page default kcal cap per meal, as a share of the day: a starting point, not a rule.
MEAL_KCAL_SHARE = {"breakfast": 0.25, "lunch": 0.3, "dinner": 0.3, "snack": 0.15}
# Import verdict: protein per 100 kcal the rest of a day can realistically reach. A recipe
# "fits" if the other meals could still bring the day to my totals at this density. Measured on 48
# planned days without the scoop: the other two meals plus curd give 8.2 at the median.
DAY_REST_PROTEIN_PER_100KCAL = 8
# Import verdict: most of a day's budget one meal may take and still leave the other meals.
MEAL_MAX_BUDGET_SHARE = 0.5
# Import tweaks: serving sizes tried, as shares of its kcal. A smaller serving needs less
# protein, so shrinking can fix what swapping grams at full size can't. 0.5 = TWEAK_MIN_FRACTION.
DAY_TWEAK_KCAL_SHARES = (1.0, 0.85, 0.7, 0.55)
# Shopping list rounds each item's weekly grams up to this step: shops sell loose produce
# and packs roughly in 50 g steps, and rounding up means never running short.
SHOPPING_ROUND_G = 50
# A week whose shopping list, rounded up, is over budget is planned again with a tighter daily
# budget (decision 0024). Tries: nearly every week needs 2-4, and each takes about 0.3 s.
BUDGET_TRIES = 8
# The daily budget is never tightened below this share of mine: cheaper days start to miss protein.
BUDGET_MIN_SHARE = 0.75

# Packaged-product judge (decisions 0013, 0014). All values per 100 g as printed on the label
# unless stated. Order: any REJECT line -> reject; all BASE lines -> base; else it must work as
# a bridge (one serving closes part of the protein gap within BRIDGE_MAX_SERVING_KCAL) or it's
# rejected.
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
# A bridge serving above this is a meal, not a top-up: about a seventh of my 1650 kcal day.
BRIDGE_MAX_SERVING_KCAL = 250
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
    "Low-fat paneer": 0.63,
    "Tofu (firm)": 0.63,  # cubed, as paneer
    "Curd (whole milk)": 1.03,
    "Hung curd (home-made)": 1.05,
    "Milk (toned)": 1.03,
    "Milk (low fat)": 1.03,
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
    "Whey scoop": 0.4,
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
    "Eggs": {"piece": 50},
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
    "Whey scoop": {"scoop": 36, "piece": 36},
    "Paneer (full fat)": {"slice": 25},
    "Low-fat paneer": {"slice": 25},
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
