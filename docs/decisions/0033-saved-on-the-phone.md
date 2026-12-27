# 0033: The app opens from the phone's own copies

Date: 2026-12-27
Status: accepted (replaces the saved menu of 0032; its uptime monitor still applies)

## Context
0032 saved only the menu, locked every change until the server answered, and dropped the copy with
each app update. Shop and Kitchen still waited up to a minute for the sleeping server.

## Options considered
1. Copy the server's answers to localStorage, by path, and show them first. Pros: one small file,
   no new library, every page works the same way. Cons: about 5 MB at most; the browser can clear it.
2. The same in IndexedDB. Pros: far more room. Cons: asynchronous, so pages flash "Loading", and
   more code. Two weeks with recipes, foods and dishes take about 80 KB, so the room isn't needed.
3. Cache API answers in the service worker. Pros: pages don't change. Cons: a page can't tell a copy
   from an answer, and a swap can't update the copy.
4. Move the planner to the phone. Pros: changes work offline. Cons: a second solver in JavaScript,
   and numbers computed in two places.

For changes while the server sleeps: lock them (0032), keep them in a stored queue until some later
day, or let them wait while the app is open.

## Decision
Option 1, in `frontend/src/saved.js`. Changes wait while the app is open.
- `useSaved(path)` gives the copy at once, then the server's answer.
- `refresh()` runs when the app starts, comes back after 5 minutes, regains signal, or changes
  something. It gets both weeks' menus and shopping lists, foods, dishes and recipes. From Friday
  it also plans next week.
- After 10 quiet minutes `api.js` asks `/health` until it answers, then sends the request once.
- Changes go one at a time; a load that overlaps one is repeated, so an old answer can't undo it.
- The service worker shows the cached page if the network takes over 2 seconds.

## Why
Looking is most of what I do in the app, and it now needs no server. The server stays the only
place that computes numbers. A stored queue could apply a swap days later to a plan I no longer
remember, so a change either happens while I watch or is put back.

## Trade-offs
- Closing the app before a waiting change is sent loses it; a note says to keep it open.
- When the server's answers change shape, raise the number in `PREFIX` in saved.js, or a page could
  read an old copy without the new field.
- Judging, importing, building a meal, insights and planning still need the server.
- If the copies ever near 5 MB, move to option 2.
