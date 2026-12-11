"""Import a recipe from a URL (T14, PIANO.md §4.2.1): fetch, read, draft.

- The page is fetched with the safe fetcher (``app.services.url_fetch``) and read with
  ``recipe-scrapers`` in "wild mode" (schema.org JSON-LD and microdata, plus the
  scrapers of the supported sites). The rules that do not depend on HTML are in
  ``app.domain.recipe_import``.
- Sections: first the site's ingredient groups (at least 2 with a name, and exactly
  the same lines), then the HTML headings before the elements, accepted only with the
  checks of ``assign_sections``. ``HowToSection`` of the steps become the sections of
  their steps, never steps.
- Photo numbers: where the HTML marks them (``span.num-step``) the text of the step is
  read from the HTML without them; elsewhere only the safe case is cleaned.
- The image is downloaded (same safe fetcher), converted to WebP like an uploaded photo
  and kept in ``$MESTOLO_DATA_DIR/imports/`` under a random token until the recipe is
  saved (``attach_import_image``); files older than a day are removed.
- Microdata values declared by an attribute (``content``, ``<data value>``, ``<time
  datetime>``…) and different from the text the element shows are never used alone
  (FIX-4, ``_AttributeValue`` and ``attribute_text``).
- A microdata ingredient line or step that is empty, or inside an element a browser
  never shows (``<template>``, ``<noscript>``, ``hidden``…), is never dropped or used:
  the page is rejected, unless the lines come from the page's JSON-LD and the
  microdata add nothing to them (FIX-6, ``unshown_line``, ``_check_unshown_microdata``).
- The result is a **draft**: nothing is saved and no compatibility is decided here.
  The editor shows it and sends it to ``POST /api/recipes``, where every line passes
  from the parser and the restrictions engine like any other recipe.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag, UnicodeDammit
from extruct.uniform import _umicrodata_microformat  # type: ignore[import-untyped]
from extruct.utils import parse_html  # type: ignore[import-untyped]
from extruct.w3cmicrodata import LxmlMicrodataExtractor  # type: ignore[import-untyped]
from recipe_scrapers import scrape_html
from sqlmodel import Session, col, select

from app.config import get_settings
from app.domain.ingredient_parser import TextLine
from app.domain.recipe_import import (
    DESCRIPTION_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    assign_sections,
    attribute_text,
    choose_times,
    clean_step_text,
    clean_tags,
    collapse,
    covered_by_lines,
    draft_ingredients_text,
    draft_steps_text,
    minutes,
    never_shown,
    normalize_source_url,
    recipe_language,
    section_name,
    servings_from_yield,
    shorten,
    tag_key,
    unshown_line,
    visible_text,
    with_sections,
)
from app.models.recipe import Recipe
from app.services.recipe_photos import (
    MAX_PHOTO_BYTES,
    PhotoError,
    convert_photo,
    write_photo_file,
)
from app.services.url_fetch import (
    Fetched,
    FetchError,
    FetchLimits,
    FetchProblem,
    allowed_hosts_from_settings,
    fetch,
)

logger = logging.getLogger(__name__)

#: ``(url, limits) -> Fetched``: the API passes the real fetcher, the tests a fake one.
Fetcher = Callable[[str, FetchLimits], Fetched]

HTML_TYPES = frozenset({"text/html", "application/xhtml+xml", ""})
IMPORTS_DIRNAME = "imports"
IMAGE_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
IMAGE_MAX_AGE_SECONDS = 24 * 3600


class NoRecipeError(Exception):
    """The page has no recipe that can be read (``import_failed`` / ``no_recipe``)."""


class ImportFailedError(Exception):
    """The import failed (``reason`` = ``params.reason`` of ``import_failed``)."""

    def __init__(self, reason: str, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


@dataclass(frozen=True, slots=True)
class Extracted:
    title: str
    description: str
    language: str
    servings: int
    prep_min: int | None
    cook_min: int | None
    tags: tuple[str, ...]
    image_url: str | None
    ingredients: tuple[TextLine, ...]
    steps: tuple[TextLine, ...]


@dataclass(frozen=True, slots=True)
class Duplicate:
    id: int
    title: str


@dataclass(frozen=True, slots=True)
class ImportDraft:
    source_url: str
    recipe: Extracted
    ingredients_text: str
    steps_text: str
    image_token: str | None
    duplicates: tuple[Duplicate, ...]


# --- reading the page -------------------------------------------------------------------


def _call(method: Callable[[], Any]) -> Any:
    """A scraper field, or ``None`` when the page does not have it (they raise)."""
    try:
        return method()
    except Exception:
        return None


def _plain(text: str, markup: bool) -> str:
    """Text of a value, single-spaced, through ``visible_text`` (no word lost)."""
    return collapse(visible_text(text, markup=markup))


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _walk(node: object) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


class _Origin:
    """Which values of the recipe were written in JSON-LD (they may hold HTML markup).

    recipe-scrapers merges JSON-LD and microdata in one ``schema.data``. A value is
    treated as JSON-LD (markup removed once, ``visible_text``) only if a ``Recipe`` in
    a JSON-LD script of the page has exactly that value for that key; every other value
    (microdata, already reduced to text by extruct, or of uncertain origin) is taken
    as text, with nothing removed.
    """

    def __init__(self, soup: BeautifulSoup) -> None:
        self._values: dict[str, set[str]] = {}
        for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
            try:
                parsed = json.loads(script.get_text())
            except ValueError:
                continue
            for node in _walk(parsed):
                types = node.get("@type", "")
                names = types if isinstance(types, list) else [types]
                if any(str(t).rsplit("/", 1)[-1].lower() == "recipe" for t in names):
                    for key, value in node.items():
                        self._values.setdefault(key, set()).add(_json(value))

    def markup(self, data: dict[str, Any], key: str) -> bool:
        return key in data and _json(data[key]) in self._values.get(key, set())


# --- microdata values declared by an attribute (FIX-4) ------------------------------------


class _AttributeValue(str):
    """A microdata value that extruct took from an attribute, not from the element's
    text, or that the page does not show (empty or ``hidden``, FIX-6).

    ``visible`` is the text the element shows (``None`` if it shows none of its
    content); ``hidden`` is true when the element or one of its ancestors is never
    shown (``never_shown``). It compares equal to the plain value, so the values of
    ``schema.data`` can be matched with it.
    """

    visible: str | None
    hidden: bool

    def __new__(cls, value: str, visible: str | None, hidden: bool = False) -> _AttributeValue:
        obj = super().__new__(cls, value)
        obj.visible = visible
        obj.hidden = hidden
        return obj

    def unshown(self) -> bool:
        """Not usable as an ingredient line or a step (``unshown_line``)."""
        return unshown_line(str(self), self.visible, hidden=self.hidden)


class _MicrodataItem(dict[str, Any]):
    """A microdata item (``HowToStep``…) as read by ``_marked_microdata``: a step item
    that gives no text is never dropped in silence (FIX-6)."""


#: A step item of the microdata without text: an empty, unshown value (FIX-6).
_NO_TEXT = _AttributeValue("", None)


#: Elements whose children a browser does not show (or that have none): when their
#: value comes from an attribute, they show no text that could be read instead (also
#: when the attribute is missing: ``<meter itemprop=…>100 g burro di arachidi</meter>``
#: is the value ``""`` for extruct, and the page is not imported).
_NO_VISIBLE_TEXT = frozenset(
    {
        "area",
        "audio",
        "canvas",
        "embed",
        "iframe",
        "img",
        "link",
        "meta",
        "meter",
        "object",
        "progress",
        "source",
        "template",
        "track",
        "video",
    }
)


class _MarkedMicrodata(LxmlMicrodataExtractor):
    """extruct's microdata extractor (the one recipe-scrapers uses), with the values that
    do not come from the element's text marked as ``_AttributeValue``."""

    def _extract_property_value(
        self, node: Any, items_seen: Any, base_url: Any, itemids: Any, force: bool = False
    ) -> Any:
        value = super()._extract_property_value(node, items_seen, base_url, itemids, force)
        if not isinstance(value, str):
            return value  # a nested item
        try:
            text: str | None = str(self._extract_textContent(node))
        except Exception:
            text = None  # unreadable: as an element that shows nothing
        hidden = _never_shown_node(node)
        if value == text and collapse(value) and not hidden:
            return value  # the element's text, as extruct reads it
        visible = None if str(node.tag).lower() in _NO_VISIBLE_TEXT else text
        return _AttributeValue(value, visible, hidden)


