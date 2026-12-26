# 0027: Kitchen units for amounts, and grouped panels for lists

Date: 2026-12-21
Status: accepted

## Context
Every amount showed as g or kg, even milk (3.35 kg), eggs (100 g) and oil (7 g). I don't count
eggs in grams or measure oil on a scale. Separately, most screens put text straight on the page
background: only meal tiles were panels, so long lists (Shop, Kitchen) and the top of Plan had no
structure.

## Options considered
1. Units as two new columns on `ingredients` (unit, grams per unit), editable in the food form.
   Pros: a food I add later can pick its unit. Cons: a schema change with no migration tool
   (create_all only), so the real database and Neon would need a hand-written ALTER; nine foods
   don't justify it.
2. A unit table by food name in `config.py`, extending the existing `UNIT_GRAMS`. Pros: no schema
   change, one place to correct a spoon weight, the same style as the other per-food tables
   (`PIECE_GRAMS`, densities). Cons: a renamed or new food falls back to grams until listed.
3. Format in the frontend from a unit table sent once. Cons: the prep notes are written in Python,
   so the rule would exist twice.

For the layout:
1. Cards for everything: every block and every row its own box. Cons: busy, and a 30-row
   shopping list becomes 30 boxes.
2. Grouped panels (like iPhone Settings): one panel per list with thin lines between rows, cards
   only for things acted on one at a time (meals), and a lighter band behind today's numbers on
   Plan. Pros: structure without clutter, uses the existing two panel shades.
3. A timeline down the left of the day. Cons: implies meal times the app doesn't have.

## Decision
Option 2 for both. `DISPLAY_UNITS` and `SHOP_UNITS` in `config.py`; `app/units.py` turns grams
into text ("250 ml", "3.35 L", "2 eggs", "1 scoop", "1½ tsp", "3 cloves"). The API adds that text
as a computed `amount` (or `amount_to_buy`) next to the grams it already sends, and foods report
`per` ("100 ml" for milk). Lists are wrapped in `.group`; Plan's header sits in `.band`.

## Why
Grams stay the only number the planner, limits, prices and shopping sums work with; units are
words on top, made in one place, so nothing can disagree. The shopping list keeps weight or volume
where that's how I buy (oil in ml, ghee and peanut butter in g).

## Trade-offs
Spoon, clove and scoop weights are averages; counts round (5½ tsp of oil is about 25 g). A new
food shows grams until it is added to the table. Revisit with option 1 if I start adding foods
that need their own units often. The Solver and Import tools still work in grams, since grams are
what they produce and what I type there.
