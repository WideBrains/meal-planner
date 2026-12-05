"""Insights (Phase 7): missed-limit checks at their boundaries, protein-cost maths, the
protein-source rule, an empty window, and the summary's number check with a fake API call.

Counted under "menu rules" (CLAUDE.md): missed limits re-check the menu's limits.
No network and no database: ingredients and planned meals are built in code.
"""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import llm
from app.config import MEAL_TAGS
from app.insights import (
    InsightIngredient,
    InsightLimits,
    SummaryReply,
    build_insights,
    cheapest_protein,
    check_summary,
    facts_json,
    missed_limits,
    numbers_in,
    protein_sources,
    summary_facts,
    window,
)
from app.menu import BridgeItem
from app.prompts import insights_user_prompt

MON = date(2026, 12, 7)


def ing(id, name, category="protein", role="base", tags=MEAL_TAGS, kcal=100, protein=10, price=100):
    return InsightIngredient(id, name, role, category, tuple(tags), kcal, protein, price)


# Per 100 g. Paneer: INR 380/kg, 18 g protein -> 380 / 180 = INR 2.11 per g protein.
PANEER = ing(1, "Paneer", kcal=265, protein=18, price=380)
SOYA = ing(2, "Soya", kcal=345, protein=52, price=140, tags=("lunch", "dinner"))
RICE = ing(3, "Rice", category="carb", kcal=350, protein=7, price=60)
WHEY = ing(4, "Whey", category="other", role="bridge", kcal=400, protein=80, price=2000)
OIL = ing(5, "Oil", category="fat", role="flavour", kcal=900, protein=0, price=150)
INGS = {i.id: i for i in (PANEER, SOYA, RICE, WHEY, OIL)}

LIMITS = InsightLimits(
    meal={m: (500.0, 20.0) for m in MEAL_TAGS},
    daily_kcal_max=2000.0,
    daily_protein_min=80.0,
    daily_budget_inr=200.0,
)


def vals(kcal, protein, cost):
    return {"kcal": kcal, "protein_g": protein, "cost_inr": cost}


def full_day(d, kcal=400, protein=20, cost=40):
    return {(d, m): vals(kcal, protein, cost) for m in MEAL_TAGS}


# --- window -------------------------------------------------------------------------------


def test_window_one_and_four_weeks():
    assert window(MON, 1) == (MON, MON + timedelta(days=6))
    assert window(MON, 4) == (MON - timedelta(days=21), MON + timedelta(days=6))


# --- missed limits ------------------------------------------------------------------------


def test_meal_limits_exactly_at_bound_are_not_missed():
    values = full_day(MON, kcal=500, protein=20)  # day: 2000 kcal, 80 g, INR 160
    assert missed_limits(values, LIMITS, [], MON) == []


def test_meal_over_cap_and_under_floor():
    values = full_day(MON)
    values[(MON, "lunch")] = vals(500.5, 19.9, 40)
    out = missed_limits(values, LIMITS, [], MON)
    misses = {(x.meal_type, x.limit): x for x in out[0].misses}
    assert misses[("lunch", "kcal cap")].gap == 0.5
    assert misses[("lunch", "protein floor")].gap == 0.1
    assert ("breakfast", "kcal cap") not in misses


def test_daily_limits_only_on_complete_days():
    values = full_day(MON, protein=20)
    values[(MON, "snack")] = vals(400, 15, 40)  # day 75 g < 80, and the snack < 20
    tue = MON + timedelta(days=1)
    values[(tue, "lunch")] = vals(400, 20, 40)  # half-planned day: no daily checks
    out = missed_limits(values, LIMITS, [], MON)
    assert [d.date for d in out] == [MON]
    daily = [x for x in out[0].misses if x.meal_type is None]
    assert [(x.limit, x.gap) for x in daily] == [("daily protein floor", 5.0)]
    assert daily[0].note.startswith("No bridge item fits")


def test_daily_kcal_and_budget():
    values = full_day(MON, kcal=500, protein=25, cost=50.01)  # 2000 kcal ok; INR 200.04
    values[(MON, "dinner")] = vals(500.1, 25, 50.01)
    limits = InsightLimits(LIMITS.meal | {"dinner": (600.0, 20.0)}, 2000.0, 80.0, 200.0)
    out = missed_limits(values, limits, [], MON)
    got = {x.limit: x.gap for x in out[0].misses}
    assert got == {"daily kcal cap": 0.1, "daily budget": 0.04}


def test_daily_protein_miss_names_the_bridge():
    values = full_day(MON, protein=19)  # 76 g: 4 g short; meals also short
    bridge = BridgeItem(id=4, name="Whey", kcal=400, protein_g=80, price_inr_per_kg=2000)
    out = missed_limits(values, LIMITS, [bridge], MON)
    note = next(x.note for x in out[0].misses if x.limit == "daily protein floor")
    assert note.startswith("5 g Whey would close it")  # 4 g / 0.8 = 5 g, rounded up to 5


