"""Recipe import (Phase 6): source detection, fetching, JSON-LD and amount parsing, unit
conversion, the per-serving verdict.

How it fits: POST /import/extract in main.py detects the source, fetches it (functions at the
bottom of this file), takes ingredient lines from JSON-LD or from the LLM (app/llm.py, which
only copies text: `check_extraction` proves it), matches names to my ingredients (decision
0016) and converts amounts to grams here. POST /import/check recomputes per-serving totals
from the database and judges whether a day can absorb them; app/solver.py `tweak` suggests changes.
Everything except the fetch functions is pure and tested without network or database.
Decisions: docs/decisions/0015-recipe-source-extraction.md,
           docs/decisions/0016-ingredient-matching-and-alias-cache.md,
           docs/decisions/0017-unit-conversion-verdict-and-tweaks.md,
           docs/decisions/0021-daily-only-limits-whole-day-planner.md (verdict against my day)
"""

import html
import json
import math
import re
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import parse_qs, urlparse

import httpx
from pydantic import BaseModel, Field

from app.config import (
    CATEGORY_DENSITY_G_PER_ML,
    DAY_REST_PROTEIN_PER_100KCAL,
    DAY_TWEAK_KCAL_SHARES,
    DENSITY_G_PER_ML,
    IMPORT_FETCH_TIMEOUT_S,
    IMPORT_MAX_LINES,
    IMPORT_MAX_PAGE_BYTES,
    IMPORT_MAX_SOURCE_CHARS,
    IMPORT_USER_AGENT,
    MEAL_MAX_BUDGET_SHARE,
    PIECE_GRAMS,
    PINCH_G,
    SIZE_FACTOR,
    TRANSCRIPT_LANGUAGES,
    UNIT_ML,
)
from app.menu import BridgeItem
from app.solver import MealLimits, SolverIngredient, Totals, TweakResult, evaluate, tweak

# --- sources --------------------------------------------------------------------------------

Source = Literal["blog", "youtube", "text"]


class ImportRefused(Exception):
    """The input can't be imported as given (e.g. an Instagram link). HTTP 422."""


def detect_source(value: str) -> Source:
    """A single http(s) token is a URL (YouTube or blog); anything else is pasted text.

    Instagram links are refused: no scraping (CLAUDE.md, prompt 06); the caption is pasted.
    """
    v = value.strip()
    if not re.fullmatch(r"https?://\S+", v):
        return "text"
    host = (urlparse(v).hostname or "").removeprefix("www.").removeprefix("m.")
    if host == "instagram.com" or host.endswith(".instagram.com"):
        raise ImportRefused("Instagram links can't be read: paste the caption text instead")
    if youtube_id(v):
        return "youtube"
    return "blog"


def youtube_id(url: str) -> str | None:
    """The 11-character video id from watch, youtu.be, shorts, embed and live URLs."""
    u = urlparse(url.strip())
    host = (u.hostname or "").removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = u.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            candidate = parse_qs(u.query).get("v", [None])[0]
        else:
            parts = u.path.strip("/").split("/")
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
                candidate = parts[1]
    if candidate and re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
        return candidate
    return None


# --- HTML and JSON-LD -----------------------------------------------------------------------


