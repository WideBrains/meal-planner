# 0022: Plan from a dish book, with bridges instead of a snack meal

Date: 2026-12-19
Status: accepted (supersedes 0021's planner; changes parts of 0012, 0017, 0018)

## Context
I'm bored of eating the same food and don't want to work out macros. My only job should be finding
base ingredients, added on any day. The planner from 0021 hit my targets but felt formulaic:
templates mixed random foods, a snack was forced in every day, and it leaned on a high-protein atta
I don't like. A trial with 8 packaged foods showed it also misused products (half a protein bar,
30 g of almond milk as a "main protein").

New limits: at most 1650 kcal, at least 130 g protein (aiming for 150), INR 280 a day, one whey
scoop at most. Monday to Saturday only. Eggs are fine, but not on Thursdays. Roti and rice are
optional. With one scoop and no atta, no combination of bases reached 150 g (the best averaged about
121 g before curd), so 130 is the floor and 150 the aim.

## Options considered
**Where meals come from**
1. **Templates over random foods (0021).** Pros: no writing. Cons: meals nobody would cook, no
   steps, foods need hand-sorting by name.
2. **Claude writes every week's menu.** Pros: most variety. Cons: cost and waiting each week, no
   plan when the API is down, and the model would be choosing numbers.
3. **A dish book: names, foods and steps without grams. Code picks dishes and sets grams.** Pros:
   real dishes with steps; planning is free, offline and fast; Claude is called once per new food.
   Cons: somebody has to write the dishes; variety is limited to the book.

**Topping up protein**
1. A fourth meal type. Cons: forces a snack on days that don't need one.
2. **Bridges added by the day's program only when they buy protein.** Pros: whey, curd and packaged
   products work the same way. Cons: one more concept.

## Decision
Dish book (`dish_ideas`, seeded with 67 dishes from `data/dishes_seed.csv`) plus bridges.
- **Planning** (`app/planner.py`): for each day draw three dishes at random, then one small integer
  program sets every gram and the bridges. Keep the first of 12 draws that reaches the floor, else
  the closest.
- **Variety** (`_choices`): a dish waits 14 days (7 if a meal would otherwise be empty); a base is
  used once a day, not in the same meal on neighbouring days, and on at most 4 days a week; one bean
  dish a day. A base's dishes share one chance, and a base rested longer is likelier.
- **Base and helping come from numbers.** The base is the protein food giving the most protein. A new
  food's range is capped at 30 g protein or 300 kcal, so nothing needs sorting by hand.
- **What counts as a bridge:** foods with that role, hung curd, and any food tagged only as a snack.
- **Bridges** are stored as a `menu_history` row with meal type `snack`, so totals, shopping and
  insights need no special case. One scoop, one curd bowl (100-250 g) and one packaged product a day
  at most; products come in whole servings.
- **New foods** (`llm.write_dishes`, Sonnet): the next time a week is planned, one call writes 6
  dishes for each new base, up to 5 foods. `app/dishes.py` refuses unknown ids, repeated names and
  any amount in the steps. If it fails, the week is planned anyway and the page says why.
- **Ratings:** More 2.5, normal 1, Less 0.3, Never 0, on dishes and on foods. Never on the Menu page
  also swaps the dish out of this week.
- **Products** (`fit_product`): plan 10 random days, force the product in, count the days that still
  meet my limits: 80% = fits, 30% = some days. The example day before and after shows what changes.
- Hung curd is made at home, so the shopping list shows the milk (2.5 ml per g).
- Opening the app plans the current week if it's empty. Ingredients never change a planned week.
- New tables only (`dish_ideas`, `planned_dishes`, `food_prefs`): there are no migrations (0001).

## Why
Measured with the seed foods and book:
- 15 runs of 4 weeks (360 days): none below 130 g, average 142 g; average 1609 kcal, never over
  1650; average INR 268, never over 280. No eggs on Thursdays; no dish back within 14 days. Under
  1 s per week on my laptop.
- At INR 250 a day, 16 of 252 trial days fell short by up to 7.4 g; at 280 none did.
- Without the 80 g limit on dry pulses the planner gave up to 200 g a day.
- A real call for one new food took 8 s, about 2,500 tokens in and 900 out: about USD 0.014.
- Import's density is now 8 g per 100 kcal: on 48 planned days, the other two meals plus curd gave
  8.2 at the median.

## Trade-offs
- The target is still tight: whey is on about 80% of days, curd on 90%, and paneer, tofu and soya
  on about 3 days a week each. More dense proteins (tempeh, skyr) would loosen it.
- Hung curd's values are estimates (1 litre of milk gives 400 g, 90% of the protein kept). Weigh a
  batch and correct them: curd carries a lot of each day.
- The paneer price is a placeholder.
- Claude's dishes are checked for rules, not taste; that's what Less and Never are for.
- A product is tried on its own, not inside a dish, so the verdict for a base is cautious.
- Deleting a food deletes its dishes.
- Revisit if days start falling short, or if the book feels repetitive: write more dishes per food
  (`DISHES_PER_FOOD`).
