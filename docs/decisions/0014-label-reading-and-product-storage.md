# 0014: Label photo reading, product explanation, and where judged products are stored

Date: 2026-12-05
Status: accepted

## Context
A product can be entered by typing label values or from a photo. The photo must be read by
the LLM (vision), then confirmed by me before anything is scored. After scoring, the LLM flags
ingredient-list red flags and writes a short explanation. Accepted products go into the
ingredient table with the role set. The ingredient table has no sugar, sodium or saturated fat
columns, and its columns mirror the seed CSV.

## Options considered
**Photo upload**
1. **Base64 JSON body, image shrunk on the phone with a canvas** (long edge 1568 px, JPEG).
   Pros: no new dependency (multipart needs `python-multipart`, resizing on the server needs
   Pillow); a few hundred KB per request, well under the API's 5 MB image limit. Cons: ~33%
   base64 overhead.
2. **Multipart upload, resize on the server**. Cons: two new dependencies.

**Reading the label**
1. **Sonnet with structured output; values copied as printed from the per-100 g column,
   null when not shown; salt converted to sodium in code** (sodium mg = salt g × 400).
   Pros: the model never does arithmetic; missing values stay visibly empty on the form.
2. Ask the model to convert per-serving values to per 100 g. Cons: an LLM computing numbers.

**Explanation and red flags**
1. **One Haiku call after scoring**, given the label, the code's verdict and reasons; returns
   `red_flags: [{term, reason}]` and `explanation`. Checks in code: every term must appear in
   the ingredient text; the explanation may contain no digits (numbers come from code and are
   shown beside it); one corrective retry (as 0010). If the call fails or there is no key, the
   verdict is still returned with a message instead of the explanation.
   Pros: judging never depends on the API; the model can't invent an ingredient or a number.
   Cons: the explanation can't quote figures.
2. Code-built explanation only. Pros: free. Cons: the prompt asks the LLM to write it, and
   flags need reading the ingredient text anyway.

**Storage of label extras (sugar, sodium, sat fat, verdict, ingredients)**
1. **A one-line summary in the ingredient's `notes`**. Pros: no schema change; visible on the
   existing ingredient form; the CSV mirror stays intact. Cons: not queryable; can't re-judge
   later without re-entering the label.
2. **A `products` table linked to the ingredient**. Pros: full label kept. Cons: a table and
   endpoints nothing else reads yet.

## Decision
Option 1 in each group. `POST /products/read-label` (photo → values, nothing saved),
`POST /products/judge` (confirmed values → verdict, metrics, flags, explanation),
`POST /products/save` (re-judges on the server with current settings, refuses a reject,
409 on a duplicate name, creates the ingredient with role = verdict and the price per kg
computed from price and pack size). Category and meal tags are chosen on the form.

## Why
Smallest path that keeps every number in code and lets the judge work offline.

## Trade-offs
Label extras are text in `notes`; move to option 2 if I want to filter or re-score products.
Revisit the photo path if labels need higher resolution than 1568 px to read.
