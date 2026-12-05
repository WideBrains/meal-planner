# 0007: Ingredient category (protein, carb, vegetable, fat, other)

Date: 2026-12-05
Status: accepted

## Context
The candidate generator builds meals as 1 protein source + 1 carb + 2 vegetables + optional
fat. The existing `role` column (base / bridge / flavour) says how an ingredient is used, not
what kind of food it is, so nothing in the data says which ingredients are protein sources.

## Options considered
1. **New `category` column** (`protein | carb | vegetable | fat | other`), set by me in the CSV
   and the form. Pros: explicit, I decide edge cases (curd = protein, potato = carb).
   Cons: schema change, so the local DB must be deleted and re-seeded (no migrations, decision
   0001); CSV imports must now include the column; one more field on the form.
2. **Derive from macros** with thresholds in config. Pros: no schema change.
   Cons: wrong in obvious cases. Spinach (12.6 g protein / 100 kcal) and mushroom (14) are
   more protein-dense per kcal than paneer (6.8); curd and milk look like vegetables by kcal;
   dals are carb-heavy but are my protein sources.
3. **Name lists in config.** Pros: quick. Cons: every new ingredient needs a code edit.

## Decision
Option 1. Required column, validated against `CATEGORIES` in config. Seed mapping:
protein = paneer, soya, tofu, the dals, rajma, kabuli chana, besan, curd, milk;
carb = oats, atta, rice, brown rice, quinoa, poha, sooji, potato, banana;
vegetable = spinach, cauliflower, broccoli, capsicum, tomato, onion, cabbage, carrot, green
peas, mushroom, bottle gourd, cucumber, sweet corn;
fat = peanuts, peanut butter, chia seeds, almonds, cooking oil, ghee, butter;
other = garlic, ginger, whey (whey is a bridge, never sampled as a base protein).

## Why
Category is a judgment about how I eat a food, which macros can't capture. One column is the
least machinery that gets it right.

## Trade-offs
Delete `backend/meal_planner.db` and re-seed after pulling this (ingredient edits made in the
app are lost unless re-imported). An ingredient has exactly one category, so a food that could
play two parts (peanuts as protein or fat) must pick one. Revisit with a multi-value field if
that bites.
