# 0016: Matching imported ingredient names to my database, and remembering matches

Date: 2026-12-05
Status: accepted

## Context
An imported line says "paneer cubes", "toor dal", "jeera" or "refined oil". It must map to
one of my ingredients (or to nothing) before macros and cost can be computed. The prompt:
LLM matching, confirm low-confidence matches once and cache the mapping; unknown
ingredients are flagged for me to add or ignore.

## Options considered
**Order of matching**
1. **Exact name (case-insensitive), then a saved mapping, then the LLM for what's left.**
   Pros: repeat imports cost no LLM calls; my confirmed choices always win. Cons: none worth
   noting.
2. LLM for every line. Cons: cost, and it could contradict a mapping I confirmed.

**What the LLM returns**: `{phrase, ingredient_id | null, confidence: high | low}` for each
phrase, given my ingredient list (id, name, category). Code checks every phrase is answered
once and every id exists; one corrective retry (0010).

**Storage of mappings**
1. **`ingredient_aliases` table**: phrase (normalised, unique) -> ingredient_id, or null
   meaning "ignore". Pros: `create_all` adds a new table without deleting the DB; one indexed
   lookup per phrase. Cons: one more table.
2. A JSON list of aliases on `Ingredient`. Cons: a new column (no migrations: delete the
   DB), no place to store "ignore", lookup means scanning every ingredient.

## Decision
Option 1 in both. High-confidence LLM matches are used and saved straight away; low ones are
shown as "confirm?" with the suggestion pre-selected, and saved when I confirm or pick
another ingredient. Unknown phrases show "Add ingredient" and "Ignore"; ignoring saves a
null mapping so the phrase is ignored next time too. If the matching call fails (no key, API
error), the import still returns, with only exact and saved matches and the reason shown.
Deleting an ingredient deletes its aliases.

## Why
Each phrase costs at most one LLM look and one tap from me, ever.

## Trade-offs
A high-confidence mistake is saved without asking; fixing it means picking the right
ingredient on a later import (which overwrites the mapping). Revisit if that happens often:
then save only confirmed matches. Phrases are normalised by case and spacing only, so
"onions" and "onion" are separate entries.
