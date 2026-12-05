Read CLAUDE.md, README.md and docs/ARCHITECTURE.md first.

We are doing PHASE 0 ONLY: a minimal working skeleton. Nothing more.

Step 1 (plan mode): propose the folder structure for backend/ and frontend/, and the DB
approach. Give 2 options each with trade-offs. Wait for my approval before writing code.

Step 2, after approval, build:
- backend/: FastAPI app, SQLAlchemy models for ingredients (columns match data/ingredients_seed.csv),
  settings (per-meal kcal cap and protein floor, daily budget), and recipes (empty for now).
  SQLite via DATABASE_URL. GET /health. GET /ingredients.
- backend/app/seed.py: `python -m app.seed` imports data/ingredients_seed.csv (idempotent).
- frontend/: Vite + React shell with HashRouter, a mobile-first layout, and one page that
  shows the ingredient count from the API. API base URL from VITE_API_URL.
- README.md: setup, run, test, env vars.
- Decision records: 0001 backend stack and DB (SQLite now, Postgres later), 0002 frontend
  routing for GitHub Pages, 0003 ingredient macro basis (per 100 g, raw/dry).
- Update docs/ARCHITECTURE.md and docs/CHANGELOG.md.

Done when: uvicorn runs, /health returns ok, the seed loads, and npm run dev shows the count.
Stop after that and list "Suggestions" separately.
