Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 4 ONLY. Plan mode first.

Goal: weekly menu and shopping list.
- Generate 7 days x (breakfast, lunch, dinner, snack) from saved recipes, generating new ones
  with the solver when the library is too small.
- Rules in code: no recipe repeats within 14 days; the same main protein source never appears in
  the same meal type on consecutive days; each day meets the daily protein floor and stays under
  the daily kcal cap; the week stays under the weekly budget.
- If a day falls short on protein, suggest a bridge item to close the gap.
- Lock/swap per meal. Keep history in menu_history.
- Shopping list: sum grams across the week, round up to a configurable step (default 50 g),
  show cost per item and total vs budget.
- pytest tests for the rules. Update docs. Stop after.
