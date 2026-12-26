# Glossary
- base: staple ingredient that carries protein/carbs/veg (paneer, dal, oats, vegetables)
- bridge: something added to a day only when its meals fall short: whey, a hung curd bowl or a
  packaged product. Not a meal (decision 0022)
- dish book: every dish the planner may pick: name, foods and steps, no grams (decision 0022)
- rating: More, Normal or Less on a dish or a food, or Never ("Never show this dish" / "Never use this food"), which keeps it out until I bring it back
- favourite: a heart on a dish. Only a mark for me; the planner ignores it (decision 0028)
- accent: coral, meaning "chosen, done or do this". Meal and macro colours mean the meal or macro (0028)
- aim / floor: the planner must reach the floor (130 g protein) and tries for the aim (150 g)
- dense base: a protein food with at least 9.5 g protein per 100 kcal (soya, tofu, low-fat paneer)
- serving: a fixed helping I enter for a food; the planner uses whole servings only
- product fit: whether my day can absorb a product, tried on 10 random days
- flavour: oil, spices, aromatics. Small quantities, usually capped
- solver: code that picks gram quantities so a meal meets its limits
- constraint: a hard limit (kcal max, protein min, fibre min, cost max)
- basis: the state a macro value refers to (raw/dry weight, per 100 g; milk per 100 ml)
- amount: grams shown in a kitchen unit ("250 ml", "2 eggs", "1½ tsp"); display only (decision 0027)
- group / band: a list shown as one panel with lines between rows; the lighter panel at the top of Plan
- settings: the single row of my limits: daily kcal cap, daily protein floor, daily budget (INR).
  Its per-meal columns are unused (decision 0021)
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
- gram bounds: min / usual / max raw grams for a food in one dish; per food in `PORTION_GRAMS`,
  else per category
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
- weekly menu: Monday to Saturday, three meals a day; each day's grams are planned together
- menu_history: the table of planned meals (date, meal type, recipe, locked); the current week
  and the history are the same rows (decision 0012)
- daily limits: `daily_protein_min` (floor) and `daily_kcal_max` (cap) in settings; the
  weekly budget is 6 x `daily_budget_inr`
- main protein source: the recipe's protein-category ingredient giving the most protein grams;
  must differ between the same meal type on consecutive days
- 14-day rule: a dish comes back from day d + 14; from d + 7 if a meal has nothing else left
- shortfall: grams of protein a day is below the daily floor after the menu is planned
- scoop: 36 g of whey, at most one a day, free
- prep: what to start the evening before a day: soaking, hanging curd, other overnight steps (decision 0025)
- status: health and 4-week totals for the Settings page, from `GET /status` (decision 0026)
- put: the dish `/menu/swap` should bring back, for Undo: `d<dish id>` or `r<recipe id>`
- lock: keep a planned meal when the week is regenerated
- swap: replace one meal; that day's other dishes may shift grams, other days don't change
- planned dish: a dish with its grams for one day, saved as a recipe; deleted once no week uses it
- shopping step: weekly grams per ingredient are rounded up to this (default 50 g, or a whole serving); cost is
  for the rounded amount
- product judge: scores a packaged product from its label in code: base, bridge or reject
  (decision 0013)
- verdict: base (protein-dense, minimally processed), bridge (processed but cheaply closes the
  protein gap within the serving kcal cap), reject (hits a reject line, or can't work as either)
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
- day fit: an imported serving fits if the day's other meals could still reach my totals at 8 g
  protein per 100 kcal, and it costs at most half the day's budget
- tweak: the smallest relative change to an imported recipe's per-serving grams (each kept
  within 50-150 %) that makes it fit my day
- incomplete verdict: a check where some lines had no ingredient or grams and were left out
- insights: per meal type figures over planned meals in a window (one week, or the 4 weeks
  ending with it), recomputed from recipe items at current prices (decision 0018)
- planned, not eaten: insights read `menu_history`, the menu plan; there is no eating log
- protein source: an ingredient in category `protein`, or any bridge item; everything else
  is "other ingredients" in the protein breakdown
- INR per g protein: cost / protein grams; for one ingredient, price per kg / (protein per
  100 g x 10)
- complete day: a day with all three meals planned; only these get daily kcal, protein and
  budget checks
- missed limit: a complete day over the daily kcal cap or budget, or under the protein floor with
  its bridges counted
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
- food colour: the colour of a main protein on every screen; set by name in `foods.js` (decision 0023)
- top up: the app's word for a bridge: whey, hung curd or a packaged product added to a day
- shop amount: grams rounded up to 50 g or a whole serving; the weekly budget counts these (decision 0024)
- keep: the app's word for a locked meal: replanning leaves it alone