class _PageParser(HTMLParser):
    """Collects JSON-LD script bodies, the <title>, and visible text, in one pass.

    Stdlib instead of BeautifulSoup: three small jobs don't justify a dependency (0015).
    """

    SKIP = {"script", "style", "noscript", "svg", "template", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.jsonld: list[str] = []
        self.title = ""
        self.text: list[str] = []
        self._stack: list[str] = []
        self._in_jsonld = False
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            kind = (dict(attrs).get("type") or "").lower()
            self._in_jsonld = kind == "application/ld+json"
            if self._in_jsonld:
                self.jsonld.append("")
        # Only the first <title> (the document's); SVG icons in the body carry their own.
        if tag == "title" and not self.title:
            self._in_title = True
        if tag in self.SKIP:
            self._stack.append(tag)
        if tag in ("p", "li", "br", "div", "h1", "h2", "h3", "h4", "tr"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_jsonld = False
        if tag == "title":
            self._in_title = False
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, data):
        if self._in_jsonld:
            self.jsonld[-1] += data
        elif self._in_title:
            self.title += data
        elif not self._stack:
            self.text.append(data)


class Page(BaseModel):
    title: str
    text: str  # visible text, whitespace collapsed per line
    jsonld: list = []  # parsed JSON-LD blocks; invalid ones skipped


def parse_page(page_html: str) -> Page:
    p = _PageParser()
    p.feed(page_html)
    blocks = []
    for raw in p.jsonld:
        try:
            # strict=False: blogs often leave raw newlines inside JSON strings.
            blocks.append(json.loads(raw, strict=False))
        except json.JSONDecodeError:
            continue
    lines = (re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in "".join(p.text).split("\n"))
    text = "\n".join(ln for ln in lines if ln)
    return Page(title=" ".join(p.title.split()), text=text, jsonld=blocks)


def _is_recipe(node: dict) -> bool:
    t = node.get("@type")
    return t == "Recipe" or (isinstance(t, list) and "Recipe" in t)


def find_recipe(blocks: list) -> dict | None:
    """First schema.org Recipe anywhere in the JSON-LD blocks.

    Walks every dict and list, because sites nest it in `@graph`, in a top-level list, or
    under `mainEntity`. Depth-first in document order, so the page's main recipe (first)
    wins over related-recipe cards later on.
    """
    todo = list(reversed(blocks))
    while todo:
        node = todo.pop()
        if isinstance(node, dict):
            if _is_recipe(node):
                return node
            todo.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            todo.extend(reversed(node))
    return None


def _clean(text: str) -> str:
    # JSON-LD strings sometimes carry HTML entities or tags from the blog editor.
    no_tags = re.sub(r"<[^>]+>", " ", html.unescape(str(text)))
    return " ".join(no_tags.split())


def recipe_from_jsonld(node: dict) -> tuple[str, str | None, list[str]]:
    """(title, servings text, ingredient lines) from a Recipe node.

    `recipeYield` may be a number, a string or a list ("4", ["4", "4 servings"]); the first
    entry is kept as text for `parse_servings`. `ingredients` is the old schema name.
    """
    raw_lines = node.get("recipeIngredient") or node.get("ingredients") or []
    if isinstance(raw_lines, str):
        raw_lines = [raw_lines]
    lines = [c for c in (_clean(x) for x in raw_lines) if c]
    y = node.get("recipeYield")
    if isinstance(y, list):
        y = y[0] if y else None
    servings_text = _clean(y) if y not in (None, "") else None
    return _clean(node.get("name") or ""), servings_text, lines[:IMPORT_MAX_LINES]


# --- amounts --------------------------------------------------------------------------------

_FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}
_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "half": 0.5,
    "quarter": 0.25,
}
# Spelling -> canonical unit. Longest first in the regex so "tbsp" isn't read as "t".
_UNITS = {
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gr": "g",
    "gram": "g",
    "grams": "g",
    "gramme": "g",
    "grammes": "g",
    "kg": "kg",
    "kgs": "kg",
    "kilo": "kg",
    "kilos": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "ml": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "l": "l",
    "ltr": "l",
    "litre": "l",
    "litres": "l",
    "liter": "l",
    "liters": "l",
    "tsp": "tsp",
    "tsps": "tsp",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "tbsp": "tbsp",
    "tbsps": "tbsp",
    "tbs": "tbsp",
    "tbl": "tbsp",
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "cup": "cup",
    "cups": "cup",
    "pinch": "pinch",
    "pinches": "pinch",
    "piece": "piece",
    "pieces": "piece",
    "pc": "piece",
    "pcs": "piece",
    "no": "piece",
    "nos": "piece",
    "whole": "piece",
    "clove": "clove",
    "cloves": "clove",
    "inch": "inch",
    "inches": "inch",
    "scoop": "scoop",
    "scoops": "scoop",
    "slice": "slice",
    "slices": "slice",
    "small": "small",
    "medium": "medium",
    "large": "large",
}
_NUM = (
    r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|"
    + "|".join(sorted(_WORDS, key=len, reverse=True))
    + r")"
)
_UNIT_RE = "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))
_AMOUNT = re.compile(
    rf"(?<![\w/.])(?P<q1>{_NUM})(?:\s*(?:-|to)\s*(?P<q2>{_NUM}))?"
    rf"(?:\s*(?P<unit>{_UNIT_RE})\.?)?(?![a-z0-9])"
)
_MASS = {"g", "kg"}
_METRIC = {"ml", "l"}
_VOLUME = set(UNIT_ML)


