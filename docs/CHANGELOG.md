# Changelog: what was built and why

## 2026-12-27: The app opens from the phone
**What I built** (decision 0033)
- This week's and next week's menus with their recipes, both shopping lists, foods, dishes and
  saved recipes are kept on the phone. Every page opens from there, also without signal, and is
  brought up to date in the background. App updates no longer clear it.
- Swaps, hearts and ratings work at once; if the server is asleep they wait for it.
- Next week plans itself from Friday when the app is opened.
- The "waking the server" note is gone.

**Why**
Saving only the menu wasn't enough: Shop, Kitchen and every change still waited for the server.

## 2026-12-27: No more waiting for the server to wake
**What I built** (decision 0032)
- Plan and the meal page show the last menu saved on the phone at once, and unlock changes when
  the server answers. A short note says when the server is waking up.
- `/health` accepts HEAD requests, so an uptime monitor can keep the free server awake.

**Why**
After 15 idle minutes the free server took about 47 seconds to answer.

## 2026-12-26: New logo
**What I built** (decision 0031)
- A new icon: a cream plate on near-black with four portions in the meal colours. Used for the
  home screen, the browser tab and Android's install prompt. Page and manifest colours moved
  from the old blue to the new background.

**Why**
The old icon was a ring in the old theme's colours; the app is about the plate.

## 2026-12-26: Backend deploys itself on push
**What I built** (decision 0030)
- A GitHub Action calls Render's deploy hook when backend code changes on `main`, so I no longer
  press "Manual Deploy". Frontend changes already deployed themselves through Pages.

**Why**
Many changes are coming, and Render still gets no access to my GitHub.

