Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 3 ONLY. Plan mode first.

Goal: turn a solved ingredient list into a saved recipe.
- Backend LLM helper (one file, model names from the config file): given the solved ingredient
  list with grams, return JSON {name, steps[], prep_minutes} validated by pydantic.
  The LLM must not change quantities. Recompute macros in code and reject if they differ.
- Save recipes (meal type, servings, items in grams, name, steps, totals, cost).
- UI: recipe library, recipe detail page, "generate recipe" from a solver candidate.
- Prompt text lives in one prompts file with comments explaining each instruction.
Decision records: prompt design, failure handling. Update docs. Stop after.