def _normalise(text: str) -> str:
    """Lowercase, unicode fractions to n/d ("1½" -> "1 1/2"), dashes to "-", spaces collapsed."""
    t = text.lower()
    for sym, frac in _FRACTIONS.items():
        t = re.sub(rf"(\d)\s*{sym}", rf"\1 {frac}", t)
        t = t.replace(sym, f" {frac}")
    t = re.sub(r"[–—−]", "-", t)
    return " ".join(t.split())


def _number(token: str) -> float:
    token = token.strip()
    if token in _WORDS:
        return float(_WORDS[token])
    if " " in token:  # mixed number "1 1/2"
        whole, frac = token.split()
        return float(whole) + _number(frac)
    if "/" in token:
        num, den = token.split("/")
        return float(num) / float(den) if float(den) else 0.0
    return float(token)


class Amount(BaseModel):
    quantity: float | None = None  # None: no amount found ("salt to taste")
    unit: str | None = None  # canonical unit; None with a quantity means a count ("2 onions")
    is_range: bool = False


def parse_amount(text: str | None) -> tuple[Amount, str]:
    """Find the amount in an ingredient line or amount phrase; return it and the rest.

    Approach: scan every number(-range)(+unit) match and keep the best: a mass unit beats a
    volume unit beats any other unit beats a bare number, so "1 cup (200 g) paneer" reads
    200 g and "Paneer - 200 grams" works with the amount after the name. Number words count
    only with a unit after them ("half cup", "a pinch") or at the start of the line ("two
    onions"), so "add a little oil" isn't read as 1 oil. Ranges use the midpoint (0017).
    Rejected: a full NLP parser (dependency; Indian blog phrasing breaks them anyway).
    Edge cases: "1/0" reads as 0; no match returns quantity None and the whole text as rest.
    """
    if not text:
        return Amount(), ""
    t = _normalise(text)
    best, best_rank = None, -1
    for m in _AMOUNT.finditer(t):
        unit = _UNITS.get(m["unit"]) if m["unit"] else None
        is_word = m["q1"] in _WORDS
        if is_word and unit is None and m.start() != 0:
            continue
        if m["q1"] in ("a", "an") and unit is None:
            continue
        rank = (
            4
            if unit in _MASS
            else 3
            if unit in _METRIC
            else 2
            if unit in _VOLUME
            else 1
            if unit
            else 0
        )
        if rank > best_rank:
            best, best_rank = m, rank
    if best is None:
        return Amount(), t
    q1 = _number(best["q1"])
    q = (q1 + _number(best["q2"])) / 2 if best["q2"] else q1
    unit = _UNITS.get(best["unit"]) if best["unit"] else None
    rest = (t[: best.start()] + " " + t[best.end() :]).strip()
    return Amount(quantity=q, unit=unit, is_range=bool(best["q2"])), rest


def line_name(rest: str) -> str:
    """Ingredient name from what's left of a line after the amount: drop brackets, anything
    after a comma ("paneer, cubed"), leading "of", other amounts, and stray punctuation."""
    t = rest
    # Innermost brackets first, repeated: blogs nest them ("onion ((½ cup chopped))").
    while (u := re.sub(r"\([^()]*\)|\[[^\[\]]*\]", " ", t)) != t:
        t = u
    # An unclosed bracket: what follows is a note, as in "paneer (crumbled".
    t = re.sub(r"[)\]]", " ", re.split(r"[(\[]", t)[0])
    t = t.split(",")[0]
    # Remove leftover numeric amounts only: "a" in "add a little oil" is a word, not an amount.
    t = _AMOUNT.sub(lambda m: m[0] if m["q1"] in _WORDS else " ", t)
    t = re.sub(r"^\W*(?:of\s+)?", "", " ".join(t.split()))
    return t.strip(" -:;.*•").strip()


def parse_line(line: str) -> tuple[Amount, str]:
    """A whole ingredient line ("2 tbsp ghee", "Paneer – 200 g, cubed") -> (amount, name)."""
    amount, rest = parse_amount(line)
    return amount, line_name(rest)


