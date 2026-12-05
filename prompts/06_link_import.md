Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 6 ONLY. Plan mode first.

Goal: paste a recipe link or text, get a macro and budget verdict.
- Blog URL: fetch and parse JSON-LD Recipe schema; LLM extraction as fallback.
- YouTube URL: transcript (youtube-transcript-api) plus description, LLM extracts ingredients.
- Instagram: no scraping. Accept pasted caption text only.
- Map extracted ingredients to my database (LLM matching, then confirm low-confidence matches once
  and cache the mapping). Unknown ingredients are flagged for me to add or ignore.
- Convert units (tbsp, cup, piece) to grams in code using a small conversion table.
- Output: macros per serving, cost per serving, fits/does not fit my meal limits and budget,
  and optional solver tweaks to make it fit.
- pytest tests for parsing and unit conversion. Update docs. Stop after.
