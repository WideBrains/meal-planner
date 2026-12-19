# 0021: Only daily totals matter; plan a whole day's grams at once

Date: 2026-12-19
Status: superseded by 0022 (daily-only limits stand; dishes, portions, whey and the limits' values
changed). Supersedes 0011

## Context
I don't want a calorie cap and protein floor per meal. Any split is fine as long as the day is at
most 1500 kcal with at least 150 g protein, with at most one scoop of whey (36 g, 140 kcal, 27 g).
I eat the same food every day and want variety. That target is tight for vegetarian food: after
the scoop, the meals need 123 g from 1360 kcal, 9 g per 100 kcal, which dal, paneer and rice miss.

The old planner chose among recipes whose grams were already fixed (0011). Tested on scratch data:
- no per-meal limits: 0 of 9 weeks planned (single meals too big to fit four in a day);
- caps adding up to 1500 kcal: weeks planned, but days had 77-140 g protein;
- a bigger pool of varied meal sizes: the weekly program didn't finish in 10 minutes, and with a
  20 s limit days still landed at 113-150 g.

## Options considered
1. **Keep 0011 with looser meal limits.** Pros: no new code. Cons: fails as above; fixed grams
   can't be balanced against the day's other meals.
2. **One program for the week choosing dishes and grams.** Pros: optimal. Cons: thousands of
   integer variables; already too slow with fixed grams, and Render's free CPU is small.
3. **Sample dishes for a day, then solve that day's grams together.** Pros: a small program per
   day (about 16 foods); any split between meals; fast. Cons: random search, so no proof that a
   missed day was impossible; days are planned in order, so the last ones have less choice.

## Decision
Option 3, in `app/planner.py`.
- **Dishes** come from templates: cooked (1-2 proteins, carb, 2 vegetables, fat), bowl (milk or
  curd, cereal, fruit or nuts), snack plate. Foods are sorted by words in their name (`MILK_WORDS`,
  `CEREAL_WORDS`...), so no new column. Saved recipes with steps are mixed in at fixed grams,
  because their steps name the grams.
- **Search:** start from a random day, replace one dish at a time, keep changes that don't lower
  the protein the day could hold. `protein_bound` answers that with arithmetic, no solver. Stop at
  the first day that can reach the floor, then `solve_day` sets the grams in 5 g steps, as close
  to each food's usual portion (`PORTION_GRAMS`) as the totals allow.
- **Variety:** no ingredient combination within 14 days (oil and aromatics ignored); no protein
  food shared with the same meal on neighbouring days; no protein food twice in a day or on more
  than `MENU_PROTEIN_MAX_DAYS` = 4 days a week (milk and curd exempt).
- **Whey:** whole scoops, one a day at most, chosen by protein per kcal instead of price. Day
  totals on the Menu page include it.
- **Swap** replaces one dish; the day's other made-up dishes keep their foods but may shift grams.
  Locked meals and other days don't change. Made-up dishes no week uses any more are deleted.
- **Other screens:** Solver's default kcal is a share of the day with no protein floor. Import
  asks whether the day's other meals could still reach my totals at 10 g protein per 100 kcal and
  whether the serving costs at most half the day's budget. Judge uses a fixed 250 kcal serving cap.
  Insights checks days only.
- The per-meal columns stay in `settings`, unused: there are no migrations (0001).

## Why
Measured on the seed foods, 18 weeks (126 days) planned back to back: 123 days hit both targets,
3 missed by at most 1.2 g. About 1 s per week on my laptop, about INR 220 a day.
- 4 days per protein, not 3: at 3 (before the "not twice a day" rule) 8 of 126 days missed, by up
  to 2.8 g; at 4, none did.
- Random draws without the one-at-a-time improvement left about half the days short.
- 10 g per 100 kcal for Import: with a 300-450 kcal serving, days still worked at 10 and never at 11.

## Trade-offs
- **It leans on the high-protein atta.** Menus average about 138 g a day (up to 195 g), twice what
  I eat now; without it all 56 test days fell short, by up to 39.5 g. Its kcal and protein come
  from my own portion figures, so check them against the pack.
- Soya is on 4 days in every test week. More high-protein foods (low-fat paneer, Greek yogurt,
  tempeh) would loosen both; then try `MENU_PROTEIN_MAX_DAYS` = 3.
- Carbs, fat, fibre and prices of the new foods are placeholders.
- Days end within a few kcal of the cap and a gram of the floor: no slack for weighing errors.
- A swap has fewer choices than a fresh day and can leave it slightly short; the page says so.
- Name words can misfile a food (a "milk" that isn't). If that happens often, add a column.
