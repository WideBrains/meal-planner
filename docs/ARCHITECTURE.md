# Architecture

Status: Phase 8 built (deploy). Update after every structural change.

Deployed (decision 0019, 0020):

```mermaid
flowchart LR
  GH[GitHub repo, push to main] -->|Actions: deploy-pages.yml, VITE_BASE + VITE_API_URL| Pages[GitHub Pages: static files, manifest, sw.js]
  Phone[iPhone, Chrome, home-screen app] -->|HTML/JS/icons, cached by sw.js| Pages
  Phone -->|fetch + Authorization: Bearer token from localStorage| Render[Render free web service: uvicorn app.main]
  Render -->|CORS: only the Pages origin| Phone
  Render --> Mid[_require_token middleware, _llm_rate_limit on LLM routes]
  Mid --> Routes[FastAPI routes]
  Routes -->|DATABASE_URL, postgresql+psycopg, pre-ping| Neon[(Neon Postgres)]
  Routes -->|ANTHROPIC_API_KEY| Claude[Anthropic API]
  Laptop[Laptop: python -m app.seed with DATABASE_URL] --> Neon
```

App data flow:

```mermaid
flowchart LR
  Phone[iPhone home-screen app] --> FE[React + Vite, HashRouter]
  FE -->|fetch, VITE_API_URL| API[FastAPI backend/app/main.py]
  API --> DB[(SQLite local / Postgres deployed)]
  FE -->|POST/PUT/DELETE /ingredients| API
  FE -->|CSV text, POST /ingredients/import| API
  API --> Val[validation.py: rules, kcal warning, computed columns]
  CSV[data/ingredients_seed.csv] -->|python -m app.seed| Val
  Val --> DB
  FE -->|POST /solve| API
  API -->|ingredients + settings limits| Solver[solver.py: generate_candidates -> solve]
  Solver -->|integer program| CBC[PuLP + bundled CBC]
  Solver -->|grams, totals, cost, unmet limits| API
  FE -->|POST /recipes/draft: ids, grams, totals| API
  API -->|recompute + limit check| Rec[recipes.py: verify_candidate, checks]
  Rec -->|solver.evaluate| Solver
  API -->|portions| LLMmod[llm.py + prompts.py]
  LLMmod -->|structured output request| Claude[Anthropic API, claude-sonnet-5-5]
  Claude -->|JSON name, steps, prep, item echo| LLMmod
  LLMmod -->|parse + item/gram checks, 1 corrective retry| Rec
  FE -->|POST /recipes: draft| API
  API -->|recipes + recipe_items| DB
  FE -->|/menu generate, lock, swap; /menu/shopping| API
  API -->|pool too small: generate_candidates, save steps-less recipes| Solver
  API -->|recipes, history +-13 days, locks, settings| Menu[menu.py: plan_week MILP, check_menu]
  Menu -->|integer program| CBC
  Menu -->|slot -> recipe| API
  API -->|menu_history rows| DB
  API -->|day totals, shortfalls| Bridge[menu.py: bridge_suggestions, shopping_list]
  FE -->|label photo, base64 JPEG| API
  API -->|read_label| LLMmod
  LLMmod -->|image, claude-sonnet-5-5| Claude
  FE -->|confirmed label values, POST /products/judge| API
  API -->|label + snack kcal cap| Judge[products.py: judge, metrics, ingredient_count]
  Judge -->|verdict, reasons, gap| API
  API -->|verdict + ingredient text: explain_product| LLMmod
  LLMmod -->|claude-haiku-5-5: red flags, explanation; checked by products.py| API
  FE -->|POST /products/save| API
  API -->|re-judge, role = verdict| DB
  FE -->|URL or pasted text, POST /import/extract| API
  API -->|blog / YouTube| Web[httpx: page, watch page; youtube-transcript-api]
  API -->|HTML, JSON-LD Recipe, amounts| Imp[importer.py: parse_page, find_recipe, parse_line, to_grams]
  API -->|no JSON-LD: page text, transcript, caption| LLMmod
  LLMmod -->|claude-haiku-5-5: names + copied amount text, checked against the source| Imp
  API -->|unknown names| LLMmod
  LLMmod -->|claude-haiku-5-5: ingredient id + confidence, ids checked| API
  API -->|exact name, ingredient_aliases, save high matches| DB
  FE -->|confirm / ignore, POST /import/alias| API
  FE -->|lines + servings + meal type, POST /import/check| API
  API -->|grams, settings| Imp
  Imp -->|whole-recipe totals: solver.evaluate, then tweak| Solver
  FE -->|GET /insights?start&weeks| API
  API -->|menu_history in window, recipe items, ingredients, settings| Ins[insights.py: build_insights, missed_limits]
  Ins -->|daily protein misses: bridge_suggestions| Bridge
  FE -->|POST /insights/summary| API
  API -->|recomputed facts JSON: summarize_insights| LLMmod
  LLMmod -->|claude-haiku-5-5: summary; every number checked against the facts| Ins
```

