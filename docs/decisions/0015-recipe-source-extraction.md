# 0015: Getting ingredient lines out of a blog, YouTube video or pasted caption

Date: 2026-12-05
Status: accepted

## Context
Phase 6 imports a recipe from a blog URL, a YouTube URL or pasted text (Instagram captions:
no scraping). The result is a list of ingredient lines with amounts, which code then matches
to my database (0016) and converts to grams (0017). CLAUDE.md: the LLM never produces final
numbers, and its output is JSON validated with pydantic.

## Options considered
**Blog pages**
1. **JSON-LD `Recipe` first, LLM on the page text as fallback.** Most recipe blogs (WordPress
   recipe plugins) embed schema.org JSON-LD with `recipeIngredient` and `recipeYield`.
   Pros: no LLM call for most blogs; exact author text. Cons: some blogs have none.
2. LLM on every page. Pros: one path. Cons: cost and latency on every import, and a chance
   to misread a list that is already structured.

**Parsing HTML**: stdlib `html.parser` (collect `application/ld+json` scripts, the title and
visible text) vs BeautifulSoup / extruct. Stdlib needs no dependency and the job is small.

**Fetching**: `httpx` (already installed as a dev dependency, moved to main) vs stdlib
`urllib`. httpx gives timeouts, redirects and streaming with a byte cap in a few lines.

**YouTube**
1. **Transcript via `youtube-transcript-api` plus the description read from the watch
   page's embedded JSON (`shortDescription`)**. Pros: no API key; the description usually
   holds the ingredient list with amounts. Cons: the page format can change (then the
   transcript alone is used, with a warning); YouTube often blocks transcript requests from
   cloud server IPs, so after deploy (Phase 8) it may only work locally.
2. YouTube Data API for the description. Pros: stable. Cons: a key, an env var, a quota.

**How the LLM reports amounts** (no JSON-LD)
1. **The LLM copies text; code reads the numbers.** Each line is `{name, amount_text}`, with
   `amount_text` copied word for word from the source ("2 tbsp", "1½ cups", "a pinch").
   Code checks every `amount_text` (and `servings_text`) appears in the source, then parses
   it. Pros: the model never outputs a quantity and can't invent one (invented text fails the
   check). Cons: spoken amounts in Hindi ("do chammach") don't parse and are left for me to
   type; one corrective retry when the model paraphrases instead of copying.
2. The LLM returns `{name, quantity, unit}`. Pros: simpler. Cons: an LLM producing numbers;
   an invented amount is undetectable.

## Decision
Blog: option 1 (JSON-LD, else LLM). Stdlib HTML parsing, httpx fetching (15 s timeout,
2 MB cap). YouTube: option 1 (description + transcript, languages en then hi). Instagram
URLs are refused with "paste the caption"; pasted text goes straight to the LLM. Amounts:
option 1. Model: `claude-haiku-5-5` (extraction), structured output, one corrective retry
(as 0010). The `name` may be translated to English (needed for matching) and is not checked.
Source text sent to the LLM is capped at `IMPORT_MAX_SOURCE_CHARS`.

## Why
Every number still comes from code reading the author's own words, and the common case
(a blog with JSON-LD) needs no LLM for extraction at all.

## Trade-offs
Pages that need JavaScript to render, or block bots, can't be fetched: paste the text.
URLs are fetched as given; there is no private-address block yet, which matters once the
API is hosted (Phase 8). Revisit the description scrape if it breaks often.
