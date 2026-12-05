# Glossary
- base: staple ingredient that carries protein/carbs/veg (paneer, dal, oats, vegetables)
- bridge: packaged or supplemental item that closes a nutrition gap (protein chips, whey)
- flavour: oil, spices, aromatics. Small quantities, usually capped
- solver: code that picks gram quantities so a meal meets its limits
- constraint: a hard limit (kcal max, protein min, fibre min, cost max)
- basis: the state a macro value refers to (raw/dry weight, per 100 g)
- settings: the single row of my limits: kcal cap and protein floor per meal type, daily budget (INR)
- seed: loading data/ingredients_seed.csv into the DB; upserts by name, safe to re-run
- meal tags: which meals an ingredient may appear in (breakfast, lunch, dinner, snack)
- kcal warning: shown when stated kcal is more than 15% away from 4P + 4C + 9F (Atwater
  estimate). Never blocks saving (decision 0004)
- Atwater factors: kcal per gram: protein 4, carbs 4, fat 9
- protein per 100 kcal: grams of protein in 100 kcal of the ingredient; higher = more protein-dense
- cost per 10 g protein: INR to get 10 g protein from the ingredient alone (= price per kg / protein per 100 g)
- import: upload a CSV with the seed columns; upserts by name; all rows valid or nothing saved
- category: what kind of food an ingredient is: protein, carb, vegetable, fat, other. The
  generator samples by it (decision 0007). Different from role (how it's used)
- objective: what the solver optimises among solutions that meet every limit: volume (most
  grams, default), cost (cheapest), protein (most protein) (decision 0005)
- candidate: one feasible meal from the generator: ingredients with exact grams, totals, cost
- combo: the set of non-fat ingredient ids in a meal; used to skip repeats and `exclude` lists
- exclude: combos not to suggest again (recent history); fat ids in them are ignored
- gram bounds: min/max raw grams for an ingredient in a meal; defaults per category in config
- infeasible: no gram choice meets every limit within the bounds
- elastic re-solve / slack: after an infeasible solve, limits get a "slack" amount they may be
  missed by; minimising slack gives the closest fit and how far off each limit is
- integer program (MILP): optimisation where variables are whole numbers (here: grams)
- CBC: the open-source solver PuLP runs; bundled with PuLP 3.x
- recipe: a saved candidate: meal type, 1 serving, ingredients with raw/dry grams, an
  LLM-written name, steps and prep time, and totals/cost computed in code at save time
- draft: a recipe the LLM has written but that isn't saved yet (Solver page, "Generate recipe")
- item echo: the LLM repeats every ingredient with its grams; code checks it matches the input
  exactly, which is how "the LLM must not change quantities" is enforced (decision 0009)
- stray grams: a gram amount in a step that isn't one of the recipe's grams; rejected
- recompute: totals and cost recalculated from current ingredient values in the database;
  a candidate whose shown totals differ is stale ("solve again")
- corrective retry: after a rule break, the model gets its reply back with the exact errors and
  one more try; then the request fails (decision 0010)
- structured outputs: API feature that forces the reply to match a JSON schema
- effort: API setting for how much the model reasons; recipes use `low`
- snapshot totals: totals stored with a recipe when saved; not updated if ingredients change
- weekly menu: 7 days x 4 meals of saved recipes, planned by one integer program under my
  rules (decision 0011)
- menu_history: the table of planned meals (date, meal type, recipe, locked); the current week
  and the history are the same rows (decision 0012)
- daily limits: `daily_protein_min` (floor) and `daily_kcal_max` (cap) in settings; the
  weekly budget is 7 x `daily_budget_inr`
- main protein source: the recipe's protein-category ingredient giving the most protein grams;
  must differ between the same meal type on consecutive days
- 14-day rule: a recipe used on day d may be used again from day d + 14
- shortfall: grams of protein a day is below the daily floor after the menu is planned
- bridge suggestion: grams of a bridge item (e.g. whey) that close a day's shortfall, rounded
  up to 5 g, within the day's kcal cap and the week's remaining budget
- lock: keep a planned meal when the week is regenerated
- swap: replace one meal, keeping every other meal of the week and every rule
- pool top-up: when a meal type has too few usable recipes, the solver generates meals and
  saves them as recipes with no steps ("no steps yet")
- shopping step: weekly grams per ingredient are rounded up to this (default 50 g); cost is
  for the rounded amount
- product judge: scores a packaged product from its label in code: base, bridge or reject
  (decision 0013)
- verdict: base (protein-dense, minimally processed), bridge (processed but cheaply closes the
  protein gap within the snack kcal cap), reject (hits a reject line, or can't work as either)
- reject line / base line: per-100 g cutoffs in config.py; a value exactly on a line passes
- processing markers: words in the ingredient list (maltodextrin, palm oil, INS 621...) that
  mean "not minimally processed"; matched in code, case-insensitive, whole words
- ingredient count: top-level items in the ingredient list; bracketed sub-ingredients count
  as one ("spices (salt, chilli)")
- gap: what a bridge closes; always the daily protein floor, stated per serving
- red flags: ingredient-list concerns the LLM points out; each term must appear in the list.
  Shown only, never change the verdict
- label read: the vision model copies the per 100 g column off a photo; unreadable = empty;
  I confirm every value before judging. Salt is converted to sodium in code (x 400)
- recipe import: turning a blog page, YouTube video or pasted caption into ingredient lines
  matched to my database, with grams, then a per-serving verdict (decisions 0015-0017)
- JSON-LD: structured data many blogs embed in a `<script type="application/ld+json">`; its
  schema.org `Recipe` has `recipeIngredient` lines and `recipeYield` (servings)
- amount text: the amount exactly as written in the source ("1½ cups"); the LLM copies it,
  code parses it into quantity + unit, and a check proves it's really in the source
- alias: a remembered match from an imported phrase ("jeera", "arhar dal") to one of my
  ingredients, or to "ignore"; stored in `ingredient_aliases` (decision 0016)
- confirm?: a low-confidence LLM match; becomes an alias once I confirm or pick another
- density: grams per ml for converting cups and spoons; per ingredient in config, with a
  per-category fallback that adds a warning
- piece weight: grams per counted item (an onion, a garlic clove, an inch of ginger); no
  entry means I type the grams
- meal budget: a meal's share of the daily budget, by its share of the daily kcal caps
- tweak: the smallest relative change to an imported recipe's per-serving grams (each kept
  within 50-150 %) that fits a meal's kcal cap, protein floor and budget
- incomplete verdict: a check where some lines had no ingredient or grams and were left out
- insights: per meal type figures over planned meals in a window (one week, or the 4 weeks
  ending with it), recomputed from recipe items at current prices (decision 0018)
- planned, not eaten: insights read `menu_history`, the menu plan; there is no eating log
- protein source: an ingredient in category `protein`, or any bridge item; everything else
  is "other ingredients" in the protein breakdown
- INR per g protein: cost / protein grams; for one ingredient, price per kg / (protein per
  100 g x 10)
- complete day: a day with all four meals planned; only these get daily kcal, protein and
  budget checks
- missed limit: a meal over its kcal cap or under its protein floor, or a complete day over
  the daily kcal cap or budget or under the daily protein floor, against current settings
- insights summary: optional LLM paragraph; every number in it must appear in the facts it
  was given, or it is refused
- app token: the shared secret (`APP_TOKEN` on the backend) the frontend sends as
  `Authorization: Bearer ...` on every request; typed once per device, kept in localStorage
  (decision 0020)
- rate limit: at most 30 LLM requests per hour and 150 per day across the app; beyond that 429
  with `Retry-After`. A cost cap, reset when the backend restarts
- CORS origin: the scheme + host allowed to call the API from a browser
  (`https://<user>.github.io`, no path). Stops other web pages, not curl: the token does that
- PWA: the frontend as an installable home-screen app: a web manifest (name, icons,
  `standalone` display) plus a service worker (decision 0019)
- service worker (`sw.js`): browser-side script that caches the app shell; never caches API
  calls
- cold start: the 30-60 s wait on the first request after Render's free service went to sleep
- Neon: hosted Postgres the deployed backend uses via `DATABASE_URL`