## Built
- `backend/app/config.py`: the one config file (env vars, seed path, placeholder limits,
  allowed roles/meal tags/categories, kcal-warning tolerance and Atwater factors, solver
  defaults: per-category gram bounds, N, max attempts, cost tie-break).
- `backend/app/db.py`: engine/session from `DATABASE_URL`; `create_all` on startup (decision 0001).
- `backend/app/models.py`: `Ingredient` (columns = seed CSV, per 100 g raw/dry, decision 0003;
  `category` = protein/carb/vegetable/fat/other, decision 0007),
  `Settings` (single row: kcal cap + protein floor per meal, daily budget), `Recipe` (name,
  meal type, servings = 1, steps JSON, prep minutes, totals/cost snapshot) and `RecipeItem`
  (recipe id, ingredient id, grams) (decision 0008).
- `backend/app/validation.py` (Phase 1, decision 0004): `IngredientIn` (hard rules: role, meal
  tags, non-negative numbers), `IngredientOut` (stored values + `protein_per_100kcal`,
  `cost_per_10g_protein`, `warnings`), `kcal_warnings`, `parse_csv` (validates every row).
- `backend/app/main.py`: `GET /health`; `GET/POST /ingredients`, `PUT/DELETE /ingredients/{id}`
  (409 on duplicate name, 404 on unknown id); `POST /ingredients/import` (raw CSV text body,
  all-or-nothing, upsert by name). CORS from `CORS_ORIGINS`.
- `backend/app/solver.py` (Phase 2, decisions 0005, 0006): `solve` (integer grams within each
  ingredient's min/max meeting kcal_max, protein_min, optional fibre_min / carbs_max; objective
  volume (default), cost or protein; if infeasible, an elastic re-solve gives the closest fit
  and which limits it misses by how much). Totals and cost are recomputed in Python from the
  grams. `generate_candidates` samples 1 protein + 1 carb + 2 vegetables + optional fat from
  base ingredients tagged for the meal (fat may be a flavour like oil), skips combos in
  `exclude` (fat ignored), solves each, keeps feasible ones, counts why others failed.
- `backend/app/main.py` also: `POST /solve` (limits default to the settings row for the meal
  type; ingredient gram bounds from `CATEGORY_GRAMS`; 422 if a pool is empty).
- `backend/app/config.py` also holds the LLM settings: `MODEL_EXTRACTION` (claude-haiku-5-5),
  `MODEL_IDEATION` (claude-sonnet-5-5), `RECIPE_EFFORT`, `RECIPE_MAX_TOKENS`, `LLM_TIMEOUT_S`,
  `LLM_FIX_RETRIES`, and the recipe bounds and totals tolerance.
- `backend/app/prompts.py` (Phase 3, decision 0009): all prompt text, every instruction
  commented: `RECIPE_SYSTEM`, `recipe_user_prompt`, `recipe_fix_prompt`.
