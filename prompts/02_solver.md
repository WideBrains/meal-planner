Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 2 ONLY. Plan mode first.

Goal: the solver, pure Python, no LLM.
- backend/app/solver.py: given chosen ingredients with min/max grams and meal limits
  (kcal_max, protein_min, optional fibre_min and carbs_max), return exact grams per ingredient
  using PuLP, plus totals and cost. If infeasible, return which constraint cannot be met.
- Objective options (choose the default and justify in a decision record): minimise cost,
  maximise volume for satiety, or maximise protein density.
- Candidate generator: for a meal type, sample combinations (1 protein source, 1 carb,
  2 vegetables, optional fat) from base ingredients tagged for that meal, solve each,
  keep the feasible ones, exclude combinations used in recent history.
- Endpoint: POST /solve returning N feasible candidates. Simple UI page to try it.
- pytest tests for feasible, infeasible and boundary cases.
Update docs. Stop after.
