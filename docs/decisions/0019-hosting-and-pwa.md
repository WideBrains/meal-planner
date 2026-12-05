# 0019: Hosting (Render + Neon + GitHub Pages) and a hand-written PWA

Date: 2026-12-05
Status: accepted

## Context
Phase 8 puts the app online for one user on an iPhone (Chrome, "Add to Home Screen"). The
frontend is static and fixed to GitHub Pages (0002). The backend is FastAPI + PuLP/CBC and
needs Postgres via `DATABASE_URL` (0001). Cost should be near zero; one GitHub Actions
workflow is the only CI CLAUDE.md allows. Deploy steps are written down, not automated.

## Options considered
**Backend host**
1. **Render free web service.** Pros: free, builds from the repo with `pip install`, HTTPS,
   env vars in a dashboard, health check path. Cons: sleeps after ~15 idle minutes; the first
   request after that waits 30-60 s; restart clears in-memory state.
2. Railway. Pros: no sleeping, quick deploys. Cons: no lasting free tier (~USD 5/month).
3. Fly.io. Pros: no sleeping on small machines. Cons: CLI-driven setup, needs a card, more
   to learn for one service.

**Postgres**
1. **Neon free.** Pros: free with no expiry, standard `postgresql://` URL, branching for
   experiments. Cons: compute suspends when idle (first query ~1 s), connections are dropped
   while suspended.
2. Supabase free. Pros: generous, a table editor. Cons: the project pauses after a week of no
   use and must be restored by hand: a worse failure than a slow first query.
3. Render Postgres free. Pros: same dashboard. Cons: free databases are deleted after 30 days.

**Postgres driver** (new dependency)
1. **`psycopg[binary]` 3.** Pros: current driver, SQLAlchemy 2 dialect `postgresql+psycopg`,
   wheels with libpq bundled (nothing to install on Render). Cons: the URL scheme Neon and
   Render give (`postgresql://`, `postgres://`) picks psycopg2 by default, so it needs a rewrite.
2. `psycopg2-binary`. Pros: SQLAlchemy's default for `postgresql://`. Cons: maintenance-only;
   the psycopg authors recommend 3 for new code.

**PWA**
1. **Hand-written `manifest.webmanifest` + `sw.js` in `frontend/public`.** Pros: no
   dependency, ~40 lines, I control what is cached. Cons: no precache of hashed assets; the
   app works offline only for files already fetched once.
2. `vite-plugin-pwa` (Workbox). Pros: precache manifest, update prompts. Cons: a dependency
   and generated code to understand, for an app that is useless offline anyway (every page
   needs the API).

## Decision
Render (free web service, root directory `backend`) + Neon (free) + GitHub Pages via one
workflow (`.github/workflows/deploy-pages.yml`). `psycopg[binary]` 3; `config.py` rewrites
`postgres://` / `postgresql://` to `postgresql+psycopg://` so the provider's URL is pasted
as is; `db.py` sets `pool_pre_ping=True` so a connection Neon closed while suspended is
replaced instead of failing the request. Use Neon's direct (non-pooler) host: one process
with a handful of connections needs no PgBouncer, and psycopg 3's automatic prepared
statements are safest without one.

PWA: manifest with `display: standalone`, relative `start_url`/`scope` (works under any
Vite base), icons 192/512 px plus a 180 px `apple-touch-icon` (iOS ignores manifest icons).
Service worker: navigations network-first with the cached page as fallback (a new deploy is
never hidden behind an old cache); other same-origin GETs cache-first, filled as they are
fetched (Vite file names are content-hashed, so a cached file never goes stale); cross-origin
requests, i.e. the API, are never touched. Registered only in production builds.

Pages build: `VITE_BASE=/<repo name>/` from the workflow context, `VITE_API_URL` from a
repository variable (not a secret: it ends up in the public bundle either way).

## Why
Free and no expiry on both sides; the only cost is a cold start, acceptable for a planner I
open a few times a day. A hand-written worker is enough to make the app installable and is
small enough to read in a minute.

## Trade-offs
- Cold starts on Render free. Revisit (Render paid instance or Railway) if the wait annoys.
- No migrations yet (0001): a schema change now means altering Neon by hand. Add Alembic
  before the next schema change.
- YouTube transcripts are often blocked from cloud IPs (0015); paste the text instead.
- The service worker only helps loading; with no network nothing works (the API is remote).
