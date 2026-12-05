# 0004: Ingredient validation and the kcal consistency warning

Date: 2026-12-05
Status: accepted

## Context
I type ingredient values by hand from packet labels and nutrition tables. Typos are easy to make
(a missing digit, a fat value in the carbs field), and a wrong row silently breaks every menu the
solver builds from it. Phase 1 needs:
- negative macros rejected (they're never valid);
- a check that kcal roughly agrees with the macros, using Atwater factors
  (4 kcal/g protein, 4 kcal/g carbs, 9 kcal/g fat), within 15%. A mismatch is a warning, not an
  error, because labels round values and some foods really do differ from the general factors.

When I ran the rule on the 44 seed rows, 7 low-kcal vegetables (spinach −22%, broccoli −21%,
mushroom −22%, cauliflower, capsicum, cucumber, sweet corn) came out 16–22% below the estimate.
Their `carbs_g` is total carbohydrate including fibre. Fibre gives about 2 kcal/g, not 4, and
in leafy vegetables fibre makes up a large share of the carbs.

## Options considered
**What 15% is measured against**
1. Relative to the macro estimate: `|kcal − est| / est`. Pros: the estimate comes from the
   values I trust most (the macros); "kcal is 22% below 4P+4C+9F" reads clearly.
   Cons: undefined when all macros are 0 (handled separately below).
2. Relative to the stated kcal. Pros: same idea. Cons: undefined for kcal = 0, and the result
   isn't symmetric in an intuitive way.

**How carbs are counted**
1. The rule as written: 4 × carbs_g. Pros: simple, matches how most labels compute kcal.
   Cons: warns on 7 high-fibre, low-kcal seed vegetables.
2. Fibre-adjusted: 4 × (carbs − fibre) + 2 × fibre. Pros: only mushroom (−16%) still warns.
   Cons: wrong for sources whose carbs already exclude fibre (IFCT reports "available
   carbohydrate"), and the seed mixes sources, so it would double-subtract fibre on some rows.

**What happens on a mismatch**
1. Warning only; saving goes through. Pros: real foods break the rule (high-fibre veg, sugar
   alcohols, rounded labels); I stay in charge. Cons: a real typo can be saved if I ignore it.
2. Block saving. Pros: no bad rows. Cons: I couldn't store correct values that break the rule.

**Where the rule runs**
1. Backend only; the API returns `warnings` with every ingredient. Pros: one copy of the rule,
   in Python as CLAUDE.md requires for numbers. Cons: the form shows the warning after saving,
   not while typing.
2. Backend and a JavaScript copy for live feedback. Pros: instant. Cons: two copies that drift.

## Decision
- Hard validation (pydantic, HTTP 422): name not empty; role is base, bridge or flavour; meal
  tags come from breakfast, lunch, dinner, snack; kcal, protein, carbs, fat, fibre and price are
  all ≥ 0.
- Soft check (`app/validation.py: kcal_warnings`): estimate = 4P + 4C + 9F; warn when
  `|kcal − estimate| / estimate > 0.15`. Exactly 15% passes. Carbs are counted as written
  (no fibre adjustment).
- Edge cases: kcal = 0 and estimate = 0 (salt, water) → no warning. Estimate = 0 but kcal > 0 →
  warning "protein, carbs and fat are all 0". Very small values (spices) are still checked:
  a warning costs nothing because it never blocks.
- Warnings never block saving, in the form or in CSV import. They come back on every ingredient
  the API returns, so the list can mark rows that need a look.
- The tolerance (0.15) and the factors (4, 4, 9) live in `app/config.py`.

## Why
The check exists to catch typos, which are usually far more than 15% off. A warning I can
dismiss beats a formula that's wrong for half my sources. Keeping one Python copy follows the
"numbers in code, on the backend" rule.

## Trade-offs
The 7 high-fibre vegetables show a warning I'll learn to ignore, which weakens it slightly for
those rows. Revisit if warnings pile up on correct rows: add a per-ingredient "carbs include
fibre" flag (or a "kcal checked" flag) instead of changing the global formula. If live feedback
while typing matters, add a `POST /ingredients/check` endpoint rather than a JS copy.
