# 0013: Packaged-product scoring rules (base / bridge / reject)

Date: 2026-12-05
Status: accepted (the snack kcal cap is now a fixed serving cap, 0021)

## Context
Phase 5 judges a packaged product from its label: is it a **base** ingredient (protein-dense,
minimally processed), a **bridge** (processed, but cheaply closes a gap within my limits), or a
**reject**? CLAUDE.md: the verdict and every number are computed in code; the LLM may only read
the photo, flag ingredient-list red flags and write the explanation. All cutoffs live in
`config.py` with a reason each. Labels give values per 100 g; Indian labels (FSSAI) must.

## Options considered
**What decides "minimally processed"**
1. **Code only**: count top-level ingredients and match a fixed keyword list of processing
   markers (maltodextrin, hydrogenated fat, palm oil, MSG/INS 621, sucralose, glucose syrup...).
   Pros: same input → same verdict; unit-testable; works without an API key. Cons: the list
   misses markers I didn't think of; a long but clean ingredient list counts as processed.
2. **LLM flags feed the verdict**. Pros: catches unusual additives. Cons: the verdict changes
   between runs and depends on the model; can't be tested offline; breaks "decided in code".
3. **A score (weighted sum) instead of rules**. Pros: one number to sort by. Cons: weights are
   arbitrary and hide *why*; a great protein figure could buy back a terrible sodium figure.

**Thresholds basis**
1. **Per 100 g** (what the label states). Pros: comparable across products; matches the UK
   front-of-pack "low/high" lines most cutoffs below borrow. Cons: ignores how much I eat.
2. **Per serving**. Cons: brands pick small servings to look good.
Per 100 g for nutrient lines, plus one per-serving check for a bridge (it has to fit a snack).

## Decision
Code-only, rule-based, per 100 g. Values are in `config.py`:

| Check | Base needs | Reject if |
|---|---|---|
| Protein per 100 kcal | ≥ 8 g | < 5 g |
| Total sugar | ≤ 5 g | > 22.5 g |
| Sodium | ≤ 240 mg | > 1000 mg |
| Saturated fat | ≤ 5 g | > 15 g |
| Top-level ingredients | ≤ 5 (list required) | – |
| Processing markers | none | – |
| Cost per 10 g protein (price ÷ pack) | – | > ₹40 |

Order: any reject line → **reject**. Otherwise all base checks pass → **base**. Otherwise it
must work as a bridge: one serving gives ≥ 5 g protein and fits the snack kcal cap from
settings → **bridge**, else **reject**. The gap a bridge closes is the daily protein floor
(the only daily gap settings define), stated with the serving's protein, kcal and cost.
The LLM's red flags are shown next to the verdict but never change it.

## Why
Rules give a verdict I can predict and read ("not base: sodium 650 mg > 240 mg"), and they
can be tested at every boundary. Code-only processing keeps the LLM in the "words" lane.

## Trade-offs
- The keyword list is incomplete; add terms to `PROCESSING_MARKERS` when I see one slip by.
- Total sugar, not added sugar, so plain dairy with lactose (~5 g) sits at the base edge.
- Paneer-like products (sat fat ~13 g) can't be base but aren't rejected; fine for staples I
  already keep as seed rows.
- Real protein chips can cost ₹40–60 per 10 g protein and would be rejected on cost; that is
  intended ("cheaply"), but revisit `REJECT_COST_PER_10G_PROTEIN` if it rejects too much.
- Fibre and other gaps aren't considered because settings have no fibre target yet.
