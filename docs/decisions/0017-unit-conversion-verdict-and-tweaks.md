# 0017: Unit conversion, the per-serving verdict and solver tweaks for imported recipes

Date: 2026-12-05
Status: accepted (the per-meal verdict is now a whole-day verdict, 0021)

## Context
Imported amounts come as grams, ml, tsp, tbsp, cups, pieces ("2 onions"), cloves, inches,
pinches and ranges ("1-2"). My database is per 100 g raw/dry (0003). The verdict compares
one serving against a meal's kcal cap, protein floor and budget; my settings only have a
daily budget. If it doesn't fit, the solver should suggest how to change the amounts.

## Options considered
**Where conversion data lives**
1. **Tables in `config.py`**: ml per volume unit, density (g/ml) per ingredient name with a
   per-category fallback, grams per piece/clove/inch/scoop per ingredient name, size factors
   (small/medium/large), grams per pinch. Pros: no schema change; every value has a comment;
   easy to extend. Cons: keyed by ingredient name, so renaming an ingredient drops its entry
   (falls back to the category density, with a warning).
2. `grams_per_cup` / `grams_per_piece` columns on `Ingredient`. Pros: editable on the form.
   Cons: schema change without migrations, and the seed CSV format changes.

**Rules in conversion**: ranges use the midpoint; a volume amount with no density entry
uses the category density and says so; a piece without a piece weight is left for me to
type (no guess); "cooked/boiled/soaked" lines warn that the database is raw/dry; mass units
in brackets win over cups ("1 cup (200 g) paneer" -> 200 g).

**Per-meal budget**
1. **Daily budget split by each meal's share of the daily kcal caps**
   (lunch = budget x 650 / 1950). Pros: a snack gets less money than lunch, as in reality.
2. An even quarter each. Cons: a snack's budget equal to lunch's.

**Tweaks**
1. **New `solver.tweak`**: integer grams per ingredient within 50-150 % of the recipe's
   per-serving amount, minimising the total *relative* change sum(|g - g0| / g0), subject to
   the kcal cap, protein floor and the meal budget. Infeasible: an elastic re-solve shows
   the closest fit and what it misses. Pros: the result reads as "a bit less rice, a bit
   more paneer", the same dish. Cons: one more small model in solver.py.
2. Reuse `solve` with those bounds and the volume objective. Cons: it pushes every
   ingredient to a bound, which doesn't read as a tweak.

## Decision
Option 1 in each group. Servings come from JSON-LD `recipeYield` or copied text, else 1 with a
warning; I can edit it. Per-serving grams = recipe grams / servings. The verdict is shown for
all four meal types; tweaks are computed for the meal type I pick, only when it doesn't fit.
Lines without grams (unknown, unconverted) are left out and listed, marking the verdict
incomplete.

## Why
Small, visible tables keep every number in code and correctable; relative change keeps a tweak
recognisable.

## Trade-offs
Densities and piece weights are averages: a "medium onion" varies by 30 %. Revisit with
per-ingredient columns if I start editing the table often. Tweaks only rescale ingredients
already in the recipe; adding a bridge item is not attempted.
