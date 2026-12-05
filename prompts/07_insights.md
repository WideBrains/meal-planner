Read CLAUDE.md, docs/ARCHITECTURE.md and docs/decisions/. PHASE 7 ONLY. Plan mode first.

Goal: insights per meal type.
- Per meal type: average kcal, protein and cost; most-used ingredients; cost per gram of protein
  by source; cheapest protein sources; days where limits were missed.
- Numbers computed in code. Optionally one LLM call to write a short weekly summary from the
  computed numbers (it must not introduce new numbers).
- One simple page, mobile-first. Update docs. Stop after.
