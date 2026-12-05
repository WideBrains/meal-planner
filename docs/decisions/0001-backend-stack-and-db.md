# 0001: Backend stack, database and layout

Date: 2026-12-05
Status: accepted

## Context
Single-user personal app. Needs a small HTTP API for the phone frontend, a relational store for
ingredients/settings/recipes, and (later) a PuLP solver and Anthropic calls, all in Python.
Runs locally first, then on a free/cheap host with Postgres (Phase 8). CLAUDE.md forbids
extra layers, caching, containers, etc.

## Options considered
**Database**
1. SQLite locally, Postgres on deploy, switched by `DATABASE_URL`; SQLAlchemy 2.0 ORM;
   tables made with `Base.metadata.create_all()` (no migrations yet).
   Pros: zero setup, one file DB, same models on Postgres. Cons: schema changes on an existing
   DB need a manual drop + re-seed; SQLite/Postgres differences can hide bugs.
2. Same, plus Alembic migrations from day one.
   Pros: safe schema evolution. Cons: extra dependency and a migration file for every phase
   while the schema is still moving and all data can be re-seeded from CSV.
3. Postgres everywhere (local install).
   Pros: dev = prod. Cons: a server to run on the laptop for a one-person app.

**Layout**
1. Flat `app/` package: `config.py`, `db.py`, `models.py`, `main.py`, `seed.py`.
   Pros: few files, readable in one sitting. Cons: `main.py` grows over phases.
2. Layered `routers/ schemas/ services/ models/`.
   Pros: scales to many endpoints. Cons: near-empty files now; the abstraction CLAUDE.md forbids.

**Config**
1. `os.getenv` + `python-dotenv` in one `config.py`. Pros: tiny, explicit. Cons: no type
   validation of env values.
2. `pydantic-settings`. Pros: typed settings. Cons: another dependency for three variables.

## Decision
SQLite now / Postgres later via `DATABASE_URL`, SQLAlchemy 2.0, `create_all` without
migrations, flat `app/` layout, `os.getenv` + `python-dotenv`. FastAPI + uvicorn for HTTP.
Dependencies: fastapi, uvicorn[standard], sqlalchemy, python-dotenv; dev: pytest, ruff, httpx
(httpx is what FastAPI's TestClient needs for the solver/rules tests in later phases).

Schema notes:
- `ingredients.name` is unique; the seed upserts on it so re-running is idempotent and ids stay
  stable (recipes will reference ids).
- `meal_tags` stays a `;`-separated string as in the CSV; the API returns a list. Four fixed
  tags don't justify a join table.
- `settings` is a single row with typed columns (kcal cap + protein floor per meal, daily
  budget), not key/value, so types and names are enforced. Placeholder defaults live in
  `config.py` and are written only if the row is missing.

## Why
Least machinery that still lets the same code run on Postgres later. All current data comes
from a CSV, so losing the local DB costs one `python -m app.seed`.

## Trade-offs
No migrations: adding a column to an existing table needs deleting `backend/meal_planner.db`
and re-seeding (losing any edits made through the app). Revisit by Phase 8 (deploy), or
earlier once the DB holds hand-entered data I can't regenerate: add Alembic then.
Split `main.py` into routers only when it becomes hard to navigate.
