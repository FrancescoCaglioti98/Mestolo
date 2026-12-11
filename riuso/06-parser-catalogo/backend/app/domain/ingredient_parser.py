"""Ingredient line parser and section headers (PIANO.md §4.2, task T11).

Pure functions, no I/O: the caller passes the ``Catalog`` (and, from T15, the
user's aliases). Italian and English lines are parsed with the same rules.

What a line becomes (``parse_line``):

- **quantity and unit**: integers, decimals with comma or dot, fractions
  (``1/2``, ``1 1/2``, ``½``, ``1½``), ranges (``2-3`` → upper limit, note
  ``"2-3"``), words (``un``, ``mezzo``, ``un paio di``, ``a dozen``), the unit
  before the number (``gr 200 farina``), the quantity at the end
  (``Farina 00: 200 g``), a weight in parentheses that wins over pieces
  (``1 (400g) can tomatoes`` → 400 g). Units are converted to the catalog
  units (``g``, ``ml``, ``piece``, ``tbsp``, ``tsp``, ``pinch``, ``clove``,
  ``bunch``, ``stalk``, ``head``, ``pack``): kg/hg/oz/lb → g, l/dl/cl/cup/
  tazza/bicchiere → ml. A bare number means pieces;
- **"q.b."** (``qb``, ``quanto basta``, ``to taste``, ``a piacere``) → no
  quantity (unless one is written) and note ``"q.b."``; **optional**
  (``facoltativo``, ``opzionale``, ``optional``, ``if desired``) → ``optional``;
- **notes**: text in parentheses and after the first comma;
- **ingredient**: see "Mapping" below. In doubt the line is **not mapped**.

Mapping order (PIANO §4.2): user alias → longest catalog phrase → fuzzy →
(phase 4) AI suggestion, never automatic.

- *Alias*: exact match of the whole **name** (``LineParse.name``: what is left
  after removing quantity, unit, notes and the q.b./optional markers,
  normalized). Never a substring.
- *Catalog*: the longest catalog name or synonym found in the name, as a
  sequence of whole words. The name must be made **only** of that phrase plus
  harmless descriptors from a closed list (``grattugiato``, ``tritato``,
  ``DOP``, ``00``, ``a cubetti``, ``chopped``...); any other word, before or
  after it, leaves the line unmapped (``pomodori san marzano``, ``olive
  ascolane``, ``pepe rosa``, ``manzo brasato``, ``brodo di pollo``). This is
  stricter than the prototype's "adjective-shaped word" rule (Lezioni §6.1).
- *Ambiguity*: another catalog ingredient anywhere else in the line, notes
  included (``sale, pepe``; ``30 g di mandorle (o pinoli)``), leaves it
  unmapped, also after an alias.
- *Fuzzy*: only if no catalog phrase appears anywhere in the line, the name is
  a single word of at least 7 characters, and that word is a single-word term
  of exactly one entry with **one letter dropped**: one of a doubled pair
  (``mozarella``) or an ``h`` after ``c``/``g`` (``spagetti``). Letters are
  never added (``pepperoni``, the cured meat, is not ``peperoni``;
  ``parmiggiano`` stays unmapped), a vowel or an ending never changes
  (``polpette`` is not ``polpetti``, ``cannelloni`` is not ``cannellini``), and
  a real word in ``NEVER_FUZZY`` is never corrected. Every form fuzzy can reach
  with the shipped catalog is listed and reviewed in
  ``tests/fixtures/fuzzy_forms_reviewed.txt``.

Section headers (``section_header``, ``split_sections``): a line starting with
``## `` is always a header. In ingredient lists a line ending with ``:``
(at most 60 characters, not starting with a digit) is a header only if it starts
with ``Per ``/``For `` or is one of the closed list of section words
(``Impasto``, ``Ripieno``, ``Sauce``...): ``Arachidi:`` stays an ingredient
line. In steps the colon is enough. A line starting with ``\\`` is never a
header (the backslash is dropped): ``sections_to_text`` uses it to keep the
round trip text → structure → text lossless.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Literal

from app.domain.catalog import Catalog, normalize, unify_apostrophes
from app.domain.types import IngredientId, ParsedLine

#: User aliases (T15): normalized name (``LineParse.name``) → ingredient id.
AliasLookup = Mapping[str, IngredientId]

MappingSourceValue = Literal["parser", "alias"]
SectionKind = Literal["ingredients", "steps"]

#: Note written for "q.b." lines (content, not a UI sentence).
QB_NOTE = "q.b."


class UnmappedReason(StrEnum):
    """Why a line was not mapped (a code for the UI and for tests)."""

    empty = "empty"  # nothing left after quantity, unit and notes
    no_match = "no_match"  # no catalog phrase, alias or fuzzy match
    other_ingredient = "other_ingredient"  # another catalog ingredient in the line
    extra_words = "extra_words"  # words around the catalog phrase that are not descriptors
    ambiguous = "ambiguous"  # two entries match equally well
    alias_unknown_target = "alias_unknown_target"  # the alias points to an id not in the catalog
    note_changes_product = "note_changes_product"  # "latte (di soia)", "panna (vegetale)"


@dataclass(frozen=True, slots=True)
class LineParse:
    """Result of parsing one ingredient line.

    ``name`` is the alias key of the line (T15). ``mapping_source`` is
    ``"parser"`` or ``"alias"`` when the line is mapped, ``None`` otherwise, and
    then ``unmapped_reason`` says why. ``mentioned`` lists the catalog entries
    whose names appear in the line (for suggestions; they are **not** mappings).
    """

    line: ParsedLine
    name: str
    mapping_source: MappingSourceValue | None
    unmapped_reason: UnmappedReason | None
    mentioned: tuple[IngredientId, ...] = ()


@dataclass(frozen=True, slots=True)
class TextLine:
    """A non-header line of a pasted list, with the section it belongs to."""

    group: str
    text: str


# --- text cleaning ---------------------------------------------------------------

_VULGAR_FRACTIONS = {
    "½": "1/2",
    "⅓": "1/3",
    "⅔": "2/3",
    "¼": "1/4",
    "¾": "3/4",
    "⅕": "1/5",
    "⅖": "2/5",
    "⅗": "3/5",
    "⅘": "4/5",
    "⅙": "1/6",
    "⅚": "5/6",
    "⅛": "1/8",
    "⅜": "3/8",
    "⅝": "5/8",
    "⅞": "7/8",
}
_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"
_CLEAN_TABLE = {ord(c): "-" for c in _DASHES} | {ord("\u2044"): "/", ord("\u2215"): "/"}
_BULLET_RE = re.compile(r"^[-*•·‣◦▪●+>]+\s+")


def clean_text(text: str) -> str:
    """Accent-preserving cleanup done before splitting a line into words.

    Apostrophe variants → ``'``, invisible characters removed, dashes → ``-``,
    fraction slash → ``/``, vulgar fractions → ``1/2``, NFKC (full-width
    digits, non-breaking spaces), single spaces.
    """
    text = unify_apostrophes(text).translate(_CLEAN_TABLE)
    for char, plain in _VULGAR_FRACTIONS.items():
        text = text.replace(char, f" {plain} ")
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.split())


def _tokens(text: str) -> list[str]:
    """Words of a normalized text, elisions split: ``d'arachidi`` → ``d'``, ``arachidi``."""
    words: list[str] = []
    for raw in text.replace("'", "' ").split():
        word = raw.strip('"“”«».,;:!?*()[]{}')
        if raw.endswith("'") and word and not word.endswith("'"):
            word += "'"
        if word and word != "'":
            words.append(word)
    return words


def _join(words: Sequence[str]) -> str:
    """Inverse of ``_tokens``: no space after an elision."""
    out = ""
    for word in words:
        if out and not out.endswith("'"):
            out += " "
        out += word
    return out


def name_key(text: str) -> str:
    """Canonical normalized form of a name, used as the alias key (T15)."""
    return _join(_tokens(normalize(text)))


# --- descriptors -------------------------------------------------------------------

#: Italian stems of harmless descriptors, completed with -o -a -i -e.
#: Only mechanical preparation, temperature, size and ripeness: never colours
#: (``pepe rosa``, ``pasta nera``), "fresh" (``pasta fresca`` has eggs), "dried",
#: "smoked", "cooked" or cooking participles (``manzo brasato``, ``pollo
#: impanato``, ``salmone marinato``), "whipped" (``panna montata`` is not in the
#: catalog on purpose), "spicy" or "sweet". A word added here must never be an
#: ingredient: ``test_no_descriptor_contains_a_catalog_term`` checks it.
_IT_DESCRIPTOR_STEMS = (
    "grattugiat",
    "tritat",
    "tagliat",
    "sminuzzat",
    "sbucciat",
    "sgusciat",
    "lavat",
    "mondat",
    "pulit",
    "sgocciolat",
    "scolat",
    "ammollat",
    "dissalat",
    "denocciolat",
    "sbattut",
    "ammorbidit",
    "macinat",
    "tostat",
    "matur",
    "inter",
    "piccol",
    "tiepid",
    "fredd",
    "cald",
    "fus",
    "gross",
)
_IT_DESCRIPTOR_WORDS = (
    "medio",
    "media",
    "medi",
    "medie",
    "grande",
    "grandi",
    "sottile",
    "sottili",
    "fine",
    "fini",
    "abbondante",
    "abbondanti",
    "finemente",
    "grossolanamente",
    "sottilmente",
    "extravergine",
    "dop",
    "igp",
    "doc",
    "docg",
    "stg",
    "bio",
    "biologico",
    "biologica",
    "biologici",
    "biologiche",
    "00",
    "0",
)
_IT_DESCRIPTOR_PHRASES = (
    "tipo 00",
    "tipo 0",
    "tipo 1",
    "tipo 2",
    "a temperatura ambiente",
    "a cubetti",
    "a cubi",
    "a dadini",
    "a pezzetti",
    "a tocchetti",
    "a rondelle",
    "a listarelle",
    "a striscioline",
    "a julienne",
    "a spicchi",
    "a quarti",
    "a meta",
    "a scaglie",
    "a lamelle",
    "senza buccia",
    "con la buccia",
    "con buccia",
    "senza semi",
    "senza pelle",
    "per friggere",
    "per la frittura",
    "per spolverare",
    "per ungere",
    "per la teglia",
    "per lo stampo",
    "per decorare",
    "per guarnire",
    "per servire",
    "per cospargere",
    "per spennellare",
    "per pennellare",
    "per il piano di lavoro",
    "per la spianatoia",
)
_EN_DESCRIPTORS = (
    "chopped",
    "finely",
    "roughly",
    "coarsely",
    "thinly",
    "freshly",
    "minced",
    "diced",
    "sliced",
    "grated",
    "shredded",
    "peeled",
    "drained",
    "rinsed",
    "cubed",
    "halved",
    "quartered",
    "crushed",
    "beaten",
    "melted",
    "softened",
    "toasted",
    "large",
    "medium",
    "small",
    "extra-large",
    "ripe",
    "whole",
    "boneless",
    "skinless",
    "organic",
    "cold",
    "warm",
    "at room temperature",
    "room temperature",
    "to serve",
    "for serving",
    "for frying",
    "for dusting",
    "for greasing",
    "for garnish",
    "for garnishing",
    "to garnish",
    "for the pan",
)


def _descriptor_phrases() -> frozenset[tuple[str, ...]]:
    phrases: set[tuple[str, ...]] = set()
    for stem in _IT_DESCRIPTOR_STEMS:
        for ending in "oaie":
            phrases.add((stem + ending,))
    for text in (*_IT_DESCRIPTOR_WORDS, *_IT_DESCRIPTOR_PHRASES, *_EN_DESCRIPTORS):
        phrases.add(tuple(_tokens(normalize(text))))
    return frozenset(phrases)


#: Every harmless descriptor, as normalized word tuples.
DESCRIPTOR_PHRASES: frozenset[tuple[str, ...]] = _descriptor_phrases()
_MAX_DESCRIPTOR_LEN = max(len(p) for p in DESCRIPTOR_PHRASES)
_PERCENT_RE = re.compile(r"^\d+(?:[.,]\d+)?%$")
_DESCRIPTOR_JOINERS = frozenset({"e", "ed", "and", "-"})


def _descriptor_at(words: Sequence[str], start: int) -> int:
    """Length of the longest descriptor starting at ``start`` (0 if none)."""
    if _PERCENT_RE.match(words[start]):
        return 1
    for length in range(min(_MAX_DESCRIPTOR_LEN, len(words) - start), 0, -1):
        if tuple(words[start : start + length]) in DESCRIPTOR_PHRASES:
            return length
    return 0


def _only_descriptors(words: Sequence[str]) -> bool:
    """True if ``words`` is a (possibly empty) sequence of descriptors, joined by 'e'/'and'."""
    i = 0
    expect_descriptor = True
    while i < len(words):
        length = _descriptor_at(words, i)
        if length:
            i += length
            expect_descriptor = False
        elif not expect_descriptor and words[i] in _DESCRIPTOR_JOINERS and i + 1 < len(words):
            i += 1
            expect_descriptor = True
        else:
            return False
    return not (words and expect_descriptor)


# --- markers: q.b., optional, approximately -------------------------------------------

_QB_RE = re.compile(
    r"(?<!\w)(?:q\.?\s?b\.?|quanto\s+basta|to\s+taste|a\s+piacere|as\s+needed)(?!\w)",
    re.IGNORECASE,
)
_OPTIONAL_RE = re.compile(
    r"(?<!\w)(?:facoltativ[oaie]|opzional[ei]|optional(?:ly)?|if\s+desired|if\s+you\s+like"
    r"|se\s+gradit[oaie]|se\s+piace)(?!\w)",
    re.IGNORECASE,
)
_APPROX_RE = re.compile(
    r"^(?:circa|about|approx\.?|approximately|ca\.)\s+|\s+(?:circa|about)$", re.IGNORECASE
)
_PAREN_RE = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")


def _strip_markers(text: str) -> tuple[str, bool, bool]:
    """Remove the q.b. and optional markers; return (text, is_qb, is_optional)."""
    text, qb_count = _QB_RE.subn(" ", text)
    text, optional_count = _OPTIONAL_RE.subn(" ", text)
    return _tidy(text), qb_count > 0, optional_count > 0


def _tidy(text: str) -> str:
    """Collapse spaces and leftover separators after removing pieces of text."""
    text = " ".join(text.split())
    text = re.sub(r"\s+([,;:])", r"\1", text)
    text = re.sub(r"([,;:-])(\s*[,;:-])+", r"\1", text)
    return text.strip(" ,;:-").strip()


# --- quantities and units ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Unit:
    unit: str | None  # catalog unit; None for vague measures
    factor: float = 1.0
    countable: bool = True  # may be used without a number ("pizzico di sale")
    plural: bool = False


def _unit_table() -> dict[str, _Unit]:
    table: dict[str, _Unit] = {}

    def add(words: str, unit: str, factor: float = 1.0, *, countable: bool = True) -> None:
        for word in words.split():
            table[word] = _Unit(unit, factor, countable)

    def add_plural(words: str, unit: str, factor: float = 1.0) -> None:
        for word in words.split():
            table[word] = _Unit(unit, factor, True, plural=True)

    add("g gr gr. grammo grammi gramm grs gram grams", "g", countable=False)
    add("kg kg. chilogrammo chilogrammi kilo kilos kilogram kilograms", "g", 1000, countable=False)
    add("chilo", "g", 1000, countable=False)
    add("hg etto etti", "g", 100, countable=False)
    add("mg", "g", 0.001, countable=False)
    add("oz ounce ounces", "g", 28.35, countable=False)
    add("lb lbs pound pounds", "g", 453.6, countable=False)
    add("ml millilitro millilitri milliliter milliliters millilitre millilitres", "ml",
        countable=False)  # fmt: skip
    add("cl centilitro centilitri", "ml", 10, countable=False)
    add("dl decilitro decilitri", "ml", 100, countable=False)
    add("l lt litro litri liter liters litre litres", "ml", 1000, countable=False)
    add("cup", "ml", 240)
    add_plural("cups", "ml", 240)
    add("tazza", "ml", 240)
    add_plural("tazze", "ml", 240)
    add("bicchiere", "ml", 200)
    add_plural("bicchieri", "ml", 200)
    add("cucchiaio tablespoon tbsp tbs tbsp. tbl", "tbsp")
    add_plural("cucchiai tablespoons tbsps", "tbsp")
    add("cucchiaino teaspoon tsp tsp.", "tsp")
    add_plural("cucchiaini teaspoons tsps", "tsp")
    add("pizzico presa pinch", "pinch")
    add_plural("pizzichi prese pinches", "pinch")
    add("spicchio clove", "clove")
    add_plural("spicchi cloves", "clove")
    add("mazzetto mazzo ciuffo bunch", "bunch")
    add_plural("mazzetti mazzi ciuffi bunches", "bunch")
    add("costa gambo stalk", "stalk")
    add_plural("coste gambi stalks", "stalk")
    add("testa cespo head", "head")
    add_plural("teste cespi heads", "head")
    add("confezione pacco pacchetto bustina rotolo package packet pack sachet", "pack")
    add_plural("confezioni pacchi pacchetti bustine rotoli packages packets packs sachets", "pack")
    add(
        "pezzo pz pz. fetta fettina foglia vasetto lattina barattolo scatola scatoletta"
        " cubetto rametto piece slice leaf can tin jar sprig",
        "piece",
    )
    add_plural(
        "pezzi fette fettine foglie vasetti lattine barattoli scatole scatolette cubetti"
        " rametti pieces slices leaves cans tins jars sprigs",
        "piece",
    )
    return table


_UNITS = _unit_table()
#: Units whose number is an amount of mass or volume (they need a number).
_MEASURE_UNITS = frozenset(word for word, unit in _UNITS.items() if not unit.countable)

#: Vague measures: no quantity, the phrase goes into the note ("un filo d'olio").
_VAGUE_WORDS = frozenset(
    {
        "qualche",
        "poco",
        "poca",
        "po'",
        "filo",
        "filino",
        "goccio",
        "goccino",
        "spruzzata",
        "spruzzo",
        "spolverata",
        "manciata",
        "manciatina",
        "pugno",
        "pugnetto",
        "handful",
        "dash",
        "splash",
        "drizzle",
        "sprinkle",
        "few",
        "some",
    }
)
#: Vague words that never start an ingredient name: no "di" needed after them.
_VAGUE_ALONE = frozenset({"qualche", "poco", "poca", "few", "some"})
#: "noce" / "knob" are a measure only before these words ("una noce di burro").
_KNOB_WORDS = frozenset({"noce", "noci", "knob", "knobs"})
_KNOB_TARGETS = frozenset({"burro", "margarina", "strutto", "butter", "margarine"})

_SPOON_MODIFIERS = frozenset(
    {
        "raso",
        "rasi",
        "rasa",
        "rase",
        "colmo",
        "colmi",
        "colma",
        "colme",
        "scarso",
        "scarsi",
        "scarsa",
        "scarse",
        "abbondante",
        "abbondanti",
    }
)
_SPOON_SUFFIXES = (("da", "tavola"), ("da", "minestra"), ("da", "caffe"), ("da", "te"))
_UNIT_PREFIX_MODIFIERS = frozenset(
    {"heaped", "heaping", "level", "rounded", "scant", "generous", "good"}
)
_CONNECTORS = frozenset({"di", "d'", "of"})

_NUMBER_WORDS: dict[str, float] = {
    "un": 1,
    "uno": 1,
    "una": 1,
    "un'": 1,
    "a": 1,
    "an": 1,
    "one": 1,
    "mezzo": 0.5,
    "mezza": 0.5,
    "half": 0.5,
    "due": 2,
    "two": 2,
    "tre": 3,
    "three": 3,
    "quattro": 4,
    "four": 4,
    "cinque": 5,
    "five": 5,
    "sei": 6,
    "six": 6,
    "sette": 7,
    "seven": 7,
    "otto": 8,
    "eight": 8,
    "nove": 9,
    "nine": 9,
    "dieci": 10,
    "ten": 10,
    "dodici": 12,
    "twelve": 12,
}
_NUMBER_PHRASES: tuple[tuple[tuple[str, ...], float], ...] = (
    (("mezza", "dozzina", "di"), 6),
    (("una", "dozzina", "di"), 12),
    (("una", "dozzina"), 12),
    (("dozzina", "di"), 12),
    (("a", "dozen"), 12),
    (("un", "paio", "di"), 2),
    (("paio", "di"), 2),
    (("a", "couple", "of"), 2),
    (("couple", "of"), 2),
    (("half", "a"), 0.5),
    (("half", "an"), 0.5),
)
_RANGE_WORDS = frozenset({"-", "o", "or", "to"})
_INT_RE = re.compile(r"^\d+$")
_DECIMAL_RE = re.compile(r"^\d+(?:[.,]\d+)?$")
_THOUSANDS_RE = re.compile(r"^\d{1,3}\.\d{3}$")
_FRACTION_RE = re.compile(r"^(\d+)/(\d+)$")
_PAREN_AMOUNT_RE = re.compile(
    r"^(?:circa\s+|about\s+|ca\.\s*)?(\d+(?:[.,]\d+)?)\s*([a-z.]+)(?:\s+(?:each|ciascuno|ciascuna|l'una|l'uno))?$"
)


@dataclass(frozen=True, slots=True)
class _Number:
    value: float
    text: str
    end: int
    is_range: bool = False


def _read_number(words: Sequence[str], start: int) -> _Number | None:
    """A numeric quantity at ``start``: integer, decimal, fraction, mixed number, range."""
    first = _read_simple_number(words, start)
    if first is None:
        return None
    value, text, end = first
    if end + 1 < len(words) and words[end] in _RANGE_WORDS:
        second = _read_simple_number(words, end + 1)
        if second is not None and second[0] > value:
            return _Number(second[0], f"{text}-{second[1]}", second[2], is_range=True)
    return _Number(value, text, end)


def _read_simple_number(words: Sequence[str], start: int) -> tuple[float, str, int] | None:
    if start >= len(words):
        return None
    word = words[start]
    fraction = _FRACTION_RE.match(word)
    if fraction:
        denominator = int(fraction.group(2))
        if denominator == 0:
            return None
        return int(fraction.group(1)) / denominator, word, start + 1
    if not _DECIMAL_RE.match(word):
        return None
    if _THOUSANDS_RE.match(word) and _next_is_small_unit(words, start + 1):
        value = float(word.replace(".", ""))
    else:
        value = float(word.replace(",", "."))
    end = start + 1
    if _INT_RE.match(word) and end < len(words):
        mixed = _FRACTION_RE.match(words[end])
        if mixed and int(mixed.group(2)) > int(mixed.group(1)) > 0:
            value += int(mixed.group(1)) / int(mixed.group(2))
            return value, f"{word} {words[end]}", end + 1
    return value, word, end


def _next_is_small_unit(words: Sequence[str], index: int) -> bool:
    """``1.000 g`` is a thousand grams; ``1.250 kg`` stays 1.25 kg."""
    if index >= len(words):
        return False
    unit = _UNITS.get(words[index])
    return unit is not None and unit.unit in {"g", "ml"} and unit.factor == 1.0


@dataclass(slots=True)
class _Amount:
    quantity: float | None = None
    unit: str | None = None
    explicit: bool = False  # a number (or "un/una") was written
    notes: list[str] = field(default_factory=list)
    consumed: int = 0  # words used by the amount
    unit_start: int | None = None  # index of the unit word, if one was read


def _read_unit(words: Sequence[str], start: int, *, has_number: bool) -> tuple[_Unit, int] | None:
    """A unit at ``start`` (with its modifiers and the following "di/of"); returns (unit, end)."""
    i = start
    while i < len(words) and words[i] in _UNIT_PREFIX_MODIFIERS:
        i += 1
    if i >= len(words):
        return None
    word = words[i]
    # "fl oz" (fluid ounce) is a volume.
    if word == "fl" and i + 1 < len(words) and words[i + 1] in {"oz", "oz."}:
        unit: _Unit | None = _Unit("ml", 29.57, countable=False)
        i += 1
    elif word == "chili":
        # "1 chili di patate" is a kilo; "1 chili pepper" is a chili pepper.
        follows = words[i + 1] if i + 1 < len(words) else ""
        unit = _Unit("g", 1000, countable=False) if follows in {"di", "d'"} else None
    else:
        unit = _UNITS.get(word)
    if unit is None or (not has_number and not unit.countable):
        return None
    i += 1
    while i < len(words) and words[i] in _SPOON_MODIFIERS:
        i += 1
    for suffix in _SPOON_SUFFIXES:
        if tuple(words[i : i + len(suffix)]) == suffix:
            i += len(suffix)
            break
    # Without a number, a unit counts only when followed by "di": "pizzico di sale".
    if not has_number and (i >= len(words) or words[i] not in _CONNECTORS):
        return None
    if i < len(words) and words[i] in _CONNECTORS:
        i += 1
    if i >= len(words):
        return None  # "4 cloves", "2 foglie": the unit word would be the whole name
    return unit, i


def _read_leading_amount(words: Sequence[str], originals: Sequence[str]) -> _Amount:
    """Quantity, unit and vague measure at the start of the (normalized) words."""
    amount = _Amount()

    # Unit before the number: "gr 200 farina".
    if words and words[0] in _MEASURE_UNITS:
        maybe = _read_number(words, 1)
        if maybe is not None:
            end = _skip_connector(words, maybe.end)
            if end < len(words):
                unit = _UNITS[words[0]]
                if maybe.is_range:
                    amount.notes.append(maybe.text)
                amount.quantity = maybe.value * unit.factor
                amount.unit = unit.unit
                amount.explicit = True
                amount.consumed = end
                return amount

    number = _read_number(words, 0)
    if number is not None and number.end >= len(words):
        number = None  # only a number: nothing to parse
    if number is None:
        for phrase, value in _NUMBER_PHRASES:
            if tuple(words[: len(phrase)]) == phrase and len(words) > len(phrase):
                number = _Number(float(value), " ".join(phrase), len(phrase))
                break
        else:
            if len(words) > 1 and words[0] in _NUMBER_WORDS:
                number = _Number(float(_NUMBER_WORDS[words[0]]), words[0], 1)
    i = 0
    if number is not None:
        i = number.end
        amount.explicit = True
        if number.is_range:
            amount.notes.append(number.text)

    # Vague measure: "un filo d'olio", "qualche foglia di basilico", "una noce di burro".
    if i < len(words):
        vague_end = _read_vague(words, i)
        if vague_end is not None and vague_end < len(words):
            amount.notes = [_join(originals[:vague_end])]
            amount.consumed = _skip_connector(words, vague_end)
            amount.explicit = False
            return amount

    unit_read = _read_unit(words, i, has_number=number is not None)
    if (
        unit_read is None
        and number is not None
        and i + 1 < len(words)
        and words[i] in {"di", "d'", "of"}
    ):
        # "1/4 di cucchiaino di sale", "1/2 of a cup": the connector before the unit.
        unit_read = _read_unit(words, i + 1, has_number=True)
        if unit_read is not None:
            i += 1
    if unit_read is not None:
        unit, end = unit_read
        base = number.value if number is not None else (None if unit.plural else 1.0)
        amount.quantity = None if base is None else base * unit.factor
        amount.unit = unit.unit
        amount.consumed = end
        amount.unit_start = i
        return amount

    if number is not None:
        amount.quantity = number.value
        amount.unit = "piece"
        amount.consumed = i
        return amount
    return _Amount()


def _read_vague(words: Sequence[str], start: int) -> int | None:
    word = words[start]
    if word in _VAGUE_ALONE:
        return start + 1
    if word in _VAGUE_WORDS:
        # "un filo d'olio", but "filo pastry" is an ingredient.
        follows = words[start + 1] if start + 1 < len(words) else ""
        return start + 1 if follows in _CONNECTORS else None
    if word == "un" and start + 1 < len(words) and words[start + 1] == "po'":
        return start + 2
    if word in _KNOB_WORDS:
        rest = words[start + 1 :]
        if len(rest) >= 2 and rest[0] in _CONNECTORS and rest[1] in _KNOB_TARGETS:
            return start + 1
    return None


def _skip_connector(words: Sequence[str], index: int) -> int:
    return index + 1 if index < len(words) and words[index] in _CONNECTORS else index


def _read_trailing_amount(words: Sequence[str]) -> tuple[_Amount, int] | None:
    """Quantity at the end: ``Farina 00: 200 g``, ``Uova 2``. Returns (amount, start index)."""
    if len(words) < 2:
        return None
    end = len(words)
    unit: _Unit | None = None
    if words[end - 1] in _UNITS and words[end - 1] not in {"a", "an"}:
        unit = _UNITS[words[end - 1]]
        end -= 1
    # Find the start of the number block that ends at ``end``.
    for start in range(max(0, end - 3), end):
        number = _read_number(words, start)
        if number is None or number.end != end:
            continue
        if number.value <= 0 or start == 0:
            return None
        if words[start - 1] == "tipo" or (unit is None and words[start] in {"00", "0"}):
            return None
        name_end = start
        while name_end > 0 and words[name_end - 1] in {":", "-", ","}:
            name_end -= 1
        if name_end == 0:
            return None
        amount = _Amount(notes=[number.text] if number.is_range else [], explicit=True)
        if unit is None:
            amount.quantity = number.value
            amount.unit = "piece"
        else:
            amount.quantity = number.value * unit.factor
            amount.unit = unit.unit
        return amount, name_end
    return None


def _paren_amount(note: str) -> tuple[float, str] | None:
    """A pure weight or volume in parentheses: ``(400 g)``, ``(14 oz)``, ``(circa 1 l)``."""
    match = _PAREN_AMOUNT_RE.match(normalize(note))
    if not match:
        return None
    unit = _UNITS.get(match.group(2))
    if unit is None or unit.countable or unit.unit is None:
        return None
    return float(match.group(1).replace(",", ".")) * unit.factor, unit.unit


# --- catalog index -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Index:
    terms_ref: Mapping[str, IngredientId]
    by_first_word: Mapping[str, tuple[tuple[tuple[str, ...], IngredientId], ...]]
    #: one-deletion typo form → ids of the single-word terms it comes from
    fuzzy_forms: Mapping[str, frozenset[IngredientId]]


_INDEX_CACHE: dict[str, _Index] = {}
_FUZZY_MIN_LENGTH = 7
_FUZZY_WORD_RE = re.compile(r"^[a-z]+$")

#: Real words (any language) that look like a one-letter typo of a catalog term
#: but name another food: never corrected by fuzzy. ``polpeti`` reads as a
#: misspelling of ``polpette`` (meatballs) as much as of ``polpetti`` (octopus);
#: ``canella`` is white cinnamon, another plant than cinnamon (``cannella``).
NEVER_FUZZY: frozenset[str] = frozenset({"polpeti", "canella"})


def fuzzy_forms(term: str) -> set[str]:
    """Typos fuzzy accepts for a single-word ``term``: one letter dropped.

    The letter is one of a doubled pair (``mozzarella`` → ``mozarella``) or an
    ``h`` after ``c``/``g`` (``spaghetti`` → ``spagetti``). Nothing is ever
    added or replaced.
    """
    forms: set[str] = set()
    if not _FUZZY_WORD_RE.match(term):
        return forms
    for i in range(1, len(term)):
        if term[i] == term[i - 1] or (term[i] == "h" and term[i - 1] in "cg"):
            forms.add(term[:i] + term[i + 1 :])
    return {f for f in forms if len(f) >= _FUZZY_MIN_LENGTH and f not in NEVER_FUZZY}


def _index(catalog: Catalog) -> _Index:
    cached = _INDEX_CACHE.get(catalog.version)
    if cached is not None and cached.terms_ref is catalog.terms:
        return cached
    grouped: dict[str, list[tuple[tuple[str, ...], IngredientId]]] = {}
    forms: dict[str, set[IngredientId]] = {}
    for term, ingredient_id in catalog.terms.items():
        words = tuple(_tokens(term))
        if not words:
            continue
        grouped.setdefault(words[0], []).append((words, ingredient_id))
        if len(words) == 1:
            for form in fuzzy_forms(words[0]):
                forms.setdefault(form, set()).add(ingredient_id)
    index = _Index(
        terms_ref=catalog.terms,
        by_first_word={
            word: tuple(sorted(entries, key=lambda e: -len(e[0])))
            for word, entries in grouped.items()
        },
        # A form that is itself a term is never a typo (it maps exactly).
        fuzzy_forms={
            form: frozenset(ids) for form, ids in forms.items() if form not in catalog.terms
        },
    )
    if len(_INDEX_CACHE) >= 8:
        _INDEX_CACHE.clear()
    _INDEX_CACHE[catalog.version] = index
    return index


@dataclass(frozen=True, slots=True)
class _Occurrence:
    start: int
    end: int
    ingredient_id: IngredientId


def _occurrences(words: Sequence[str], index: _Index) -> list[_Occurrence]:
    """Every catalog phrase found in ``words`` as whole words (overlapping ones included)."""
    found: list[_Occurrence] = []
    for start, word in enumerate(words):
        for term_words, ingredient_id in index.by_first_word.get(word, ()):
            end = start + len(term_words)
            if tuple(words[start:end]) == term_words:
                found.append(_Occurrence(start, end, ingredient_id))
    return found


# --- what a text names (FIX-5) -------------------------------------------------------------

#: A run of letters or a run of digits: every other character separates words.
_NAMING_WORD_RE = re.compile(r"[^\W\d_]+|\d+")


def naming_words(text: str) -> list[str]:
    """Words of ``text`` for deciding which catalog entries it **names** (FIX-5).

    Every character that is not a letter or a digit separates words like a space:
    punctuation and symbols (``/ - , ( ) [ ] + ; : & * _ . ' "``, typographic dashes
    and quotes...) and invisible format characters (zero-width space, word
    joiner...). Letters and digits are separated too (``arachidi2``). So
    "basil/peanuts", "peanut-butter", "basilico(arachidi)" and "burro di arachidi"
    with a zero-width space name what they contain. The catalog terms are split in
    the same way (``_naming_index``), so the phrases that really contain an
    apostrophe or a hyphen ("olio d'oliva", "sedano-rapa", "gluten-free bread")
    still match.

    Used only to *forbid* (an alias, a mapping, a custom name), never to map: the
    parser maps with ``_tokens``/``_split_words``, so this reading can only leave
    more lines unmapped.
    """
    # Before normalizing: NFKD turns some symbols into letters ("™" → "tm").
    spaced = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in text)
    return _NAMING_WORD_RE.findall(normalize(spaced))


def _is_hidden_separator(char: str) -> bool:
    """A character the parser's cleanup removes or turns into letters, gluing two words.

    Invisible format characters (zero-width space, word joiner, soft hyphen...) and
    symbols whose compatibility form has letters ("™" → "TM", "℠", "㎏").
    """
    category = unicodedata.category(char)
    if category == "Cf":
        return True
    return category[0] not in "LNM" and any(
        c.isalpha() for c in unicodedata.normalize("NFKC", char)
    )


def _hidden_separators_as_space(text: str) -> str:
    return "".join(" " if _is_hidden_separator(c) else c for c in text)


def naming_key(text: str) -> str:
    """``naming_words`` joined by single spaces: "Peanut-Butter" → "peanut butter"."""
    return " ".join(naming_words(text))


_NAMING_CACHE: dict[str, tuple[_Index, Mapping[str, IngredientId]]] = {}


def _naming_index(catalog: Catalog) -> tuple[_Index, Mapping[str, IngredientId]]:
    """The catalog terms split with ``naming_words``: phrase index and whole-term keys."""
    cached = _NAMING_CACHE.get(catalog.version)
    if cached is not None and cached[0].terms_ref is catalog.terms:
        return cached
    grouped: dict[str, list[tuple[tuple[str, ...], IngredientId]]] = {}
    keys: dict[str, IngredientId] = {}
    for term, ingredient_id in catalog.terms.items():
        words = tuple(naming_words(term))
        if not words:
            continue
        grouped.setdefault(words[0], []).append((words, ingredient_id))
        keys.setdefault(" ".join(words), ingredient_id)
    index = _Index(
        terms_ref=catalog.terms,
        by_first_word={
            word: tuple(sorted(entries, key=lambda e: -len(e[0])))
            for word, entries in grouped.items()
        },
        fuzzy_forms={},
    )
    if len(_NAMING_CACHE) >= 8:
        _NAMING_CACHE.clear()
    _NAMING_CACHE[catalog.version] = (index, keys)
    return index, keys


def _longest(hits: Sequence[_Occurrence]) -> list[_Occurrence]:
    """The hits not inside a longer hit (a phrase inside a longer one belongs to it)."""
    return [
        h
        for h in hits
        if not any(
            o.start <= h.start and h.end <= o.end and o.end - o.start > h.end - h.start
            for o in hits
        )
    ]


def named_entries(
    text: str, catalog: Catalog, *, longest: bool = True, only_naming_words: bool = False
) -> tuple[IngredientId, ...]:
    """Entries whose name or synonym appears in ``text`` as whole words.

    Two readings, and what either finds counts: the parser's words
    (``_tokens``: elisions split, invisible characters removed) and
    ``naming_words`` (every non-alphanumeric character is a space). With
    ``longest`` only the longest phrases of each reading count. With
    ``only_naming_words`` only the second reading (for a text whose words were
    already split by hand, where the parser's elisions read wrongly: "d 'arachidi").
    """
    readings = [_occurrences(naming_words(text), _naming_index(catalog)[0])]
    if not only_naming_words:
        readings.insert(0, _occurrences(_tokens(normalize(text)), _index(catalog)))
    hits = [h for reading in readings for h in (_longest(reading) if longest else reading)]
    return tuple(dict.fromkeys(h.ingredient_id for h in hits))


def catalog_phrases_in(name: str, catalog: Catalog) -> tuple[IngredientId, ...]:
    """Entries whose name or synonym appears in ``name`` as whole words (T15, FIX-5).

    Only the longest phrases count: a phrase inside a longer one of the catalog
    belongs to it ("latte" in "latte di mandorla" is the almond milk entry, as the
    parser reads it). Punctuation, symbols and invisible characters separate words
    (``naming_words``): "basil/peanuts" and "peanut-butter" name what they contain.
    Used to check that an alias does not hide what the catalog already knows about
    its name (``app.domain.custom_ingredients``).
    """
    return named_entries(name, catalog, longest=True)


def term_named_by(name: str, catalog: Catalog) -> IngredientId | None:
    """The entry with a name or synonym equal to ``name``, punctuation ignored (FIX-5).

    "Pomodoro", "peanut-butter", "burro d arachidi" are catalog terms
    ("pomodoro", "peanut butter", "burro d'arachidi").
    """
    exact = catalog.terms.get(normalize(name))
    if exact is not None:
        return exact
    key = naming_key(name)
    return _naming_index(catalog)[1].get(key) if key else None


def is_measure_only(name: str) -> bool:
    """True if ``name`` has no ingredient word: only numbers and units ("g", "pizzico")."""
    return all(w in _UNITS or not any(c.isalpha() for c in w) for w in _tokens(normalize(name)))


# --- mapping ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Mapping:
    ingredient_id: IngredientId | None
    source: MappingSourceValue | None
    reason: UnmappedReason | None


def _map_name(
    name_words: Sequence[str],
    note_words: Sequence[str],
    catalog: Catalog,
    aliases: AliasLookup | None,
) -> tuple[_Mapping, tuple[IngredientId, ...]]:
    index = _index(catalog)
    name_hits = _occurrences(name_words, index)
    note_hits = _occurrences(note_words, index)
    mentioned = tuple(dict.fromkeys(h.ingredient_id for h in (*name_hits, *note_hits)))
    if not name_words:
        return _Mapping(None, None, UnmappedReason.empty), mentioned

    # 1. User alias: exact match of the whole name.
    if aliases:
        target = aliases.get(_join(name_words))
        if target is not None:
            if target not in catalog:
                return _Mapping(None, None, UnmappedReason.alias_unknown_target), mentioned
            if any(h.ingredient_id != target for h in note_hits):
                return _Mapping(None, None, UnmappedReason.other_ingredient), mentioned
            return _Mapping(target, "alias", None), mentioned

    # 2. Longest catalog phrase, surrounded only by descriptors.
    if name_hits:
        longest = max(h.end - h.start for h in name_hits)
        best = [h for h in name_hits if h.end - h.start == longest]
        main = best[0]
        if len({h.ingredient_id for h in best}) > 1:
            return _Mapping(None, None, UnmappedReason.ambiguous), mentioned
        others = [
            h
            for h in name_hits
            if h.ingredient_id != main.ingredient_id
            and not (main.start <= h.start and h.end <= main.end)
        ]
        others += [h for h in note_hits if h.ingredient_id != main.ingredient_id]
        if others:
            return _Mapping(None, None, UnmappedReason.other_ingredient), mentioned
        before, after = name_words[: main.start], name_words[main.end :]
        if not (_only_descriptors(before) and _only_descriptors(after)):
            return _Mapping(None, None, UnmappedReason.extra_words), mentioned
        return _Mapping(main.ingredient_id, "parser", None), mentioned

    # 3. Fuzzy: only when no catalog phrase appears anywhere in the line.
    if not note_hits:
        fuzzy = _fuzzy(name_words, index)
        if fuzzy is not None:
            return _Mapping(fuzzy, "parser", None), mentioned
    return _Mapping(None, None, UnmappedReason.no_match), mentioned


def _fuzzy(name_words: Sequence[str], index: _Index) -> IngredientId | None:
    """A one-letter typo of a single-word term of exactly one entry (see ``fuzzy_forms``)."""
    start, end = 0, len(name_words)
    while start < end and _descriptor_at(name_words, start):
        start += _descriptor_at(name_words, start)
    core = name_words[start:end]
    while core and _only_descriptors(core[-1:]):
        core = core[:-1]
    if len(core) != 1:
        return None  # several words: one of them may be a real word of another food
    ids = index.fuzzy_forms.get(core[0])
    if ids is None or len(ids) != 1:
        return None
    return next(iter(ids))


# --- line parsing ------------------------------------------------------------------------


_SEPARATORS = frozenset({",", ";", ":", "-"})
_IMMEDIATE_PAREN_RE = re.compile(r"^\d+(?:[.,/]\d+)?(?:\s+\d+/\d+)?\s*\(")


def _split_words(text: str) -> tuple[list[str], list[str]]:
    """Words of a cleaned line: (normalized words, the same words as written).

    Separators (``,`` ``;`` ``:`` and a lone ``-``) are words of their own;
    decimal commas, fractions and elisions are kept together or split as
    ``_tokens`` does.
    """
    text = re.sub(r"(\d)([^\W\d_])", r"\1 \2", text)  # 200g → 200 g
    text = re.sub(r"(\d)\s*-\s*(\d)", r"\1 - \2", text)  # 2-3 → 2 - 3
    text = re.sub(r",(?!\d)|(?<!\d),", " , ", text)  # keep decimal commas
    text = re.sub(r"[:;]", lambda m: f" {m.group(0)} ", text)
    text = re.sub(r"(?:^|\s)-(?:\s|$)", " - ", text)
    originals: list[str] = []
    for raw in text.replace("'", "' ").split():
        if raw in _SEPARATORS:
            originals.append(raw)
            continue
        word = raw.strip('"“”«».!?*{}')
        if raw.endswith("'") and word and not word.endswith("'"):
            word += "'"
        if word and word != "'":
            originals.append(word)
    normalized = [normalize(word) or word for word in originals]
    return normalized, originals


def _map_line(
    name_words: Sequence[str],
    alt_name_words: Sequence[str] | None,
    note_words: Sequence[str],
    catalog: Catalog,
    aliases: AliasLookup | None,
) -> tuple[_Mapping, tuple[IngredientId, ...], Sequence[str]]:
    """Map the name; when the unit word starts a catalog phrase, read it both ways.

    "1 bustina di lievito": "lievito" alone has no entry, but "bustina di
    lievito" is a synonym of baking powder. If the two readings give two
    different entries ("2 gram flour": flour or chickpea flour) the line is
    ambiguous and stays unmapped.
    """
    mapping, mentioned = _map_name(name_words, note_words, catalog, aliases)
    if not alt_name_words:
        return mapping, mentioned, name_words
    hits = _occurrences(alt_name_words, _index(catalog))
    if not any(h.start == 0 and h.end > 1 for h in hits):
        return mapping, mentioned, name_words
    alt_mapping, alt_mentioned = _map_name(alt_name_words, note_words, catalog, aliases)
    if alt_mapping.ingredient_id is None:
        return mapping, mentioned, name_words
    if mapping.ingredient_id is None:
        return alt_mapping, alt_mentioned, alt_name_words
    if mapping.ingredient_id != alt_mapping.ingredient_id:
        both = tuple(dict.fromkeys((*mentioned, *alt_mentioned)))
        return _Mapping(None, None, UnmappedReason.ambiguous), both, name_words
    return mapping, mentioned, name_words


def parse_line(
    text: str,
    catalog: Catalog,
    *,
    aliases: AliasLookup | None = None,
    group: str = "",
) -> LineParse:
    """Parse one ingredient line (see the module docstring).

    The cleanup removes invisible format characters (zero-width space, word
    joiner, soft hyphen: right inside a word, "pi<soft hyphen>noli") and turns
    symbols such as "™" into letters; but such a character may also stand between
    two words ("burro di<zero-width space>arachidi"). Then the line is read a
    second time with it as a space, and the two readings must agree (FIX-5): a
    mapping survives only if the second reading maps nothing else and names
    nothing else.
    """
    result, _ = _parse_line(text, catalog, aliases, group)
    raw_text = text.strip()
    if not any(_is_hidden_separator(c) for c in raw_text):
        return result
    spaced, spaced_named = _parse_line(
        _hidden_separators_as_space(raw_text), catalog, aliases, group
    )
    mentioned = tuple(dict.fromkeys((*result.mentioned, *spaced.mentioned)))
    target = result.line.ingredient_id
    if target is not None:
        forbidden = set(spaced_named.in_notes) | spaced_named.from_unit
        if result.mapping_source == "parser" or spaced.name != result.name:
            # Only the naming reading: the hidden separator may have been next to an
            # elision ("burro d<zero-width space>'arachidi" → "d 'arachidi").
            forbidden |= set(
                named_entries(spaced.name, catalog, longest=True, only_naming_words=True)
            )
        if spaced.line.ingredient_id not in {None, target} or forbidden - {target}:
            return replace(
                result,
                line=replace(result.line, ingredient_id=None),
                mapping_source=None,
                unmapped_reason=UnmappedReason.other_ingredient,
                mentioned=mentioned,
            )
    return replace(result, mentioned=mentioned)


def line_names(text: str, catalog: Catalog) -> tuple[str, ...]:
    """The names an alias of the line ``text`` must not hide anything of (D29, FIX-5).

    First the name of the line (``LineParse.name``, the alias key); then, when
    different, the name read from the unit word ("bustina di lievito/basilico" for
    the name "lievito/basilico": the unit word starts a catalog phrase) and the
    names read with the hidden separators as spaces (see ``parse_line``: "burro
    diarachidi" and "burro di arachidi").
    """
    readings = [text]
    if any(_is_hidden_separator(c) for c in text):
        readings.append(_hidden_separators_as_space(text))
    names: list[str] = []
    for reading in readings:
        result, named = _parse_line(reading, catalog, None, "")
        names.append(result.name)
        if named.unit_name is not None:
            names.append(named.unit_name)
    return tuple(dict.fromkeys(n for n in names if n))


@dataclass(frozen=True, slots=True)
class _Named:
    """Entries a line names, read with ``named_entries``: name (longest phrases), notes (all).

    ``from_unit`` are the longest phrases that start at the unit word and are not in
    the name ("**bustina** di lievito": baking powder, while the name is "lievito").
    ``unit_name`` is the name read from the unit word, when there is one.
    """

    in_name: frozenset[IngredientId]
    in_notes: frozenset[IngredientId]
    from_unit: frozenset[IngredientId]
    unit_name: str | None


def _phrases_from_unit_word(unit_name: str, catalog: Catalog) -> frozenset[IngredientId]:
    """Entries of the catalog phrases that start at the unit word and go past it."""
    hits = [
        *_occurrences(_tokens(unit_name), _index(catalog)),
        *_occurrences(naming_words(unit_name), _naming_index(catalog)[0]),
    ]
    return frozenset(h.ingredient_id for h in hits if h.start == 0 and h.end > 1)


def _parse_line(
    text: str,
    catalog: Catalog,
    aliases: AliasLookup | None,
    group: str,
) -> tuple[LineParse, _Named]:
    raw_text = text.strip()
    cleaned = _BULLET_RE.sub("", clean_text(raw_text)).lstrip("\\").strip()
    immediate_paren = bool(_IMMEDIATE_PAREN_RE.match(cleaned))

    # Notes in parentheses (nested ones are read from the inside out).
    paren_notes: list[str] = []

    def keep_note(match: re.Match[str]) -> str:
        paren_notes.append((match.group(1) or match.group(2) or "").strip())
        return " "

    body = cleaned
    while _PAREN_RE.search(body):
        body = _PAREN_RE.sub(keep_note, body)
    body = re.sub(r"[()\[\]]", " ", body)

    body, is_qb, is_optional = _strip_markers(body)
    notes: list[str] = []
    for note in paren_notes:
        stripped, note_qb, note_optional = _strip_markers(note)
        is_qb = is_qb or note_qb
        is_optional = is_optional or note_optional
        if stripped:
            notes.append(stripped)
    approx = bool(_APPROX_RE.search(body))
    body = _APPROX_RE.sub(" ", body).strip()

    words, originals = _split_words(body)
    while words and words[-1] in _SEPARATORS:
        words.pop()
        originals.pop()

    amount = _read_leading_amount(words, originals)
    name_start, name_end = amount.consumed, len(words)
    if amount.consumed == 0:
        trailing = _read_trailing_amount(words)
        if trailing is not None:
            amount, name_end = trailing

    # Name, then notes after the first separator.
    cut = next((i for i in range(name_start, name_end) if words[i] in {",", ";", "-"}), name_end)
    name_words = [w for w in words[name_start:cut] if w != ":"]
    while name_words and name_words[0] in _CONNECTORS:
        name_words.pop(0)
    alt_name_words: list[str] | None = None
    if amount.unit_start is not None:
        alt_name_words = [w for w in words[amount.unit_start : cut] if w != ":"]
    comma_note = _tidy(_join([w for w in originals[cut + 1 : name_end] if w != ":"]))

    quantity, unit = amount.quantity, amount.unit
    # A weight or volume in parentheses wins over pieces: "1 (400 g) can tomatoes".
    if unit in {None, "piece", "pack"} and not (is_qb and not amount.explicit):
        count = quantity if (quantity is not None and amount.explicit) else 1.0
        for note in list(notes):
            parsed = _paren_amount(note)
            if parsed is None:
                continue
            if immediate_paren or count == 1.0:
                quantity, unit = count * parsed[0], parsed[1]
                notes.remove(note)
            break
    if (is_qb and not amount.explicit) or quantity is None:
        quantity, unit = None, None

    note_parts = [*amount.notes]
    if approx:
        note_parts.append("circa")
    note_parts.extend(notes)
    if comma_note:
        note_parts.append(comma_note)
    if is_qb:
        note_parts.append(QB_NOTE)

    note_words = _tokens(normalize(" , ".join([*notes, comma_note])))
    mapping, mentioned, used_name = _map_line(
        name_words, alt_name_words, note_words, catalog, aliases
    )
    if mapping.ingredient_id is not None and any(
        _note_changes_product(note, mapping.ingredient_id, catalog) for note in (*notes, comma_note)
    ):
        mapping = _Mapping(None, None, UnmappedReason.note_changes_product)
    if (
        mapping.source == "parser"
        and len(used_name) == 1
        and used_name[0] in _UNITS
        and unit in {None, "piece"}
    ):
        # "4 cloves", "cloves q.b.": the word is also a unit (garlic cloves), the
        # ingredient may be missing.
        mapping = _Mapping(None, None, UnmappedReason.ambiguous)

    # What the line names, with punctuation and symbols as word separators (FIX-5):
    # "burro/arachidi", "basil (peanut-butter)". This reading only ever unmaps.
    note_text = " , ".join([*notes, comma_note])
    name_text = _join(used_name)
    in_name = frozenset(named_entries(name_text, catalog, longest=True))
    # The unit word may start a catalog phrase the name lacks: "1 bustina di lievito/
    # basilico" has the name "lievito/basilico" but names baking powder (gluten).
    unit_name = _join(alt_name_words) if alt_name_words else None
    from_unit = (
        _phrases_from_unit_word(unit_name, catalog) - in_name
        if unit_name is not None and unit_name != name_text
        else frozenset()
    )
    named = _Named(
        in_name=in_name,
        in_notes=frozenset(named_entries(note_text, catalog, longest=False)),
        from_unit=from_unit,
        unit_name=unit_name,
    )
    mentioned = tuple(
        dict.fromkeys(
            (
                *mentioned,
                *named_entries(name_text, catalog, longest=False),
                *named.in_notes,
                *sorted(named.from_unit),
            )
        )
    )
    if mapping.ingredient_id is not None:
        forbidden = set(named.in_notes) | named.from_unit
        if mapping.source == "parser":
            # An alias name may contain phrases its target covers: D29 decides that.
            forbidden |= named.in_name
        if forbidden - {mapping.ingredient_id}:
            mapping = _Mapping(None, None, UnmappedReason.other_ingredient)

    line = ParsedLine(
        raw_text=raw_text,
        quantity=_round(quantity),
        unit=unit,
        ingredient_id=mapping.ingredient_id,
        note=", ".join(p for p in note_parts if p),
        optional=is_optional,
        group=group,
    )
    return (
        LineParse(
            line=line,
            name=name_text,
            mapping_source=mapping.source,
            unmapped_reason=mapping.reason,
            mentioned=mentioned,
        ),
        named,
    )


#: Grammar words a harmless note may contain: articles, prepositions and
#: joiners. Alternatives ("o", "oppure", "or") are here too: what follows them
#: must still be harmless or name the same entry ("mozzarella (o fiordilatte)"),
#: so "(o di semi)", "(o gianduia)", ", or cricket flour" leave the line unmapped.
_NOTE_GRAMMAR_WORDS = frozenset(
    {
        "il",
        "lo",
        "la",
        "i",
        "gli",
        "le",
        "l'",
        "un",
        "uno",
        "una",
        "un'",
        "di",
        "d'",
        "del",
        "dello",
        "della",
        "dei",
        "degli",
        "delle",
        "dell'",
        "a",
        "ad",
        "al",
        "allo",
        "alla",
        "ai",
        "agli",
        "alle",
        "all'",
        "da",
        "dal",
        "dalla",
        "in",
        "nel",
        "nella",
        "con",
        "col",
        "per",
        "e",
        "ed",
        "o",
        "od",
        "oppure",
        "piu",
        "the",
        "an",
        "of",
        "with",
        "for",
        "to",
        "into",
        "at",
        "and",
        "or",
        "plus",
        "if",
        "as",
        ",",
        ";",
        ":",
        "-",
        "/",
        "+",
        "&",
    }
)
#: Preparation words a harmless note may contain, besides ``DESCRIPTOR_PHRASES``.
#: Same rules as the descriptors: never an ingredient, a colour, "fresco",
#: "secco", "affumicato", "cotto" or a cooking participle (``test_no_note_word_
#: contains_a_catalog_term``). Any other word in a note leaves the line unmapped.
_IT_NOTE_STEMS = (
    "morbid",
    "sciolt",
    "setacciat",
    "spremut",
    "pesat",
    "ridott",
    "divis",
    "intiepidit",
    "scremat",
)
_NOTE_WORDS = (
    "succo",
    "scorza",
    "buccia",
    "solo",
    "soltanto",
    "circa",
    "altro",
    "altra",
    "altri",
    "altre",
    "temperatura",
    "ambiente",
    "semolato",
    "parzialmente",
    "ben",
    "bene",
    "juice",
    "zest",
    "juiced",
    "zested",
    "only",
    "about",
    "approximately",
    "more",
    "extra",
    "additional",
    "divided",
    "packed",
    "lightly",
    "loosely",
    "firmly",
    "sifted",
    "squeezed",
    "cut",
    "pieces",
    "chunks",
    "cubes",
    "wedges",
    "strips",
    "inch",
    "inches",
    "thick",
    "trimmed",
    "pitted",
    "cored",
    "needed",
    "well",
    "room",
    "temperature",
)


def _note_word_phrases() -> frozenset[tuple[str, ...]]:
    phrases: set[tuple[str, ...]] = set()
    for stem in _IT_NOTE_STEMS:
        for ending in "oaie":
            phrases.add((stem + ending,))
    for text in _NOTE_WORDS:
        phrases.add(tuple(_tokens(normalize(text))))
    return frozenset(phrases)


#: Every harmless note word that is not a descriptor, as normalized word tuples.
NOTE_WORD_PHRASES: frozenset[tuple[str, ...]] = _note_word_phrases()
#: Words that, in a note, mean a substitute product with other allergens.
_PRODUCT_MODIFIERS: frozenset[tuple[str, ...]] = frozenset(
    tuple(_tokens(normalize(text)))
    for text in (
        "vegetale",
        "vegetali",
        "vegano",
        "vegana",
        "vegani",
        "vegane",
        "vegan",
        "veg",
        "plant-based",
        "plant based",
        "dairy-free",
        "dairy free",
        "senza glutine",
        "gluten-free",
        "gluten free",
        "senza lattosio",
        "lactose-free",
        "lactose free",
        "senza uova",
        "egg-free",
        "soia",
        "soya",
        "soy",
    )
)


_NUMBER_WITH_UNIT_RE = re.compile(r"^\d+(?:[.,]\d+)?-?([a-z]+)$")


def _number_with_unit(word: str) -> bool:
    """``150g``, ``2cm``: a number glued to a unit."""
    match = _NUMBER_WITH_UNIT_RE.match(word)
    return match is not None and (match.group(1) in _UNITS or match.group(1) in {"cm", "inch"})


def _note_changes_product(note: str, ingredient_id: IngredientId, catalog: Catalog) -> bool:
    """True if a note may describe another product than the mapped entry.

    A note is harmless only if every word is a descriptor, a preparation word
    (``NOTE_WORD_PHRASES``), a number, a unit or quantity word, a grammar word,
    or a catalog phrase of the same entry. Anything else (an alternative, an
    addition, an unknown word: "(o di semi)", "(o gianduia)", "(salsa)", "(di
    soia)") leaves the line unmapped: in doubt, no mapping. A substitute-product
    word ("vegetale", "senza glutine") always blocks, even if listed elsewhere.
    """
    words = _tokens(normalize(note))
    if not words:
        return False
    if any(
        tuple(words[i : i + len(modifier)]) == modifier
        for modifier in _PRODUCT_MODIFIERS
        for i in range(len(words))
    ):
        return True
    same_entry = {
        h.start: h.end
        # Shortest first, so the longest phrase at each start wins.
        for h in sorted(_occurrences(words, _index(catalog)), key=lambda h: h.end - h.start)
        if h.ingredient_id == ingredient_id
    }
    i = 0
    while i < len(words):
        word = words[i]
        if i in same_entry:
            i = same_entry[i]
            continue
        descriptor = _descriptor_at(words, i)
        if descriptor:
            i += descriptor
            continue
        if (word,) in NOTE_WORD_PHRASES or (
            word in _NOTE_GRAMMAR_WORDS
            or word in _UNITS
            or word in _NUMBER_WORDS
            or _DECIMAL_RE.match(word)
            or _FRACTION_RE.match(word)
            or _number_with_unit(word)
        ):
            i += 1
            continue
        return True
    return False


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


# --- sections ---------------------------------------------------------------------------

#: Closed list of section words for ingredient lists (PIANO §4.2), normalized.
INGREDIENT_SECTION_WORDS: frozenset[str] = frozenset(
    {
        "impasto",
        "ripieno",
        "condimento",
        "salsa",
        "crema",
        "base",
        "guarnizione",
        "decorazione",
        "topping",
        "dough",
        "filling",
        "sauce",
        "dressing",
        "garnish",
    }
)
_HEADER_MAX_LENGTH = 60
_HASH_HEADER_RE = re.compile(r"^##(?:\s+(.*))?$")
_ESCAPE = "\\"


def section_header(line: str, kind: SectionKind) -> str | None:
    """The section name if ``line`` is a header, else ``None`` (``""`` = end of sections).

    ``## Name`` is always a header (``##`` alone closes the current section).
    A line ending with ``:`` (≤ 60 characters, not starting with a digit) is a
    header in steps; in ingredients only if it starts with ``Per ``/``For `` or
    is a section word of the closed list. A line starting with ``\\`` never is.
    """
    stripped = line.strip()
    if not stripped or stripped.startswith(_ESCAPE):
        return None
    hashed = _HASH_HEADER_RE.match(stripped)
    if hashed:
        return (hashed.group(1) or "").strip()
    if not stripped.endswith(":") or len(stripped) > _HEADER_MAX_LENGTH:
        return None
    if stripped[0].isdigit():
        return None
    body = stripped[:-1].strip()
    if not body:
        return None
    if kind == "steps":
        return body
    folded = normalize(clean_text(body))
    if folded.startswith(("per ", "for ")) or folded in INGREDIENT_SECTION_WORDS:
        return body
    return None


def split_sections(text: str, kind: SectionKind) -> tuple[TextLine, ...]:
    """Split pasted text into non-empty lines with their section (headers removed)."""
    group = ""
    lines: list[TextLine] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        header = section_header(stripped, kind)
        if header is not None:
            group = header
            continue
        if stripped.startswith(_ESCAPE):
            stripped = stripped[1:].strip()
            if not stripped:
                continue
        lines.append(TextLine(group=group, text=stripped))
    return tuple(lines)


def sections_to_text(lines: Iterable[TextLine], kind: SectionKind) -> str:
    """Inverse of ``split_sections``: ``## Name`` before each section change.

    A line that would read as a header (``Salsa:``, a step ending with ``:``)
    or that starts with ``\\`` is written with a leading ``\\``, so that
    ``split_sections(sections_to_text(lines))`` gives back the same lines.
    """
    out: list[str] = []
    current = ""
    for item in lines:
        group = " ".join(item.group.split())
        text = item.text.strip()
        if not text:
            continue
        if group != current:
            out.append(f"## {group}" if group else "##")
            current = group
        if text.startswith(_ESCAPE) or section_header(text, kind) is not None:
            text = _ESCAPE + text
        out.append(text)
    return "\n".join(out)


def parse_ingredients(
    text: str,
    catalog: Catalog,
    *,
    aliases: AliasLookup | None = None,
) -> tuple[LineParse, ...]:
    """Parse a pasted ingredient list: sections, then every line (in order)."""
    return tuple(
        parse_line(item.text, catalog, aliases=aliases, group=item.group)
        for item in split_sections(text, "ingredients")
    )
