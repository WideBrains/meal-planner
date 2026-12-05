# 0010: LLM failure handling (recipe writing)

Date: 2026-12-05
Status: accepted

## Context
The recipe draft depends on an external API that can be missing (no key), slow, down,
rate-limited, refuse, or return output that breaks our rules. The phone needs a clear
message in each case, and nothing wrong may be saved.

## Options considered
1. **Fail fast, no retries of our own.** Pros: simplest. Cons: an occasional
   rule-break (one gram number off) means I tap again by hand.
2. **One corrective retry**: send the model its reply plus the exact errors and ask for a
   corrected JSON; if it still fails, give up. Pros: fixes most rule-breaks in one round;
   bounded cost and time. Cons: a second call's latency when it happens.
3. **Repair in code** (overwrite the echoed grams, strip numbers from steps). Cons: hides
   the model getting it wrong and may leave steps that contradict the grams; violates
   "LLM output validated, never trusted".

## Decision
Option 2. Cases:
| Case | Retry? | HTTP | Message |
|---|---|---|---|
| Totals sent by the phone differ from a recompute from the DB | no LLM call | 422 | ingredient changed since solving, solve again |
| Candidate misses a current limit (settings changed) | no LLM call | 422 | which limit, by how much |
| `ANTHROPIC_API_KEY` not set | no | 503 | set it in backend/.env |
| Auth / bad request (our bug) | no | 502 | API error text |
| Network, timeout, 429, 5xx | SDK retries 2x with backoff | 502 | try again later |
| Refusal / hit max_tokens | no | 502 | model declined / too long |
| JSON invalid, schema error, quantities changed, stray grams | 1 corrective retry | 502 | each rule broken |
Saving (`POST /recipes`) recomputes totals and re-checks limits and step grams again, so an
edited or stale draft can't be saved.

## Why
One corrective round is the cheapest thing that recovers from the likely failure (a small
rule-break) without ever accepting or patching bad output.

## Trade-offs
Worst case is two LLM calls plus SDK retries (bounded by `LLM_TIMEOUT_S` per attempt).
Revisit the retry count (config `LLM_FIX_RETRIES`) if rule-breaks are common or rare.
