# 0024: The weekly budget counts what I buy, not what I eat

Date: 2026-12-19
Status: accepted (adds to 0022)

## Context
The planner kept each day under INR 280 using exact grams, but the shopping list rounds every food up
to 50 g or a whole serving. Over 30 planned weeks the list cost INR 1753 on average against a budget of
1680, and 29 of the 30 were over.

## Options considered
1. Lower the daily budget by a fixed amount. Pros: one line. Cons: wrong for every week, and for weeks
   that are partly planned.
2. Buying amounts as integer variables in one program for the week. Pros: the true optimum. Cons: days
   are planned one at a time (0021 rejected a whole-week program as too slow).
3. **Plan, price the whole week's list, and plan again with a tighter daily budget if it is over.** Pros:
   uses the same code as the Shop page, so the two agree; small. Cons: plans a few times.

## Decision
Option 3: `plan_to_budget` in `backend/app/planner.py`. At most `BUDGET_TRIES` plans, the daily budget never
below `BUDGET_MIN_SHARE` of mine. A plan that misses the protein floor never replaces one that reaches it.

## Why
Over 60 planned weeks: none over budget, INR 1627 on average, highest 1679. Protein 140 g a day on
average, lowest 130.2; at most 1650 kcal. About 0.9 s a week instead of 0.3 s.

## Trade-offs
- About 2.5 g less protein a day than before (142.7 to 140.3): the money comes from somewhere.
- If no try fits, for example after locking expensive meals, I still get a menu and Shop says it is over.
- Leftovers from last week are not counted. Revisit if I start tracking what is in the kitchen.
