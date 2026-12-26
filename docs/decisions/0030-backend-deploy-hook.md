# 0030: Deploy the backend on push through Render's deploy hook

Date: 2026-12-26
Status: accepted (changes the "no auto-deploy" trade-off of 0029)

## Context
Render builds from the public repo URL and has no access to GitHub (0029), so it can't see
pushes and every backend change needed "Manual Deploy". There will be many changes.

## Options considered
1. Connect Render's GitHub app, scoped to this repo. Pros: built in, no workflow file.
   Cons: Render keeps a standing permission on my GitHub account, which 0029 avoided.
2. A GitHub Action that calls Render's deploy hook when `backend/` changes on `main`.
   Pros: Render still has no GitHub access; the Action needs no repo permissions. Cons: one
   more workflow (CLAUDE.md allows no CI; this runs no tests, it only starts a deploy), and a
   secret to keep (`RENDER_DEPLOY_HOOK`).

## Decision
Option 2: `.github/workflows/deploy-backend.yml`, with the hook URL as a repository secret.

## Why
Hands-free deploys without giving Render a way into GitHub.

## Trade-offs
- Anyone with the hook URL can start deploys (not change code or read secrets). If it leaks,
  regenerate it in Render -> Settings -> Deploy Hook and run `gh secret set RENDER_DEPLOY_HOOK`.
- Tests are not run before deploying; I run pytest before pushing.