- `backend/app/llm.py` (decisions 0009, 0010): the only module calling the Anthropic API.
  `write_recipe` sends a structured-output request (JSON schema), parses and checks the reply,
  allows one corrective retry; raises `LLMUnavailable` (503) or `LLMFailed` (502).
- `backend/app/recipes.py`: pure functions and API models: `RecipeText` (what the LLM may
  return), `parse_recipe_reply`, `check_recipe_text` (item echo must match exactly),
  `step_gram_errors`, `recompute` (via `solver.evaluate`), `verify_candidate` (totals must
  match the DB, limits from current settings).
- `backend/app/main.py` also: `POST /recipes/draft`, `POST /recipes`, `GET /recipes`
  (`?meal_type=`), `GET /recipes/{id}`; deleting an ingredient used by a recipe is 409.
- `backend/app/seed.py`: `upsert_ingredients` (shared with the import endpoint) and the seed
  script, which validates the CSV with `parse_csv`; creates the settings row if missing.
- `frontend/src`: `main.jsx` (HashRouter, decision 0002), `App.jsx` (mobile shell: top bar,
  content, bottom nav: Home, Ingredients), `api.js` (`apiGet`, `apiSend`, readable API errors),
  `pages/Home.jsx` (ingredient count), `pages/Ingredients.jsx` (search, role/tag chips,
  computed columns, ⚠ on warned rows, CSV import), `pages/IngredientForm.jsx` (add/edit/delete;
  shows the warning after saving and stays open; category select), `pages/Solver.jsx` (meal
  type, objective, N, optional limit overrides; candidate cards; "Show others" sends shown
  combos as `exclude`; each card has "Generate recipe" → draft → Save),
  `pages/Recipes.jsx` (library, meal-type chips), `pages/RecipeDetail.jsx` (detail; exports
  `RecipeView`, also used for drafts). Bottom nav: Home, Ingredients, Solver, Recipes.
- `backend/app/menu.py` (Phase 4, decisions 0011, 0012): pure functions. `main_protein`
  (protein-category ingredient giving the most protein grams), `plan_week` (one MILP for 28
  slots: no repeats within 14 days incl. history, protein rotation per meal type, daily kcal
  cap, weekly budget, elastic daily protein floor, room for the bridge item; locks and swap
  bans; infeasible → `MenuInfeasible` naming the blocking rule), `check_menu` (re-checks every
  hard rule in plain Python), `day_totals`, `pick_bridge`, `bridge_suggestions` (grams rounded
  up, within kcal and remaining budget, cheapest per g protein), `shopping_list` (sum, round up
  to a step, cost of the rounded amount).
- `backend/app/models.py` also: `Settings.daily_protein_min`, `daily_kcal_max`; `MenuHistory`
  (date, meal_type, recipe_id, locked; unique per date + meal type).
- `backend/app/main.py` also: `GET /menu?start=`, `POST /menu/generate`, `POST /menu/lock`,
  `POST /menu/swap`, `GET /menu/shopping?start=`; `_top_up_pool` generates and saves solver
  meals (no LLM, no steps) when a meal type has fewer than `MENU_MIN_POOL` usable recipes or
  one main protein. `_solver_ingredients` / `_get_settings` shared with `POST /solve`.
- `frontend/src/pages/Menu.jsx` (week picker, 7 day cards, lock 🔒 / swap ⇄ per meal, daily
  totals, short-protein line with the bridge suggestion, week cost vs budget) and
  `pages/Shopping.jsx` (rounded grams, cost per item, total vs budget). Menu tab in the nav;
  RecipeDetail says "No steps yet" for generated meals.
- `backend/app/products.py` (Phase 5, decisions 0013, 0014): pure functions. `LabelIn`
  (confirmed label values per 100 g plus serving, pack, price, ingredient text; rejects
  impossible combos), `metrics` (protein per 100 kcal, price per kg, cost per 10 g protein,
  ingredient count, processing markers, per-serving kcal/protein/cost), `judge` (reject lines,
  then base lines, then the bridge serving test; the gap is the protein floor),
  `ingredient_notes` (summary stored in `notes`), `LabelRead` + `label_from_read` (photo values,
  salt -> sodium in code), `ProductNotes` + `check_product_notes` (flag terms must be in the
  ingredient text; no digits in the explanation).
