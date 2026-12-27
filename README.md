# Meal Planner (personal)

Weekly menus (Monday to Saturday) from my own ingredients and a book of dishes, strictly within daily
calorie/protein limits and a budget. Packaged-product judge. Recipe link import with budget check.

## How to feed this to Claude Code (desktop app)
1. Unzip, then in a terminal: `cd meal-planner && git init && git add . && git commit -m "starter"`.
   Create a GitHub repo and push.
2. In the Claude Code desktop app, open this folder as the project.
3. In the prompt box, install plugins:
   `/plugin install code-simplifier@claude-plugins-official`
   `/plugin install feature-dev@claude-plugins-official`
   `/plugin install code-review@claude-plugins-official`
   (If the marketplace is not found, add it first with `/plugin marketplace add anthropics/claude-plugins-official`.)
4. Turn on plan mode. Paste the contents of `prompts/00_kickoff.md`.
5. Read the plan, approve or adjust. After it builds, read `docs/decisions/` first, then the diff.
   Run the app, then commit.
6. Start a NEW session for each next prompt: 01 to 08, in order. One phase per session.

## Setup
Needs Python 3.12 and Node 20+.

```bash
# backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env            # optional; defaults work locally
.venv/bin/python -m app.seed    # loads the foods and dishes in data/ (safe to re-run)

# frontend
cd ../frontend
npm install
cp .env.example .env.local      # optional; defaults point at localhost:8000
```

## Run
```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev      # http://localhost:5173
```
Check: http://localhost:8000/health returns `{"status":"ok"}`; the frontend opens on
Plan and plans this week. Re-running the seed after editing the CSV updates rows by name.

The app has three places (decision 0023): **Plan** (the week, a day, a meal), **Shop** (the list, tick it
off) and **Kitchen** (foods, dishes, saved recipes). **+** scans a label, pastes a recipe, adds a food or
builds a meal. The icon at the top of Plan opens Settings: health, the last 4 weeks and "Check for updates". Colours are variables at the top of
`frontend/src/styles.css` (decision 0025).

Kitchen, Foods: search, filter by use and meal, tap a food to see where it's used, rate it or edit it.
"Import foods from a CSV file" (bottom of the list) takes the same columns as
`data/ingredients_seed.csv`. It updates existing rows by name and adds new ones, and imports nothing if
any row is invalid. Rows whose kcal doesn't match 4P+4C+9F within 15% say "check the values" (decision 0004).

