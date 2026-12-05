# 0006: Solver formulation, infeasibility report and candidate generator

Date: 2026-12-05
Status: accepted

## Context
`app/solver.py` turns chosen ingredients (each with min/max grams) and meal limits into exact
grams, and explains failure ("which constraint cannot be met"). A generator samples ingredient
combinations for a meal type and keeps feasible ones. Problems are tiny (4–5 variables).
PuLP is listed in the CLAUDE.md stack; it is the one new dependency. Pinned to `pulp>=3,<4`:
PuLP 3.x bundles the CBC solver binary (macOS arm64 included), so nothing to install
system-wide. PuLP 4.x dropped the bundled CBC and changed parts of the API (e.g.
`LpVariable(cat=...)`); using it would mean adding a solver package such as `highspy` too.

## Options considered
**Variables**
1. Integer grams (MILP). Pros: the answer is exactly what I weigh; every limit holds with no
   rounding step. Cons: MILP instead of LP (CBC solves these in milliseconds anyway).
2. Continuous grams, then round. Pros: plain LP. Cons: rounding can push protein 0.3 g under the
   floor or kcal 1 kcal over the cap, so a second fix-up step is needed.

**Explaining infeasibility**
1. Elastic re-solve: add a non-negative slack to each meal limit, minimise the sum of
   slack / limit, report each limit with slack > 0 and the amount. Pros: one extra solve; gives
   amounts ("short 6.0 g protein"); handles two limits conflicting. Cons: when several
   combinations of relaxations are equally cheap, it reports one of them.
2. Drop each constraint in turn and re-solve. Pros: simple idea. Cons: n extra solves; no
   amounts; when two limits conflict, dropping either "fixes" it, so the answer is ambiguous.
3. Ask the solver for an IIS. Cons: CBC through PuLP doesn't provide one.

**Candidate generation**
1. Random sampling of (1 protein, 1 carb, 2 vegetables, fat or none), solving each until N
   feasible or a max-attempts cap. Pros: fast, varied, bounded time. Cons: may miss feasible
   combos if they are rare.
2. Enumerate every combination. Cons: lunch alone is ~10 × 9 × C(16,2) × 8 ≈ 86 000 solves.

**Recent history**
1. `exclude` parameter (lists of ingredient ids) passed by the caller. Pros: pure function,
   testable; Phase 3/4 pass saved recipes/menus. Cons: the caller has to supply it.
2. A `solve_history` table now. Cons: duplicates what Phase 3 recipes will store.

## Decision
- MILP with integer gram variables bounded by each ingredient's [min_g, max_g]; CBC with
  `msg=False`. Totals and cost are recomputed in Python from the integer grams (never taken
  from the solver's objective value).
- Infeasible → elastic re-solve; the result lists each unmet limit with the best achievable
  value and the gap. Ingredient bounds stay hard: they define the dish. If even the elastic
  model fails (it can't, bounds alone are always satisfiable) the solver says so.
- Generator: random sampling with a seedable RNG, `SOLVER_MAX_ATTEMPTS` cap (config).
  Pools: role `base` ingredients tagged for the meal, by category (decision 0007); the optional
  fat may also be `flavour` role (oil, ghee), since those are the usual cooking fats.
- A combination is identified by its protein + carb + vegetables (fat ignored: adding oil
  doesn't make a new meal). Duplicates within one run and anything in `exclude` are skipped.
- Gram bounds come from per-category defaults in config (`CATEGORY_GRAMS`); the solver takes
  explicit bounds per ingredient so a later phase can override them.

## Why
Integer grams make "exact grams" literally true without a fix-up pass. The elastic model gives
the actionable answer (how far off, on which limit) for one extra solve.

## Trade-offs
Sampling can return fewer than N candidates for tight meals (snack: 250 kcal cap with two
vegetables) even when some feasible combos exist; the response reports how many were tried and
why the rest failed. Revisit with per-meal structures or enumeration of small pools if that
happens often. Each rejected sample costs two CBC runs (subprocess calls); if latency matters,
skip the elastic solve inside the generator or switch to an in-process solver (HiGHS).
Revisit the `<4` pin if PuLP 3.x stops installing on a new Python or on the deploy host: then
move to PuLP 4 with its `pulp[cbc]` extra (`COIN_CMD`, `prob.add_variable`) or `highspy`
(a dependency decision of its own). PuLP 3.3 already prints deprecation warnings about this;
pytest filters them.
