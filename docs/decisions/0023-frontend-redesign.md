# 0023: Frontend redesign: three places, and colour means food

Date: 2026-12-19
Status: accepted (replaces the six-tab layout; 0002 and 0019 still stand)

## Context
I hated the old frontend: six tabs named after features (Menu, Dishes, Ingredients, Solver, Recipes,
Judge), grey cards of numbers, and no path from a meal to its food, its other days or the shopping
list. I want it minimal, with colour, shape and type doing the work, and related things connected.
It is used on an iPhone, by one person.

## Options considered
**Structure**
1. Keep six tabs and restyle. Pros: least work. Cons: the pages stay disconnected.
2. One long scrolling page. Pros: everything in one place. Cons: slow to find anything in a shop.
3. **Plan, Shop, Kitchen and a + button.** Pros: named after what I'm doing; features sit where they
   are needed. Cons: the solver and insights are one tap deeper.

**What colour does**
1. One accent colour. Pros: simple. Cons: says nothing.
2. A colour per meal type. Cons: every day looks the same, which hides a repetitive week.
3. **A colour per main protein food.** Pros: a boring week is visible at a glance, and the same food is
   recognisable on every screen. Cons: needs a rule for foods I add later.

**Look** (chosen from live sketches): palettes Fresh market, Deep market, Orchard, Aubergine, Midnight;
near-blacks tinted green, blue or wine; shapes Bowl, Round, Leaf, Tile; three fonts.

## Decision
- **Structure:** Plan (week, day, meal, the week's numbers), Shop (grouped, tickable), Kitchen (foods,
  dishes, saved recipes). + holds scan a label, paste a recipe, add a food and build a meal.
- **Connections:** meal -> its foods, its other days and what I'm buying; food -> its days, dishes and
  price; scanned product -> does it fit -> this week's plan.
- **Look:** Deep market accents, slightly brighter, on Forest black `#0D1512`; square tiles (9 px);
  Gabarito. One dark look only, so a food never changes colour.
- **Colours** live in `frontend/src/foods.js`. Known foods match by word in the name; any other food gets
  one of three spare colours from a hash of its name, so it is stable and needs nothing from me.
- **Font** files (Latin and Latin-extended, which holds the rupee sign) are in the repo under the SIL Open
  Font License: no CDN request, works offline, no new package.
- The API gained fields only: `items` and bridge ids in the menu, `category` in shopping, `base` in dishes.

## Why
My problem is eating the same food every day. A week drawn in food colours answers "is this varied?"
before any number does.

## Trade-offs
- Colour is never the only signal: every tile also names its food.
- Beyond eight proteins, colours repeat. Add more to `SPARE` in `foods.js` if that gets confusing.
- No light theme, so it may be harder to read in direct sun. Revisit if that happens.
- Ticks on the shopping list are kept on the phone only, per week.
