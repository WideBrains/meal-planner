# 0028: Full-colour theme, favourite dishes and recipe filters

Date: 2026-12-26
Status: accepted (supersedes the look in 0025 and 0027; their behaviour stays)

## Context
I chose "Cards 1: full colour, whole page" on the design canvas (artifact "Meal planner UI
canvas") as the final look, with coral as the accent. That design also adds things the app did
not have: a heart on each meal card, a dish list that shows only names (so how often a dish
comes up moves to a page per dish), and filters on the recipes list by macros and by food.

## Options considered
1. Restyle with CSS only, keeping every page's markup.
   Pros: smallest change. Cons: the canvas changes layout (floating nav, coloured meal cards
   with a macro pill, day pills, segmented tabs, round back button), not only colour.
2. New tokens in one stylesheet plus small shared pieces in `ui.jsx` (Icon, Macros pill,
   Segments, TopBar, Heart), and markup changes page by page. Pros: matches the canvas, one place
   for each look. Cons: touches every page.
3. A component library or CSS framework. Cons: a dependency for a one-person app (CLAUDE.md).

For the heart:
- a) Heart = "show it more often" (rating `more`). Pros: no new data. Cons: mixes "I like it"
  with "plan it more"; I asked for a favourite mark instead.
- b) A separate favourite mark the planner ignores. Pros: means one thing. Cons: one more table.

For the recipe filters:
- Server-side query parameters vs. filtering on the phone. The recipe list is small and already
  loaded whole, so the phone filters it; the API only adds each recipe's food names.

## Decision
Option 2 with heart (b) and phone-side filters.
- `FavouriteDish` table (dish id only). `PUT /dishes/{id}/favourite {favourite}`; `favourite`
  is returned on menu meals and on `/dishes`. Deleting a food deletes its dishes' marks too.
- `GET /recipes` items gain `foods` (ingredient names).
- New page `/dishes/:id`: the meal page's layout with only what a dish has (no grams, so no
  macros): steps, foods, How often (More / Normal / Less) and "Never show this dish".
- Colour has two jobs only: meaning (each meal and each macro has a fixed colour) and the
  coral accent ("chosen, done or do this").

## Why
The canvas was the design I approved; building it with shared pieces keeps each look in one
place. A favourite that doesn't steer the planner is what I asked for, and keeps ratings honest.

## Trade-offs
- Coral now means the accent, dinner, fat and warnings. Revisit if warnings get missed.
- The heart is only a mark; nothing uses it yet. Revisit if I want "plan my favourites".
- The tool pages (Scan, Paste, Build, Add a food) keep their own layouts in the new colours
  rather than every detail of their canvas boards.
- Recipe filter steps (20/30/40 g protein, 300/400/500 kcal, 30/50 g carbs, 10/20 g fat) are
  UI choices, not planner limits, so they live in `Kitchen.jsx`.