## 2026-12-26: Live on the web
**What I built** (decision 0029)
- The app runs at https://widebrains.github.io/meal-planner/, with the API on Render
  (https://meal-planner-api-j5u8.onrender.com) and the data on Neon in Singapore.
- Render builds from the public repo and has no access to my GitHub. Secrets are only in
  Render. Dependabot security updates are on.

**Why**
So I can use the app on my phone without my Mac, without opening my accounts to attack.

## 2026-12-26: Full-colour theme, hearts, dish pages and recipe filters
**What I built** (decision 0028)
- The canvas design in the app: near-black page, a floating nav (Plan, Shop, Kitchen pill and a
  round +), meal cards in their colours (breakfast lime, lunch yellow, dinner coral, snack grey)
  with every macro and its icon, day pills, and coral as the one accent.
- A heart on each meal and dish: a mark for me that doesn't change how often it comes up.
- Kitchen: Foods / Dishes / Recipes tabs; the dish list shows names only and opens a dish page
  with its steps, foods and how often. Recipes can be filtered by protein, calories, carbs, fat
  and the foods they contain.
- Shop picks This week or Next week (Plan no longer links to it). Settings shows the version as
  one line. The Add page has four coloured cards.

**Why**
I picked this design on the canvas; it reads at a glance which meal is which and what it gives.

## 2026-12-21: Kitchen units, and panels that group each screen
**What I built** (decision 0027)
- Amounts use the unit I'd use: milk in ml and L, eggs counted, whey in scoops, oil and ghee in
  teaspoons, peanut butter and chia in tablespoons, garlic in cloves. Everything else stays in g/kg.
  The shopping list buys oil in ml and ghee, peanut butter, chia and garlic by weight.
- Evening prep says "Use about 750 ml milk". Milk's page shows values "In 100 ml".
- Plan's ring and week sit in a lighter band at the top. Lists (Shop, Kitchen, prep, Settings,
  a food's week, Week in numbers) are one panel each with thin lines between rows; the recipe steps
  and "What goes in" have panels too. Meals stay cards.

**Why**
Grams for milk and eggs meant converting in my head, and text sitting straight on the background
made long screens hard to scan.

## 2026-12-20: Settings page, simpler recipe page, ring fixed on iPhone
**What I built** (decision 0026)
- Settings, from the icon at the top of Plan: health, the last 4 weeks, and "Check for updates".
- Recipe page: how to make it comes first and larger, ingredients without bars, smaller controls.
- The macro ring no longer fills the screen on iPhone. It is now checked in Safari's engine too.

**Why**
I need to see at a glance whether the app works, and the recipe page should read like a recipe.

## 2026-12-20: Evening prep, swipes, new colours, no money on screen
**What I built** (decision 0025)
- Plan shows what to do tonight for the next day: soak beans or dal, hang curd, with amounts to tick off.
- Home: a macro ring for the day, plain days, meal tags and macros on each card.
- Swipe a meal left to replace it, right to remove it for good, with Undo. "Replan the week" is gone; this
  week and next plan themselves.
- Shop is a checklist. Money shows only when something is over budget.
- Deep ink with one apricot accent on every screen, and a matching icon.
- SuperYou is now "Whey scoop" and free. Existing databases are updated when the backend starts.

**Why**
The coloured tiles competed with each other, and the app has to tell me about soaking in time.

## 2026-12-19: Budget at shop amounts, new icon
**What I built**
- The weekly budget now counts the shopping list, rounded up to what shops sell (decision 0024). Planning,
  swapping and "Use it this week" all follow it.
- A day just above 130 g can no longer show as 129.9 g after rounding.
- The home-screen icon shows the week strip in food colours.

**Why**
29 of 30 test weeks cost more at the shop than my budget. Now none of 60 do.

## 2026-12-19: New frontend
**What I built**
- Three places instead of six tabs: Plan, Shop, Kitchen, and a + for anything new (decision 0023).
- Colour means food: each main protein has one colour on every screen, so a repetitive week shows.
  Foods added later get a colour by themselves.
- Look: Deep market accents on Forest black, square tiles, Gabarito (bundled, works offline).
- Links between related things: meal to its foods, its other days and the shopping list; food to its
  days and dishes; product check to the day it went into.
- Shopping is grouped and can be ticked off. A tick clears if the plan later needs more.
- The API returns each meal's foods with grams, the shopping category and each dish's main food.

**Why**
The old pages were lists of numbers with no path between them. I want to see the week at a glance.

**Fixed on the way**: the product check compared "a day without it" with a day that had it, when the
product was already in the rotation. It now shows one day.

## 2026-12-19: Dish book, bridges, ratings and product check
**What I built**
- A dish book of 67 dishes with steps (decision 0022). Each day the planner picks three and sets the
  grams. No templates, no forced snack; roti and rice are optional.
- Limits: at most 1650 kcal, at least 130 g protein (aiming for 150), INR 280 a day, one scoop at most.
  Monday to Saturday; no eggs on Thursdays.
- Whey, hung curd or a packaged product is added only when the meals fall short.
- The app opens on the Menu and plans the current week by itself. New ingredients get dishes from
  Claude the next time a week is planned.
- More / Less / Never on every dish, a Dishes page to bring removed ones back, and the same choice
  per ingredient.
- After saving a product: does it fit my day, what changes, and "Use it this week".
- Foods: low-fat paneer and milk from my labels, home-made hung curd, eggs. Removed the high-protein
  atta and generic whey.
- Insights and the shopping list count bridges; hung curd is listed as milk.
- Tests rewritten for the planner, menu and insights; checks on written dishes added.

**Why**
The menus hit my numbers but were formulaic and needed me to manage them. On 360 test days none fell
below 130 g or went over 1650 kcal or INR 280.

**Check before trusting it**: hung curd values are estimates and the paneer price is a placeholder.

**To update an existing database**: `python -m app.seed --limits` (see README).

## 2026-12-19: Daily totals only, whole-day planner
**What I built**
- `app/planner.py` (decision 0021): plans each day as a whole. At most 1500 kcal, at least 150 g
  protein, at most one whey scoop, any split between meals. Replaces the weekly program (0011).
- Variety rules: no dish twice in 14 days, no protein food twice in a day, on neighbouring days in
  the same meal, or on more than 4 days a week. Milk-and-cereal bowls never get vegetables.
- My foods: high-protein atta, low-fat milk, muesli, SuperYou (replaces the generic whey row).
  Portion sizes (min, usual, max) per food in `config.py`.
- Menu: day totals include the scoop. Swap rebalances that day's other made-up meals. Unused
  made-up dishes are deleted when a week is replanned.
- Solver, Import, Judge and Insights no longer use per-meal limits.
- Tests: `test_planner.py` new; menu, insights, import and product tests updated.

**Why**
Per-meal limits couldn't reach my targets: days came out at 77-140 g. Planning the day together
hit both targets on 123 of 126 test days, the rest within 1.2 g.

**Check before trusting it**: the menus lean on the high-protein atta (about 138 g a day) and have
soya 4 days a week. Carbs, fat, fibre and prices of the new foods are placeholders.

**To update a database seeded earlier**: re-run the seed, delete "Whey protein (generic)" on the
Ingredients page, and set `daily_kcal_max` 1500 and `daily_protein_min` 150 in `settings`.

## 2026-12-05: Phase 8, deploy
**What I built**
- Hosting plan (decision 0019): Render free web service for the backend, Neon free Postgres,
  GitHub Pages for the frontend through `.github/workflows/deploy-pages.yml` (the only CI):
  `VITE_BASE=/<repo>/`, `VITE_API_URL` from a repository variable; the build fails early if it
  is missing. Step-by-step deploy in the README; nothing on Render or Neon is automated.
- Postgres: `psycopg[binary]` 3 added (approved); provider URLs are rewritten to the psycopg
  dialect in `config.py`; `pool_pre_ping` for Neon's suspended connections.
- Security (decision 0020): `APP_TOKEN` checked by a middleware on every route except
  `/health` and CORS preflight, constant-time compare; the server won't start on Postgres
  without it. CORS limited to `CORS_ORIGINS`, four methods and two headers. In-memory rate
  limit on the five LLM routes (30/hour, 150/day, in `config.py`), 429 with `Retry-After`.
- Frontend: token form shown on any 401, token kept in localStorage and sent as a Bearer
  header. PWA: manifest (standalone), placeholder icons (192, 512, 180 apple-touch), minimal
  service worker registered in production builds, iOS meta tags.

**Why**
- Free with no expiry on both sides; Supabase pauses idle free projects and Render's free
  Postgres is deleted after 30 days. Cost: a 30-60 s cold start after idle.
- The token is typed on the phone, not built in: `VITE_*` values are public on Pages.
- A middleware covers routes added later; it sits inside CORS so a 401 is readable by the
  app and turns into the token form.
- Hand-written service worker instead of vite-plugin-pwa: the app needs the API anyway, so
  offline precaching buys nothing; network-first pages mean a deploy is never hidden.

**Checked**: ruff, pytest (227 passed). A throwaway TestClient script: no token / wrong token
401 (with CORS header), right token 200, `/health` open, preflight allowed only for the listed
origin, 4th call over a limit of 3 -> 429 `Retry-After: 3600`, startup refused on Postgres
without a token. Browser: a production build under `/meal-planner/` against a token-protected
local backend showed the token form, rejected a wrong token, loaded data with the right one;
the service worker controlled the page at the right scope and cached no API responses.
No auth tests in the suite: CLAUDE.md limits tests to solver, menu rules, scoring, parsing.

## 2026-12-05: Phase 7, insights
**What I built**
- Insights page (Menu -> "Insights"): week picker, "This week" / "4 weeks to it"; per meal
  type: average kcal, protein and cost, most-used ingredients (meals and grams), protein by
  source (grams, share, INR per g protein, plus an "Other ingredients" row), cheapest protein
  sources tagged for that meal (marked "not used" if absent from the plans); missed limits by
  day, with the bridge that would close a daily protein gap.
- `app/insights.py`: pure functions; every planned meal recomputed from recipe items x the
  current ingredient table and checked against current settings.
- `GET /insights`, `POST /insights/summary`: one Haiku call writes a 3-5 sentence summary
  from the computed facts; `check_summary` refuses any number not in those facts (one
  corrective retry). Failure shows in place of the summary.
- Config: `INSIGHTS_WEEKS`, `INSIGHTS_TOP_N`, `INSIGHTS_PROTEIN_CATEGORIES`, summary limits.
- Decision 0018. Tests: `tests/test_insights.py` (14).

**Why**
- Recomputing everything keeps the page consistent with itself and with today's prices; the
  page says it can differ from the Menu page's saved totals.
- Protein sources are by category, not a g/100 g cutoff (changed from the plan): with a
  cutoff, rice and wheat counted as protein and topped the "cheapest protein" list.
- Daily checks only on complete days: a half-planned day would always look short.
- Checking summary numbers against the exact prompt lets the summary quote figures without
  being able to invent one.

**Note**: an existing `backend/meal_planner.db` from before Phase 4 lacks the daily-limit
columns and every menu or insights call fails with "no such column"; reset it as in 0012.

## 2026-12-05: Phase 6, recipe import
**What I built**
- Import page (Recipes tab -> "Import from link"): paste a blog or YouTube link or recipe
  text; see every ingredient line with its matched ingredient and grams; confirm, pick, ignore
  or add ingredients; set servings and meal type; "Check" shows per-serving kcal, macros and
  cost, ✓/✗ for all four meal types with the reason, and solver tweaks for the chosen one.
  State survives "Add ingredient" and back (sessionStorage).
- `app/importer.py`: source detection (Instagram links refused: paste the caption), page
  fetch (httpx, 15 s, 2 MB), stdlib HTML parsing, JSON-LD `Recipe` finder (`@graph`, lists,
  nested), amount parser (fractions, ½, number words, ranges -> midpoint, units, "1 cup
  (200 g)" -> 200 g), servings parser, unit conversion from config tables, verdict helpers,
  YouTube description + transcript.
- `app/llm.py`: `extract_recipe` (Haiku; returns names and *copied* amount phrases, checked
  against the source) and `match_ingredients` (Haiku; ids checked). Prompts in `prompts.py`.
- `solver.tweak`: smallest relative change to the recipe's grams (50-150 % each) meeting the
  kcal cap, protein floor and meal budget; closest fit and what it misses otherwise.
- `ingredient_aliases` table: remembered matches and ignores. `POST /import/extract`,
  `/import/alias`, `/import/check`. Conversion tables and import limits in `config.py`.
- 80 new tests in `tests/test_import.py` (213 total). Checked by hand against two real
  Indian recipe blogs and a pasted caption with Hindi words.
- Decisions 0015 (extraction), 0016 (matching and aliases), 0017 (conversion, verdict,
  tweaks). Dependencies: `youtube-transcript-api` (new), `httpx` (moved from dev).

**Why**
- JSON-LD first: most blogs carry it, so most imports need no extraction LLM call (0015).
- The LLM copies amount text; code parses it and checks it's really in the source, so the
  LLM never produces a number and can't invent an amount (0015).
- Exact name, then remembered alias, then LLM: each phrase costs one LLM look and at most one
  tap from me, ever (0016).
- Conversion tables in config, not columns: no schema change, every value commented (0017).
- Budget per meal by kcal share, since settings only hold a daily budget (0017).

**Install**: `cd backend && .venv/bin/pip install -e ".[dev]"` picks up `youtube-transcript-api`.

**Note**: your local `backend/meal_planner.db` still predates Phase 4 (see the Phase 5 note):
`/import/check` needs the settings row, so reset it as decision 0012 says.

## 2026-12-05: Phase 5, packaged-product judge
**What I built**
- Judge tab: take or pick a label photo (Sonnet copies the per 100 g values; unreadable
  fields stay empty), or type the values; confirm; "Judge" shows base / bridge / reject with
  the gap a bridge closes, why it isn't base (or why it's rejected), protein per 100 kcal,
  ₹ per 10 g protein, ingredient count, a short explanation and red flags (Haiku). Base and
  bridge products save as an ingredient with role = verdict, price per kg from price and pack,
  and a label summary in notes.
- `app/products.py`: all scoring in code. Thresholds in `config.py` with a reason each.
- `POST /products/read-label`, `/products/judge`, `/products/save`. The verdict never depends
  on the LLM: without a key, judging still works and says why there's no explanation.
- 49 new tests in `tests/test_products.py` (133 total), including the protein-chips example
  (bridge, not base) and every threshold at its boundary.
- Decisions 0013 (scoring rules) and 0014 (photo reading, explanation checks, storage).
- Bottom nav spacing tightened so six tabs fit a 375 px phone.

**Why**
- Fixed rules over a weighted score: each failed line reads as a reason, and one good figure
  can't buy back a bad one (0013).
- Processing judged by a keyword list and ingredient count in code, so the same label always
  gets the same verdict; LLM flags are shown beside it (0013).
- Explanation has no digits and flags must quote the ingredient list, so the LLM can't state
  a number or an ingredient that disagrees with the label (0014).
- Label extras live in `notes`: no schema change; a `products` table can come later (0014).

**Note**: a local database created before Phase 4 fails `/products/judge` and `/menu` with
"no such column: settings.daily_protein_min". Fix as decision 0012 says: drop the `settings`
table (or delete `backend/meal_planner.db`) and re-run `python -m app.seed`.

## 2026-12-05: Phase 4, weekly menu and shopping list
**What I built**
- Menu tab: pick a start date, "Generate week" fills 7 days x (breakfast, lunch, dinner,
  snack) from saved recipes. Each meal has 🔒 lock (kept on regenerate) and ⇄ swap (replaces
  just that meal). Each day shows kcal, protein and cost; a short day shows the bridge item to
  add (e.g. "Add 20 g Whey protein (+16 g P, 80 kcal, ₹44)"). Week cost vs budget on top.
- `app/menu.py`: one integer program for the week (PuLP/CBC, already a dependency). Rules in
  code: no recipe within 14 days of its last use (history before and after the week), no same
  main protein in a meal type on consecutive days, daily kcal cap, weekly budget (7 x daily
  budget), daily protein floor with a penalised shortfall, room reserved for a bridge item.
  Every answer is re-checked in plain Python (`check_menu`). Infeasible → 422 naming the rule.
- Too few recipes → the solver generates meals for that meal type (objective `protein`) and
  saves them as recipes named after their ingredients, with no steps (no LLM call).
- `menu_history` table; settings gained `daily_protein_min` (100) and `daily_kcal_max` (1950).
- Shopping list page: grams summed across the week, rounded up to 50 g (`SHOPPING_ROUND_G`),
  cost of the rounded amount, bridge items marked, total vs weekly budget.
- 31 new tests in `tests/test_menu.py` (84 total).
- Decisions 0011 (MILP, elastic protein, bridge) and 0012 (table, daily limits, steps-less
  generated recipes).

**Why**
- The rules are linear and the budget is weekly, so one integer program states them directly;
  greedy filling can't see the budget until the end (0011).
- Bridge room is inside the program because the first version (bridge checked afterwards)
  never found room: generated recipes sit at their meal kcal caps and the placeholder daily
  cap is exactly their sum. Found while checking the UI, fixed with two extra tests.
- Generated meals skip the LLM so a week plans in about a second, free and offline (0012).

**Schema change**: `settings` has two new columns. Drop it and re-seed (placeholders come
back): `sqlite3 backend/meal_planner.db "drop table settings;" && .venv/bin/python -m app.seed`
from `backend/`, then restart the backend. My local DB has NOT been changed.

**Checked**: ruff + 84 tests pass. On a scratch copy of the DB with the real seed: generate
(~1 s), lock, swap, swap on a locked meal (409), regenerate keeps the lock, a second week
avoids the first week's recipes, shopping list; with a 150 g floor / 2100 kcal cap every short
day got a whey suggestion and the week landed at ₹1749 of ₹1750. Mobile screenshots of Menu
and Shopping; no console errors.

## 2026-12-05: Phase 3, recipes from solver candidates
**What I built**
- "Generate recipe" on each Solver candidate: the backend recomputes the candidate's totals
  from the database and checks them against my current limits, then asks Claude
  (claude-sonnet-5-5, effort low) for `{name, steps[], prep_minutes, items[]}`. The draft
  shows under the card with Save and Try again; nothing is saved until Save.
- `app/llm.py` (the only file that calls the API), `app/prompts.py` (all prompt text, each
  instruction commented), `app/recipes.py` (pure checks: pydantic schema, echoed items must
  match the input names and grams exactly, any "N g" in a step must be a listed gram amount,
  recompute + compare totals, limit check).
- Failure handling: no key → 503; API/network failure → 502 after the SDK's own retries; rule
  break → one corrective retry with the exact errors, then 502; stale totals or over-limit
  candidate → 422 before any API call (0010).
- Saved recipes: `recipes` (name, meal type, servings = 1, steps, prep time, totals and cost
  snapshot) + `recipe_items` (ingredient id, grams). `POST /recipes` re-runs every check.
  Deleting an ingredient a recipe uses → 409.
- Recipes tab: library with meal-type chips; detail page with grams, totals, steps.
- `solver._result` renamed `evaluate` and reused, so recipes and candidates are measured the
  same way. New dependency: `anthropic` SDK (approved; 0009).
- 30 new tests in `tests/test_recipes.py` (53 total), no network: valid reply, changed /
  missing / extra / duplicate items, stray grams, bad JSON, schema limits, recompute,
  stale totals, over-limit, retry-then-pass, retry-then-fail, refusal, no key.
- Decisions 0008 (storage), 0009 (prompt, model, structured outputs, SDK), 0010 (failures).

**Why**
- The LLM only writes words. Asking it to echo the items turns "don't change quantities" into
  an exact comparison in code; the step gram check catches "add 40 g oats" when the plan says
  60 g. Bad replies are retried or rejected, never patched (0010).
- Structured outputs instead of a forced tool call: Sonnet 5.5 rejects forced `tool_choice`.
- Draft-then-save so a weak recipe never reaches the library (there's no delete yet).
- Item rows rather than JSON so Phase 4 can sum a shopping list and the delete guard works.

**Schema change**: the empty stub `recipes` table in my local DB was dropped so it is
recreated with the new columns (ingredients and settings untouched). On another machine,
delete `backend/meal_planner.db` and re-seed, or `sqlite3 backend/meal_planner.db "drop table
recipes;"` if no recipes are saved yet.

**Checked**: the API end to end in-process against a scratch DB (503 without a key, 422 on
stale totals and stray grams, save, list, filter, 404, delete guard). Screens on a 375 px
viewport: empty library, the no-key error on a Solver card, and (with the draft/save
responses faked in the browser) draft, save → detail page, library row and meal-type filter.
Fixes from that check: the draft no longer repeats the grams and totals the card already
shows; a filtered empty library says "No dinner recipes saved yet."; links in cards use the
accent colour. **Not verified**: a live Claude call (no `backend/.env` / API key here).

## 2026-12-05: Phase 2, solver
**What I built**
- `app/solver.py`: `solve` returns whole grams per ingredient (each within its min/max) that
  meet kcal max, protein min, and optional fibre min / carbs max, plus totals and cost computed
  in Python. If no answer exists it returns the closest fit and which limit fails by how much,
  e.g. "protein_min: closest fit has 22.0 g protein, need ≥ 30 (short by 8.0)".
- Objectives: `volume` (default: most food under the kcal cap), `cost`, `protein` (0005).
- `generate_candidates`: samples 1 protein + 1 carb + 2 vegetables + optional fat from base
  ingredients tagged for the meal (oil/ghee allowed as the fat), skips combos in `exclude`,
  solves each, keeps the feasible ones, and counts why the rest failed.
- `POST /solve`: limits default to my settings for that meal; ingredient bounds per category
  from `CATEGORY_GRAMS` in config.
- New `category` column on ingredients (CSV, model, API, form select, list badge) (0007).
  **Delete `backend/meal_planner.db` and re-run the seed.** CSV imports now need the column.
  Seed categories to review: protein = paneer, soya, tofu, moong/toor/chana/masoor dal, rajma,
  kabuli chana, besan, curd, milk; carb = oats, atta, rice, brown rice, quinoa, poha, sooji,
  potato, banana; vegetable = spinach, cauliflower, broccoli, capsicum, tomato, onion, cabbage,
  carrot, green peas, mushroom, bottle gourd, cucumber, sweet corn; fat = peanuts, peanut
  butter, chia, almonds, oil, ghee, butter; other = garlic, ginger, whey.
- Solver page (bottom nav): meal type, objective, how many, optional limit overrides; cards
  with grams, kcal, protein, ₹; "Show others" asks for new combos.
- 23 pytest tests (feasible, infeasible per limit, boundaries, objectives, generator).
- Decisions 0005 (objective), 0006 (formulation, infeasibility, generator, PuLP pin),
  0007 (category).

**Why**
- Integer grams so the numbers are exactly what I weigh and no rounding step can break a limit.
- Volume by default: min-cost makes the smallest meal that just reaches the protein floor,
  leaving kcal unused; most food under the cap is what keeps me full.
- Category is my call about how I eat a food; macros alone put spinach with the proteins.
- History is a request parameter for now; Phase 3 recipes will be the real history.
- PuLP pinned to `>=3,<4`: 4.x no longer bundles the CBC solver.

**Numbers seen** (placeholder settings, seed data): ~0.1 s for 5 candidates; all four meal
types return 5 feasible candidates. An impossible request (protein min 200) takes ~3.4 s,
because it tries all 120 samples and solves each twice.

## 2026-12-05: Phase 1, ingredient management
**What I built**
- API: create, update, delete ingredients; `POST /ingredients/import` takes CSV text with the
  seed columns, upserts by name, and imports nothing if any row is invalid (row-numbered
  errors). Duplicate names get a 409.
- Validation (`app/validation.py`): role and meal tags from fixed lists; kcal, macros, fibre
  and price must be ≥ 0 (422). kcal more than 15% away from 4P+4C+9F is a warning only.
- Computed columns on every ingredient: protein per 100 kcal, cost per 10 g protein (INR).
- UI: Ingredients tab with search, role/meal-tag chips, ⚠ on warned rows, CSV import; add/edit
  form with delete. After a save with a warning the form stays open showing it.
- Seed script now goes through the same validator and upsert as the import endpoint.
- Decision 0004 (validation and the kcal warning).

**Why**
- The warning catches typos without stopping me from saving correct values that break the
  rule. 7 high-fibre seed vegetables (spinach, broccoli, mushroom, cauliflower, capsicum,
  cucumber, sweet corn) warn because their carbs include fibre; kept as written (0004).
- CSV goes as raw text rather than a file upload, which would need the python-multipart
  dependency. The rule and the computed columns exist only in Python, so the form shows the
  warning after saving rather than while typing.
- All-or-nothing import so a bad file can't leave the database half updated.

## 2026-12-05: Phase 0, skeleton
**What I built**
- Backend (FastAPI + SQLAlchemy, SQLite via `DATABASE_URL`): models for ingredients (columns
  match the seed CSV), settings (per-meal kcal cap and protein floor, daily budget) and a
  recipe stub; `GET /health`, `GET /ingredients`.
- `python -m app.seed`: loads `data/ingredients_seed.csv` (44 rows), upserting by name so it's
  safe to re-run; creates the settings row with placeholder limits if missing.
- Frontend (Vite + React, HashRouter, plain CSS): mobile-first shell (sticky top bar, bottom
  nav, safe-area padding, dark mode) and a home page showing the ingredient count from the API.
- Decision records 0001 (stack/DB/layout), 0002 (routing for GitHub Pages), 0003 (macro basis).
- README setup/run/test/env sections, `.gitignore`, `.env.example` files.

**Why**
The smallest thing that proves the full path phone -> React -> API -> DB works, so each later
phase adds a feature instead of plumbing. No migrations, no routers package, no state library:
all data can be re-seeded and there's one user (see 0001).

**Placeholders to replace**: the settings limits in `backend/app/config.py` (`DEFAULT_SETTINGS`)
are guesses; set your real targets (a settings UI isn't built yet).
