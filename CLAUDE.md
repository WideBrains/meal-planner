# Meal Planner: project rules

## What this is
Personal, single-user app (owner: Dev). Builds weekly menus (breakfast, lunch, dinner, snack)
from my own ingredient database, strictly within per-meal calorie and protein limits and a budget.
Vegetarian only. Also: judge packaged products (base / bridge / reject), and import recipe links
(blog, YouTube, Instagram caption) and check whether they fit my macros and budget.

## Keep it small (most important rule)
- One user, personal app. NO: Docker, CI/CD, microservices, Redis/caching, queues, user roles,
  multi-tenancy, i18n, plugin systems, state-management libraries, extra abstraction layers.
- Prefer plain functions and few files. Three similar lines beat a premature abstraction.
- Do ONLY what the current prompt asks. No unrequested features, refactors, or "improvements".
  If you notice something worth doing, list it under "Suggestions" at the end and do NOT do it.
- Ask before adding any dependency, and justify it in the decision log.

## Stack (defaults; changing any of these requires a decision record)
- Backend: Python 3.12, FastAPI, SQLAlchemy, SQLite locally (DATABASE_URL env var switches to
  Postgres on deploy), PuLP for the solver, pytest, ruff.
- Frontend: React + Vite, plain CSS, HashRouter, fetch. Mobile-first (used as an iPhone
  home-screen app). Deployed as static files to GitHub Pages, so the base path must be configurable.
- LLM: Anthropic API, called from the backend only. Key in backend/.env as ANTHROPIC_API_KEY,
  never in frontend code. Model names live in ONE config file:
  extraction/matching = claude-haiku-5-5; label vision and recipe ideation = claude-sonnet-5-5.

## Hard rules on numbers
- Calories, macros, gram quantities, cost, shopping totals and menu rules are computed in CODE.
  The LLM never produces final numbers.
- LLM output must be JSON validated with pydantic. After any LLM extraction, recompute macros
  from the database and re-validate against my limits before saving.
- Units: grams, kcal, INR. Ingredient macros are per 100 g of the stated basis
  (raw/dry weight unless notes say otherwise).

## Documentation rules (mandatory)
1. Decision log: for every non-trivial choice (library, schema, algorithm, architecture) add
   `docs/decisions/NNNN-title.md` BEFORE or WITH the code, using `0000-template.md`:
   Context, Options considered (at least 2, with pros and cons), Decision, Why, Trade-offs
   and when to revisit.
2. Comments explain WHY, not WHAT. Every module starts with a docstring: purpose, how it fits
   in the app, link to the relevant decision file.
3. Functions with a non-obvious approach get a docstring: approach, alternatives rejected, edge cases.
4. Thresholds and magic numbers (e.g. packaged-product scoring cutoffs) live in one config file,
   each with a comment on why that value.
5. Keep `docs/ARCHITECTURE.md` current (components, data flow, a Mermaid diagram) after any
   structural change. Keep `docs/GLOSSARY.md` current.
6. After each task add a "What I built and why" entry to `docs/CHANGELOG.md`.
7. `README.md` must always have: setup, run, test, deploy, env vars.

## Workflow
- Start every task in plan mode: restate the task, give options with trade-offs, wait for approval.
- One phase per session. First read docs/ARCHITECTURE.md and the latest decision files.
- When done: run ruff and pytest, update docs, then stop. Do not start the next phase.
- Do not run git commit; I commit. Never read or edit .env files.
- Tests only for: solver, menu rules, product scoring, recipe parsing. No UI tests.