def parse_servings(text: str | None) -> int | None:
    """First whole number in a servings phrase ("Serves 4", "4-5 servings", "two").

    The lower end of a range: fewer servings means a bigger portion, the cautious side for a
    kcal cap. Outside 1..50 is a misread (a yield in grams, a year) and gives None.
    """
    if not text:
        return None
    t = _normalise(str(text))
    m = re.search(r"\d+", t)
    if m:
        n = int(m.group())
    else:
        words = [w for w in re.findall(r"[a-z]+", t) if w in _WORDS and w not in ("a", "an")]
        if not words or _WORDS[words[0]] < 1:
            return None
        n = int(_WORDS[words[0]])
    return n if 1 <= n <= 50 else None


_RAW_BASIS_WORDS = re.compile(r"\b(cooked|boiled|soaked|sprouted|steamed|roasted)\b")


def to_grams(
    amount: Amount, ingredient_name: str | None, category: str | None
) -> tuple[float | None, list[str]]:
    """Grams for an amount of one of my ingredients, from the tables in config.py (0017).

    g and kg need no ingredient. Volumes need a density: the ingredient's own, else its
    category's (with a warning). Counts ("2 onions", "1 large", "3 cloves") need a weight in
    PIECE_GRAMS; without one, None: I type the grams rather than get a guess.
    Returns (grams rounded to 1 decimal, warnings).
    """
    q, unit = amount.quantity, amount.unit
    if q is None:
        return None, ["no amount: enter grams"]
    if unit == "g":
        return round(q, 1), []
    if unit == "kg":
        return round(q * 1000, 1), []
    if unit == "pinch":
        return round(q * PINCH_G, 1), []
    if ingredient_name is None:
        return None, ["match an ingredient to convert this amount"]
    if unit in UNIT_ML:
        ml = q * UNIT_ML[unit]
        density = DENSITY_G_PER_ML.get(ingredient_name)
        warnings = []
        if density is None:
            density = CATEGORY_DENSITY_G_PER_ML.get(category or "other", 0.5)
            warnings.append(f"no density for {ingredient_name}: assumed {density} g/ml")
        return round(ml * density, 1), warnings
    # Counted units. A size word or a bare number counts pieces.
    factor = SIZE_FACTOR.get(unit, 1.0)
    kind = "piece" if unit in (None, *SIZE_FACTOR) else unit
    per = PIECE_GRAMS.get(ingredient_name, {}).get(kind)
    if per is None:
        return None, [f"no weight per {kind} for {ingredient_name}: enter grams"]
    return round(q * per * factor, 1), []


def basis_warnings(text: str) -> list[str]:
    """My database is raw/dry weight (0003); a cooked or soaked amount weighs more."""
    m = _RAW_BASIS_WORDS.search(text.lower())
    return [f"says '{m.group(1)}': my values are raw/dry weight"] if m else []


# --- LLM extraction output and its checks ---------------------------------------------------


