# 0008: Recipe storage (recipes + recipe_items tables)

Date: 2026-12-05
Status: accepted

## Context
Phase 3 saves a solver candidate as a recipe: meal type, servings, each ingredient with
grams, an LLM-written name and steps, prep time, totals and cost. Phase 4 (weekly menu,
shopping list) will read the ingredients and grams back, and an ingredient that a saved
recipe uses must not be silently deleted. There are still no migrations (decision 0001).

## Options considered
1. **`recipe_items` table** (recipe_id, ingredient_id, grams). Pros: plain rows that the
   shopping list can sum with one query; an ingredient-delete guard is a one-line existence
   check. Cons: a second table and a join on read.
2. **JSON column on `recipes`** with `[{id, name, grams}]`. Pros: one table, one read.
   Cons: no way to ask "which recipes use paneer?" without loading and parsing every recipe;
   no delete guard; Phase 4 would parse JSON to build the shopping list.

Totals: **stored snapshot** (kcal, macros, grams, cost at save time) vs **always recomputed**
from current ingredient values. Snapshot pros: the library shows what was checked against
my limits when I saved it; a list page needs no join. Cons: goes stale if I later edit an
ingredient's macros or price.

Steps: JSON list in a column vs a `recipe_steps` table. Steps are only ever read and
written as a whole, in order, so a table adds nothing.

## Decision
Option 1, with totals stored as a snapshot and steps as a JSON column. `servings` is stored
and is always 1 for solver recipes: the solver's grams are one portion, so grams and totals
are per serving. Deleting an ingredient used by any recipe returns 409.
`recipes` was a stub (no rows); its columns changed, so the old table is dropped and
recreated (delete `backend/meal_planner.db` and re-seed, or drop just `recipes`).

## Why
Phase 4 needs to query ingredients by recipe, and the delete guard needs a real reference;
both are natural with rows and awkward with JSON.

## Trade-offs
Snapshot totals can go stale after ingredient edits. Revisit if that bites: recompute on read
and show a "changed since saved" marker. Servings > 1 (batch cooking) would need scaling
rules; not built.
