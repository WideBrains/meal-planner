Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 8 ONLY. Plan mode first.

Goal: deploy.
- Frontend: GitHub Pages via a GitHub Actions workflow (the only CI allowed). Vite base path set,
  HashRouter, VITE_API_URL from a repository variable.
- PWA: manifest (standalone display, icons) and a minimal service worker, so Chrome on iPhone can
  Add to Home Screen.
- Backend: deployment steps for Render (or Railway) with Postgres (Neon or Supabase) via DATABASE_URL.
  Provide exact steps, do not automate.
- Security: a shared secret token sent by the frontend and checked by the backend on every route,
  CORS limited to my Pages URL, rate limit on LLM endpoints. Secrets only in backend env vars.
- Decision records: hosting choice, auth approach. Update README with deploy steps. Stop after.
