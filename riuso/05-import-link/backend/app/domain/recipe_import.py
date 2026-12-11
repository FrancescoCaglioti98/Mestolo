"""Rules of the import from a URL (T14, PIANO.md §4.2.1), as pure functions.

No I/O here: the page is fetched by ``app.services.url_fetch`` and read by
``app.services.recipe_import`` (recipe-scrapers + BeautifulSoup); this module
holds the decisions that do not depend on HTML parsing:

- the address typed by the user (``check_import_url``) and its normalized form for
  the duplicates (``normalize_source_url``);
- servings from a free-text yield, times, tags without noise, language;
- the text of a value of the page without its HTML (``visible_text``): only real HTML
  markup is removed, never words (``<arachidi>`` is text, not a tag);
- the text of a microdata value declared by an attribute and not shown in the page
  (``attribute_text``, FIX-4);
- the microdata ingredient lines and steps that the page does not show (empty, or
  inside an element a browser never shows: ``never_shown``, ``unshown_line``,
  ``covered_by_lines``, FIX-6);
- the cleaning of photo numbers left in the text of the steps (``clean_step_text``);
- the acceptance of sections recovered from the HTML headings (``assign_sections``);
- the editor text of the draft (``draft_ingredients_text`` / ``draft_steps_text``).

The import never decides anything about compatibility: the lines of the draft are
plain text that the editor sends back to ``POST /api/recipes``, where they pass from
the parser and the restrictions engine like every other recipe.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import parse_qsl, urlencode, urlsplit

from app.domain.ingredient_parser import TextLine, sections_to_text

#: Longest address accepted (as ``source_url`` in ``POST /api/recipes``).
URL_MAX_LENGTH = 2000
#: Servings when the page gives none or an unreadable value (PIANO §4.2.1).
DEFAULT_SERVINGS = 2
SERVINGS_MIN, SERVINGS_MAX = 1, 100
#: Limits of ``POST /api/recipes`` that the draft respects by shortening harmless text.
TITLE_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 5000
GROUP_MAX_LENGTH = 100
TAG_MAX_LENGTH = 40
TAGS_MAX = 12
MINUTES_MAX = 1440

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
#: other ``<word>`` is text: ``"burro <arachidi>"`` keeps "arachidi" (PIANO §1).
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

    ``markup=False`` (a value already reduced to text, as microdata by extruct, or one
    whose origin is not certain): returned as it is, nothing removed or decoded.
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


_TOKEN_RE = re.compile(r"\w+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(unicodedata.normalize("NFKC", text).casefold()))


def attribute_text(declared: str, shown: str | None, *, strict: bool) -> str | None:
    """The text of a microdata value declared by an attribute (FIX-4, PIANO §1).

    For microdata the value of some elements is an attribute, not the text a reader
    sees: ``content`` on any element, ``<data value>``, ``<meter value>``, ``<time
    datetime>``, ``<a href>``, ``<img src>``, ``<meta content>``. ``declared`` is that
    value (``""`` when the attribute is missing), ``shown`` the visible text of the
    element, ``None`` when the element shows none of its content (``<meta>``,
    ``<img>``, ``<meter>``…).

    - Same text apart from whitespace: ``declared``, as before.
    - Otherwise the attribute is never used alone: ``shown`` is used when it is not
      empty and has every word of ``declared`` (the line keeps all that the page says,
      visibly and in the attribute: ``content="100 g burro"`` on "100 g burro di
      arachidi" gives "100 g burro di arachidi").
    - When ``shown`` is not reliable (``None``, empty, or without some word of
      ``declared``): ``None`` for a ``strict`` field (ingredient lines and steps: the
      page is not imported, "incolla il testo"); for the other fields (title,
      description, tags, names of the step sections, which decide nothing about
      compatibility) ``shown`` if it is not empty, else ``declared``.
    """
    if shown is not None and collapse(declared) == collapse(shown):
        return declared
    if shown is not None and collapse(shown) and _tokens(declared) <= _tokens(shown):
        return shown
    if strict:
        return None
    return shown if shown is not None and collapse(shown) else declared


#: Elements whose content a browser never shows (FIX-6): a microdata property inside
#: one of them (or that is one of them) is not text the reader sees.
#:
#: - HTML: ``template`` is never rendered; ``noscript`` only without JavaScript;
#:   ``script``/``style`` are not text; ``head``/``title`` are not in the page;
#:   ``datalist`` (suggestions of an input), ``noembed``, ``noframes``, ``frameset``,
#:   ``rp`` (shown only where ruby is not supported); the fallback content of
#:   ``iframe``, ``object``, ``applet``, ``embed``, ``audio``, ``video``, ``canvas``,
#:   ``meter``, ``progress``, shown only when the element itself cannot be;
#: - SVG elements that are never drawn, with all they contain (lxml gives the names in
#:   lower case): ``defs``, ``symbol``, ``desc``, ``title``, ``metadata``, ``clipPath``,
#:   ``mask``, ``pattern``, ``marker``, ``linearGradient``, ``radialGradient``,
#:   ``meshGradient``, ``filter``, ``hatch``, ``solidcolor``, ``cursor``, ``view``,
#:   ``font-face``, ``glyph``, ``missing-glyph``, the animation elements; and the
#:   content of ``switch`` (only the first child that matches is drawn: which one
#:   cannot be decided here, so none counts as shown);
#: - MathML ``annotation`` and ``annotation-xml`` (only the first child of
#:   ``semantics`` is rendered).
#:
#: Shown (not listed): ``details`` (closed, it opens with a tap: its text is in the
#: page), ``select``/``option`` (the options are shown when the list opens, like
#: ``details``), ``map`` (its content is rendered; ``area`` has no text and its value
#: is an ``href``, judged by ``attribute_text``), ``slot``, ``textarea``, ``font``
#: (HTML), SVG ``text``/``g``/``foreignObject``.
NEVER_SHOWN_TAGS = frozenset(
    {
        # HTML
        "applet",
        "audio",
        "canvas",
        "datalist",
        "embed",
        "frameset",
        "head",
        "iframe",
        "meter",
        "noembed",
        "noframes",
        "noscript",
        "object",
        "progress",
        "rp",
        "script",
        "style",
        "template",
        "title",
        "video",
        # SVG
        "animate",
        "animatecolor",
        "animatemotion",
        "animatetransform",
        "clippath",
        "cursor",
        "defs",
        "desc",
        "filter",
        "font-face",
        "glyph",
        "hatch",
        "lineargradient",
        "marker",
        "mask",
        "meshgradient",
        "metadata",
        "missing-glyph",
        "mpath",
        "pattern",
        "radialgradient",
        "set",
        "solidcolor",
        "switch",
        "symbol",
        "view",
        # MathML
        "annotation",
        "annotation-xml",
    }
)
_HIDE_ONLY_CONTENT_TAGS = frozenset({"meter", "progress"})

#: A CSS escape (``\6e``, ``\n``) or a comment (``/* … */``, also unterminated),
#: read left to right like the CSS tokenizer (an escaped ``/`` does not open a comment).
_CSS_ESCAPE_OR_COMMENT_RE = re.compile(
    r"\\(?:([0-9a-fA-F]{1,6})[ \t\r\n\f]?|(.))|/\*.*?(?:\*/|\Z)", re.DOTALL
)
_IMPORTANT_RE = re.compile(r"!\s*important\s*$", re.IGNORECASE)
_ZERO_RE = re.compile(r"^[+-]?(?:0+(?:\.0*)?|\.0+)%?$")


def _css_unescaped(match: re.Match[str]) -> str:
    hex_digits, char = match.group(1), match.group(2)
    if hex_digits is not None:
        code = int(hex_digits, 16)
        return "\ufffd" if code == 0 or 0xD800 <= code <= 0xDFFF or code > 0x10FFFF else chr(code)
    return "" if char is None else char  # a comment disappears


def _hiding_declaration(prop: str, value: str) -> bool:
    """A CSS declaration (or SVG presentation attribute) that hides the element."""
    name = collapse(prop).lower()
    val = collapse(_IMPORTANT_RE.sub("", collapse(value))).lower()
    if name == "display":
        return val == "none"
    if name == "visibility":
        return val in {"hidden", "collapse"}
    if name == "content-visibility":
        return val == "hidden"
    if name == "opacity":
        return bool(_ZERO_RE.match(val))
    return False


def hiding_style(style: str) -> bool:
    """Whether an inline ``style`` hides the element (FIX-6).

    Comments are removed and CSS escapes decoded first, as a browser does
    (``display:none /* x */``, ``/*x*/display:none``, ``display:\\6e one``); any
    Unicode whitespace counts as a space. Hiding declarations: ``display:none``,
    ``visibility:hidden|collapse``, ``content-visibility:hidden``, ``opacity:0`` (with
    or without ``!important``). Prudent: any one of them is enough, even if a later
    declaration would undo it. Styles from a stylesheet or a class cannot be seen
    without a CSS engine and are not detected.
    """
    text = _CSS_ESCAPE_OR_COMMENT_RE.sub(_css_unescaped, style)
    for declaration in text.split(";"):
        prop, colon, value = declaration.partition(":")
        if colon and _hiding_declaration(prop, value):
            return True
    return False


def never_shown(tag: str, attributes: Mapping[str, str], *, container: bool = True) -> bool:
    """Whether a browser never shows this element and its content (FIX-6).

    ``container``: the element contains the microdata property (it is an ancestor);
    ``False`` for the property's own element. True for:

    - the elements of ``NEVER_SHOWN_TAGS`` (``meter``/``progress`` only as containers);
    - a ``<dialog>`` without the ``open`` attribute (``<dialog open>`` is shown);
    - an element with the ``hidden`` attribute (any value, also ``until-found``) or
      the ``popover`` attribute (any value: hidden until a script or a button opens
      it);
    - ``aria-hidden="true"`` (hidden from screen readers: content that is decorative
      or duplicated, not reliably what the reader is given);
    - ``<input type="hidden">``;
    - an inline style that hides it (``hiding_style``), or an SVG presentation
      attribute ``display="none"``, ``visibility="hidden"``, ``opacity="0"``.

    Prudent: a ``True`` only rejects a page ("incolla il testo"), never changes a line.
    """
    name = tag.lower()
    if name in NEVER_SHOWN_TAGS and (container or name not in _HIDE_ONLY_CONTENT_TAGS):
        return True
    attrs = {key.lower(): value for key, value in attributes.items()}
    if name == "dialog" and "open" not in attrs:
        return True
    if "hidden" in attrs or "popover" in attrs:
        return True
    if attrs.get("aria-hidden", "").strip().lower() == "true":
        return True
    if name == "input" and attrs.get("type", "").strip().lower() == "hidden":
        return True
    if any(
        _hiding_declaration(key, attrs[key])
        for key in ("display", "visibility", "opacity")
        if key in attrs
    ):
        return True
    return hiding_style(attrs.get("style", ""))


def unshown_line(declared: str, shown: str | None, *, hidden: bool) -> bool:
    """A microdata ingredient line or step that the page does not show (FIX-6, PIANO §1).

    ``declared``/``shown`` as in ``attribute_text`` (for a value read from the
    element's text they are the same); ``hidden`` when the element, or one of its
    ancestors, is never shown (``never_shown``). True when:

    - ``hidden``: the reader does not see it, the visible page may say something else;
    - the value is empty, as the visible text (``<input itemprop=… value="100 g burro di
      arachidi">``, ``<li itemprop=…><img alt="…"></li>``, ``<meta content="">``): the
      line would disappear without a word;
    - ``attribute_text`` cannot read it (FIX-4).

    Such a line is never dropped or used: the page is rejected (``no_recipe``), unless
    the lines come from the page's JSON-LD and the value adds nothing to them
    (``covered_by_lines``).
    """
    if hidden:
        return True
    if not collapse(declared) and not (shown is not None and collapse(shown)):
        return True
    return attribute_text(declared, shown, strict=True) is None


def covered_by_lines(declared: str, shown: str | None, lines: Sequence[str]) -> bool:
    """An unshown microdata line adds nothing to ``lines`` (from the JSON-LD; FIX-6).

    True only if the value is not empty and every word of ``declared`` and of
    ``shown`` (casefold, NFKC) is in one single line of ``lines`` (each text may match
    a different line): ``"100 g burro"`` is covered by ``"100 g burro di arachidi"``,
    not the other way round. An empty value is never covered: what it hides
    (``<input value>``, ``<img alt>``) cannot be read.
    """
    texts = [text for text in (declared, shown or "") if collapse(text)]
    if not texts:
        return False
    line_tokens = [_tokens(line) for line in lines]
    return all(any(_tokens(text) <= tokens for tokens in line_tokens) for text in texts)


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
    """Servings from ``recipeYield`` (text, number or list): first integer, default 2."""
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
        if number is not None and SERVINGS_MIN <= number <= SERVINGS_MAX:
            return number
    return DEFAULT_SERVINGS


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

#: Generic words that sites put among keywords and categories (PIANO §4.2.1): never tags.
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


def clean_tags(candidates: Iterable[str], *, noise: Iterable[str | None] = ()) -> tuple[str, ...]:
    """Tags of the draft: no generic words, no author or site name, no duplicates.

    ``noise`` holds the author, the site name and the title of the recipe. Tags longer
    than ``TAG_MAX_LENGTH`` or made only of digits are dropped; at most ``TAGS_MAX``.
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
                or len(tag) > TAG_MAX_LENGTH
                or key.replace(" ", "").isdigit()
            ):
                continue
            seen.add(key)
            out.append(tag)
            if len(out) == TAGS_MAX:
                return tuple(out)
    return tuple(out)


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
    heading before it. Accepted only if (PIANO §4.2.1): the number of elements is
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
