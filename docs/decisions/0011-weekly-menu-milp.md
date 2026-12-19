# 0011: Weekly menu as one integer program, elastic protein, bridge suggestion

Date: 2026-12-05
Status: superseded by 0021

## Context
Phase 4 fills 7 days x 4 meals from saved recipes under rules that must hold in code:
no recipe repeats within 14 days; the same main protein source never in the same meal type on
consecutive days; each day under the daily kcal cap and at or above the daily protein floor;
the week under the weekly budget. Some slots may be locked; a swap replaces one slot only.
When a day can't reach the protein floor, the app suggests a bridge item (e.g. whey).
The pool is small (a handful to a few dozen recipes per meal type). PuLP + CBC is already in.

## Options considered
1. **Greedy day-by-day fill with backtracking.** Pros: no solver, easy to read. Cons: can't see
   the weekly budget until the end (early cheap/expensive picks paint it into a corner); the
   consecutive-protein and daily-protein rules need hand-written backtracking; "which rule
   blocks this" is hard to say.
2. **One MILP for the week.** Binary x[day, meal, recipe]. Pros: every rule is one linear
   constraint; budget is global; locks are "x = 1", a swap is "fix every other slot, ban the
   current recipe"; ~28 x 15 binaries solve in well under a second. Cons: a second integer
   program in the code base; variety needs an explicit random term.
3. **Random restarts** (shuffle, check rules, repeat). Pros: trivial. Cons: no guarantee, and
   with a tight budget can fail even when a valid menu exists.

Protein floor: **hard constraint** (no menu at all when short) vs **elastic** (per-day
shortfall variable with a large penalty). Elastic still produces a week and says exactly how
many grams each day is short, which is what the bridge suggestion needs.

## Decision
Option 2 (`app/menu.py`, `plan_week`).
- Slot eligibility, before the MILP: recipe of that meal type; not used in history within 13
  days of that date (both directions, so a planned next week counts too); not banned (swap);
  main protein differs from the history meal of that type on the neighbouring day outside
  the week. A locked slot's only candidate is its recipe.
- Constraints: one recipe per slot; each recipe at most once in the week (7 days < 14);
  for each meal type, protein source and adjacent day pair, at most one of the two slots uses
  that protein; daily kcal <= cap; week cost <= 7 x daily budget; daily protein + shortfall
  >= floor.
- Bridge room inside the program: each day also gets an integer number of `BRIDGE_ROUND_G`
  steps of the bridge item `pick_bridge` chooses (cheapest per gram of protein), counted in
  that day's protein and kcal and in the week's cost. First built without this (bridge
  checked only afterwards); with the placeholder limits every pool recipe sits at its meal
  kcal cap and the daily cap is their sum, so no day ever had room and every short day said
  "no bridge fits". The program now gives up a little recipe kcal or cost to fit the scoop.
- Objective: `MENU_SHORTFALL_PENALTY` x total shortfall + `MENU_BRIDGE_STEP_WEIGHT` per
  bridge step + a random weight in [0, 1) per x (seedable). The penalty is far larger than
  everything else, so protein always wins; a bridge step costs about one variety weight, so
  a higher-protein recipe is preferred to a scoop when both work.
- Hard rules infeasible: re-solve with one rule group relaxed at a time (kcal, budget,
  protein rotation, no-repeat) and report the groups whose relaxation alone fixes it.
- The answer is re-checked in plain Python (`check_menu`); totals and shortfalls shown to me
  are computed from recipe values in code, never read from the solver.
- Main protein source: the recipe's `protein`-category ingredient contributing the most
  protein grams; a recipe with none never conflicts.
- Bridge suggestion (`bridge_suggestions`, the numbers I see): for each short day in date
  order, among `bridge`
  role ingredients, grams = shortfall / protein per g, rounded up to `BRIDGE_ROUND_G`; keep
  those that fit the day's kcal room and the week's remaining budget; pick the cheapest per
  gram of protein. Its cost comes out of the room for later days. Suggested items go on the
  shopping list.

## Why
The rules are linear and global (budget across the week); an integer program states them
directly and is the same tool the meal solver already uses (0006).

## Trade-offs
Variety is "random among optimal", not "maximally different". The program reserves room
for one bridge item (the cheapest per gram of protein); if several exist, the suggestion may
still pick another that fits. A day can stay short when no recipe mix leaves room even for one
step (e.g. 0.2 g short on a day at 1949 kcal of 1950): the day then says no bridge fits.
Revisit if that is common: the fix is in the limits (daily cap above the sum of meal caps) or
in generating pool meals below their kcal cap.
Recipe totals are the saved snapshot (0008), so edited ingredient values aren't reflected
until a recipe is re-saved.
