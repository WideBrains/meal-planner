# 0020: Shared token auth, strict CORS, rate limit on LLM endpoints

Date: 2026-12-05
Status: accepted

## Context
Once deployed, the API is public on the internet. Anyone who finds the URL could read or
change my data and spend my Anthropic credit. One user, no accounts. The frontend is public
static files on GitHub Pages, so anything built into it is readable by anyone.

## Options considered
**Where the frontend gets the token**
1. **Typed once on the phone, kept in `localStorage`.** Pros: the token never appears in the
   repo or the public bundle. Cons: entered once per browser (the home-screen app has its own
   storage, so once there too); readable by any script running on the page (there is none but
   ours).
2. Built in from a repository secret / `VITE_*` variable. Pros: nothing to type. Cons: Vite
   inlines it into public JS on Pages: anyone can read it. Not a secret any more.
3. Username/password login with a session cookie. Pros: familiar. Cons: password hashing,
   sessions, cross-site cookies from github.io to the API host: lots of code for one user.

**How the backend checks it**
1. **One HTTP middleware: `Authorization: Bearer <token>` compared with `APP_TOKEN` using
   `hmac.compare_digest`.** Pros: covers every route, including ones added later, in one
   place. Cons: must be ordered inside the CORS middleware so 401s still carry CORS headers.
2. A FastAPI dependency on every route (or app-wide). Pros: shows in OpenAPI. Cons: an
   app-wide dependency also blocks `/health`, which Render polls without a token.

**Rate limit**
1. **In-memory sliding windows in plain code, one global counter.** Pros: ~20 lines, no
   dependency; one process and one user, so no per-IP keys needed. Cons: resets when Render
   restarts or wakes.
2. `slowapi`. Pros: decorators, per-key limits. Cons: dependency for what is one deque.
3. Count inside `llm.py` per API call (retries included). Pros: exact cost cap. Cons: needs a
   new error type through every LLM path; endpoints that skip the LLM would still be free
   anyway, so counting requests is close enough.

## Decision
- Token: option 1 for both. `APP_TOKEN` is a backend env var only. Unset means auth is off
  (local dev); the backend refuses to start if `DATABASE_URL` is not SQLite and `APP_TOKEN`
  is missing, so a deploy cannot go live unprotected. Exempt: CORS preflight (`OPTIONS`,
  which browsers send without credentials) and `GET /health` (returns only `{"status":"ok"}`).
  The frontend shows a one-field token form when it has no token or gets a 401.
- CORS: origins from `CORS_ORIGINS` (on deploy: `https://<user>.github.io`, an origin has no
  path); methods GET/POST/PUT/DELETE; headers `Content-Type` and `Authorization` only.
- Rate limit: option 1 on the five LLM routes (`/recipes/draft`, `/products/read-label`,
  `/products/judge`, `/import/extract`, `/insights/summary`): at most `LLM_RATE_PER_HOUR`
  and `LLM_RATE_PER_DAY` requests (config.py), 429 with `Retry-After` beyond that.
  Only allowed requests are counted.

## Why
The token is the real protection and costs a dozen lines; CORS only stops other web pages,
not curl. The rate limit is a cost cap if the token leaks or a bug loops, not security.

## Trade-offs
- A shared token is all-or-nothing: if it leaks, change `APP_TOKEN` on Render and re-enter it
  on the phone. No per-device revoke.
- The rate counter resets on restart; set a monthly spend limit in the Anthropic console as
  the hard cap.
- `/docs` is blocked on the deployed API (a browser tab can't send the header); use the local
  backend for the interactive docs.
- The startup check lives in the server's startup, not in `config.py`, so the seed script can
  still be run from the laptop against Neon without `APP_TOKEN`.
