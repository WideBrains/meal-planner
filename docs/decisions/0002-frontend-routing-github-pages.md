# 0002: Frontend routing and base path for GitHub Pages

Date: 2026-12-05
Status: accepted

## Context
The React + Vite frontend is served as static files from GitHub Pages at
`https://<user>.github.io/<repo>/` and used as an iPhone home-screen app. GitHub Pages cannot
rewrite unknown paths to `index.html`, so a deep link or reload on `/<repo>/menu` would 404.

## Options considered
1. **HashRouter** (`/#/menu`).
   Pros: works on any static host with zero config; reloads and home-screen launches always
   hit `index.html`. Cons: `#` in URLs; no server-side rendering (not needed).
2. **BrowserRouter + `404.html` redirect trick** (copy `index.html` to `404.html`, or a script
   that rewrites the path into a query string).
   Pros: clean URLs. Cons: real 404 status on every deep link, a hack to maintain, flaky with
   home-screen launches.
3. **BrowserRouter on a host with rewrites** (Netlify/Vercel/Cloudflare Pages).
   Pros: clean URLs. Cons: leaves GitHub Pages, which CLAUDE.md fixes as the host.

## Decision
HashRouter (react-router-dom). Vite `base` comes from `VITE_BASE` (default `/`), so the same
code builds for local dev (`/`) and Pages (`/<repo>/`). API URL comes from `VITE_API_URL`.
Dependencies: react, react-dom, react-router-dom, vite, @vitejs/plugin-react; no CSS framework
(plain CSS per CLAUDE.md).

## Why
It's the only option that works on GitHub Pages without workarounds, and URLs don't matter in
a single-user home-screen app.

## Trade-offs
Uglier URLs, and switching later means rewriting links. Revisit only if the frontend moves to a
host with rewrite rules.