- `backend/app/llm.py` also: `read_label` (Sonnet, image, structured output, nullable fields)
  and `explain_product` (Haiku, red flags + explanation, one corrective retry); `_call` now
  takes model, prompt, schema, max tokens and effort. Prompts in `prompts.py`
  (`LABEL_SYSTEM`, `PRODUCT_SYSTEM`, `product_user_prompt`, `product_fix_prompt`).
- `backend/app/main.py` also: `POST /products/read-label` (nothing saved), `POST
  /products/judge` (verdict in code; LLM failure -> `notes_error`, not an HTTP error),
  `POST /products/save` (re-judged with current settings; reject -> 422; duplicate -> 409).
- `frontend/src/pages/Judge.jsx`: photo button (canvas shrink to 1568 px JPEG), confirm form,
  verdict card (gap, reasons, metrics, explanation, red flags), category + meal tags, save.
  Judge tab in the bottom nav.
- `backend/app/importer.py` (Phase 6, decisions 0015, 0016, 0017): `detect_source` (blog,
  YouTube, text; Instagram links refused), `youtube_id`, `parse_page` (stdlib HTMLParser:
  JSON-LD blocks, first `<title>`, visible text), `find_recipe` (first schema.org Recipe in any
  nesting), `recipe_from_jsonld`, `parse_amount` / `parse_line` (fractions, number words,
  ranges, units; mass > ml > cups > counts), `parse_servings`, `to_grams` (config tables:
  `UNIT_ML`, `DENSITY_G_PER_ML` + category fallback, `PIECE_GRAMS`, `SIZE_FACTOR`, `PINCH_G`),
  `basis_warnings`, `ExtractedRecipe` + `check_extraction` (copied phrases must be in the
  source), `MatchReply` + `check_matches`, `meal_budget`, `per_serving`, `meal_fit`; network
  helpers `fetch_html`, `youtube_details`, `youtube_transcript`.
- `backend/app/solver.py` also: `tweak` (min sum |g - g0| / g0 within 50-150 % of each amount,
  kcal cap, protein floor, cost cap; elastic closest fit when infeasible).
- `backend/app/llm.py` also: `extract_recipe` and `match_ingredients` (Haiku, structured
  output, shared `_ask` loop with one corrective retry). Prompts `EXTRACT_SYSTEM`,
  `MATCH_SYSTEM` in `prompts.py`.
- `backend/app/models.py` also: `IngredientAlias` (phrase unique -> ingredient id, null =
  ignore). Deleting an ingredient deletes its aliases.
- `backend/app/main.py` also: `POST /import/extract` (`_read_source` -> lines, `_match_names`
  -> statuses, `to_grams`), `POST /import/alias`, `POST /import/check` (lines -> grams,
  whole-recipe totals via `solver.evaluate`, per serving, `meal_fit` x 4, `tweak`).
- `frontend/src/pages/Import.jsx`: paste box, line cards (ingredient select, grams override,
  confirm / ignore / add), servings, meal-type chips, verdict card with tweaks; state in
  sessionStorage. Reached from the Recipes page ("Import from link"), not a nav tab.
- `backend/app/insights.py` (Phase 7, decision 0018): pure functions. `window` (the week, or
  the 4 weeks ending with it), `meal_values` (each planned meal recomputed from recipe items x
  current ingredients), `ingredient_usage`, `protein_sources` (protein, share, cost and INR per
  g protein per source; the rest as "Other ingredients"), `cheapest_protein` (base/bridge
  protein sources tagged for the meal), `missed_limits` (per-meal caps/floors; daily kcal,
  protein and budget on complete days; bridge note from `menu.bridge_suggestions`),
  `build_insights`; `summary_facts`, `SummaryReply`, `check_summary` (every number in the
  summary must be a number in the prompt).