# --- protein maths ------------------------------------------------------------------------


def test_protein_sources_cost_share_and_other_row():
    items = {10: [(1, 100), (3, 100), (5, 10)]}  # paneer 18 g P, rice 7 g P, oil 0
    out = protein_sources([10, 10], items, INGS)  # twice: 36 g + 14 g = 50 g
    paneer, other = out
    assert (paneer.name, paneer.protein_g, paneer.share_pct) == ("Paneer", 36.0, 72.0)
    assert paneer.cost_inr == 76.0 and paneer.inr_per_g_protein == 2.11
    assert (other.name, other.protein_g, other.inr_per_g_protein) == ("Other ingredients", 14, None)
    assert other.cost_inr == 15.0  # rice 2 x INR 6 + oil 2 x INR 1.5


def test_cheapest_uses_category_not_a_cutoff():
    # Rice (7 g/100 g) would be cheapest per g protein but is a carb: not a protein source.
    out = cheapest_protein("lunch", INGS, used={1})
    assert [(c.name, c.inr_per_g_protein, c.used) for c in out] == [
        ("Soya", 0.27, False),
        ("Paneer", 2.11, True),
        ("Whey", 2.5, False),
    ]
    assert [c.name for c in cheapest_protein("snack", INGS, set())] == ["Paneer", "Whey"]


def test_empty_window():
    out = build_insights([], {}, INGS, LIMITS, [], MON, 1)
    assert out.planned_meals == 0 and out.missed_days == []
    assert all(m.meals == 0 and m.avg_kcal == 0 and m.most_used == [] for m in out.meal_types)


def test_build_averages_drop_rows_outside_window_and_rank_usage():
    items = {10: [(1, 100), (3, 100)], 11: [(2, 50), (3, 150)]}
    planned = [
        (MON, "lunch", 10),
        (MON + timedelta(days=1), "lunch", 11),
        (MON + timedelta(days=7), "lunch", 10),  # next week: outside a 1-week window
    ]
    out = build_insights(planned, items, INGS, LIMITS, [], MON, 1)
    lunch = next(m for m in out.meal_types if m.meal_type == "lunch")
    # Meal 10: 265 + 350 = 615 kcal, 25 g P, INR 44; meal 11: 172.5 + 525 = 697.5, 36.5, 16.
    assert (lunch.meals, lunch.avg_kcal, lunch.avg_protein_g, lunch.avg_cost_inr) == (
        2,
        656.2,
        30.8,
        30.0,
    )
    assert [(u.name, u.meals, u.grams) for u in lunch.most_used][0] == ("Rice", 2, 250)
    assert {(d.date, x.limit) for d in out.missed_days for x in d.misses} == {
        (MON, "kcal cap"),
        (MON + timedelta(days=1), "kcal cap"),
    }


# --- summary number check -----------------------------------------------------------------


def test_numbers_in_handles_formats():
    assert numbers_in("1,950 kcal, 23.0 g and 23 g, ₹2.11/g") == {1950.0, 23.0, 2.11}


def test_check_summary_allows_copied_and_refuses_new_numbers():
    prompt = insights_user_prompt(json.dumps({"avg_kcal": 656.2, "avg_cost_inr": 30.0}))
    assert check_summary(SummaryReply(summary="Lunch averaged 656.2 kcal for ₹30."), prompt) == []
    errors = check_summary(SummaryReply(summary="Lunch averaged about 656 kcal."), prompt)
    assert "656" in errors[0]


def fake_api(monkeypatch, replies: list[str]) -> list:
    monkeypatch.setattr(llm, "ANTHROPIC_API_KEY", "test-key")
    calls = []

    def _call(_client, messages, **kwargs):
        calls.append((messages, kwargs))
        text = SimpleNamespace(type="text", text=replies[len(calls) - 1])
        return SimpleNamespace(stop_reason="end_turn", content=[text])

    monkeypatch.setattr(llm, "_call", _call)
    return calls


def _facts():
    items = {10: [(1, 100), (3, 100)]}
    out = build_insights([(MON, "lunch", 10)], items, INGS, LIMITS, [], MON, 1)
    return facts_json(summary_facts(out))


def test_summary_retries_once_then_succeeds(monkeypatch):
    calls = fake_api(
        monkeypatch,
        [
            json.dumps({"summary": "Lunch cost 44 rupees and gave 99 g protein."}),
            json.dumps({"summary": "Lunch gave 25 g protein and ran over its kcal cap."}),
        ],
    )
    assert llm.summarize_insights(_facts()).startswith("Lunch gave 25 g")
    assert len(calls) == 2
    assert calls[0][1]["model"] == llm.MODEL_EXTRACTION
    assert "99" in calls[1][0][-1]["content"]


def test_summary_gives_up_after_one_retry(monkeypatch):
    bad = json.dumps({"summary": "You spent 12345 rupees."})
    fake_api(monkeypatch, [bad, bad])
    with pytest.raises(llm.LLMFailed):
        llm.summarize_insights(_facts())
