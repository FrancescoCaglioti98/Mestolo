"""Import a recipe from a URL (T12, PIANO.md §4.2): fetch, read, draft.

- The page is fetched with the safe fetcher (``app.services.url_fetch``) and read with
  ``recipe-scrapers`` in "wild mode" (schema.org JSON-LD and microdata, plus the
  scrapers of the supported sites). The rules that do not depend on HTML are in
  ``app.domain.recipe_import``.
- Ingredients and steps are read from the raw schema.org values of the page; only when
  the page has none there, the lines of the site's scraper are used (e.g. Fatto in casa
  da Benedetta keeps its steps in ``div.step``).
- Sections: the HTML headings before the elements, accepted only with the checks of
  ``assign_sections``. ``HowToSection`` of the steps become the sections of their
  steps, never steps.
- Photo numbers: where the HTML marks them (``span.num-step``, GialloZafferano) the
  text of the step is read from the HTML without them; elsewhere only the safe case is
  cleaned. Prices added to the ingredient lines (Budget Bytes) are removed.
- The image is downloaded (same safe fetcher), converted to WebP like an uploaded photo
  and kept in ``$MESTOLO_DATA_DIR/imports/`` under a random token until the recipe is
  saved (``take_import_image``); files older than a day are removed.
- The result is a **draft**: nothing is saved here. The editor shows it and sends it to
  ``POST /api/recipes``, where every line passes from the parser like any other recipe.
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
from recipe_scrapers import scrape_html
from sqlmodel import Session, col

from app.config import get_settings
from app.domain.ingredient_parser import TextLine
from app.domain.recipe_import import (
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    assign_sections,
    choose_times,
    clean_ingredient_text,
    clean_step_text,
    collapse,
    draft_ingredients_text,
    draft_steps_text,
    draft_tags,
    minutes,
    normalize_source_url,
    recipe_language,
    section_name,
    servings_from_yield,
    shorten,
    tag_key,
    visible_text,
    with_sections,
)
from app.models.recipes import Recipe
from app.services.recipe_photos import (
    MAX_PHOTO_BYTES,
    PhotoError,
    convert_photo,
    write_photo_file,
)
from app.services.recipes import active_recipes
from app.services.url_fetch import (
    Fetched,
    FetchError,
    FetchLimits,
    FetchProblem,
    allowed_hosts_from_settings,
    fetch,
    only_allowed_hosts_from_settings,
)

logger = logging.getLogger(__name__)

#: ``(url, limits) -> Fetched``: the API passes the real fetcher, the tests a fake one.
Fetcher = Callable[[str, FetchLimits], Fetched]

HTML_TYPES = frozenset({"text/html", "application/xhtml+xml", ""})
IMPORTS_DIRNAME = "imports"
IMAGE_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
IMAGE_MAX_AGE_SECONDS = 24 * 3600
#: ``params.reason`` of ``import_failed`` when the page has no recipe.
NO_RECIPE = "no_recipe"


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
    (microdata, already reduced to text, or of uncertain origin) is taken as text, with
    nothing removed.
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


def _plain_lines(text: str, markup: bool) -> list[str]:
    """The lines of a value: ``<br>`` and block elements end a line (no word lost)."""
    text = visible_text(text, "\n", markup=markup)
    return [collapse(line) for line in text.splitlines() if collapse(line)]


def _schema_steps(node: object, group: str, out: list[TextLine], markup: bool) -> None:
    """Steps of ``recipeInstructions``: a ``HowToSection`` is a section, never a step."""
    if isinstance(node, str):
        out.extend(TextLine(group, line) for line in _plain_lines(node, markup))
    elif isinstance(node, list):
        for item in node:
            _schema_steps(item, group, out, markup)
    elif isinstance(node, dict):
        children = _step_children(node)
        if children is not None and "howtosection" in _types(node):
            raw_name = node.get("name") or ""
            name = section_name(_plain(raw_name if isinstance(raw_name, str) else "", markup))
            _schema_steps(children, name or group, out, markup)
        elif children is not None:
            _schema_steps(children, group, out, markup)
        else:
            text = _step_text(node)
            if text is not None:
                out.extend(TextLine(group, line) for line in _plain_lines(text, markup))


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
    "div.step",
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

    ``None`` when the page has none, or not as text (an object item). An empty list is
    the page saying there are no ingredients. Each line passes from ``visible_text``.
    """
    key = next((k for k in ("recipeIngredient", "ingredients") if k in data), None)
    if key is None:
        return None
    raw = data[key]
    markup = origin.markup(data, key)
    if isinstance(raw, str):
        # All the ingredients in one text: one line for each of its lines (or <br>).
        return _plain_lines(raw, markup)
    if not isinstance(raw, list):
        return None
    flat = [item for value in raw for item in (value if isinstance(value, list) else [value])]
    if not all(isinstance(item, str) for item in flat):
        return None
    return [text for text in (_plain(item, markup) for item in flat) if text]


