Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 1 ONLY. Plan mode first.

Goal: manage my ingredient database from the phone.
- API: create, update, delete ingredients. CSV import endpoint (same columns as the seed file).
- UI: searchable ingredient list filtered by role (base / bridge / flavour) and meal tag;
  add/edit form; show protein per 100 kcal and cost per 10 g protein as computed columns.
- Validation: macros must be non-negative; kcal within 15% of 4*protein + 4*carbs + 9*fat,
  otherwise show a warning (do not block saving).
Write a decision record for the validation rule. Update docs. Stop after.
