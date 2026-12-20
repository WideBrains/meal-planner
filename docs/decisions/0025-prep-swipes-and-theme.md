# 0025: Evening prep, swipes, one accent colour, money only when over budget

Date: 2026-12-20
Status: accepted (replaces the colours and "colour means food" in 0023; its layout still stands)

## Context
After using the new frontend: the coloured tiles looked worse than the sample, money was on every page,
"Replan the week" was a blunt tool, and nothing told me to soak dal the evening before. I also get my
whey for free.

## Options considered
**Colour**
1. Keep food colours, softer. Pros: repeats still show. Cons: three to six fills still compete.
2. **One accent on deep ink.** Pros: the accent always means "chosen, done or do this". Cons: a
   repetitive week no longer shows by colour. The planner already prevents repeats.

**Knowing what to soak**
1. A "soak" column on foods. Pros: explicit. Cons: moong needs it for a batter but not for soup; every
   new food needs it set; existing databases need a migration.
2. Ask the LLM. Pros: handles odd dishes. Cons: cost, and it would be writing amounts.
3. **Read it from the dish steps in code**, with big beans always counted. Pros: no new data, works for
   dishes written later. Cons: depends on the steps saying "soak".

**Changing a day**
1. Replan the week. Pros: exists. Cons: throws away meals I like to change one.
2. Buttons on each card. Pros: visible. Cons: clutter.
3. **Swipe left to replace, right to remove for good, with Undo.** Pros: quick. Cons: hidden, so there is
   a hint until the first swipe, and the meal page keeps both as buttons.

## Decision
- Deep ink (#0a1230) and apricot (#ff8f3a). Two blues only for carbs and fat in the macro ring. Errors red.
- `backend/app/prep.py` lists evening jobs per day: long soaks, hanging curd, other overnight steps. Soya
  is a 15-minute note on the meal. Plan shows the next planned day's jobs; Saturday shows Monday's.
- Replacing a meal today skips dishes that needed a soak last night.
- Swipes were written by hand with pointer events, so no gesture library is needed.
- `/menu/swap` takes `put`, so Undo brings back the same dish; that day's grams are solved again.
- This week and the next plan themselves when opened. `/menu/generate` is unchanged; only the button went.
- No money on screen unless a week, day or imported recipe is over budget, or a product is rejected for
  its price. Price stays an input, because the planner needs it.
- "SuperYou protein" is now "Whey scoop" at INR 0. `rename_foods` runs at startup and in the seed script,
  keeps the id, and takes the cost off meals already planned.

## Why
The page should answer "what do I eat, and what do I do tonight" and nothing else.

Free whey, over 60 planned weeks: none over budget, shop INR 1289 on average (was 1627), highest 1432,
protein 145.8 g a day (was 140.3), lowest 130.2, at most 1650 kcal.

## Trade-offs and when to revisit
- A step that forgets to say "soak" for a small dal is missed. Fix the dish's steps.
- Prep shows only when the app is open. Revisit if I want phone notifications.
- Curd has to be set from milk before it is hung; the task says so, but does not plan that earlier step.
- Undo can give slightly different grams than before.
