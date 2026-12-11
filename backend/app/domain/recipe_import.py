"""Rules of the import from a URL (T12, PIANO.md §4.2), as pure functions.

No I/O here: the page is fetched by ``app.services.url_fetch`` and read by
``app.services.recipe_import`` (recipe-scrapers + BeautifulSoup); this module
holds the decisions that do not depend on HTML parsing:

- the address typed by the user (``check_import_url``) and its normalized form for
  the duplicates (``normalize_source_url``);
- servings from a free-text yield, times, tags without noise, language;
- the text of a value of the page without its HTML (``visible_text``): only real HTML
  markup is removed, never words;
- the cleaning of photo numbers left in the text of the steps (``clean_step_text``)
  and of the prices some sites add to the ingredient lines (``clean_ingredient_text``);
- the acceptance of sections recovered from the HTML headings (``assign_sections``);
- the editor text of the draft (``draft_ingredients_text`` / ``draft_steps_text``).

The lines of the draft are plain text that the editor sends back to
``POST /api/recipes``, where they pass from the parser like every other recipe.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from urllib.parse import parse_qsl, urlencode, urlsplit

from app.domain import recipes
from app.domain.ingredient_parser import TextLine, sections_to_text
from app.domain.limits import MAX_SERVINGS

#: Longest address accepted (as ``source_url`` in ``POST /api/recipes``).
URL_MAX_LENGTH: Final = 2000
#: Portions of the draft when the page gives none or an unreadable value (riuso/05; the
#: same default as a recipe written by hand, T11).
DEFAULT_PORTIONS: Final = 2
#: Limits of ``POST /api/recipes`` that the draft respects by shortening harmless text.
TITLE_MAX_LENGTH: Final = 200
GROUP_MAX_LENGTH: Final = 100
#: At most this many tags proposed by the import (the user removes the ones not wanted).
TAGS_MAX: Final = 12
MINUTES_MAX: Final = 1440

_WS_RE = re.compile(r"\s+")


class UrlProblem(StrEnum):
    """Why an address cannot be imported (the API answers ``invalid_url``)."""

    empty = "empty"
    too_long = "too_long"
    scheme = "scheme"
    no_host = "no_host"
    credentials = "credentials"
    malformed = "malformed"


@dataclass(frozen=True, slots=True)
class CheckedUrl:
    url: str
    problem: UrlProblem | None


def collapse(text: str) -> str:
    """Whitespace (also line breaks and non-breaking spaces) as single spaces, trimmed."""
    return _WS_RE.sub(" ", text).strip()


# --- text of the page ----------------------------------------------------------------

#: HTML elements whose markup ``visible_text`` removes (their content is kept). Any
#: other ``<word>`` is text: ``"burro <arachidi>"`` keeps "arachidi".
HTML_ELEMENTS = frozenset(
    [
        "a",
        "abbr",
        "article",
        "aside",
        "b",
        "bdi",
        "bdo",
        "big",
        "blockquote",
        "br",
        "caption",
        "center",
        "cite",
        "code",
        "col",
        "colgroup",
        "data",
        "dd",
        "del",
        "details",
        "dfn",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "font",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "i",
        "img",
        "ins",
        "kbd",
        "label",
        "li",
        "main",
        "mark",
        "nav",
        "nobr",
        "ol",
        "p",
        "picture",
        "pre",
        "q",
        "s",
        "samp",
        "section",
        "small",
        "source",
        "span",
        "strike",
        "strong",
        "sub",
        "summary",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "time",
        "tr",
        "tt",
        "u",
        "ul",
        "wbr",
    ]
)
#: Elements that separate words or lines (replaced by ``line_break``); the others are
#: inline and disappear like in a browser ("bur<b>ro</b>" is "burro").
_BREAK_ELEMENTS = frozenset(
    [
        "article",
        "aside",
        "blockquote",
        "br",
        "caption",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    ]
)
# A tag: known name, then only ``name=value`` attributes (a bare word after the name,
# as in "<p nocciole>", makes it text, not a tag).
_TAG_RE = re.compile(
    r"<(/?)([a-zA-Z][a-zA-Z0-9]*)"
    r"((?:\s+[a-zA-Z_:][-a-zA-Z0-9_:.]*\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))*)"
    r"\s*/?>"
)
# A well-formed entity (with its ";"): "&notte" or "&para" are text, never "¬te" or "¶".
_ENTITY_RE = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_UNESCAPE_ROUNDS = 4


def _strip_tags(text: str, line_break: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(2).lower()
        if name not in HTML_ELEMENTS:
            return match.group(0)
        return line_break if name in _BREAK_ELEMENTS else ""

    return _TAG_RE.sub(replace, text)


def _decode_entities(text: str) -> str:
    return _ENTITY_RE.sub(lambda match: html.unescape(match.group(0)), text)


def visible_text(raw: str, line_break: str = " ", *, markup: bool = True) -> str:
    """The text of a value of the page without its HTML: no word is ever removed.

    ``markup=True`` (a JSON-LD value, which may hold HTML): the markup of real HTML
    elements is removed **once**, from the value as it is written; then well-formed
    entities are decoded (also when escaped twice, ``&amp;lt;``). Whatever appears only
    after a decoding is text and stays: ``&lt;arachidi&gt;``, ``&lt;!-- di arachidi
    --&gt;`` and ``&lt;span title=arachidi&gt;`` keep all their words. Comments are
    never removed, not even unescaped ones (their words stay in the line); a ``<word>``
    that is not an HTML element, or a tag with a bare word after the name (``<p
    nocciole>``), is text too. ``<br>`` and block elements become ``line_break`` (a
    space inside a line: "mandorle<br>o pinoli" is "mandorle o pinoli").

    ``markup=False`` (a value already reduced to text, as microdata, or one whose
    origin is not certain): returned as it is, nothing removed or decoded.
    Whitespace is not collapsed here.
    """
    if not markup:
        return raw
    text = _strip_tags(raw, line_break)
    for _ in range(_UNESCAPE_ROUNDS):
        decoded = _decode_entities(text)
        if decoded == text:
            break
        text = decoded
    return text


def check_import_url(text: str) -> CheckedUrl:
    """The address to fetch, or why it is refused (only ``http``/``https`` with a host)."""
    url = text.strip()
    if not url:
        return CheckedUrl(url, UrlProblem.empty)
    if len(url) > URL_MAX_LENGTH:
        return CheckedUrl(url, UrlProblem.too_long)
    if any(ch.isspace() or unicodedata.category(ch) == "Cc" for ch in url):
        return CheckedUrl(url, UrlProblem.malformed)
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return CheckedUrl(url, UrlProblem.malformed)
    del port
    if parts.scheme.lower() not in {"http", "https"}:
        return CheckedUrl(url, UrlProblem.scheme)
    if not parts.hostname:
        return CheckedUrl(url, UrlProblem.no_host)
    if parts.username is not None or parts.password is not None:
        return CheckedUrl(url, UrlProblem.credentials)
    return CheckedUrl(url, None)


#: Query parameters that only track the visit: dropped by ``normalize_source_url``.
TRACKING_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "gclsrc",
        "dclid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "_ga",
        "_gl",
        "ref",
        "ref_src",
        "spm",
        "si",
        "share",
        "amp",
    }
)
_TRACKING_PREFIXES = ("utm_", "pk_", "mtm_", "hsa_", "oly_")
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _is_tracking(name: str) -> bool:
    lowered = name.lower()
    return lowered in TRACKING_PARAMS or lowered.startswith(_TRACKING_PREFIXES)


def normalize_source_url(url: str) -> str | None:
    """Form of an address used to find duplicates (``None`` if it is not http(s)).

    Equal for addresses that differ only in the scheme (``http``/``https``), the
    ``www.`` prefix, the case of the host, a default port, the trailing slash, the
    fragment, tracking parameters (``utm_*``, ``fbclid``…) or the order of the other
    parameters. Example: ``https://www.Sito.it/ricetta/?utm_source=x#top`` →
    ``sito.it/ricetta``.
    """
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").rstrip(".")
    if scheme not in _DEFAULT_PORTS or not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    netloc = host if port in (None, _DEFAULT_PORTS[scheme]) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/")
    query = sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k)
    )
    out = netloc + path
    if query:
        out += "?" + urlencode(query)
    return out


# --- servings, times, language ---------------------------------------------------------

_INT_RE = re.compile(r"\d+")


def first_integer(text: str) -> int | None:
    """The first whole number in a text ("4 porzioni" → 4, "Serves 6-8" → 6)."""
    match = _INT_RE.search(text)
    return int(match.group()) if match else None


def servings_from_yield(value: object) -> int:
    """Servings from ``recipeYield`` (text, number or list): first integer in
    1…``MAX_SERVINGS``, else ``DEFAULT_PORTIONS``."""
    candidates: list[object] = list(value) if isinstance(value, list | tuple) else [value]
    for item in candidates:
        number: int | None
        if isinstance(item, bool):
            number = None
        elif isinstance(item, int):
            number = item
        elif isinstance(item, float):
            number = int(item) if item.is_integer() else None
        elif isinstance(item, str):
            number = first_integer(item)
        else:
            number = None
        if number is not None and 1 <= number <= MAX_SERVINGS:
            return number
    return DEFAULT_PORTIONS


def minutes(value: object) -> int | None:
    """Minutes in the range accepted by the recipes (``None`` if missing or out of range)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = round(value)
    return number if 0 < number <= MINUTES_MAX else None


