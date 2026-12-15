"""Tolerant ingredient line parser and section headers (PIANO.md §4.1, §4.3, T07).

Pure functions, no I/O: the caller passes the ``Catalog`` and the user's aliases
(a mapping, read from the ``ingredient_alias`` table by the services). Italian and
English lines are parsed with the same rules.

What a line becomes (``parse_line``):

- **quantity and unit** (taken from the v2 parser, riuso/06): integers, decimals
  with comma or dot, fractions (``1/2``, ``1 1/2``, ``½``, ``1½``), ranges (``2-3``
  → upper limit, note ``"2-3"``), words (``un``, ``mezzo``, ``un paio di``,
  ``a dozen``), the unit before the number (``gr 200 farina``), the quantity at the
  end (``Farina 00: 200 g``), a weight in parentheses that wins over pieces
  (``1 (400g) can tomatoes``, ``1 (15 oz.) can`` → 400 g, 425 g), as does a size
  before a container (``1 15oz. can diced tomatoes`` → 425 g). Units are the
  catalog's ``UNITS``: kg/hg/oz/lb → g, l/dl/cl/bicchiere → ml; a cup (``cup``,
  ``tazza``) stays a ``cup`` (it is millilitres only for a liquid, an ingredient
  measured in ml: never ml for a solid, FIX-22); containers are ``can`` (can, tin,
  lattina, scatola, barattolo) and ``jar`` (jar, vasetto); a bare number means
  pieces. A clove, a stalk or a container of an ingredient counted in pieces
  (garlic, celery) is a piece;
- **"q.b."** (``qb``, ``quanto basta``, ``to taste``, ``a piacere``) → no quantity
  (unless one is written) and note ``"q.b."``; **optional** (``facoltativo``,
  ``opzionale``, ``optional``, ``if desired``) → ``optional``; vague measures
  (``un filo d'olio``, ``una noce di burro``) → no quantity, the measure in the note;
- **notes**: text in parentheses and after the first comma;
- **ingredient**: see "Mapping".

Mapping (tolerant, PIANO.md §4.3, LEZIONI.md §6.1): a wrong mapping costs at most
one shopping item, an unrecognized line goes to the list with its original text.

1. *alias* of the user: the whole name of the line (``LineParse.name``) → an id,
   or ``None`` = "nessuno" (the line stays unrecognized on purpose);
2. the **longest catalog phrase in the name** (whole words; the words around it are
   descriptors and are ignored): "burro di arachidi" beats "burro", "brodo
   vegetale" is not "dado", "noce moscata" is not "noci"; on a tie the first one,
   unless the phrase right after it is more specific ("pasta brisé" is not "pasta");
3. the longest catalog phrase **anywhere in the line** (notes, unit word);
4. **fuzzy**: the name without descriptor words, if at least
   ``FUZZY_MIN_LENGTH`` characters long, against every catalog term with difflib
   (ratio ≥ ``FUZZY_CUTOFF``): ``mozarella``, ``spagetti``, ``parmiggiano``;
5. otherwise not recognized (``ingredient_id = None``).

Section headers (``section_header``, ``split_sections``): a line starting with
``## `` is always a header. In ingredient lists a line ending with ``:`` (at most
60 characters, not starting with a digit) is a header only if it starts with
``Per ``/``For `` or is a known section word (``Impasto``, ``Ripieno``,
``Sauce``...): ``Farina 00: 200 g`` and ``Arachidi:`` stay ingredient lines. In
steps the colon is enough. A line starting with ``\\`` is never a header (the
backslash is dropped): ``sections_to_text`` uses it to keep the round trip
text → structure → text lossless.

``PARSER_VERSION`` must change whenever a change here can change the result of a
line already saved: the startup hook ``recipes.reparse`` (priority 25) then
parses the saved lines again (``app.services.recipe_lines``).
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.domain.catalog import Catalog, normalize, unify_apostrophes
from app.domain.scaling import CUP_ML
from app.domain.types import IngredientId, ParsedLine

#: Version of the parsing rules. Bump it with every change that can change the
#: result of a saved line: the saved lines are then parsed again at startup.
PARSER_VERSION = "3.3"

#: User aliases: normalized line name (``LineParse.name``) → catalog id, or
#: ``None`` = the user chose "nessuno" (the line stays unrecognized).
AliasLookup = Mapping[str, IngredientId | None]

#: How a line was recognized: user alias, catalog phrase in the name, catalog
#: phrase elsewhere in the line, fuzzy match; ``None`` = not recognized.
MatchKind = Literal["alias", "name", "line", "fuzzy"]
SectionKind = Literal["ingredients", "steps"]

#: Note written for "q.b." lines (content, not a UI sentence).
QB_NOTE = "q.b."

#: Fuzzy matching (PIANO.md §4.3): difflib ratio threshold and minimum length of
#: the name (descriptors removed) for a fuzzy match to be tried.
FUZZY_CUTOFF = 0.85
FUZZY_MIN_LENGTH = 5

#: Units that mean "one piece" of an ingredient counted in pieces: a garlic clove
#: and a celery stalk are the catalog's piece (``default_unit: piece``, T06), and so
#: is a container of such an ingredient (as before containers had their own unit).
PIECE_LIKE_UNITS: frozenset[str] = frozenset({"clove", "stalk", "can", "jar"})
#: Containers: a size written before one is the amount ("1 15oz. can", FIX-22).
CONTAINER_UNITS: frozenset[str] = frozenset({"can", "jar", "pack"})


@dataclass(frozen=True, slots=True)
class LineParse:
    """Result of parsing one ingredient line.

    ``name`` is the normalized name of the line (what is left after removing the
    quantity, the unit, the notes and the q.b./optional markers): the key of the
    user's aliases (``ingredient_alias.text``). ``match`` says how the ingredient
    was recognized (``None`` = not recognized).
    """

    line: ParsedLine
    name: str
    match: MatchKind | None


@dataclass(frozen=True, slots=True)
class TextLine:
    """A non-header line of a pasted list (ingredients or steps), with its section."""

    group: str
    text: str


# --- text cleaning ---------------------------------------------------------------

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
    """Canonical normalized form of a name (the form of ``LineParse.name``, the alias key)."""
    return _join(_tokens(normalize(text)))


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


def strip_to_taste(text: str) -> str:
    """``text`` without its "q.b." markers (the ones ``parse_line`` reads: ``q.b.``,
    ``qb``, ``quanto basta``, ``to taste``, ``a piacere``, ``as needed``).

    For the shopping list (PIANO.md §4.3: an unrecognized line goes there without what
    the parser read): "erbette di campo q.b." and "erbette di campo (q.b.)" →
    "erbette di campo"; "erbette (fresche, q.b.)" → "erbette (fresche)". A text without
    markers is returned unchanged; notes in parentheses or after a comma stay.
    """
    if not _QB_RE.search(text):
        return text

    def in_parentheses(match: re.Match[str]) -> str:
        whole = match.group(0)
        if not _QB_RE.search(whole):
            return whole
        content = _tidy(_QB_RE.sub(" ", whole[1:-1]))
        return f"{whole[0]}{content}{whole[-1]}" if content else " "

    return _tidy(_QB_RE.sub(" ", _PAREN_RE.sub(in_parentheses, text)))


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
    add("cup tazza", "cup")
    add_plural("cups tazze", "cup")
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
    add("lattina barattolo scatola scatoletta can tin", "can")
    add_plural("lattine barattoli scatole scatolette cans tins", "can")
    add("vasetto jar", "jar")
    add_plural("vasetti jars", "jar")
    add("pezzo pz pz. fetta fettina foglia cubetto rametto piece slice leaf sprig", "piece")
    add_plural("pezzi fette fettine foglie cubetti rametti pieces slices leaves sprigs", "piece")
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


_FLUID_OUNCE = _Unit("ml", 29.57, countable=False)


def _is_fluid_ounce(words: Sequence[str], i: int) -> bool:
    return i + 1 < len(words) and words[i] == "fl" and words[i + 1] in {"oz", "oz."}


def _read_sized_container(words: Sequence[str], start: int) -> tuple[float, str, int] | None:
    """A size before a container: "15 oz can", "400 g lattina" → (amount, unit, end).

    Only a weight or a volume followed by a container word, and some name after it.
    """
    size = _read_simple_number(words, start)
    if size is None:
        return None
    value, _, i = size
    if _is_fluid_ounce(words, i):
        measure: _Unit | None = _FLUID_OUNCE
        i += 2
    else:
        measure = _UNITS.get(words[i]) if i < len(words) else None
        i += 1
    if measure is None or measure.countable or measure.unit is None:
        return None
    container = _UNITS.get(words[i]) if i < len(words) else None
    if container is None or container.unit not in CONTAINER_UNITS:
        return None
    end = _skip_connector(words, i + 1)
    if end >= len(words):
        return None
    return value * measure.factor, measure.unit, end


def _read_unit(words: Sequence[str], start: int, *, has_number: bool) -> tuple[_Unit, int] | None:
    """A unit at ``start`` (with its modifiers and the following "di/of"); returns (unit, end)."""
    i = start
    while i < len(words) and words[i] in _UNIT_PREFIX_MODIFIERS:
        i += 1
    if i >= len(words):
        return None
    word = words[i]
    # "fl oz" (fluid ounce) is a volume.
    if _is_fluid_ounce(words, i):
        unit: _Unit | None = _FLUID_OUNCE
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
        # A size before a container: "1 15oz. can diced tomatoes" → 425 g.
        sized = _read_sized_container(words, i)
        if sized is not None:
            size, unit_code, end = sized
            amount.quantity = number.value * size
            amount.unit = unit_code
            amount.consumed = end
            amount.unit_start = i
            return amount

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
    word = match.group(2)
    unit = _UNITS.get(word) or _UNITS.get(word.rstrip("."))  # "(15 oz.)"
    if unit is None or unit.countable or unit.unit is None:
        return None
    return float(match.group(1).replace(",", ".")) * unit.factor, unit.unit


# --- descriptors (only used to find the core of a name for fuzzy matching) ---------

#: Words that describe an ingredient without naming it (normalized, it + en). The
#: catalog phrase match ignores the words around the phrase anyway: this list only
#: decides which words fuzzy matching compares, so it is deliberately broad.
DESCRIPTOR_WORDS: frozenset[str] = frozenset(
    {
        # grammar
        "di",
        "d'",
        "del",
        "dello",
        "della",
        "dei",
        "degli",
        "delle",
        "da",
        "dal",
        "dalla",
        "a",
        "al",
        "allo",
        "alla",
        "ai",
        "agli",
        "alle",
        "in",
        "con",
        "senza",
        "per",
        "e",
        "o",
        "oppure",
        "tipo",
        "il",
        "lo",
        "la",
        "i",
        "gli",
        "le",
        "un",
        "uno",
        "una",
        "un'",
        "of",
        "the",
        "and",
        "or",
        "for",
        "with",
        "without",
        "to",
        "an",
        # quality, origin, grade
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
        "organic",
        "extra",
        "00",
        "0",
        "1",
        "2",
        "nostrano",
        "nostrana",
        "casereccio",
        "casereccia",
        "fresco",
        "fresca",
        "freschi",
        "fresche",
        "fresh",
        "secco",
        "secca",
        "secchi",
        "secche",
        "dried",
        "dry",
        "surgelato",
        "surgelata",
        "surgelati",
        "surgelate",
        "frozen",
        "intero",
        "intera",
        "interi",
        "intere",
        "whole",
        "maturo",
        "matura",
        "maturi",
        "mature",
        "ripe",
        "qualita",
        "buono",
        "buona",
        "good",
        "quality",
        # size
        "piccolo",
        "piccola",
        "piccoli",
        "piccole",
        "small",
        "medio",
        "media",
        "medi",
        "medie",
        "medium",
        "grande",
        "grandi",
        "large",
        "big",
        "grosso",
        "grossa",
        "grossi",
        "grosse",
        "sottile",
        "sottili",
        "thin",
        "spesso",
        "spessa",
        "thick",
        "fine",
        "fini",
        # preparation
        "grattugiato",
        "grattugiata",
        "grattugiati",
        "grattugiate",
        "grattato",
        "grattata",
        "tritato",
        "tritata",
        "tritati",
        "tritate",
        "tagliato",
        "tagliata",
        "tagliati",
        "tagliate",
        "affettato",
        "affettata",
        "affettati",
        "affettate",
        "sminuzzato",
        "sminuzzata",
        "sbucciato",
        "sbucciata",
        "sbucciati",
        "sbucciate",
        "sgusciato",
        "sgusciata",
        "sgusciati",
        "sgusciate",
        "lavato",
        "lavata",
        "lavati",
        "lavate",
        "mondato",
        "mondata",
        "mondati",
        "mondate",
        "pulito",
        "pulita",
        "puliti",
        "pulite",
        "sgocciolato",
        "sgocciolata",
        "sgocciolati",
        "sgocciolate",
        "scolato",
        "scolata",
        "scolati",
        "scolate",
        "ammollato",
        "ammollati",
        "dissalato",
        "dissalati",
        "denocciolato",
        "denocciolata",
        "denocciolati",
        "denocciolate",
        "sbattuto",
        "sbattuta",
        "sbattuti",
        "sbattute",
        "ammorbidito",
        "morbido",
        "morbida",
        "morbidi",
        "macinato",
        "macinata",
        "macinati",
        "macinate",
        "tostato",
        "tostata",
        "tostati",
        "tostate",
        "fuso",
        "fusa",
        "fusi",
        "fuse",
        "setacciato",
        "setacciata",
        "freddo",
        "fredda",
        "freddi",
        "fredde",
        "tiepido",
        "tiepida",
        "tiepidi",
        "tiepide",
        "caldo",
        "calda",
        "caldi",
        "calde",
        "finemente",
        "grossolanamente",
        "sottilmente",
        "cubetti",
        "dadini",
        "pezzetti",
        "rondelle",
        "listarelle",
        "julienne",
        "scaglie",
        "lamelle",
        "temperatura",
        "ambiente",
        "buccia",
        "semi",
        "friggere",
        "spolverare",
        "ungere",
        "decorare",
        "guarnire",
        "servire",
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
        "crushed",
        "ground",
        "softened",
        "melted",
        "cold",
        "warm",
        "room",
        "temperature",
        "boneless",
        "skinless",
        "unsalted",
        "salted",
        "plain",
        "packed",
        "trimmed",
        "halved",
        "quartered",
        "cubed",
        "beaten",
        "toasted",
        "divided",
        "juiced",
        "zested",
        "garnish",
        "serving",
        "dusting",
    }
)


def _core_words(words: Sequence[str]) -> list[str]:
    """The words of a name that are not descriptors nor numbers."""
    return [
        w
        for w in words
        if w not in DESCRIPTOR_WORDS and any(c.isalpha() for c in w) and w not in _UNITS
    ]


# --- catalog index ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Index:
    terms_ref: Mapping[str, IngredientId]
    #: first word of a term → (term words, id), longest terms first
    by_first_word: Mapping[str, tuple[tuple[tuple[str, ...], IngredientId], ...]]
    #: every normalized term, sorted (fuzzy candidates)
    all_terms: tuple[str, ...]
    #: id → the proper leading word sequences of its multi-word terms
    #: ("pasta brisee" → ("pasta",)): the entry is a kind of those words
    heads: Mapping[IngredientId, frozenset[tuple[str, ...]]]


_INDEX_CACHE: dict[str, _Index] = {}


def _index(catalog: Catalog) -> _Index:
    cached = _INDEX_CACHE.get(catalog.version)
    if cached is not None and cached.terms_ref is catalog.terms:
        return cached
    grouped: dict[str, list[tuple[tuple[str, ...], IngredientId]]] = {}
    heads: dict[IngredientId, set[tuple[str, ...]]] = {}
    for term, ingredient_id in catalog.terms.items():
        words = tuple(_tokens(term))
        if words:
            grouped.setdefault(words[0], []).append((words, ingredient_id))
            entry_heads = heads.setdefault(ingredient_id, set())
            entry_heads.update(words[:size] for size in range(1, len(words)))
    index = _Index(
        terms_ref=catalog.terms,
        by_first_word={
            word: tuple(sorted(entries, key=lambda e: -len(e[0])))
            for word, entries in grouped.items()
        },
        all_terms=tuple(sorted(_join(_tokens(term)) for term in catalog.terms)),
        heads={ingredient_id: frozenset(found) for ingredient_id, found in heads.items()},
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


def _longest_phrase(words: Sequence[str], index: _Index) -> IngredientId | None:
    """The entry of the longest catalog phrase in ``words`` (most words).

    "burro di arachidi" beats "burro", "olio extravergine d'oliva" beats "olio".
    On a tie the first phrase wins: in Italian the first noun names the product
    ("latte di anacardi", "pane al sesamo", "sale e pepe"), unless the phrase
    right after it is **more specific**: its entry has a longer term that starts
    with the words of the first phrase. "pasta brisé" → "pasta" and "brise" tie,
    but ``brisee_pastry`` is a "pasta …" ("pasta brisée"), so the pastry wins over
    the dry pasta. Only a phrase that follows directly counts: in "burro o
    margarina" the alternatives keep the first-named rule.
    """
    hits = _occurrences(words, index)
    if not hits:
        return None
    longest = max(hit.end - hit.start for hit in hits)
    tied = sorted((hit for hit in hits if hit.end - hit.start == longest), key=lambda h: h.start)
    best = tied[0]
    for hit in tied[1:]:
        if hit.start == best.end and tuple(words[best.start : best.end]) in index.heads.get(
            hit.ingredient_id, frozenset()
        ):
            best = hit
    return best.ingredient_id


def _fuzzy(name_words: Sequence[str], catalog: Catalog, index: _Index) -> IngredientId | None:
    """The closest catalog term to the core of the name (difflib ratio ≥ FUZZY_CUTOFF)."""
    core = _join(_core_words(name_words))
    if len(core) < FUZZY_MIN_LENGTH:
        return None
    close = difflib.get_close_matches(core, index.all_terms, n=1, cutoff=FUZZY_CUTOFF)
    if not close:
        return None
    return catalog.terms.get(close[0]) or catalog.terms.get(normalize(close[0]))


def map_name(
    name_words: Sequence[str],
    line_words: Sequence[str],
    catalog: Catalog,
    aliases: AliasLookup | None = None,
) -> tuple[IngredientId | None, MatchKind | None]:
    """Map a line on the catalog: alias → name → line → fuzzy → not recognized."""
    if aliases and name_words:
        key = _join(name_words)
        if key in aliases:
            target = aliases[key]
            if target is None:
                return None, None  # the user chose "nessuno"
            if target in catalog:
                return target, "alias"
            # The alias points to an entry no longer in the catalog: parse normally.
    index = _index(catalog)
    found = _longest_phrase(name_words, index)
    if found is not None:
        return found, "name"
    found = _longest_phrase(line_words, index)
    if found is not None:
        return found, "line"
    found = _fuzzy(name_words, catalog, index)
    if found is not None:
        return found, "fuzzy"
    return None, None


def is_measure_only(name: str) -> bool:
    """True if ``name`` has no ingredient word: only numbers and units ("g", "pizzico")."""
    return all(w in _UNITS or not any(c.isalpha() for c in w) for w in _tokens(normalize(name)))


def catalog_terms(catalog: Catalog, ingredient_id: IngredientId | None) -> str:
    """Names and synonyms (it + en) of an entry, space separated; ``""`` if unknown.

    The value of ``recipe_ingredient.catalog_terms`` (search by ingredient,
    PIANO.md §4.1): written by the recipes service (T10) and by the re-parse hook.
    """
    ingredient = catalog.get(ingredient_id) if ingredient_id is not None else None
    if ingredient is None:
        return ""
    return " ".join(dict.fromkeys(ingredient.terms()))


# --- line parsing ------------------------------------------------------------------


_SEPARATORS = frozenset({",", ";", ":", "-"})
_IMMEDIATE_PAREN_RE = re.compile(r"^\d+(?:[.,/]\d+)?(?:\s+\d+/\d+)?\s*\(")
#: Characters that separate words when the whole line is searched (step 3).
_LINE_SEPARATORS_RE = re.compile(r"[/+&|]")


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


def parse_line(
    text: str,
    catalog: Catalog,
    *,
    aliases: AliasLookup | None = None,
    group: str = "",
) -> LineParse:
    """Parse one ingredient line (see the module docstring)."""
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
    comma_note = _tidy(_join([w for w in originals[cut + 1 : name_end] if w != ":"]))

    quantity, unit = amount.quantity, amount.unit
    # A weight or volume in parentheses wins over pieces: "1 (400 g) can tomatoes".
    if (unit is None or unit == "piece" or unit in CONTAINER_UNITS) and not (
        is_qb and not amount.explicit
    ):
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

    line_words = _tokens(normalize(_LINE_SEPARATORS_RE.sub(" ", cleaned)))
    ingredient_id, match = map_name(name_words, line_words, catalog, aliases)
    ingredient = catalog.get(ingredient_id) if ingredient_id is not None else None
    if ingredient is not None and unit in PIECE_LIKE_UNITS and ingredient.default_unit == "piece":
        unit = "piece"  # a garlic clove, a celery stalk
    if ingredient is not None and unit == "cup" and quantity is not None:
        if ingredient.default_unit == "ml":
            quantity, unit = quantity * CUP_ML, "ml"  # a cup of milk, of broth

    line = ParsedLine(
        raw_text=raw_text,
        quantity=_round(quantity),
        unit=unit,
        ingredient_id=ingredient_id,
        note=", ".join(p for p in note_parts if p),
        optional=is_optional,
        group=group,
    )
    return LineParse(line=line, name=_join(name_words), match=match)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


# --- sections ---------------------------------------------------------------------------

#: Known section words for ingredient lists (PIANO.md §4.1), normalized: "Impasto:"
#: is a header, "Arachidi:" is an ingredient line.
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
        "glassa",
        "copertura",
        "farcia",
        "farcitura",
        "marinata",
        "marinatura",
        "sugo",
        "besciamella",
        "frosting",
        "icing",
        "glaze",
        "marinade",
        "batter",
        "crust",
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


def parse_steps(text: str) -> tuple[TextLine, ...]:
    """Split pasted steps into steps with their section (a header only needs ``:``)."""
    return split_sections(text, "steps")