def _scraper_lines(method: Callable[[], Any]) -> list[str] | None:
    """Lines read by the site's scraper (only when the schema.org values have none)."""
    value = _call(method)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    lines = [collapse(v) for v in value if collapse(v)]
    return lines or None


def _schema_text(data: dict[str, Any], origin: _Origin, *keys: str) -> str:
    """A text field of the page's recipe (first of ``keys`` that is text), via ``visible_text``."""
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and (text := _plain(value, origin.markup(data, key))):
            return text
    return ""


def _ingredient_texts(data: dict[str, Any], origin: _Origin, scraper: Any) -> list[str] | None:
    """The ingredient lines; ``None`` when the page has none that can be read as text.

    Only when the schema.org values have no ingredient key at all are the lines of the
    site's scraper used. Items that are not text (objects) are never stringified: the
    page is not imported and the user writes the recipe by hand.
    """
    if any(key in data for key in ("recipeIngredient", "ingredients")):
        texts = _schema_ingredients(data, origin)
    else:
        texts = _scraper_lines(scraper.ingredients)
    if texts is None:
        return None
    return [line for line in (clean_ingredient_text(t) for t in texts) if line]


def _step_lines(
    data: dict[str, Any], origin: _Origin, soup: BeautifulSoup, scraper: Any
) -> list[TextLine]:
    """The steps of ``recipeInstructions``, else those of the site's scraper."""
    steps: list[TextLine] = []
    key = next((k for k in ("recipeInstructions", "RecipeInstructions") if data.get(k)), None)
    if key is not None:
        _schema_steps(data[key], "", steps, origin.markup(data, key))
    if not steps:
        steps = [TextLine("", line) for line in _scraper_lines(scraper.instructions_list) or []]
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


def extract_recipe(html: str, url: str) -> Extracted:
    """Read the recipe of a page; ``NoRecipeError`` if there is none."""
    try:
        scraper = scrape_html(html, org_url=url, supported_only=False)
    except Exception:
        raise NoRecipeError from None
    soup = scraper.soup
    data: dict[str, Any] = scraper.schema.data if isinstance(scraper.schema.data, dict) else {}

    # Titles, lines and tags come from the raw values of the page through
    # ``visible_text`` (only real HTML markup is removed, never words).
    origin = _Origin(soup)
    title = shorten(_schema_text(data, origin, "name", "headline"), TITLE_MAX_LENGTH)
    found = _ingredient_texts(data, origin, scraper)
    if found is None:
        raise NoRecipeError
    texts = found
    steps = _step_lines(data, origin, soup, scraper)
    if not title or not (texts or steps):
        raise NoRecipeError

    ingredients = with_sections(texts, html_sections(soup, INGREDIENT_ITEM_SELECTORS, texts))
    language_raw = data.get("inLanguage") if isinstance(data.get("inLanguage"), str) else None
    language = recipe_language(language_raw or _call(scraper.language))
    yield_raw = data.get("recipeYield") or data.get("yield")
    prep, cook = choose_times(
        minutes(_call(scraper.prep_time)),
        minutes(_call(scraper.cook_time)),
        minutes(_call(scraper.total_time)),
    )
    candidates = [
        _plain(text, origin.markup(data, key))
        for key in ("keywords", "recipeCategory", "recipeCuisine")
        for text in _strings(data.get(key))
    ]
    author = _call(scraper.author)
    site = _call(scraper.site_name)
    tags = draft_tags(candidates, noise=[a for a in (author, site, title) if isinstance(a, str)])
    return Extracted(
        title=title,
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
        only_allowed_hosts=only_allowed_hosts_from_settings(),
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
    """Recipes of the recipe book with the same normalized address (deleted ones excluded)."""
    normalized = normalize_source_url(source_url)
    if normalized is None:
        return ()
    rows = session.exec(
        active_recipes()
        .where(col(Recipe.source_url_normalized) == normalized)
        .order_by(col(Recipe.created_at), col(Recipe.id))
    ).all()
    return tuple(Duplicate(r.id, r.title) for r in rows if r.id is not None)


def import_from_url(session: Session, url: str, fetcher: Fetcher) -> ImportDraft:
    """Fetch and read the page of ``url`` (already checked); raises ``ImportFailedError``."""
    limits = FetchLimits(
        allowed_hosts=allowed_hosts_from_settings(),
        only_allowed_hosts=only_allowed_hosts_from_settings(),
    )
    try:
        fetched = fetcher(url, limits)
    except FetchError as error:
        raise ImportFailedError(error.problem.value, error.status) from None
    if fetched.content_type not in HTML_TYPES:
        raise ImportFailedError(FetchProblem.not_html.value)
    try:
        recipe = extract_recipe(decode_page(fetched), fetched.url)
    except NoRecipeError:
        raise ImportFailedError(NO_RECIPE) from None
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
