# 0032: Hiding the free server's slow start

Date: 2026-12-27
Status: accepted, its saved menu replaced by 0033 (changes the "sleeps when idle" trade-off of 0029)

## Context
Render's free server stops after 15 minutes without requests. The next open waited 47 s
(measured); awake, it answers in about 0.15 s. The menu request itself makes 12 queries, so the
code isn't the slow part.

## Options considered
1. An outside monitor opens `/health` every 5 minutes. Pros: free, the server never idles;
   `/health` doesn't touch the database, so Neon still sleeps. Cons: one more account; uses about
   744 of the 750 free hours a month.
2. The same ping from a scheduled GitHub Action. Pros: no new account. Cons: scheduled runs can
   start late, and a gap over 15 minutes lets the server sleep.
3. Keep the last menu on the phone and show it at once. Pros: also covers restarts and poor
   signal. Cons: only for looking; changes still need the server.
4. Render's paid plan, $7 a month. Pros: nothing to maintain. Cons: a monthly cost.

## Decision
1 and 3. `frontend/src/saved.js` keeps the last menu of this week and later ones in
localStorage; Plan and Meal show it, with every change turned off until the real menu arrives.
`/health` also answers HEAD, which some monitors send.

## Why
The ping removes the wait; the saved menu covers what the ping can't. Both are free.

## Trade-offs
- The free hours are per Render workspace: a second free service there would use them up, and
  Render then suspends both until the next month. If that happens, use option 4.
- Changes are off on a saved menu, so a late reply can't overwrite a swap.
- A new version of the app drops saved menus, as their fields may differ: one plain load after
  each update.
- Shop and Kitchen still wait for the server.
