# 0029: Hosting set-up and account security

Date: 2026-12-26
Status: accepted (carries out 0019 and 0020)

## Context
The app went live on Neon (database), Render (backend) and GitHub Pages (frontend), as planned
in 0019. The repository is public, and the accounts behind it should be hard to attack.

## Options considered
1. Render connected to GitHub through its GitHub app. Pros: auto-deploy on every push.
   Cons: Render holds lasting access to the GitHub account; a breach at Render reaches it.
2. Render building from the public repository URL. Pros: Render has no GitHub access at all.
   Cons: deploys are started by hand in Render.
3. Neon and Render with their own email and password logins vs. signing in with GitHub.
   Own logins: one more password each. GitHub sign-in: one account to protect well.

## Decision
- Render builds from the public repository URL (option 2), on the free plan, in Singapore.
- Neon and Render are reached through GitHub sign-in; GitHub has two-step sign-in.
- Secrets live only in Render's environment: `DATABASE_URL`, `APP_TOKEN`,
  `ANTHROPIC_API_KEY`, pasted by me; nothing secret is in the repo or in `VITE_*`.
- The Claude key is used only by this app and has a monthly spend limit.
- Repo: secret scanning, push protection and Dependabot security updates on.
- `CORS_ORIGINS` is only `https://widebrains.github.io`; every route but `/health` needs the token.

## Why
The token and CORS keep strangers out of the API; keeping Render away from GitHub and putting
everything behind one well-protected login keeps strangers out of the accounts.

## Trade-offs
- No auto-deploy: after a backend change, press "Manual Deploy" in Render. Revisit if that
  gets annoying (connect the GitHub app with access to this one repository only).
- Free Render sleeps when idle (about 50 s to wake); the in-app AI rate limit resets on restart.
- Neon has no IP allow-list on the free plan; the password in `DATABASE_URL` is the only lock.
  Rotate it in Neon (Roles -> Reset password) if it ever leaks, then update Render.
