"""Rules for dishes the LLM writes for a new ingredient, checked before they join the dish book.

Pure functions, no database and no network. The model only chooses foods from my list, a name
and cooking steps; it never gives a gram, kcal or macro (app/planner.py sets those each day).
app/llm.py `write_dishes` calls `check_dishes` on every reply.
Decision: docs/decisions/0022-dish-book-and-bridges.md
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.config import DISH_MAX_STEPS, DISH_MIN_STEPS, MAIN_MEALS

# "100 g", "2 cups", "250 kcal": amounts belong to the planner. Times and temperatures are fine.
_AMOUNT = re.compile(
    r"\d\s*(g|gm|gms|grams?|kg|ml|l|litres?|kcal|calories|cups?|tbsp|tsp|tablespoons?|teaspoons?)\b",
    re.IGNORECASE,
)


class DishText(BaseModel):
    name: str = Field(min_length=3, max_length=80)
    meal_types: list[Literal[MAIN_MEALS]] = Field(min_length=1)
    ingredient_ids: list[int] = Field(min_length=2, max_length=10)
    steps: list[str] = Field(min_length=DISH_MIN_STEPS, max_length=DISH_MAX_STEPS)

    @field_validator("ingredient_ids")
    @classmethod
    def once_each(cls, v):
        return list(dict.fromkeys(v))


class DishReply(BaseModel):
    dishes: list[DishText] = Field(min_length=1)


def check_dishes(
    reply: DishReply, new_ids: set[int], valid_ids: set[int], taken: set[str]
) -> list[str]:
    """Every rule a JSON schema can't express. Returns readable errors for the fix round.

    `new_ids`: foods that need dishes (each must get at least one); `taken`: names in use.
    """
    errors = []
    seen = {n.lower() for n in taken}
    for d in reply.dishes:
        if d.name.lower() in seen:
            errors.append(f"{d.name}: this name is already used; write a different dish")
        seen.add(d.name.lower())
        if bad := [i for i in d.ingredient_ids if i not in valid_ids]:
            errors.append(f"{d.name}: unknown ingredient ids {bad}")
        if not new_ids & set(d.ingredient_ids):
            errors.append(f"{d.name}: uses none of the new ingredients")
        if any(_AMOUNT.search(s) for s in d.steps):
            errors.append(f"{d.name}: remove every amount (grams, ml, cups, spoons) from the steps")
    used = {i for d in reply.dishes for i in d.ingredient_ids}
    errors += [f"no dish uses new ingredient id {i}" for i in sorted(new_ids - used)]
    return errors
