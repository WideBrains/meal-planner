# 0009: Recipe-writing prompt, model and LLM client

Date: 2026-12-05
Status: accepted

## Context
Given a solved ingredient list with exact grams, the LLM writes a dish name, method steps
and prep time. CLAUDE.md: the LLM never produces final numbers, output is JSON validated by
pydantic, and macros are recomputed in code. The quantities must reach the plate unchanged:
if a step says "add 40 g oats" while the plan says 60 g, the plan's macros are wrong.

## Options considered
**How to get JSON back**
1. Forced tool call (`tool_choice` = the tool). Cons: Claude Sonnet 5.5 rejects forced
   `tool_choice` with a 400, so this does not work on the configured model.
2. Structured outputs (`output_config.format` with a JSON schema). Pros: the API guarantees
   the reply parses and has the required fields; one plain request. Cons: the schema can't
   express every rule (grams must match, no stray numbers), so code must check anyway.
3. "Reply with JSON only" in the prompt. Cons: can come back wrapped in prose or truncated;
   more retries.

**Should the LLM see / return quantities?**
1. Send grams and ask for an echo `items: [{name, grams}]`, then compare exactly in code.
   Pros: a cheap, explicit check that the model read the list right; any drift is caught.
   Cons: a few more output tokens.
2. Send names only. Cons: the steps can't be sized sensibly ("a pinch" vs "a bowl").
3. Return only name/steps. Cons: nothing to check quantities against except free text.

**Model**: CLAUDE.md fixes two: claude-haiku-5-5 for extraction/matching, claude-sonnet-5-5
for label vision and recipe ideation. Writing a dish from fixed ingredients is ideation.

**Client**: official `anthropic` SDK vs hand-written `httpx` calls. SDK pros: typed errors,
built-in retry with backoff for 429/5xx/timeouts, `output_config` support; one dependency,
approved for this phase. httpx pros: no new dependency. Cons: ~30 lines of request and error
handling to own and keep current with API changes.

## Decision
- `anthropic` SDK (dependency, approved), model `MODEL_IDEATION` = claude-sonnet-5-5 from
  `app/config.py`, effort `low` (short writing task; keeps the phone waiting less).
- Structured outputs with a hand-written JSON schema; then pydantic (`RecipeText`) validates
  again, and `app/recipes.py` checks: echoed items match the input exactly (names, grams,
  nothing missing or extra) and every gram amount written in a step is one of the input
  grams.
- Prompt text lives only in `app/prompts.py`, each instruction commented. The prompt sends
  name, category and raw/dry grams per ingredient, the meal type, and says: use exactly
  these, add only water, salt and dry spices (no kcal worth counting), no oil or other
  ingredient that isn't listed, don't restate quantities except as given, grams are raw/dry,
  vegetarian, Indian home kitchen, short steps.
- No server-side refusal fallback: a refusal on a vegetarian recipe is very unlikely, and
  the beta parameter can't be tested here without a key. A refusal is reported as an error.

## Why
Structured outputs is the only JSON-guaranteeing option that works on Sonnet 5.5, and the
item echo turns "the LLM must not change quantities" into a comparison code can do.

## Trade-offs
"Water, salt and dry spices" are untracked; their kcal are negligible. A step that changes a
quantity in words ("half the onion") is not caught by the gram check; the echo check plus
the instruction is the defence. Revisit: add refusal fallbacks if refusals ever appear;
switch to Haiku if Sonnet's latency or cost is a problem and quality holds.
