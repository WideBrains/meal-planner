"""Insights per meal type (Phase 7): averages, ingredient use, protein cost, missed limits.

Pure functions over planned meals (`menu_history` rows: there is no log of what I ate). Every
slot is recomputed from its recipe items x the current ingredient table and checked against
the current settings, so a price change shows up here; that is also why these figures can
differ from the Menu page, which shows each recipe's saved totals. app/main.py loads the rows
and calls `build_insights`. The optional summary (app/llm.py `summarize_insights`) only
rewords these numbers; `check_summary` proves it introduced none.
Decision: docs/decisions/0018-insights.md
"""

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.config import (
    BRIDGE_ROUND_G,
    INSIGHTS_PROTEIN_CATEGORIES,
    INSIGHTS_SUMMARY_MAX_CHARS,
    INSIGHTS_SUMMARY_MAX_MISSES,
    INSIGHTS_TOP_N,
    MEAL_TAGS,
)
from app.menu import BridgeItem, bridge_suggestions

_TOL = 1e-6  # float noise when comparing sums with limits, as in menu.py

Planned = tuple[date, str, int]  # (date, meal type, recipe id)


@dataclass(frozen=True)
class InsightIngredient:
    """An ingredient as the insights need it (values per 100 g, price per kg)."""

    id: int
    name: str
    role: str
    category: str
    meal_tags: tuple[str, ...]
    kcal: float
    protein_g: float
    price_inr_per_kg: float


@dataclass(frozen=True)
class InsightLimits:
    meal: dict[str, tuple[float, float]]  # meal type -> (kcal cap, protein floor)
    daily_kcal_max: float
    daily_protein_min: float
    daily_budget_inr: float


class UsedIngredient(BaseModel):
    name: str
    meals: int  # planned meals it appears in
    grams: int  # total raw/dry grams over the window


class ProteinSource(BaseModel):
    name: str
    protein_g: float
    share_pct: float  # of all protein in this meal type's planned meals
    cost_inr: float
    # None for the "other ingredients" row: grains and vegetables are bought for other reasons.
    inr_per_g_protein: float | None


class CheapSource(BaseModel):
    name: str
    role: str
    protein_per_100g: float
    inr_per_g_protein: float
    used: bool  # appears in this meal type's planned meals in the window


class MealInsight(BaseModel):
    meal_type: str
    meals: int
    avg_kcal: float
    avg_protein_g: float
    avg_cost_inr: float
    most_used: list[UsedIngredient]
    protein_sources: list[ProteinSource]
    cheapest: list[CheapSource]


class Miss(BaseModel):
    meal_type: str | None  # None = a daily limit
    limit: str  # "kcal cap" | "protein floor" | "daily kcal cap" | ...
    value: float
    bound: float
    gap: float  # always positive: how far past the limit
    note: str | None = None


class MissedDay(BaseModel):
    date: date
    misses: list[Miss]


class InsightsOut(BaseModel):
    start: date  # the selected week's first day
    first: date  # window start
    last: date  # window end
    weeks: int
    planned_meals: int
    complete_days: int  # days with all four meals planned: only these get daily checks
    meal_types: list[MealInsight]
    missed_days: list[MissedDay]


def window(start: date, weeks: int) -> tuple[date, date]:
    """The selected week, or that week plus the weeks before it (decision 0018)."""
    return start - timedelta(days=7 * (weeks - 1)), start + timedelta(days=6)


def is_protein_source(ing: InsightIngredient) -> bool:
    return ing.category in INSIGHTS_PROTEIN_CATEGORIES or ing.role == "bridge"


def inr_per_g_protein(ing: InsightIngredient) -> float:
    # 1 kg costs price_inr_per_kg and holds protein_g x 10 grams of protein.
    return ing.price_inr_per_kg / (ing.protein_g * 10)


def meal_values(items: list[tuple[int, int]], ingredients: dict[int, InsightIngredient]) -> dict:
    """kcal, protein and cost of one planned meal from its items' grams (same maths as
    solver.evaluate: per 100 g values x grams / 100, price per kg x grams / 1000)."""
    kcal = protein = cost = 0.0
    for ing_id, g in items:
        ing = ingredients[ing_id]
        kcal += ing.kcal * g / 100
        protein += ing.protein_g * g / 100
        cost += ing.price_inr_per_kg * g / 1000
    return {"kcal": kcal, "protein_g": protein, "cost_inr": cost}