class ExtractedLine(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    # Copied word for word from the source; None when the source gives no amount.
    amount_text: str | None = Field(default=None, max_length=80)


class ExtractedRecipe(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    servings_text: str | None = Field(default=None, max_length=80)
    ingredients: list[ExtractedLine] = Field(max_length=IMPORT_MAX_LINES)


def _flat(text: str) -> str:
    return _normalise(text).replace("*", "")


def check_extraction(ext: ExtractedRecipe, source: str) -> list[str]:
    """Every copied phrase must appear in the source (decision 0015).

    This is what keeps the LLM from producing numbers: an amount it made up, rounded or
    converted isn't in the text and fails. Compared after `_normalise` on both sides so case,
    unicode fractions and spacing don't matter.
    """
    src = _flat(source)

    def copied(phrase: str) -> bool:
        # Whole-word match: "200 g" must not pass because the source says "200 grams".
        return re.search(rf"(?<!\w){re.escape(_flat(phrase))}(?!\w)", src) is not None

    errors = []
    for line in ext.ingredients:
        if line.amount_text and not copied(line.amount_text):
            errors.append(
                f"amount_text '{line.amount_text}' for {line.name} is not copied exactly "
                "from the source"
            )
    if ext.servings_text and not copied(ext.servings_text):
        errors.append(f"servings_text '{ext.servings_text}' is not copied exactly from the source")
    if not ext.ingredients:
        errors.append("no ingredients found")
    return errors


# --- matching -------------------------------------------------------------------------------


def phrase_key(name: str) -> str:
    """How phrases are stored and looked up in ingredient_aliases: case and spacing only."""
    return " ".join(name.casefold().split())[:120]


class Match(BaseModel):
    phrase: str
    ingredient_id: int | None
    confidence: Literal["high", "low"]


class MatchReply(BaseModel):
    matches: list[Match]


def check_matches(reply: MatchReply, phrases: list[str], valid_ids: set[int]) -> list[str]:
    """Every phrase answered exactly once, and every id is one of my ingredients."""
    errors = []
    answered = [m.phrase for m in reply.matches]
    for p in phrases:
        if answered.count(p) != 1:
            errors.append(f"phrase '{p}' must be answered exactly once")
    errors += [f"phrase '{a}' was not asked" for a in answered if a not in phrases]
    errors += [
        f"ingredient_id {m.ingredient_id} for '{m.phrase}' is not in the list"
        for m in reply.matches
        if m.ingredient_id is not None and m.ingredient_id not in valid_ids
    ]
    return errors


# --- API models -----------------------------------------------------------------------------

LineStatus = Literal["matched", "confirm", "unknown", "ignored"]


class ImportLine(BaseModel):
    text: str  # as shown: the original line, or "name: amount_text"
    name: str  # phrase used for matching and aliases
    quantity: float | None
    unit: str | None
    ingredient_id: int | None
    ingredient_name: str | None
    status: LineStatus
    match: Literal["exact", "saved", "llm"] | None
    grams: float | None  # whole recipe, converted in code
    warnings: list[str] = []


class ImportOut(BaseModel):
    source: Source
    title: str
    servings: int
    servings_note: str | None  # e.g. "not stated: assumed 1"
    lines: list[ImportLine]
    warnings: list[str] = []
    match_error: str | None = None  # why the LLM matcher didn't run


class DayFit(BaseModel):
    """Can one serving be part of a day that still meets my totals?"""

    fits: bool
    rest_kcal: float  # what the day's other three meals would have left
    rest_protein_g: float  # what they would have to bring
    problems: list[str]


# (daily kcal cap, daily protein floor, daily budget) and one scoop's (kcal, protein, INR).
ScoopValues = tuple[float, float, float]


def scoop_values(bridge: list[BridgeItem], grams: int) -> ScoopValues:
    """kcal, protein and cost of the day's scoop; zeros when I have no bridge item."""
    if not bridge:
        return 0.0, 0.0, 0.0
    b = bridge[0]
    return b.kcal * grams / 100, b.protein_g * grams / 100, b.price_inr_per_kg * grams / 1000


def per_serving(totals: Totals, servings: int) -> Totals:
    """Whole-recipe totals divided by servings, rounded like solver totals."""
    s = max(servings, 1)
    return Totals(
        grams=round(totals.grams / s),
        kcal=round(totals.kcal / s, 1),
        protein_g=round(totals.protein_g / s, 1),
        carbs_g=round(totals.carbs_g / s, 1),
        fat_g=round(totals.fat_g / s, 1),
        fibre_g=round(totals.fibre_g / s, 1),
        cost_inr=round(totals.cost_inr / s, 2),
    )


def _protein_needed(kcal: float, day_kcal: float, day_protein: float, scoop: ScoopValues) -> float:
    """Protein a serving of `kcal` must bring so the rest of the day can still reach the floor
    at DAY_REST_PROTEIN_PER_100KCAL."""
    rest_kcal = day_kcal - scoop[0] - kcal
    return day_protein - scoop[1] - rest_kcal * DAY_REST_PROTEIN_PER_100KCAL / 100


def day_fit(
    serving: Totals, day_kcal: float, day_protein: float, day_budget: float, scoop: ScoopValues
) -> DayFit:
    """Fits = the day's other meals could still bring it to my totals (decision 0021).

    Approach: subtract the serving and one scoop from the day; what is left must need no more
    than DAY_REST_PROTEIN_PER_100KCAL of protein per 100 kcal, and the serving may take at most
    MEAL_MAX_BUDGET_SHARE of the day's budget. Rejected: a kcal cap and protein floor per meal
    (0017), which refused a small low-protein snack that a good day easily absorbs.
    """
    rest_kcal = day_kcal - scoop[0] - serving.kcal
    rest_protein = max(0.0, day_protein - scoop[1] - serving.protein_g)
    problems = []
    if rest_kcal < 0:
        problems.append(f"{serving.kcal:g} kcal is more than a whole day allows")
    else:
        gap = _protein_needed(serving.kcal, day_kcal, day_protein, scoop) - serving.protein_g
        if gap > 1e-6:
            problems.append(
                f"too little protein for its calories: the other meals would need "
                f"{rest_protein:.0f} g from {rest_kcal:.0f} kcal (short by {gap:.1f} g)"
            )
    budget = day_budget * MEAL_MAX_BUDGET_SHARE
    if serving.cost_inr > budget:
        problems.append(
            f"₹{serving.cost_inr:g} is over half the day's budget, ₹{budget:g} "
            f"(over by ₹{serving.cost_inr - budget:.2f})"
        )
    return DayFit(
        fits=not problems,
        rest_kcal=round(rest_kcal, 1),
        rest_protein_g=round(rest_protein, 1),
        problems=problems,
    )


def tweak_for_day(
    ingredients: list[SolverIngredient],
    grams: list[int],
    day_kcal: float,
    day_protein: float,
    day_budget: float,
    scoop: ScoopValues,
) -> TweakResult:
    """The smallest gram changes that make a serving fit my day.

    How much protein a serving needs depends on its own kcal, which `tweak` can't express, so
    this asks for a few kcal sizes (full, then smaller) and returns the first that works, or the
    closest fit at full size.
    """
    now = evaluate(ingredients, grams, MealLimits(kcal_max=1e9, protein_min=0)).totals.kcal
    cap = min(now, day_kcal - scoop[0])
    first = None
    for share in DAY_TWEAK_KCAL_SHARES:
        kcal = max(cap * share, 1)
        limits = MealLimits(
            kcal_max=kcal,
            # Rounded up to 0.1 so the message reads cleanly and the result still fits.
            protein_min=max(
                0.0, math.ceil(_protein_needed(kcal, day_kcal, day_protein, scoop) * 10) / 10
            ),
        )
        result = tweak(ingredients, grams, limits, max_cost=day_budget * MEAL_MAX_BUDGET_SHARE)
        if result.feasible:
            return result
        first = first or result
    return first


# --- network (not unit-tested) --------------------------------------------------------------


class FetchFailed(Exception):
    """The page or video couldn't be read. HTTP 502 with "paste the text instead"."""


def fetch_html(url: str) -> str:
    """GET a page with a timeout and a byte cap (decision 0015). Only http(s)."""
    try:
        with httpx.Client(
            timeout=IMPORT_FETCH_TIMEOUT_S,
            follow_redirects=True,
            headers={"User-Agent": IMPORT_USER_AGENT, "Accept-Language": "en"},
        ) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                body = b""
                for chunk in resp.iter_bytes():
                    body += chunk
                    if len(body) > IMPORT_MAX_PAGE_BYTES:
                        break
                return body[:IMPORT_MAX_PAGE_BYTES].decode(resp.encoding or "utf-8", "replace")
    except httpx.HTTPStatusError as exc:
        raise FetchFailed(f"the site answered {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise FetchFailed(f"could not fetch the page ({type(exc).__name__})") from None


def youtube_details(video_id: str) -> tuple[str, str | None]:
    """(title, description) from the watch page's embedded player JSON.

    Fragile by nature (0015): on any failure the description is None and the caller says so.
    """
    page = fetch_html(f"https://www.youtube.com/watch?v={video_id}")
    title = parse_page(page).title.removesuffix(" - YouTube")
    m = re.search(r'"shortDescription":"((?:\\.|[^"\\])*)"', page)
    if not m:
        return title, None
    try:
        return title, json.loads(f'"{m.group(1)}"')
    except json.JSONDecodeError:
        return title, None


def youtube_transcript(video_id: str) -> str | None:
    """Transcript text in the first available language of TRANSCRIPT_LANGUAGES, or None."""
    # Imported here: only this path needs it, and tests never load it.
    import requests  # the library's own HTTP client; its network errors aren't wrapped
    from youtube_transcript_api import YouTubeTranscriptApi, YouTubeTranscriptApiException

    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=TRANSCRIPT_LANGUAGES)
    except (YouTubeTranscriptApiException, requests.RequestException):
        return None
    return " ".join(s.text for s in fetched)


def cap_source(text: str) -> str:
    return text[:IMPORT_MAX_SOURCE_CHARS]
