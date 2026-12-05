Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 5 ONLY. Plan mode first.

Goal: judge packaged products from label values.
- Input: per-100g label values, serving size, price, pack size, ingredient text, or a label photo
  (vision extracts the values, then I confirm them before scoring).
- Score in CODE: protein per 100 kcal, protein per rupee, sugar, sodium, saturated fat.
  All thresholds in one config file with a comment for each value.
- LLM only for: reading the photo, flagging ingredient-list red flags, writing the explanation.
- Verdict: base (high protein density, minimal processing), bridge (processed but cheaply closes a
  gap within limits, say which gap), or reject. Save accepted products to the ingredient table with
  the role set.
- Example to test with: a protein chips product (bridge, not base).
- pytest tests for the scoring. Decision records for the scoring rules. Update docs. Stop after.