def ingredient_usage(
    recipe_ids: list[int],
    items: dict[int, list[tuple[int, int]]],
    ingredients: dict[int, InsightIngredient],
) -> list[UsedIngredient]:
    """Most-used ingredients over these planned meals: by meals it appears in, then grams.

    An ingredient listed twice in one recipe counts as one meal. Sorted by meals, grams
    (both descending), then name, so ties are stable.
    """
    meals: dict[int, int] = {}
    grams: dict[int, int] = {}
    for rid in recipe_ids:
        seen = set()
        for ing_id, g in items.get(rid, []):
            grams[ing_id] = grams.get(ing_id, 0) + g
            if ing_id not in seen:
                meals[ing_id] = meals.get(ing_id, 0) + 1
                seen.add(ing_id)
    ranked = sorted(meals, key=lambda i: (-meals[i], -grams[i], ingredients[i].name))
    return [
        UsedIngredient(name=ingredients[i].name, meals=meals[i], grams=grams[i])
        for i in ranked[:INSIGHTS_TOP_N]
    ]


def protein_sources(
    recipe_ids: list[int],
    items: dict[int, list[tuple[int, int]]],
    ingredients: dict[int, InsightIngredient],
) -> list[ProteinSource]:
    """Protein grams, share and cost per protein source used; the rest as one "other" row.

    Approach: sum grams per ingredient, then protein and cost from the totals. INR per g
    protein is cost / protein (for one ingredient this equals its price ratio; the row adds
    how much of my protein it actually supplied). Sorted by protein supplied, largest first.
    Edge cases: no protein at all -> empty list; "other" is left out when it's 0 g.
    """
    grams: dict[int, int] = {}
    for rid in recipe_ids:
        for ing_id, g in items.get(rid, []):
            grams[ing_id] = grams.get(ing_id, 0) + g
    total = sum(ingredients[i].protein_g * g / 100 for i, g in grams.items())
    if total <= _TOL:
        return []
    rows = []
    other_protein = other_cost = 0.0
    for i, g in grams.items():
        ing = ingredients[i]
        protein = ing.protein_g * g / 100
        cost = ing.price_inr_per_kg * g / 1000
        if is_protein_source(ing) and protein > _TOL:
            rows.append((protein, cost, ing.name))
        else:
            other_protein += protein
            other_cost += cost
    out = [
        ProteinSource(
            name=name,
            protein_g=round(p, 1),
            share_pct=round(100 * p / total, 1),
            cost_inr=round(c, 2),
            inr_per_g_protein=round(c / p, 2),
        )
        for p, c, name in sorted(rows, key=lambda r: (-r[0], r[2]))
    ]
    if other_protein > _TOL:
        out.append(
            ProteinSource(
                name="Other ingredients",
                protein_g=round(other_protein, 1),
                share_pct=round(100 * other_protein / total, 1),
                cost_inr=round(other_cost, 2),
                inr_per_g_protein=None,
            )
        )
    return out


def cheapest_protein(
    meal: str, ingredients: dict[int, InsightIngredient], used: set[int]
) -> list[CheapSource]:
    """Protein sources I could use for this meal, cheapest per gram of protein first.

    Candidates: base or bridge role, tagged for the meal, protein source (category / bridge).
    Edge cases: no protein or no price (0 = not filled in) can't be ranked, so left out.
    """
    pool = [
        ing
        for ing in ingredients.values()
        if ing.role in ("base", "bridge")
        and meal in ing.meal_tags
        and is_protein_source(ing)
        and ing.protein_g > 0
        and ing.price_inr_per_kg > 0
    ]
    pool.sort(key=lambda i: (inr_per_g_protein(i), i.name))
    return [
        CheapSource(
            name=i.name,
            role=i.role,
            protein_per_100g=i.protein_g,
            inr_per_g_protein=round(inr_per_g_protein(i), 2),
            used=i.id in used,
        )
        for i in pool[:INSIGHTS_TOP_N]
    ]


