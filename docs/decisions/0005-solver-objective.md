# 0005: Solver objective (default: maximise volume)

Date: 2026-12-05
Status: accepted

## Context
For a fixed set of ingredients and meal limits (kcal cap, protein floor, optional fibre floor
and carbs cap) there are usually many gram combinations that fit. The solver needs one rule to
pick between them. The limits are mostly one-sided: a kcal *cap* with no floor, a protein
*floor* with no cap. Whatever the objective pushes on decides what the meal looks like.

## Options considered
1. **Minimise cost.** Pros: cheapest meal; budget is a project goal.
   Cons: with no kcal floor, it pushes every ingredient down to its minimum grams. The result is
   the smallest meal that just reaches the protein floor, often 200–300 kcal under the cap: I
   would be hungry an hour later.
2. **Maximise volume (total grams) for satiety.** Pros: under a kcal cap, the most grams come
   from low-kcal-per-gram food (vegetables, curd), which is what keeps me full; it uses the kcal
   budget instead of leaving it unspent. Cons: ignores cost unless something else bounds it;
   gram weight is raw/dry (decision 0003), so 60 g dry dal "counts" less than its cooked bulk.
3. **Maximise protein density.** protein / kcal is a ratio, so not linear. The linear stand-in
   is "maximise protein grams under the kcal cap". Pros: high-protein meals.
   Cons: drives kcal to the cap with the densest source, and protein is already guaranteed by
   `protein_min`, so it optimises something that's already a hard constraint.

## Decision
Default `volume`: maximise total grams, minus a tiny cost tie-breaker
(`COST_TIEBREAK_EPS` × cost, in config) so that between equal-volume solutions the cheaper one
wins and results are deterministic. `cost` and `protein` stay selectable per request
(`objective` field), because each is about three lines in the model.

## Why
Hitting the protein floor is a constraint, not a goal; staying full on a capped kcal budget is
what makes a plan sustainable. Volume is the only objective that actively uses the kcal room.

## Trade-offs
Volume ignores price beyond tie-breaks, so a candidate can be pricier than it needs to be;
cost is shown on every candidate and Phase 4 enforces the budget at menu level. Revisit if
menus come out over budget: add a per-meal cost cap constraint, or a weighted objective
(grams − λ·cost). If dry-weight volume misjudges dals and grains, weight grams by a
cooked-yield factor (would need the `cooked_yield` column from 0003).