API (http://localhost:8000/docs for the interactive version):
| Method | Path | Notes |
|---|---|---|
| GET | `/ingredients` | Includes `protein_per_100kcal`, `cost_per_10g_protein`, `warnings` |
| POST | `/ingredients` | JSON body; 422 on invalid values, 409 on duplicate name |
| PUT | `/ingredients/{id}` | Same body as POST |
| DELETE | `/ingredients/{id}` | 204 |
| POST | `/ingredients/import` | Raw CSV text body, e.g. `curl --data-binary @data/ingredients_seed.csv -H 'Content-Type: text/csv' localhost:8000/ingredients/import` |
| GET | `/recipes` | Saved recipes, newest first; optional `?meal_type=lunch` |
| GET | `/recipes/{id}` | One recipe: items (raw/dry grams), totals snapshot, steps |
| POST | `/recipes/draft` | `{"meal_type": "lunch", "items": [{"id": 3, "grams": 147}, ...], "totals": {...}}` (a solver candidate). Re-checks the numbers, then Claude writes name/steps/prep time. Nothing saved. 422 stale or over limit, 503 no API key, 502 LLM failure |
| POST | `/recipes` | The draft body plus `name`, `steps`, `prep_minutes`. Same checks again; 201 with the saved recipe |
| GET | `/menu?start=2026-12-07` | The week's meals, bridges, day totals and macros, evening prep, protein shortfall, cost vs budget, `rule_errors` if something changed since planning. Any day of the week works as `start` |
| POST | `/menu/generate` | `{"start": "2026-12-07", "today": "2026-12-09", "seed": null}`. Keeps locked meals and days before `today`; writes dishes for new foods first (`notes` says so). 422 with the reason if a day can't be planned |
| POST | `/menu/use` | `{"start", "today", "ingredient_id"}`: replan one day of this week so it contains that food. writes its dishes first if it's new |
| GET | `/dishes` | The dish book with ratings |
| PUT | `/dishes/{id}/rating` | `{"rating": "more" \| "normal" \| "less" \| "never"}` |
| GET, PUT | `/ingredients/{id}/pref` | `{"serving_g": 60, "rating": "normal"}`; null serving = none |
| GET | `/products/{id}/fit` | Verdict (`fits`, `sometimes`, `no`), share of days it works on, what it replaces, an example day before and after |
| POST | `/menu/lock` | `{"start", "date", "meal_type", "locked": true}` |
| POST | `/menu/swap` | `{"start", "date", "meal_type", "today": null, "put": null, "seed": null}`. `put` brings a dish back (Undo). That day's other dishes may shift grams. 409 if locked or the week isn't complete |
| GET | `/menu/shopping?start=2026-12-07` | Items with `grams_needed`, `grams_to_buy`, `cost_inr`, `bridge`; total vs budget |
| POST | `/import/extract` | `{"source": "<blog or YouTube URL, or pasted text>"}`. Ingredient lines with match status, ingredient and grams (whole recipe), servings, warnings. 422 Instagram link / nothing found, 502 fetch or LLM failure, 503 no API key |
| POST | `/import/alias` | `{"phrase": "jeera", "ingredient_id": null}`: remember a match (`null` = ignore). 204 |
| POST | `/import/check` | `{"servings": 2, "lines": [{"name", "ingredient_id", "quantity", "unit", "grams", "ignored"}]}`. Per-serving macros and cost, whether my day can absorb it, tweaks if not. Nothing saved |
| GET | `/status?start=2026-12-07` | Settings page: backend start time, database, Claude key and uses, weeks planned, foods to check, totals of the last 4 weeks |
| GET | `/insights?start=2026-12-07&weeks=1` | Per meal type averages, most-used ingredients, protein by source, cheapest protein sources, missed limits by day. `weeks=4`: the 4 weeks ending with that week. Recomputed at current prices and limits |
| POST | `/insights/summary` | `{"start": "2026-12-07", "weeks": 4}`. `{summary, error}`: LLM text that may only repeat the computed numbers; 422 if nothing is planned |
| POST | `/solve` | `{"meal_type": "lunch", "n": 5, "objective": "volume", "kcal_max": null, "protein_min": null, "fibre_min": null, "carbs_max": null, "exclude": [[1, 3, 5, 6]], "seed": null}`. Only `meal_type` is required; null `kcal_max` = that meal's share of the day, null `protein_min` = none. Returns `{limits, objective, candidates, tried, rejected}` |

Build a meal (under +): pick a meal and tap "Find meals" to get up to N meals with exact raw/dry grams, totals
and cost that fit my limits (decisions 0005–0007). "Show others" gives combinations not shown
yet. If nothing fits, the line above the cards says which limits the tried combos missed.

Recipes: tap "Write a recipe" under a candidate. Claude writes a name, steps
and prep time for exactly those grams; the backend rejects any reply that changes a quantity
(decisions 0009, 0010). Tap Save to keep it, or Try again. Kitchen, My recipes lists the
saved ones. Needs `ANTHROPIC_API_KEY` in `backend/.env`. An ingredient used
by a saved recipe can't be deleted.

Schema changed? There are no migrations yet (decision 0001): delete `backend/meal_planner.db`
and re-run the seed. **Phase 2 added the `category` column, so do this once after pulling it.**
**Phase 3 changed the `recipes` table**: if you have no saved recipes,
`sqlite3 backend/meal_planner.db "drop table recipes;"` is enough (restart the backend after).
CSV imports must include the `category` column (protein, carb, vegetable, fat, other).
**Phase 4 added two columns to `settings`** (`daily_protein_min`, `daily_kcal_max`):
`sqlite3 backend/meal_planner.db "drop table settings;"`, re-run the seed (placeholder limits
come back; set your real ones), restart the backend.

Plan (decisions 0022, 0025): this week and next week plan themselves when opened. Every day stays under
1650 kcal and INR 280 and reaches 130 g protein, aiming for 150. No eggs on Thursdays, nothing on
Sundays. Swipe a meal left to replace it for that day, right to remove the dish for good; both have Undo.
Removed dishes come back in Kitchen, Dishes, Removed. Tap a meal for its grams and steps, for More / Less
(how often it comes up) and Keep (holds it in place). If the meals fall short, "Top up" says what to add.
"Prepare tonight" lists what to soak or hang for the next day. The shopping list rounds up to 50 g or whole
servings and lists milk instead of hung curd; the weekly budget counts those amounts (decision 0024), and
money shows only when something is over it. Portions and variety rules are in `backend/app/config.py`.

Adding food: tap +, then "Add a food" or "Scan a label". A base gets six dishes
from Claude (about USD 0.014 each food) the next time a week is planned; weeks already planned don't
change. Give packaged food a serving size so it's only used in whole servings. After saving a product,
the app shows whether it fits your day, what changes, and "Use it this week".

**Updating a database seeded earlier?** Run this once. It adds the dishes and new foods, retires the
generic whey and the high-protein atta, and sets the limits in `config.py`:
```bash
cd backend && .venv/bin/python -m app.seed --limits
```
If it stops with `no such column: settings.daily_protein_min`, the file is from before Phase 4: run
`sqlite3 backend/meal_planner.db "drop table settings;"` from the project folder, then the seed again.
Without `--limits` the seed never changes your limits, and it always keeps your ratings. It does
overwrite foods listed in `data/ingredients_seed.csv`, so correct their prices and macros there. Locally that's
the SQLite file; for Neon, put `DATABASE_URL` in front as in the deploy steps.

Scan a label (decisions 0013, 0014): "Take a photo of the label" fills the form from a photo (check every
value; unreadable ones stay empty), or type the per 100 g values, serving, pack size, price
and ingredient list. "Is it worth it?" gives good for meals (base), good for topping up (bridge) or leave it (reject), computed in code from the
thresholds in `backend/app/config.py`, plus an LLM explanation and red flags. Base and bridge
products can be saved as ingredients. If judging fails with "no such column:
settings.daily_protein_min", your database predates Phase 4: delete `backend/meal_planner.db`
(or drop its `settings` table) and re-run `python -m app.seed`.

Import (decisions 0015-0017): tap +, then "Paste a recipe". Paste a blog or
YouTube link, or the recipe text (for Instagram, paste the caption: links aren't read).
Blogs with recipe data (JSON-LD) are read in code; other pages, YouTube (description +
transcript) and pasted text go through Claude, which only copies the amount phrases; code
turns them into numbers. Each line shows its matched ingredient: confirm the "is this right?" ones,
pick or ignore unknown ones (spices you don't track: Ignore), or "Add this food". Every choice
is remembered for next time. Type grams where the conversion had none. Set servings, then
"Does it fit my day?": per-serving macros and cost, whether the rest of the day can still reach your totals
(decision 0021), and, if not, the smallest change to the amounts (each within 50-150 %) that would. Cups, spoons and piece weights are in
`backend/app/config.py` (`DENSITY_G_PER_ML`, `PIECE_GRAMS`); add entries as needed. The import
adds an `ingredient_aliases` table, created on startup: no reset needed.

## Test
```bash
cd backend
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```
Tests cover only the solver, menu rules, product scoring and recipe parsing (CLAUDE.md).
`tests/test_solver.py` checks feasible, infeasible and boundary cases, the objectives and the
candidate generator, using hand-built ingredients (no database needed).
`tests/test_planner.py` plans weeks from the seed foods and dishes and checks limits, variety, eggs,
ratings, locks, swaps, bridges and the product check. `tests/test_menu.py` checks each rule on a
stored week and the shopping list.
`tests/test_products.py` checks the product verdict at every threshold, the protein-chips
example, ingredient-list parsing and the checks on the LLM's flags and explanation.
`tests/test_import.py` checks source detection, JSON-LD reading, amount and servings parsing,
unit conversion, the copied-text check on LLM extraction, matching checks, the verdict and
the tweak solver (inline HTML and a fake API: no network).
`tests/test_insights.py` checks the insights window, missed limits at their boundaries (counted
under menu rules), protein-cost maths and the summary's number check with a fake API call.
`tests/test_recipes.py` checks LLM reply parsing and the quantity rules, recompute and the retry
logic, and the rules for dishes Claude writes, with a fake API call: no network, no API key, no cost. The seed doubles as a
check of the CSV: it validates every row and refuses to load if any is invalid.

PuLP is pinned to `>=3,<4` because 3.x bundles the CBC solver; nothing else to install
(decision 0006).

## Deploy
Frontend on GitHub Pages, backend on Render (free), database on Neon (free), all locked with a
shared token (decisions 0019, 0020). Do the steps in this order. Placeholders: `<user>` = your
GitHub username, `<repo>` = the repository name.

**0. Push the code** to a GitHub repository with `main` as the default branch.

**1. Make the app token** (keep it in your password manager; it goes only into Render and onto
the phone):
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

**2. Database: Neon**
1. Sign up at neon.tech -> New project. Region: AWS Asia Pacific (Singapore), the closest to
   India and the same as Render's Singapore region below. Postgres version: the default.
2. Dashboard -> Connect -> copy the connection string (`postgresql://...neon.tech/neondb?sslmode=require`).
   Turn "Connection pooling" **off** (the direct host, without `-pooler`): one user needs no
   pooler, and psycopg's prepared statements are safest on a direct connection. Paste the URL
   as is: the backend rewrites the scheme for psycopg.
3. Create the tables and load the ingredients from your laptop. The leading space keeps the
   line out of zsh history if `HIST_IGNORE_SPACE` is set; otherwise clear it afterwards:
   ```bash
   cd backend
    DATABASE_URL='<the Neon URL>' .venv/bin/python -m app.seed
   ```
   This writes the limits in `config.py` (1650 kcal, 130 g protein, INR 280 a day) into
   `settings`. To change them, edit the `daily_...` columns of the `settings` row in Neon's SQL editor (Tables -> settings). Recipes, menus and
   aliases from your local SQLite are not copied.

**3. Backend: Render**
1. render.com (sign in with GitHub) -> New -> Web Service -> **Public Git Repository** ->
   `https://github.com/<user>/<repo>`. Render then needs no access to your GitHub account
   (decision 0029). Pushes still deploy (decision 0030): Render -> the service -> Settings ->
   Deploy Hook -> copy, then run `gh secret set RENDER_DEPLOY_HOOK` and paste it at the prompt.
   `.github/workflows/deploy-backend.yml` then calls the hook whenever `backend/` changes on `main`.
2. Settings:
   - Name: e.g. `meal-planner-api`. If the name is taken, Render adds a suffix
     (live: `https://meal-planner-api-j5u8.onrender.com`)
   - Region: Singapore. Branch: `main`. Root Directory: `backend`
   - Runtime: Python 3. Build Command: `pip install .`
   - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Instance type: Free
3. Environment variables:
   | Key | Value |
   |---|---|
   | `PYTHON_VERSION` | `3.12.8` (Render's default Python may be newer than the project expects) |
   | `DATABASE_URL` | the Neon URL |
   | `APP_TOKEN` | the token from step 1 |
   | `CORS_ORIGINS` | `https://<user>.github.io` (origin only: no `/<repo>`, no trailing slash) |
   | `ANTHROPIC_API_KEY` | your key from console.anthropic.com |
4. Advanced -> Health Check Path: `/health`. Create the service and wait for "Live".
5. Check it: `https://<service>.onrender.com/health` shows `{"status":"ok"}`, and
   `https://<service>.onrender.com/ingredients` shows `Missing or wrong app token`. If the
   deploy log says `APP_TOKEN must be set`, the variable is missing.
6. In console.anthropic.com -> Limits, set a monthly spend limit. The in-app rate limit
   (30 AI requests/hour, 150/day) resets whenever Render restarts.

Paste each value bare: no quotes, no `DATABASE_URL=` or `psql` in front. A wrapped Neon URL
fails at start with "Could not parse SQLAlchemy URL".

If the seed on your laptop fails with "failed to resolve host ... neon.tech", your network's
DNS refuses Neon's names. Add `&hostaddr=<IP>` to the URL for that one command (look the IP up
with `nslookup <host> 1.1.1.1`); Render needs no such change.

Keep it awake (decision 0032): the free server stops after 15 idle minutes and takes about 50 s to
start. At uptimerobot.com (free), add an HTTP(s) monitor for `https://<service>.onrender.com/health`
every 5 minutes. Never put the app token in it.

**4. Frontend: GitHub Pages**
1. Repository -> Settings -> Pages -> Build and deployment -> Source: **GitHub Actions**.
2. Settings -> Secrets and variables -> Actions -> **Variables** tab -> New repository variable:
   `VITE_API_URL` = `https://<service>.onrender.com` (no trailing slash). A variable, not a
   secret: it is visible in the built JS either way. Never put the token here.
3. Actions -> "Deploy frontend to GitHub Pages" -> Run workflow (it also runs on every push to
   `main` that changes `frontend/`). The site is `https://<user>.github.io/<repo>/`.
   If the repository is named `<user>.github.io`, change `VITE_BASE` in
   `.github/workflows/deploy-pages.yml` to `/`.

**5. Phone (iPhone, Chrome; needs iOS 16.4+)**
1. Open `https://<user>.github.io/<repo>/` in Chrome. The first load after a while can take
   30-60 s: Render's free service is waking up.
2. The "App token" form appears; paste the token from step 1.
3. Share button (in the address bar) -> Add to Home Screen. Open it from the home screen: it
   runs full screen and asks for the token once more (home-screen apps keep their own storage).

**Later**
- Backend changes: push to `main`; Render redeploys on its own. Frontend changes: the workflow
  redeploys. A new service worker takes over on the next launch.
- Token leaked or changed: set a new `APP_TOKEN` on Render; the app asks for it again.
- Schema changes: there are no migrations yet (0001); a new column means altering Neon by hand
  or dropping the table and re-seeding.
- YouTube transcripts are often blocked from cloud servers (0015): paste the text instead.
- The interactive API docs (`/docs`) need the token, so use them on the local backend.

## Environment variables
| Where | Variable | Default | Purpose |
|---|---|---|---|
| backend/.env | `DATABASE_URL` | SQLite at `backend/meal_planner.db` | Neon `postgresql://...` on deploy (pasted as is) |
| backend/.env | `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API; `https://<user>.github.io` on deploy |
| backend/.env | `APP_TOKEN` | (none: auth off) | Shared secret every request must send as `Authorization: Bearer ...` (decision 0020). Required when `DATABASE_URL` is Postgres; the server won't start without it |
| backend/.env | `ANTHROPIC_API_KEY` | (none) | Dishes for new foods, recipe writing, label photos, product explanations, recipe import, insights summary. Without it, menus are planned from the existing dishes, "Generate recipe", "Read a label photo" and importing pages without recipe data return 503; judging still works without the explanation, and blog imports with JSON-LD still work with exact and remembered matches only |
| frontend/.env.local | `VITE_API_URL` | `http://localhost:8000` | Backend base URL. On Pages: the `VITE_API_URL` repository variable |
| frontend/.env.local | `VITE_BASE` | `/` | Public base path. On Pages the workflow sets `/<repo>/` |
| Render | `PYTHON_VERSION` | Render's default | `3.12.8` |

On deploy, the backend variables are set in Render's dashboard, not in a file. Locally,
leave `APP_TOKEN` empty and the app never asks for a token.

`VITE_*` values are baked into the public JS bundle, so never put secrets in them (the app
token is typed on the phone instead).

## Notes
- Macro and price values in data/ingredients_seed.csv are approximate placeholders for Indian
  staples. Check them against IFCT 2017 or your packet labels, and update prices to what you
  actually pay in Pune.
- The Anthropic API key is separate from a Claude subscription and is billed separately. Get one from
  console.anthropic.com and put it in backend/.env as ANTHROPIC_API_KEY (never commit it).
  Model names and LLM settings are in `backend/app/config.py`; prompt text in
  `backend/app/prompts.py`. One recipe is one Sonnet call (two if the first breaks a rule).
  An import is up to two Haiku calls (extraction, skipped for JSON-LD blogs; matching, skipped
  when every name is known), each with at most one corrective retry.
- YouTube transcripts use `youtube-transcript-api` (no key). YouTube often blocks transcript
  requests from cloud servers, so after deploy this may only work when the backend runs
  locally; the description is still read, and you can always paste the text (decision 0015).