- `backend/app/llm.py` also: `summarize_insights` (Haiku, structured output, `_ask` with one
  corrective retry). Prompt `INSIGHTS_SYSTEM` in `prompts.py`.
- `backend/app/main.py` also: `GET /insights?start=&weeks=1|4`, `POST /insights/summary`
  (recomputes; LLM failure -> `error`, not an HTTP error; 422 when nothing is planned).
- `frontend/src/pages/Insights.jsx`: week picker, This week / 4 weeks chips, summary button,
  one card per meal type (averages, most used, protein by source, cheapest protein), missed
  limits by day. Reached from the Menu page ("Insights"), not a nav tab.
- `backend/tests/test_insights.py`: window, missed limits at their boundaries, complete-day
  rule, bridge note, protein maths, category rule, empty window, the summary number check and
  retry handling with a fake API call.
- `backend/tests/test_import.py`: source detection, JSON-LD shapes, amount/servings parsing,
  conversion, the copied-text and matching checks, retry handling, verdict, tweaks.
- `backend/tests/test_products.py`: every verdict line at its boundary, the protein-chips
  example, ingredient-list parsing, label pre-fill, flag/explanation checks, retry handling.
- `backend/tests/test_menu.py`: every menu rule, history edges, lock/swap, infeasible
  diagnosis, bridge maths and room, shopping rounding.
- `backend/tests/test_solver.py`: feasible, infeasible, boundary, objective and generator tests.
- `backend/tests/test_recipes.py`: reply parsing, item/gram checks, recompute, verification and
  retry handling with a fake API call (no network, no DB).

- Phase 8 (decisions 0019, 0020): `config.py` adds `APP_TOKEN`, `LLM_RATE_PER_HOUR`,
  `LLM_RATE_PER_DAY` and rewrites `postgres(ql)://` URLs to `postgresql+psycopg://`; `db.py`
  uses `pool_pre_ping`. `main.py`: `_require_token` middleware (all routes but `/health` and
  preflight; inside CORS so 401s carry CORS headers), CORS limited to the listed origins,
  methods and two headers, `_llm_rate_limit` dependency on `/recipes/draft`,
  `/products/read-label`, `/products/judge`, `/import/extract`, `/insights/summary`; startup
  refuses a non-SQLite DB without `APP_TOKEN`.
- `frontend/src/api.js`: sends the token from localStorage; a 401 clears it and fires
  `app-token-needed`; `App.jsx` then shows the token form (reload after saving).
- `frontend/public`: `manifest.webmanifest` (standalone, relative scope), icons (192, 512,
  180 apple-touch), `sw.js` (network-first pages, cache-first same-origin files, API never
  cached). `main.jsx` registers it in production builds under `BASE_URL`.
- `.github/workflows/deploy-pages.yml`: the only CI; builds `frontend` and deploys to Pages.

## Data flow
0. Every request (deployed): phone -> `Authorization: Bearer <token>` -> CORS ->
   `_require_token` (401 -> token form) -> LLM routes: `_llm_rate_limit` (429) -> route.
1. Seed: CSV -> `seed.py` -> `ingredients` + `settings` tables.
2. Read: phone -> `apiGet('/ingredients')` -> FastAPI -> DB -> `to_out` adds computed columns
   and warnings -> JSON -> the page filters on the phone.
3. Write: form -> `apiSend` JSON -> `IngredientIn` (422 on bad input) -> DB -> `to_out` ->
   the form shows any warning (saving is never blocked by it).
4. Import: file picked on the phone -> its text -> `POST /ingredients/import` -> `parse_csv`
   (any bad row = 422, nothing saved) -> `upsert_ingredients` -> counts + warnings.
5. Solve: Solver page -> `POST /solve {meal_type, n, objective, overrides, exclude}` -> limits
   from settings (overrides win) -> DB ingredients -> `generate_candidates` -> per sample
   `solve` (CBC) -> `GenerateResult {limits, candidates, tried, rejected}` -> cards.
