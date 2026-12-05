# 0003: Ingredient macro basis (per 100 g, raw/dry weight)

Date: 2026-12-05
Status: accepted

## Context
The solver picks gram quantities and computes kcal, protein and cost in code. That only works if
every ingredient's numbers refer to the same thing. Dals, rice, oats and soya change weight a lot
when cooked (rice roughly x2.5–3, dal x2–3, soya chunks ~x3), and cooked yield depends on water
and time, so cooked-weight values vary from kitchen to kitchen.

## Options considered
1. **Per 100 g of raw/dry weight** (unless `notes` say otherwise, e.g. "fresh", "kernels").
   Pros: matches IFCT tables and packet labels; what I weigh before cooking; stable; price per
   kg is also for the raw product. Cons: can't directly check a cooked portion on the plate.
2. **Per 100 g cooked weight.**
   Pros: matches what's on the plate. Cons: depends on how much water I use; few reliable
   sources; price per kg doesn't line up.
3. **Per serving / per piece.**
   Pros: intuitive for packaged items. Cons: servings differ per item, so the solver can't
   compare or scale them.

## Decision
All ingredient macros (`kcal`, `protein_g`, `carbs_g`, `fat_g`, `fibre_g`) are per 100 g of the
raw/dry basis, unless the ingredient's `notes` state a different basis. Prices are INR per kg of
the same product as bought. Units everywhere: grams, kcal, INR.

## Why
Labels and nutrition tables use it, it's what I weigh, and it makes solver maths linear
(grams x value / 100).

## Trade-offs
Recipes show raw/dry grams; to plate by cooked weight I'd need cooked-yield factors. Revisit if
I want a "cooked portion" view: add an optional `cooked_yield` column then, never change the
basis.