def _miss(meal, limit, value, bound, note=None) -> Miss:
    return Miss(
        meal_type=meal,
        limit=limit,
        value=round(value, 2 if "budget" in limit else 1),
        bound=bound,
        gap=round(abs(value - bound), 2 if "budget" in limit else 1),
        note=note,
    )


def missed_limits(
    values: dict[tuple[date, str], dict],
    limits: InsightLimits,
    bridges: list[BridgeItem],
    first: date,
) -> list[MissedDay]:
    """Every limit a planned day missed, checked in plain Python against current settings.

    Per meal: over its kcal cap, under its protein floor. Per complete day (all four meals
    planned; a half-planned day would always look short): over the daily kcal cap, under the
    daily protein floor, over the daily budget. A daily protein miss says whether a bridge item
    would close it, via menu.bridge_suggestions with each 7-day block's remaining budget (the
    same room the Menu page uses when the block is the selected week).
    Edge cases: a day with no misses is left out; days come back in date order.
    """
    by_day: dict[date, dict[str, dict]] = {}
    for (d, meal), v in values.items():
        by_day.setdefault(d, {})[meal] = v
    complete = {d: m for d, m in by_day.items() if len(m) == len(MEAL_TAGS)}
    totals = {
        d: {k: sum(v[k] for v in meals.values()) for k in ("kcal", "protein_g", "cost_inr")}
        for d, meals in complete.items()
    }

    # Bridge notes, one 7-day block at a time so the budget room is per week.
    notes: dict[date, str] = {}
    blocks: dict[int, list[date]] = {}
    for d in by_day:
        blocks.setdefault((d - first).days // 7, []).append(d)
    for days in blocks.values():
        spent = sum(v["cost_inr"] for d in days for v in by_day[d].values())
        short = {
            d: limits.daily_protein_min - totals[d]["protein_g"]
            for d in days
            if d in totals and totals[d]["protein_g"] < limits.daily_protein_min - _TOL
        }
        found = bridge_suggestions(
            short,
            {d: totals[d]["kcal"] for d in short},
            limits.daily_kcal_max,
            7 * limits.daily_budget_inr - spent,
            bridges,
            BRIDGE_ROUND_G,
        )
        for d, b in found.items():
            notes[d] = (
                f"{b.grams} g {b.name} would close it (+{b.protein_g} g protein, "
                f"{b.kcal} kcal, INR {b.cost_inr})"
                if b
                else "No bridge item fits this day's kcal or the week's budget"
            )

    out = []
    for d in sorted(by_day):
        misses = []
        for meal in MEAL_TAGS:
            v = by_day[d].get(meal)
            if v is None:
                continue
            kcal_max, protein_min = limits.meal[meal]
            if v["kcal"] > kcal_max + _TOL:
                misses.append(_miss(meal, "kcal cap", v["kcal"], kcal_max))
            if v["protein_g"] < protein_min - _TOL:
                misses.append(_miss(meal, "protein floor", v["protein_g"], protein_min))
        t = totals.get(d)
        if t is not None:
            if t["kcal"] > limits.daily_kcal_max + _TOL:
                misses.append(_miss(None, "daily kcal cap", t["kcal"], limits.daily_kcal_max))
            if t["protein_g"] < limits.daily_protein_min - _TOL:
                misses.append(
                    _miss(
                        None,
                        "daily protein floor",
                        t["protein_g"],
                        limits.daily_protein_min,
                        notes.get(d),
                    )
                )
            if t["cost_inr"] > limits.daily_budget_inr + _TOL:
                misses.append(_miss(None, "daily budget", t["cost_inr"], limits.daily_budget_inr))
        if misses:
            out.append(MissedDay(date=d, misses=misses))
    return out


def build_insights(
    planned: list[Planned],
    items: dict[int, list[tuple[int, int]]],
    ingredients: dict[int, InsightIngredient],
    limits: InsightLimits,
    bridges: list[BridgeItem],
    start: date,
    weeks: int,
) -> InsightsOut:
    """Everything the Insights page shows, for planned meals inside the window.

    `planned` may include rows outside the window (they're dropped); `items` maps recipe id ->
    (ingredient id, grams) per serving. Averages are over planned meals of that meal type; a
    meal type with none gets zeros and empty lists, not an error.
    """
    first, last = window(start, weeks)
    planned = [p for p in planned if first <= p[0] <= last]
    values = {(d, meal): meal_values(items.get(rid, []), ingredients) for d, meal, rid in planned}
    meal_types = []
    for meal in MEAL_TAGS:
        rids = [rid for _d, m, rid in planned if m == meal]
        vals = [v for (_d, m), v in values.items() if m == meal]
        n = len(vals)
        used = {i for rid in rids for i, _g in items.get(rid, [])}
        meal_types.append(
            MealInsight(
                meal_type=meal,
                meals=n,
                avg_kcal=round(sum(v["kcal"] for v in vals) / n, 1) if n else 0,
                avg_protein_g=round(sum(v["protein_g"] for v in vals) / n, 1) if n else 0,
                avg_cost_inr=round(sum(v["cost_inr"] for v in vals) / n, 2) if n else 0,
                most_used=ingredient_usage(rids, items, ingredients),
                protein_sources=protein_sources(rids, items, ingredients),
                cheapest=cheapest_protein(meal, ingredients, used),
            )
        )
    days: dict[date, int] = {}
    for d, _m, _r in planned:
        days[d] = days.get(d, 0) + 1
    return InsightsOut(
        start=start,
        first=first,
        last=last,
        weeks=weeks,
        planned_meals=len(planned),
        complete_days=sum(1 for c in days.values() if c == len(MEAL_TAGS)),
        meal_types=meal_types,
        missed_days=missed_limits(values, limits, bridges, first),
    )


# --- optional LLM summary --------------------------------------------------------------


def day_label(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def summary_facts(out: InsightsOut) -> dict:
    """The computed insights, trimmed to what a paragraph needs. The model sees only this, and
    `check_summary` allows only the numbers in it."""
    misses = [
        {"day": day_label(md.date), "meal": m.meal_type or "whole day", **m.model_dump()}
        for md in out.missed_days
        for m in md.misses
    ]
    for m in misses:
        del m["meal_type"]
    return {
        "window": f"{day_label(out.first)} to {day_label(out.last)}",
        "planned_meals": out.planned_meals,
        "meal_types": [
            {
                "meal_type": mi.meal_type,
                "meals": mi.meals,
                "avg_kcal": mi.avg_kcal,
                "avg_protein_g": mi.avg_protein_g,
                "avg_cost_inr": mi.avg_cost_inr,
                "most_used": [u.name for u in mi.most_used],
                "protein_sources": [s.model_dump() for s in mi.protein_sources],
                "cheapest_protein": [c.model_dump() for c in mi.cheapest],
            }
            for mi in out.meal_types
            if mi.meals
        ],
        "missed_limits": misses[:INSIGHTS_SUMMARY_MAX_MISSES],
        "missed_limits_total": len(misses),
    }


class SummaryReply(BaseModel):
    summary: str = Field(min_length=1, max_length=INSIGHTS_SUMMARY_MAX_CHARS)


# "1,950" is one number; strip thousands separators before finding numbers.
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    """Every number written in `text`, as floats so "23" and "23.0" are the same number."""
    return {float(n) for n in _NUMBER.findall(_THOUSANDS.sub("", text))}


def check_summary(reply: SummaryReply, prompt: str) -> list[str]:
    """Every number in the summary must be one the model was given (decision 0018).

    Approach: compare number sets, not strings, so formatting ("23" vs 23.0) doesn't matter
    but rounding (23.4 -> 23) or arithmetic (a new total or difference) does.
    Rejected: no digits at all (as products.check_product_notes): too vague to be useful.
    Edge case: a number in the facts for another reason (a day of the month) is allowed.
    """
    new = sorted(numbers_in(reply.summary) - numbers_in(prompt))
    if not new:
        return []
    shown = ", ".join(f"{n:g}" for n in new)
    return [
        f"summary: these numbers are not in the data: {shown}. Use only numbers copied exactly "
        "from the data, or write without them"
    ]


def facts_json(facts: dict) -> str:
    return json.dumps(facts, ensure_ascii=False, default=str)
