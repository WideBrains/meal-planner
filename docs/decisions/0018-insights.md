# 0018: Insights per meal type, computed from planned meals, with an optional checked summary

Date: 2026-12-05
Status: accepted (per-meal limit checks removed by 0021; bridges are
planned rows since 0022)

## Context
Phase 7 shows, per meal type: average kcal, protein and cost; most-used ingredients; cost per
gram of protein by source; the cheapest protein sources; and the days where limits were
missed. Numbers must come from code. An optional LLM call may write a short summary but must
not introduce numbers. The only record of meals is `menu_history`: planned meals, not a log
of what I ate.

## Options considered
**Time window**
1. **The selected week, or the 4 weeks ending with it (toggle).** Pros: same week picker as
   the Menu page; 4 weeks gives averages and rankings enough rows (7 per meal type is few).
   Cons: two windows to explain on the page.
2. One week only. Pros: simplest. Cons: rankings over 7 rows mean little.
3. A free date range. Pros: flexible. Cons: more UI for no clear gain.

**Where the numbers come from**
1. **Recompute every slot from `recipe_items` x the current ingredient table and check it
   against the current settings.** Pros: one source for every figure on the page; the
   per-ingredient stats need item grams anyway; today's prices show. Cons: if a price or a
   macro changed since a recipe was saved, the Insights page differs from the Menu page (which
   shows each recipe's saved totals). The page says so.
2. Saved recipe totals for the averages, recompute only per-ingredient stats. Pros: matches the
   Menu page. Cons: two sources on one page that can disagree with each other.

**What counts as a protein source**
1. **Ingredient category `protein`, plus any `bridge` item** (the category the solver and
   `main_protein` already use; bridge items exist to add protein). Pros: no new number;
   matches how meals are built. Cons: depends on categories being set right.
2. A cutoff of 5 g protein per 100 g (the plan's first idea). Cons: rice (~7 g) and wheat
   (~12 g) pass and, being cheap, top the "cheapest protein" list: misleading.

**Cheapest protein sources**
1. **Every base/bridge protein source tagged for that meal type, ranked by INR per g protein,
   marked used / not used.** Pros: can point at something I'm not eating yet.
2. Only ingredients already in the plans. Cons: repeats the "by source" list.

**LLM summary check**
1. **Every number in the summary must equal a number in the prompt the model was given.**
   Pros: the summary can quote figures; nothing new can appear. Cons: a number that happens
   to be in the facts for another reason (a day of the month) would pass.
2. No digits at all (as `check_product_notes`). Pros: strictest. Cons: a vague summary.

## Decision
Option 1 in each group. Specifics:
- Window: `start - 21 days .. start + 6` for 4 weeks; allowed sizes in `INSIGHTS_WEEKS`.
- Missed limits, per day: each meal over its kcal cap or under its protein floor; and, for
  complete days only (all four meals planned), the daily kcal cap, daily protein floor and
  daily budget. A daily protein miss notes the bridge suggestion that would close it
  (`menu.bridge_suggestions`, budget room per 7-day block of the window).
- "Cost per gram of protein by source": per protein source used, its protein grams, share of
  the meal type's protein, cost and INR per g protein; the rest of the protein (grains,
  vegetables) is one "other ingredients" row without a price per gram, because those are
  bought for other reasons.
- Summary: extraction model (Haiku), structured output `{summary}`, pydantic, `check_summary`,
  one corrective retry (0010). Failure is shown in place of the summary, not as an HTTP error.
  Nothing stored; regenerated on each tap.

## Why
One computed source keeps every number on the page consistent with itself and with my current
prices and limits. The category rule reuses what the app already knows about ingredients.
Checking numbers against the exact prompt is the strongest rule that still lets the summary
say something concrete.

## Trade-offs
Insights describe plans, not what I ate; revisit if I add an "eaten" log. Recomputed figures
can differ from the Menu page after a price change. A coincidental number passes the summary
check; tighten to option 2 if summaries start quoting odd figures.