6. Draft: card -> `POST /recipes/draft {meal_type, items: [{id, grams}], totals}` ->
   `verify_candidate` (recompute from DB; 422 if totals differ or a current limit is missed) ->
   `write_recipe` (Claude, structured output) -> `parse_recipe_reply` + `check_recipe_text`
   (one corrective retry) -> draft with code-computed portions and totals.
7. Save: draft -> `POST /recipes` (same checks again + step grams) -> `recipes` +
   `recipe_items` -> detail page. Library: `GET /recipes`, `GET /recipes/{id}`.
8. Menu: Menu page -> `POST /menu/generate {start}` -> history rows within 13 days either side
   of the week -> `_top_up_pool` (solver meals saved as recipes if a meal type is short) ->
   locked rows of the week become locks -> `plan_week` (CBC) -> `check_menu` -> week rows
   updated in place / inserted in `menu_history` -> `_menu_out`: day totals, shortfalls and
   bridge suggestions recomputed in code on every read.
9. Lock / swap: `POST /menu/lock` flips `locked`; `POST /menu/swap` re-plans with every other
   slot locked and the current recipe banned from that slot, then updates that one row.
10. Shopping: `GET /menu/shopping?start=` -> recipe items of the week's slots + bridge grams ->
   `shopping_list` (sum, round up to `SHOPPING_ROUND_G`) -> total vs 7 x daily budget.
11. Label photo: Judge page -> canvas shrink -> `POST /products/read-label` -> `read_label`
   (Sonnet) -> `LabelRead` -> `label_from_read` -> form pre-filled; nothing scored yet.
12. Judge: confirmed form -> `POST /products/judge` -> `LabelIn` (422 on impossible values) ->
   `judge` with the settings' snack kcal cap -> `explain_product` (Haiku) ->
   `check_product_notes` (one corrective retry) -> verdict card; explanation optional.
13. Save: `POST /products/save {label, category, meal_tags}` -> `judge` again -> reject = 422
   -> `IngredientIn` (role = verdict, price per kg from price and pack) -> `ingredients`.
   A saved bridge item joins the menu's bridge pool; a base item tagged for a meal joins the
   solver's pool.
14. Import: Import page -> `POST /import/extract {source}` -> `detect_source`. Blog:
   `fetch_html` -> `parse_page` -> `find_recipe` -> `recipeIngredient` lines -> `parse_line`;
   no Recipe -> page text to `extract_recipe`. YouTube: description + transcript ->
   `extract_recipe`. Text: `extract_recipe`. Extraction replies pass `check_extraction` (one
   corrective retry), then `parse_amount` on the copied phrases. Names -> exact ingredient name
   / `ingredient_aliases` / `match_ingredients` (high saved as alias, low = "confirm?") ->
   `to_grams` -> lines. Nothing about the recipe is saved.
15. Confirm / ignore: `POST /import/alias {phrase, ingredient_id | null}` -> `ingredient_aliases`.
16. Check: `POST /import/check {meal_type, servings, lines}` -> grams (typed, else `to_grams`)
   summed per ingredient -> `evaluate` (whole recipe) -> `per_serving` -> `meal_fit` for each
   meal type (budget = kcal share of daily budget) -> `tweak` for the chosen meal if it misses.
17. Insights: Insights page -> `GET /insights?start=&weeks=` -> `menu_history` rows in the
   window + their `recipe_items` + all ingredients + settings -> `build_insights` (every meal
   recomputed at current prices, checked against current limits) -> per meal type cards and
   missed days. Nothing stored.
18. Summary: `POST /insights/summary {start, weeks}` -> same computation -> `summary_facts` ->
   `summarize_insights` (Haiku) -> `check_summary` (one corrective retry) -> text or `error`.

## Components (planned)
None. Next candidates: Alembic migrations (0001, 0019), copying local data to Neon.

## Rule: where LLMs are allowed
Reading messy text, matching names, writing names/steps/explanations. Never final numbers.
