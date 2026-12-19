# 0012: menu_history table, daily limits in settings, auto-generated recipes without steps

Date: 2026-12-05
Status: accepted (storage stands; pool top-up and the bridge choice replaced by 0021,
then 0022; bridges are now stored as rows)

## Context
The menu needs a current week, lock flags and a history for the 14-day no-repeat rule.
The rules need a daily protein floor and daily kcal cap; settings only had per-meal limits.
When the library is too small, the solver must create new meals.

## Options considered
**Menu storage**
1. **One `menu_history` table** (date, meal_type, recipe_id, locked), unique per
   (date, meal_type). The current week is just its newest dates. Pros: one table; the
   no-repeat check and the menu page read the same rows. Cons: regenerating a week overwrites
   its unlocked rows, so a discarded draft week leaves no trace.
2. **`menus` + `menu_slots` + separate history.** Pros: keeps every generated version.
   Cons: three tables and copying between them for one person's weekly plan.

**Daily limits**
1. **New columns** `daily_protein_min`, `daily_kcal_max`. Pros: the daily floor can sit above
   the sum of meal floors, so bridge suggestions mean something. Cons: the settings table must
   be recreated (no migrations, 0001).
2. **Sum of per-meal limits.** Pros: no schema change. Cons: every recipe already meets its
   meal limits, so the daily rule would almost never bite.

**New recipes when the pool is short**
1. **Save solver meals with a code-built name and no steps.** Pros: fast, free, offline,
   deterministic. Cons: those recipes need steps written later.
2. **Run the Phase 3 LLM flow per meal.** Cons: up to ~20 API calls per week, minutes of
   waiting, cost, and fails without the key.

## Decision
Option 1 in each group. Weekly budget = 7 x `daily_budget_inr` (no new column). Placeholder
daily limits: 100 g protein, 1950 kcal (the sum of the placeholder meal caps). Pool top-up:
per meal type, if fewer than `MENU_MIN_POOL` recipes are usable for the week or they have
fewer than 2 main proteins, `generate_candidates` (objective `protein`, existing recipes'
combos excluded) fills the gap; each is saved as a `Recipe` with `steps = []`,
`prep_minutes = 0`, name = its ingredient names. `menu_history.recipe_id` is a foreign key,
so a recipe in the history can't disappear. Bridge suggestions are not stored; they are
recomputed whenever the menu is read.

## Why
Smallest storage that serves lock, swap, history and the shopping list. A daily floor above
the meal floors is the only way the "bridge to close the gap" rule has work to do.

## Trade-offs
To pick up the new columns: drop the `settings` table (or delete `backend/meal_planner.db`)
and re-seed; the settings row returns with placeholders. Discarded weeks are not kept;
revisit with option 2 if I want "go back to last version". Steps-less recipes show "No steps
yet"; a "write steps" button is a later addition.