def choose_times(
    prep: int | None, cook: int | None, total: int | None
) -> tuple[int | None, int | None]:
    """``(prep_min, cook_min)``: when only the total time is known it goes to cooking."""
    if prep is None and cook is None and total is not None:
        return None, total
    return prep, cook


def recipe_language(value: str | None) -> str:
    """``"en"`` for an English page, ``"it"`` otherwise (the recipes are it/en)."""
    if value and value.strip().lower().replace("_", "-").split("-")[0] == "en":
        return "en"
    return "it"


# --- tags -------------------------------------------------------------------------------

#: Generic words that sites put among keywords and categories (Lezioni §6.3): never tags.
NOISY_TAGS = frozenset(
    {
        "ricetta",
        "ricette",
        "ricetta facile",
        "ricette facili",
        "cucina",
        "cucina italiana",
        "in cucina",
        "food",
        "foodblog",
        "food blog",
        "blog",
        "cibo",
        "recipe",
        "recipes",
        "easy recipe",
        "cooking",
        "cook",
        "kitchen",
        "home",
        "homepage",
        "senza categoria",
        "uncategorized",
        "uncategorised",
        "altro",
        "other",
        "varie",
        "news",
        "video",
    }
)


def tag_key(text: str) -> str:
    """Comparison key: lower case, no accents, single spaces."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return collapse("".join(ch for ch in decomposed if not unicodedata.combining(ch)))


def draft_tags(candidates: Iterable[str], *, noise: Iterable[str | None] = ()) -> tuple[str, ...]:
    """Tags of the draft: no generic words, no author or site name, no duplicates.

    ``noise`` holds the author, the site name and the title of the recipe. Tags longer
    than ``recipes.MAX_TAG_LENGTH`` or made only of digits are dropped; at most
    ``TAGS_MAX``. The result is cleaned like every tag of a recipe (``recipes.clean_tags``:
    lower case, single spaces), so the editor shows what will be saved.
    """
    banned = set(NOISY_TAGS) | {tag_key(n) for n in noise if n}
    out: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        for piece in raw.split(","):
            tag = collapse(piece).strip("#").strip()
            key = tag_key(tag)
            if (
                not key
                or key in seen
                or key in banned
                or len(tag) > recipes.MAX_TAG_LENGTH
                or key.replace(" ", "").isdigit()
            ):
                continue
            seen.add(key)
            out.append(tag)
            if len(out) == TAGS_MAX:
                return recipes.clean_tags(out)
    return recipes.clean_tags(out)


# --- text of the steps -------------------------------------------------------------------

# A photo reference left by the site in the structured data: a small number standing
# alone right before the final period, with a space before the period ("…nell'olio
# caldo 5 ."). Real text never puts a space before a period, so this is the only case
# cleaned without the HTML (Lezioni §5: in the middle of a sentence, "cipolla 1 ,
# sedano 2 e carota", a number cannot be told from a quantity).
_PHOTO_NUMBER_RE = re.compile(r"(?<=\S)\s+\d{1,2}\s+\.(?=\s|$)")


def clean_step_text(text: str) -> str:
    """The text of a step without the safe-to-remove photo numbers, single-spaced."""
    return collapse(_PHOTO_NUMBER_RE.sub(".", collapse(text)))


# A price that some sites add to every ingredient line (Budget Bytes: "1 onion ($0.32)",
# "1 lb. chicken ($4.99*)"): not part of the ingredient, and prices are not a goal of
# Mestolo (PIANO.md §1). Only a parenthesis holding nothing but a currency amount.
_PRICE_RE = re.compile(r"\s*\(\s*(?:[$€£]\s*\d+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?\s*€)\*?\s*\)")


def clean_ingredient_text(text: str) -> str:
    """An ingredient line without the price annotations, single-spaced."""
    return collapse(_PRICE_RE.sub("", text))


# --- sections ---------------------------------------------------------------------------

#: Headings that introduce the whole list, not a section of it.
GENERIC_HEADINGS = frozenset(
    {
        "ingredienti",
        "ingredienti per",
        "gli ingredienti",
        "lista degli ingredienti",
        "ingredients",
        "preparazione",
        "procedimento",
        "come preparare",
        "istruzioni",
        "metodo",
        "method",
        "instructions",
        "directions",
        "preparation",
        "steps",
        "passaggi",
        "dosi",
        "note",
        "notes",
    }
)


def section_name(text: str | None) -> str:
    """A section name: single spaces, without the final ``:``, at most 100 characters."""
    if not text:
        return ""
    name = collapse(text).rstrip(":").strip()
    if tag_key(name) in GENERIC_HEADINGS or tag_key(name).startswith("ingredienti per "):
        return ""
    return name[:GROUP_MAX_LENGTH].strip()


def assign_sections(headings: Sequence[str | None], expected: int) -> tuple[str, ...] | None:
    """Sections recovered from the HTML headings, or ``None`` (the list stays flat).

    ``headings`` has, for every element found in the HTML (in order), the last
    heading before it. Accepted only if (Lezioni §6.3): the number of elements is
    the number extracted, there are at least 2 named sections, and no element
    without a section comes after one with a section.
    """
    if expected == 0 or len(headings) != expected:
        return None
    names = tuple(section_name(h) for h in headings)
    if len({n for n in names if n}) < 2:
        return None
    seen_named = False
    for name in names:
        if name:
            seen_named = True
        elif seen_named:
            return None
    return names


def with_sections(texts: Sequence[str], sections: Sequence[str] | None) -> list[TextLine]:
    """The lines with their sections (``None`` = no sections)."""
    if sections is None:
        return [TextLine("", t) for t in texts]
    return [TextLine(g, t) for g, t in zip(sections, texts, strict=True)]


# --- draft -------------------------------------------------------------------------------


def shorten(text: str, limit: int) -> str:
    """Harmless text (title, description) shortened to the limit of the recipes."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def draft_ingredients_text(lines: Iterable[TextLine]) -> str:
    """The ingredient lines in the editor's text format (``## Section``, escapes).

    Every line is kept whole: an ingredient is never shortened or dropped by the
    import (an over-long line is refused when saving, so the user sees it).
    """
    return sections_to_text(
        (TextLine(section_name(t.group), collapse(t.text)) for t in lines), "ingredients"
    )


def draft_steps_text(lines: Iterable[TextLine]) -> str:
    return sections_to_text(
        (TextLine(section_name(t.group), collapse(t.text)) for t in lines), "steps"
    )
