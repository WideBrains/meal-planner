# 0026: A settings page, and the recipe page reads like a recipe

Date: 2026-12-20
Status: accepted (adds to 0023 and 0025)

## Context
I want one place to see whether the app works and how the plans are doing. On the phone the app has no
refresh button, so I also can't tell which version I have. On the recipe page the steps were below
everything else, and the bars beside the ingredients took space without telling me anything.

## Options considered
**Where settings live**
1. A fourth item in the bottom bar. Pros: always visible. Cons: rarely used, and the bar is for daily things.
2. **An icon at the top of Plan.** Pros: one tap from home. Cons: not reachable from other pages directly.

**Finding a newer version**
1. A version number kept by hand. Pros: readable. Cons: forgotten sooner or later.
2. **Compare the script name in the page on the server with mine.** Vite names files by content. Pros:
   nothing to maintain. Cons: says "newer" for any different build.

## Decision
- `/settings` with health, the last 4 weeks in totals and the version. `GET /status` gives all of it in one
  read; it calls no outside service, so "Key set" does not prove that the Claude key works.
- "Week in numbers" moved from Plan to here.
- "Check for updates" asks with `no-store`, which the service worker lets through, then offers a reload.
- Recipe page: steps first and larger, ingredients in two columns with no bars, small controls last.
  "Other days with..." is gone; a food's own page still shows its days.
- The macro ring has a fixed size. Safari stretched it across the screen, Chrome did not.

## Trade-offs and when to revisit
- Limits can't be edited here. Revisit if I change them often.
- The totals are about planned days, not what I really ate.
- Claude uses are counted since the backend last started (0020).