def _never_shown_node(node: Any) -> bool:
    """The element, or one of its ancestors, is never shown by a browser (FIX-6,
    ``never_shown``). Elements that show no text of their own (``<meta>``, ``<img>``…)
    are judged by ``attribute_text`` (FIX-4) and as empty values (``unshown_line``)."""
    element = node
    while element is not None:
        tag = element.tag
        if isinstance(tag, str) and never_shown(
            tag, dict(element.attrib), container=element is not node
        ):
            return True
        element = element.getparent()
    return False


def _as_items(value: Any) -> Any:
    """The dictionaries of the microdata as ``_MicrodataItem`` (strings kept as they are)."""
    if isinstance(value, dict):
        return _MicrodataItem({k: _as_items(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_as_items(v) for v in value]
    return value


def _marked_microdata(html: str) -> list[Any] | None:
    """The microdata items of the page as recipe-scrapers gets them (``extruct.extract``
    with ``uniform=True``), with the values taken from attributes marked; ``None`` if
    they cannot be read."""
    try:
        tree = parse_html(html, encoding="UTF-8")
        items = _MarkedMicrodata().extract_items(tree, None)
        return [_as_items(item) for item in _umicrodata_microformat(items, "http://schema.org")]
    except Exception:
        logger.info("microdata of the page not readable", exc_info=True)
        return None


#: Text fields of the recipe read from the page, and those that must be shown in the
#: page (ingredient lines and steps: a value that is not shown rejects the page).
_TEXT_KEYS = (
    "name",
    "headline",
    "description",
    "recipeIngredient",
    "ingredients",
    "recipeInstructions",
    "RecipeInstructions",
    "keywords",
    "recipeCategory",
    "recipeCuisine",
)
_INGREDIENT_KEYS = ("recipeIngredient", "ingredients")
_STEP_KEYS = ("recipeInstructions", "RecipeInstructions")
_STRICT_KEYS = frozenset(_INGREDIENT_KEYS + _STEP_KEYS)


def _shown(value: str, markup: bool, *, strict: bool) -> tuple[str, bool]:
    """A text of the page and whether it may hold markup (``visible_text``).

    For a value declared by an attribute, the text is chosen by ``attribute_text``;
    the visible text of an element is already text (nothing more is removed from it).
    Raises ``NoRecipeError`` when a strict value is not shown in the page: declared by
    an attribute that the visible text does not confirm (FIX-4), empty, or inside an
    element that is never shown (FIX-6, ``unshown_line``).
    """
    if not isinstance(value, _AttributeValue):
        return value, markup
    if strict and value.unshown():
        raise NoRecipeError
    text = attribute_text(str(value), value.visible, strict=strict)
    if text is None:
        raise NoRecipeError
    return text, markup and text == str(value)


def _signature(value: object) -> object:
    """A value with the marks of ``_AttributeValue`` made visible (to compare two)."""
    if isinstance(value, _AttributeValue):
        return {"declared": str(value), "visible": value.visible, "hidden": value.hidden}
    if isinstance(value, dict):
        return {k: _signature(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_signature(v) for v in value]
    return value


def _hides_text(value: object) -> bool:
    """A value holds an attribute that would not be used as it is (``attribute_text``),
    or a text that is empty or never shown (``unshown_line``, FIX-6)."""
    if isinstance(value, _AttributeValue):
        return value.unshown() or (
            attribute_text(str(value), value.visible, strict=True) != str(value)
        )
    if isinstance(value, dict):
        return any(_hides_text(v) for v in value.values())
    if isinstance(value, list):
        return any(_hides_text(v) for v in value)
    return False


_UNREAD: Any = object()


def _with_microdata_marks(
    html: str, data: dict[str, Any], origin: _Origin, marked: Any = _UNREAD
) -> dict[str, Any]:
    """``data`` with its microdata text fields marked where they come from attributes.

    A field equal to the value of a microdata ``Recipe`` of the page is replaced by
    that value, whose strings taken from attributes, empty or never shown are
    ``_AttributeValue`` (read later with ``_shown``). Two different markings of the
    same value reject the page. A strict field that is JSON-LD keeps the marks of the
    attributes but not those of the hidden elements: its lines are checked against the
    microdata by ``_check_unshown_microdata`` (FIX-6). A strict field that is not
    JSON-LD and matches no microdata value (rewritten by a scraper of a known site)
    rejects the page if the page's microdata for that field hide some text behind an
    attribute, are empty or never shown. If the microdata cannot be read again, a
    strict field that is not JSON-LD rejects the page. ``marked``: the result of
    ``_marked_microdata`` when already read.
    """
    if marked is _UNREAD:
        marked = _marked_microdata(html)
    if marked is None:
        if any(key in data and not origin.markup(data, key) for key in _STRICT_KEYS):
            raise NoRecipeError
        return data
    recipes = _microdata_recipes(marked)
    out = dict(data)
    for key in _TEXT_KEYS:
        if key not in data:
            continue
        found = [r[key] for r in recipes if key in r and r[key] == data[key]]
        if found:
            if len({_json(_signature(v)) for v in found}) > 1:
                raise NoRecipeError
            json_ld = key in _STRICT_KEYS and origin.markup(data, key)
            out[key] = _shown_anyway(found[0]) if json_ld else found[0]
        elif (
            key in _STRICT_KEYS
            and not origin.markup(data, key)
            and any(_hides_text(r[key]) for r in recipes if key in r)
        ):
            raise NoRecipeError
    return out


def _microdata_recipes(marked: list[Any]) -> list[dict[str, Any]]:
    return [node for node in _walk(marked) if any("recipe" in t for t in _types(node))]


def _shown_anyway(value: object) -> object:
    """A value without the marks of the hidden elements (the JSON-LD lines are checked
    against them by ``_check_unshown_microdata``); the marks of the attributes stay."""
    if isinstance(value, _AttributeValue) and value.hidden:
        return _AttributeValue(str(value), value.visible)
    if isinstance(value, dict):
        return type(value)({k: _shown_anyway(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_shown_anyway(v) for v in value]
    return value


def _ingredient_strings(value: object) -> Iterator[str]:
    """Every string of a microdata ingredient field (also inside nested items)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _ingredient_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _ingredient_strings(item)


def _step_strings(node: object) -> Iterator[str]:
    """The strings of ``recipeInstructions`` read as steps (as ``_schema_steps``); a
    microdata step item without text is ``_NO_TEXT``."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _step_strings(item)
    elif isinstance(node, dict):
        children = _step_children(node)
        if children is not None:
            yield from _step_strings(children)
        else:
            text = _step_text(node)
            if text is not None:
                yield text
            elif isinstance(node, _MicrodataItem):
                yield _NO_TEXT


def _check_unshown_microdata(
    html_has_lines: bool,
    recipes: list[dict[str, Any]] | None,
    ingredient_lines: Sequence[str],
    step_lines: Sequence[str],
) -> None:
    """Reject the page when **any** microdata ``Recipe`` of the page has an ingredient
    line or a step that the page does not show (empty, never shown, or an attribute
    that the visible text does not confirm: ``unshown_line``), unless that value adds
    nothing to the lines of the draft (``covered_by_lines``: not empty, and each of its
    words in one line of the draft). FIX-6.

    The lines of the draft never come from such a value: when they are microdata,
    ``_shown`` has already rejected it; so the exception holds only when the lines come
    from the page's JSON-LD (a value equal to a microdata value keeps only the marks of
    the attributes, ``_shown_anyway``), or for the values of another microdata
    ``Recipe``. If the microdata cannot be read and the page has elements with an
    ingredient or step ``itemprop``, the page is rejected.
    """
    if recipes is None:
        if html_has_lines:
            raise NoRecipeError
        return
    groups = (
        (_INGREDIENT_KEYS, ingredient_lines, _ingredient_strings),
        (_STEP_KEYS, step_lines, _step_strings),
    )
    for keys, lines, strings in groups:
        for recipe in recipes:
            for key in keys:
                for value in strings(recipe.get(key)):
                    if (
                        isinstance(value, _AttributeValue)
                        and value.unshown()
                        and not covered_by_lines(str(value), value.visible, lines)
                    ):
                        raise NoRecipeError


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list | tuple):
        return [v for v in value if isinstance(v, str)]
    return []


def _types(node: dict[str, Any]) -> set[str]:
    raw = node.get("@type", "")
    values = raw if isinstance(raw, list) else [raw]
    return {str(v).rsplit("/", 1)[-1].lower() for v in values}


def _step_children(node: dict[str, Any]) -> Any:
    """The steps inside a ``HowToSection`` or an ``ItemList``; ``None`` for a step."""
    types = _types(node)
    elements = node.get("itemListElement")
    if "howtosection" in types:
        return elements or []
    if "itemlist" in types and elements is not None:
        return elements
    return None


def _step_text(node: dict[str, Any]) -> str | None:
    """The text of a step item (``text``, the ``text`` of its ``itemListElement``, or
    ``name``); ``None`` if it has none."""
    text = node.get("text")
    elements = node.get("itemListElement")
    if not isinstance(text, str) and isinstance(elements, dict):
        text = elements.get("text")
    if not isinstance(text, str):
        text = node.get("name") if isinstance(node.get("name"), str) else None
    return text if isinstance(text, str) else None


def _schema_steps(node: object, group: str, out: list[TextLine], markup: bool) -> None:
    """Steps of ``recipeInstructions``: a ``HowToSection`` is a section, never a step.

    A microdata step item without text rejects the page (FIX-6: never dropped)."""
    if isinstance(node, str):
        for line in _plain_lines(*_shown(node, markup, strict=True)):
            out.append(TextLine(group, line))
    elif isinstance(node, list):
        for item in node:
            _schema_steps(item, group, out, markup)
    elif isinstance(node, dict):
        children = _step_children(node)
        if children is not None and "howtosection" in _types(node):
            raw_name = node.get("name") or node.get("Name") or ""
            raw_name = raw_name if isinstance(raw_name, str) else str(raw_name)
            name = section_name(_plain(*_shown(raw_name, markup, strict=False)))
            _schema_steps(children, name or group, out, markup)
        elif children is not None:
            _schema_steps(children, group, out, markup)
        else:
            text = _step_text(node)
            if text is None and isinstance(node, _MicrodataItem):
                raise NoRecipeError
            if text is not None:
                for line in _plain_lines(*_shown(text, markup, strict=True)):
                    out.append(TextLine(group, line))


def _plain_lines(text: str, markup: bool) -> list[str]:
    """The lines of a value: ``<br>`` and block elements end a line (no word lost)."""
    text = visible_text(text, "\n", markup=markup)
    return [collapse(line) for line in text.splitlines() if collapse(line)]


# Elements of the lists in the HTML, tried in order for the sections (first match with
# the right count wins).
INGREDIENT_ITEM_SELECTORS = (
    "[itemprop=recipeIngredient]",
    "[itemprop=ingredients]",
    ".gz-ingredient",
    ".wprm-recipe-ingredient",
    ".tasty-recipes-ingredients li",
    ".ingredients li",
    "[class*=ingredient] li",
    "[id*=ingredient] li",
)
STEP_ITEM_SELECTORS = (
    "[itemprop=recipeInstructions] [itemprop=text]",
    "[itemprop=step]",
    "[itemprop=recipeInstructions] li",
    ".gz-content-recipe-step",
    ".wprm-recipe-instruction",
    ".instructions li",
    "[class*=instruction] li",
    "[class*=preparazione] li",
    "[class*=procedimento] li",
    "[class*=method] li",
    "[class*=step] li",
    "[id*=instruction] li",
    "[id*=preparazione] li",
)
_HEADING_TAGS = frozenset({"h2", "h3", "h4", "h5", "h6"})
_HEADING_CLASS_RE = re.compile(r"title|heading|header|group-name|section|subtitle", re.I)
_HEADING_MAX_LENGTH = 80
_WORD_RE = re.compile(r"[a-z]{3,}")


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(tag_key(text)))


def _aligned(items: Sequence[Tag], texts: Sequence[str]) -> bool:
    """Every HTML element shares a word with the line extracted at the same position."""
    for item, text in zip(items, texts, strict=True):
        own = _words(text)
        if own and not own & _words(item.get_text(" ")):
            return False
        if not own and tag_key(item.get_text(" ")) != tag_key(text):
            return False
    return True


def _heading_text(element: Tag) -> str | None:
    """The text of a section heading, ``None`` if the element is not one."""
    text = collapse(element.get_text(" "))
    if not text or len(text) > _HEADING_MAX_LENGTH:
        return None
    if element.name in _HEADING_TAGS:
        return text
    classes = " ".join(element.get("class") or [])
    if element.name in {"p", "div", "span", "dt", "legend", "caption"} and (
        _HEADING_CLASS_RE.search(classes)
    ):
        return text
    if element.name == "p":
        strong = element.find(["strong", "b"])
        if strong is not None and collapse(strong.get_text(" ")) == text:
            return text
    return None


def _headings_before(soup: BeautifulSoup, items: Sequence[Tag]) -> list[str | None]:
    """For every element, the last heading before it in the document."""
    item_ids = {id(i) for i in items}
    inside: set[int] = set()
    containers: set[int] = set()
    for item in items:
        inside.update(id(d) for d in item.descendants if isinstance(d, Tag))
        containers.update(id(p) for p in item.parents)
    out: list[str | None] = []
    current: str | None = None
    for element in soup.find_all(True):
        key = id(element)
        if key in item_ids:
            out.append(current)
        elif key in inside or key in containers:
            continue
        elif element.name == "h1":
            current = None
        else:
            heading = _heading_text(element)
            if heading is not None:
                current = heading
    return out


def html_sections(
    soup: BeautifulSoup, selectors: Sequence[str], texts: Sequence[str]
) -> tuple[str, ...] | None:
    """Sections from the HTML headings, only if all the checks pass."""
    for selector in selectors:
        try:
            items = [i for i in soup.select(selector) if isinstance(i, Tag)]
        except Exception:
            continue
        if len(items) != len(texts) or not _aligned(items, texts):
            continue
        sections = assign_sections(_headings_before(soup, items), len(texts))
        if sections is not None:
            return sections
    return None


def _photo_number_free_texts(soup: BeautifulSoup) -> dict[str, str]:
    """Text of the HTML blocks with ``span.num-step``, keyed without spaces."""
    out: dict[str, str] = {}
    for span in soup.select("span.num-step"):
        block = span.find_parent(["p", "li", "div"])
        if block is None:
            continue
        key = re.sub(r"\s+", "", block.get_text())
        clean = copy.copy(block)
        for number in clean.select("span.num-step"):
            number.decompose()
        out.setdefault(key, collapse(clean.get_text(" ")))
    return out


def _without_photo_numbers(steps: Iterable[TextLine], soup: BeautifulSoup) -> list[TextLine]:
    from_html = _photo_number_free_texts(soup)
    out: list[TextLine] = []
    for step in steps:
        text = from_html.get(re.sub(r"\s+", "", step.text), step.text)
        # Punctuation left alone by a removed number ("caldo ." → "caldo.").
        text = re.sub(r"\s+([.,;:])", r"\1", text) if text != step.text else text
        out.append(TextLine(step.group, clean_step_text(text)))
    return [s for s in out if s.text]


def _schema_ingredients(data: dict[str, Any], origin: _Origin) -> list[str] | None:
    """``recipeIngredient`` as written in the page (JSON-LD or microdata).

    ``None`` when the page has none, or not as text (an object item): the lines of a
    recipe-scrapers scraper are never used instead, because the library removes every
    ``<…>`` after decoding entities ("burro &lt;arachidi&gt;" would become "burro") and
    a scraper of a known site may read any element or attribute (verification 2 of
    T14). The page then is not imported ("incolla il testo"). An empty list is the page
    saying there are no ingredients. Each line passes from ``visible_text``.
    """
    key = next((k for k in ("recipeIngredient", "ingredients") if k in data), None)
    if key is None:
        return None
    raw = data[key]
    markup = origin.markup(data, key)
    if isinstance(raw, str):
        # All the ingredients in one text: one line for each of its lines (or <br>).
        text, markup = _shown(raw, markup, strict=True)
        lines = visible_text(text, "\n", markup=markup).splitlines()
        return [line for line in (collapse(t) for t in lines) if line]
    if not isinstance(raw, list):
        return None
    flat = [item for value in raw for item in (value if isinstance(value, list) else [value])]
    if not all(isinstance(item, str) for item in flat):
        return None
    shown = [_shown(item, markup, strict=True) for item in flat]
    return [text for text in (_plain(*item) for item in shown) if text]


def _schema_text(data: dict[str, Any], origin: _Origin, *keys: str) -> str:
    """A text field of the page's recipe (first of ``keys`` that is text), via ``visible_text``."""
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and (
            text := _plain(*_shown(value, origin.markup(data, key), strict=False))
        ):
            return text
    return ""


def _ingredient_lines(soup: BeautifulSoup, texts: list[str]) -> list[TextLine]:
    """The lines with the sections from the HTML headings (``html_sections``).

    The groups of recipe-scrapers (``ingredient_groups``) are not used: their lines and
    names are rewritten by the library, which removes every ``<…>``.
    """
    return with_sections(texts, html_sections(soup, INGREDIENT_ITEM_SELECTORS, texts))


def _step_lines(data: dict[str, Any], origin: _Origin, soup: BeautifulSoup) -> list[TextLine]:
    """The steps of ``recipeInstructions`` (never the library's ``instructions``)."""
    steps: list[TextLine] = []
    key = next((k for k in ("recipeInstructions", "RecipeInstructions") if data.get(k)), None)
    if key is not None:
        _schema_steps(data[key], "", steps, origin.markup(data, key))
    steps = _without_photo_numbers(steps, soup)
    if steps and not any(s.group for s in steps):
        texts = [s.text for s in steps]
        steps = with_sections(texts, html_sections(soup, STEP_ITEM_SELECTORS, texts))
    return steps


def _image_url(scraper: Any, page_url: str) -> str | None:
    image = _call(scraper.image)
    if not isinstance(image, str) or not image.strip():
        return None
    absolute = urljoin(page_url, image.strip())
    if not absolute.lower().startswith(("http://", "https://")) or len(absolute) > URL_MAX_LENGTH:
        return None
    return absolute


def _has_line_itemprop(soup: BeautifulSoup) -> bool:
    """An element of the page declares an ingredient line or steps in microdata."""
    for element in soup.select("[itemprop]"):
        names = element.get("itemprop")
        tokens = names.split() if isinstance(names, str) else list(names or [])
        if any(token in _STRICT_KEYS for token in tokens):
            return True
    return False


def extract_recipe(html: str, url: str) -> Extracted:
    """Read the recipe of a page; ``NoRecipeError`` if there is none."""
    try:
        scraper = scrape_html(html, org_url=url, supported_only=False)
    except Exception:
        raise NoRecipeError from None
    soup = scraper.soup
    data: dict[str, Any] = scraper.schema.data if isinstance(scraper.schema.data, dict) else {}

    # Every text of the draft comes from the raw values of the page through
    # ``visible_text`` (or from the visible text of HTML elements): never from the
    # cleaned values of recipe-scrapers, which drop any "<…>". A microdata value taken
    # from an attribute is read through ``_shown`` (FIX-4).
    origin = _Origin(soup)
    marked = _marked_microdata(html)
    data = _with_microdata_marks(html, data, origin, marked)
    title = shorten(_schema_text(data, origin, "name", "headline"), TITLE_MAX_LENGTH)
    texts = _schema_ingredients(data, origin)
    if texts is None:
        raise NoRecipeError
    steps = _step_lines(data, origin, soup)
    _check_unshown_microdata(
        _has_line_itemprop(soup),
        None if marked is None else _microdata_recipes(marked),
        texts,
        [s.text for s in steps],
    )
    if not title or not (texts or steps):
        raise NoRecipeError

    ingredients = _ingredient_lines(soup, texts) if texts else []
    description = shorten(_schema_text(data, origin, "description"), DESCRIPTION_MAX_LENGTH)
    language_raw = data.get("inLanguage") if isinstance(data.get("inLanguage"), str) else None
    language = recipe_language(language_raw or _call(scraper.language))
    yield_raw = data.get("recipeYield") or data.get("yield")
    prep, cook = choose_times(
        minutes(_call(scraper.prep_time)),
        minutes(_call(scraper.cook_time)),
        minutes(_call(scraper.total_time)),
    )
    candidates = [
        _plain(*_shown(text, origin.markup(data, key), strict=False))
        for key in ("keywords", "recipeCategory", "recipeCuisine")
        for text in _strings(data.get(key))
    ]
    author = _call(scraper.author)
    site = _call(scraper.site_name)
    tags = clean_tags(
        candidates,
        noise=[a for a in (author, site, title) if isinstance(a, str)],
    )
    return Extracted(
        title=title,
        description=description,
        language=language,
        servings=servings_from_yield(yield_raw),
        prep_min=prep,
        cook_min=cook,
        tags=tags,
        image_url=_image_url(scraper, url),
        ingredients=tuple(ingredients),
        steps=tuple(steps),
    )


def decode_page(fetched: Fetched) -> str:
    known = [fetched.charset] if fetched.charset else []
    dammit = UnicodeDammit(fetched.body, known_definite_encodings=known, is_html=True)
    if dammit.unicode_markup is None:
        raise ImportFailedError(FetchProblem.not_html.value)
    return str(dammit.unicode_markup)


# --- images -----------------------------------------------------------------------------


def imports_dir() -> Path:
    return get_settings().data_dir / IMPORTS_DIRNAME


def import_image_path(token: str) -> Path | None:
    """The temporary image of a token, if the token is well formed and the file exists."""
    if not IMAGE_TOKEN_RE.fullmatch(token):
        return None
    path = imports_dir() / f"{token}.webp"
    return path if path.is_file() else None


def remove_old_import_images(now: float | None = None) -> None:
    folder = imports_dir()
    if not folder.is_dir():
        return
    limit = (time.time() if now is None else now) - IMAGE_MAX_AGE_SECONDS
    for path in folder.glob("*.webp"):
        try:
            if path.stat().st_mtime < limit:
                path.unlink(missing_ok=True)
        except OSError:
            logger.warning("could not remove the old import image %s", path)


def store_import_image(webp: bytes) -> str:
    folder = imports_dir()
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)
    temporary = folder / f".{token}.tmp"
    temporary.write_bytes(webp)
    os.replace(temporary, folder / f"{token}.webp")
    return token


def download_image(url: str, fetcher: Fetcher) -> str | None:
    """Download and convert the recipe image; its token, or ``None`` if it fails."""
    limits = FetchLimits(
        max_bytes=MAX_PHOTO_BYTES,
        accept="image/webp,image/png,image/jpeg,image/gif;q=0.9,*/*;q=0.1",
        allowed_hosts=allowed_hosts_from_settings(),
    )
    try:
        fetched = fetcher(url, limits)
        webp = convert_photo(fetched.body)
    except (FetchError, PhotoError) as error:
        logger.info("recipe image not imported: %s", error)
        return None
    return store_import_image(webp)


def take_import_image(recipe_id: int, token: str) -> str | None:
    """Move a temporary image into the photos; its stored path (``None`` if missing)."""
    path = import_image_path(token)
    if path is None:
        return None
    relative = write_photo_file(recipe_id, path.read_bytes())
    path.unlink(missing_ok=True)
    return relative


# --- import -------------------------------------------------------------------------------


def find_duplicates(session: Session, source_url: str) -> tuple[Duplicate, ...]:
    normalized = normalize_source_url(source_url)
    if normalized is None:
        return ()
    rows = session.exec(
        select(Recipe)
        .where(col(Recipe.source_url_normalized) == normalized)
        .order_by(col(Recipe.created_at), col(Recipe.id))
    ).all()
    return tuple(Duplicate(r.id, r.title) for r in rows if r.id is not None)


def import_from_url(session: Session, url: str, fetcher: Fetcher) -> ImportDraft:
    """Fetch and read the page of ``url`` (already checked); raises ``ImportFailedError``."""
    limits = FetchLimits(allowed_hosts=allowed_hosts_from_settings())
    try:
        fetched = fetcher(url, limits)
    except FetchError as error:
        raise ImportFailedError(error.problem.value, error.status) from None
    if fetched.content_type not in HTML_TYPES:
        raise ImportFailedError(FetchProblem.not_html.value)
    try:
        recipe = extract_recipe(decode_page(fetched), fetched.url)
    except NoRecipeError:
        raise ImportFailedError("no_recipe") from None
    remove_old_import_images()
    token = download_image(recipe.image_url, fetcher) if recipe.image_url else None
    return ImportDraft(
        source_url=url,
        recipe=recipe,
        ingredients_text=draft_ingredients_text(recipe.ingredients),
        steps_text=draft_steps_text(recipe.steps),
        image_token=token,
        duplicates=find_duplicates(session, url),
    )


def real_fetcher(url: str, limits: FetchLimits) -> Fetched:
    return fetch(url, limits)
