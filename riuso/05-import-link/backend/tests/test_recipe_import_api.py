"""Import from a URL (T14): ``POST /api/recipes/import`` and the imported image.

The pages are the hand-written fixtures of ``tests/fixtures/pages/`` (never downloaded
from a real site), served by a fake fetcher that replaces the network.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.recipe_import import fetcher_dependency
from app.domain.ingredient_parser import split_sections
from app.main import create_app
from app.services import recipe_import
from app.services.url_fetch import Fetched, FetchError, FetchLimits, FetchProblem

PAGES = Path(__file__).parent / "fixtures" / "pages"


class FakeWeb:
    """URL → page; records the requests and the limits they were made with."""

    def __init__(self) -> None:
        self.pages: dict[str, tuple[str, bytes] | FetchError] = {}
        self.requests: list[tuple[str, FetchLimits]] = []

    def page(self, url: str, fixture: str, content_type: str = "text/html; charset=utf-8") -> None:
        media = content_type.split(";")[0]
        self.pages[url] = (media, (PAGES / fixture).read_bytes())

    def raw(self, url: str, body: bytes, content_type: str) -> None:
        self.pages[url] = (content_type, body)

    def error(self, url: str, error: FetchError) -> None:
        self.pages[url] = error

    def __call__(self, url: str, limits: FetchLimits) -> Fetched:
        self.requests.append((url, limits))
        found = self.pages.get(url)
        if found is None:
            raise FetchError(FetchProblem.http_status, 404)
        if isinstance(found, FetchError):
            raise found
        media, body = found
        return Fetched(url=url, content_type=media, charset=None, body=body)


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture
def api(web: FakeWeb) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[fetcher_dependency] = lambda: web
    with TestClient(app) as client:
        yield client


def _png() -> bytes:
    return (PAGES / "import-photo.png").read_bytes()


GZ_URL = "https://ricette.giallozafferano.it/Lasagne-alla-Bolognese.html"
GZ_IMAGE = "https://ricette.giallozafferano.it/import-photo.png"
BLOG_URL = "https://blog.example.it/insalata-pollo/"
BLOG_IMAGE = "https://blog.example.it/wp-content/uploads/insalata.jpg"
MICRODATA_URL = "https://www.cucinadicasa.example/minestrone"
EN_URL = "https://www.goodfood.example/recipes/easy-pancakes"
EN_IMAGE = "https://images.example.com/pancakes-1280.jpg"
TIRAMISU_URL = "https://www.cucchiaio.example/tiramisu"
NO_RECIPE_URL = "https://blog.example.it/dispensa"


def _import(api: TestClient, url: str) -> Any:
    return api.post("/api/recipes/import", json={"url": url})


def _ok(api: TestClient, url: str) -> dict[str, Any]:
    resp = _import(api, url)
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


def _sections(text: str, kind: str = "ingredients") -> list[tuple[str, str]]:
    return [(line.group, line.text) for line in split_sections(text, kind)]  # type: ignore[arg-type]


# --- five sites ----------------------------------------------------------------


def test_giallozafferano_sections_photo_numbers_and_image(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.raw(GZ_IMAGE, _png(), "image/png")
    draft = _ok(api, GZ_URL)

    assert draft["title"] == "Lasagne alla bolognese"
    assert draft["source_url"] == GZ_URL
    assert draft["language"] == "it"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (8, 60, 180)
    # Generic words, the title and the site name are not tags.
    assert draft["tags"] == ["Primi piatti", "forno"]
    groups = [g for g, _ in _sections(draft["ingredients_text"])]
    assert groups == ["Per il ragù"] * 7 + ["Per la besciamella"] * 4 + ["Per la composizione"] * 2
    steps = _sections(draft["steps_text"], "steps")
    assert [g for g, _ in steps] == ["Ragù"] * 2 + ["Besciamella"] * 2 + ["Composizione"] * 2
    # The photo numbers marked with span.num-step are gone, also in the middle of a sentence.
    assert (
        steps[0][1] == "Per preparare il ragù tritate finemente la cipolla, il sedano e la carota."
    )
    assert steps[1][1].endswith("per 10 minuti. Unite la carne e la passata e cuocete per 2 ore.")
    assert steps[5][1] == "Cuocete in forno a 180° per 40 minuti."
    # The image was downloaded with the image limits and can be previewed.
    assert draft["image_url"] == GZ_IMAGE
    assert draft["image_token"] and draft["image_preview_url"].endswith(draft["image_token"])
    image_limits = next(limits for url, limits in web.requests if url == GZ_IMAGE)
    assert image_limits.max_bytes == 10 * 1024 * 1024
    preview = api.get(draft["image_preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(preview.content)).format == "WEBP"
    assert draft["duplicates"] == []


def test_blog_with_graph_wprm_groups_and_howtosection(api: TestClient, web: FakeWeb) -> None:
    web.page(BLOG_URL, "import-blog-insalata.html")
    draft = _ok(api, BLOG_URL)
    assert draft["title"] == "Insalata di pollo con salsa di arachidi"
    assert draft["description"] == "Un'insalata fresca con una salsa cremosa."
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (4, None, 35)
    assert draft["tags"] == ["insalata", "pollo", "estate", "Secondi piatti", "Italiana"]
    assert _sections(draft["ingredients_text"]) == [
        ("Per l'insalata", "2 petti di pollo"),
        ("Per l'insalata", "1 cespo di lattuga"),
        ("Per l'insalata", "1 cetriolo"),
        ("Per la salsa", "Arachidi:"),  # an ingredient line, never a heading
        ("Per la salsa", "30 g di arachidi tostate"),
        ("Per la salsa", "2 cucchiai di salsa di soia"),
        ("Per la salsa", "1 lime"),
    ]
    # HowToSection names are sections of the steps, never steps.
    assert _sections(draft["steps_text"], "steps") == [
        ("Il pollo", "Cuocete i petti di pollo sulla griglia per 12 minuti."),
        ("Il pollo", "Tagliateli a striscioline."),
        ("La salsa", "Frullate le arachidi con la salsa di soia e il succo di lime."),
        ("", "Unite tutto e servite."),
    ]
    # The image could not be downloaded (not served): the draft has none, no error.
    assert draft["image_url"] == BLOG_IMAGE
    assert draft["image_token"] is None and draft["image_preview_url"] is None


def test_microdata_page_with_html_headings(api: TestClient, web: FakeWeb) -> None:
    web.page(MICRODATA_URL, "import-microdata-minestrone.html")
    draft = _ok(api, MICRODATA_URL)
    assert draft["title"] == "Minestrone di verdure"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (6, None, 70)
    groups = [g for g, _ in _sections(draft["ingredients_text"])]
    assert groups == ["Per il soffritto"] * 2 + ["Per la minestra"] * 5
    assert [t for _, t in _sections(draft["steps_text"], "steps")] == [
        "Tritate la cipolla e fatela appassire nell'olio.",
        "Aggiungete le verdure a cubetti e i fagioli.",
        "Coprite con il brodo e cuocete per 1 ora.",
    ]
    assert draft["tags"] == [] and draft["image_url"] is None


def test_english_site(api: TestClient, web: FakeWeb) -> None:
    web.page(EN_URL, "import-en-pancakes.html")
    web.raw(EN_IMAGE, _png(), "image/png")
    draft = _ok(api, EN_URL)
    assert draft["title"] == "Easy pancakes"
    assert draft["language"] == "en"
    assert draft["description"] == "Learn how to make perfect pancakes with our easy recipe."
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (6, 10, 20)
    assert draft["tags"] == ["Pancakes", "Shrove Tuesday", "breakfast"]
    assert _sections(draft["ingredients_text"]) == [
        ("For the batter", "100g plain flour"),
        ("For the batter", "2 large eggs"),
        ("For the batter", "300ml milk"),
        ("For the batter", "1 tbsp sunflower oil"),
        ("To serve", "lemon wedges, to serve"),
        ("To serve", "caster sugar, to serve"),
    ]
    steps = [t for _, t in _sections(draft["steps_text"], "steps")]
    assert steps[2] == "Cook the pancakes for 1 min on each side & serve with lemon and sugar."
    assert draft["image_token"] is not None


def test_webpage_main_entity_flat_and_safe_photo_number(api: TestClient, web: FakeWeb) -> None:
    web.page(TIRAMISU_URL, "import-it-tiramisu.html")
    draft = _ok(api, TIRAMISU_URL)
    assert draft["title"] == "Tiramisù classico"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (8, 40, None)
    assert draft["tags"] == ["Tiramisù", "dolci", "senza cottura"]
    assert all(g == "" for g, _ in _sections(draft["ingredients_text"]))
    steps = [t for _, t in _sections(draft["steps_text"], "steps")]
    assert len(steps) == 5
    assert steps[1] == "Montate i tuorli con lo zucchero."


# --- errors → "incolla il testo" --------------------------------------------------------------


def test_page_without_recipe_is_import_failed(api: TestClient, web: FakeWeb) -> None:
    web.page(NO_RECIPE_URL, "import-no-recipe.html")
    resp = _import(api, NO_RECIPE_URL)
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"code": "import_failed", "params": {"reason": "no_recipe"}}}


@pytest.mark.parametrize(
    ("error", "params"),
    [
        (FetchError(FetchProblem.connection), {"reason": "connection"}),
        (FetchError(FetchProblem.timeout), {"reason": "timeout"}),
        (FetchError(FetchProblem.dns), {"reason": "dns"}),
        (FetchError(FetchProblem.blocked_address), {"reason": "blocked_address"}),
        (FetchError(FetchProblem.too_large), {"reason": "too_large"}),
        (FetchError(FetchProblem.http_status, 403), {"reason": "http_status", "status": 403}),
    ],
)
def test_network_errors_are_import_failed(
    api: TestClient, web: FakeWeb, error: FetchError, params: dict[str, object]
) -> None:
    web.error("https://sito.example/r", error)
    resp = _import(api, "https://sito.example/r")
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"code": "import_failed", "params": params}}


def test_not_html_is_import_failed(api: TestClient, web: FakeWeb) -> None:
    web.raw("https://sito.example/r.pdf", b"%PDF-1.7", "application/pdf")
    resp = _import(api, "https://sito.example/r.pdf")
    assert resp.json()["detail"] == {"code": "import_failed", "params": {"reason": "not_html"}}


def test_binary_garbage_is_not_a_crash(api: TestClient, web: FakeWeb) -> None:
    web.raw("https://sito.example/x", bytes(range(256)) * 50, "text/html")
    resp = _import(api, "https://sito.example/x")
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "import_failed"


@pytest.mark.parametrize(
    ("url", "problem"),
    [
        ("", "empty"),
        ("ftp://sito.example/r", "scheme"),
        ("javascript:alert(1)", "scheme"),
        ("file:///etc/passwd", "scheme"),
        ("www.sito.example/r", "scheme"),
        ("http://utente:pw@sito.example/", "credentials"),
        ("http://sito .example/", "malformed"),
    ],
)
def test_invalid_url(api: TestClient, web: FakeWeb, url: str, problem: str) -> None:
    resp = _import(api, url)
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"code": "invalid_url", "params": {"problem": problem}}}
    assert web.requests == []


@pytest.mark.parametrize(
    "body",
    [{}, {"url": 3}, {"url": "https://a.it", "extra": 1}, {"url": "https://a.it/" + "x" * 10_001}],
)
def test_body_shape(api: TestClient, body: dict[str, object]) -> None:
    assert api.post("/api/recipes/import", json=body).status_code == 422


def test_import_saves_nothing(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    _ok(api, GZ_URL)
    assert api.get("/api/recipes?people=").json()["total"] == 0


# --- saving the draft: same path as every recipe ------------------------------------------------


def _save(api: TestClient, draft: dict[str, Any], query: str = "") -> dict[str, Any]:
    body = {
        "title": draft["title"],
        "description": draft["description"],
        "language": draft["language"],
        "servings": draft["servings"],
        "prep_min": draft["prep_min"],
        "cook_min": draft["cook_min"],
        "tags": draft["tags"],
        "source_type": "url",
        "source_url": draft["source_url"],
        "image_url": draft["image_url"],
        "ingredients_text": draft["ingredients_text"],
        "steps_text": draft["steps_text"],
    }
    resp = api.post(f"/api/recipes{query}", json=body)
    assert resp.status_code == 201, resp.text
    saved: dict[str, Any] = resp.json()
    return saved


def _person(api: TestClient, **fields: Any) -> int:
    resp = api.post("/api/people", json={"name": fields.pop("name", "Ospite"), **fields})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


def test_saved_draft_lines_pass_from_parser_and_engine(api: TestClient, web: FakeWeb) -> None:
    web.page(BLOG_URL, "import-blog-insalata.html")
    draft = _ok(api, BLOG_URL)
    assert "compatibility" not in draft  # the import decides nothing about compatibility
    peanuts = _person(api, name="Allergico", allergens=["peanuts"])
    saved = _save(api, draft, f"?people={peanuts}")
    lines = [(line["group"], line["raw_text"]) for line in saved["ingredients"]]
    assert ("Per la salsa", "Arachidi:") in lines
    assert len(lines) == 7
    assert saved["source_type"] == "url" and saved["source_url"] == BLOG_URL
    assert saved["compatibility"]["status"] == "BLOCKED"
    assert any(
        r["code"] == "allergen" and r["params"].get("allergen") == "peanuts"
        for r in saved["compatibility"]["reasons"]
    )


UNKNOWN_PAGE = """<html lang="it"><head><script type="application/ld+json">
{"@context": "https://schema.org", "@type": "Recipe", "name": "Biscotti proteici",
 "recipeIngredient": ["100 g di farina di grillo", "1 uovo"],
 "recipeInstructions": ["Impastate e cuocete."]}
</script></head><body></body></html>"""


def test_saved_import_with_an_unknown_line_is_to_verify(api: TestClient, web: FakeWeb) -> None:
    web.raw("https://sito.example/biscotti", UNKNOWN_PAGE.encode(), "text/html")
    vegetarian = _person(api, name="Vegetariano", diets=["vegetarian"])
    saved = _save(api, _ok(api, "https://sito.example/biscotti"), f"?people={vegetarian}")
    assert [line["mapped"] for line in saved["ingredients"]] == [False, True]
    # Not recognised → "da verificare", never "compatible" for someone with restrictions.
    assert saved["compatibility"]["status"] == "UNKNOWN"


# --- duplicates ----------------------------------------------------------------


def test_duplicates_on_the_normalized_url(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    saved = _save(api, _ok(api, GZ_URL))
    variant = "http://www.ricette.giallozafferano.it/Lasagne-alla-Bolognese.html/?utm_source=x#top"
    web.page(variant, "import-gz-lasagne.html")
    draft = _ok(api, variant)
    assert draft["duplicates"] == [{"id": saved["id"], "title": "Lasagne alla bolognese"}]
    other = "https://ricette.giallozafferano.it/Carbonara.html"
    web.page(other, "import-gz-lasagne.html")
    assert _ok(api, other)["duplicates"] == []


def test_source_url_normalized_follows_source_url(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    draft = _ok(api, GZ_URL)
    saved = _save(api, draft)
    body = {"title": saved["title"], "source_type": "url", "source_url": "https://altro.example/x"}
    assert api.put(f"/api/recipes/{saved['id']}", json=body).status_code == 200
    assert _ok(api, GZ_URL)["duplicates"] == []


# --- image ----------------------------------------------------------------


def test_attach_imported_image(api: TestClient, web: FakeWeb, data_dir: Path) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.raw(GZ_IMAGE, _png(), "image/png")
    draft = _ok(api, GZ_URL)
    saved = _save(api, draft)
    resp = api.put(f"/api/recipes/{saved['id']}/photo/import", json={"token": draft["image_token"]})
    assert resp.status_code == 200, resp.text
    photo_url = resp.json()["photo_url"]
    assert api.get(f"/api/recipes/{saved['id']}").json()["photo_url"] == photo_url
    photo = api.get(photo_url)
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/webp"
    # The temporary image is gone: the token works only once.
    assert list((data_dir / "imports").glob("*.webp")) == []
    again = api.put(
        f"/api/recipes/{saved['id']}/photo/import", json={"token": draft["image_token"]}
    )
    assert again.status_code == 404
    assert again.json()["detail"]["code"] == "import_image_not_found"


@pytest.mark.parametrize("token", ["../../mestolo.db", "a" * 31, "A" * 32, "x" * 32, ""])
def test_bad_tokens(api: TestClient, token: str) -> None:
    created = api.post("/api/recipes", json={"title": "Prova"}).json()
    resp = api.put(f"/api/recipes/{created['id']}/photo/import", json={"token": token})
    assert resp.status_code == 404
    # "../" is resolved by the client into another route (422): never a file.
    assert api.get(f"/api/recipes/import/images/{token or 'x'}").status_code in {404, 422}


def test_attach_to_missing_recipe(api: TestClient) -> None:
    resp = api.put("/api/recipes/999/photo/import", json={"token": "0" * 32})
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "recipe_not_found"


@pytest.mark.parametrize(
    ("body", "content_type"),
    [(b"<html>not an image</html>", "image/png"), (b"", "image/jpeg")],
)
def test_image_that_is_not_an_image_is_skipped(
    api: TestClient, web: FakeWeb, body: bytes, content_type: str
) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.raw(GZ_IMAGE, body, content_type)
    draft = _ok(api, GZ_URL)
    assert draft["image_token"] is None and draft["image_url"] == GZ_IMAGE


def test_image_blocked_address_is_skipped(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.error(GZ_IMAGE, FetchError(FetchProblem.blocked_address))
    assert _ok(api, GZ_URL)["image_token"] is None


def test_old_temporary_images_are_removed(api: TestClient, web: FakeWeb, data_dir: Path) -> None:
    folder = data_dir / "imports"
    folder.mkdir(parents=True)
    old = folder / ("a" * 32 + ".webp")
    old.write_bytes(b"x")
    import os

    os.utime(old, (1_000_000, 1_000_000))
    fresh = folder / ("b" * 32 + ".webp")
    fresh.write_bytes(b"y")
    web.page(TIRAMISU_URL, "import-it-tiramisu.html")
    _ok(api, TIRAMISU_URL)
    assert not old.exists() and fresh.exists()


def test_real_fetcher_is_used_by_default() -> None:
    # The dependency gives the safe fetcher (the tests always replace it).
    assert fetcher_dependency() is recipe_import.real_fetcher


FetcherFn = Callable[[str, FetchLimits], Fetched]


def test_page_limits_include_allowed_hosts(
    api: TestClient, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import get_settings

    monkeypatch.setenv("MESTOLO_IMPORT_ALLOWED_HOSTS", "127.0.0.1:18303")
    get_settings.cache_clear()
    web.page(TIRAMISU_URL, "import-it-tiramisu.html")
    _ok(api, TIRAMISU_URL)
    assert web.requests[0][1].allowed_hosts == frozenset({"127.0.0.1:18303"})
    assert web.requests[0][1].max_bytes == 5 * 1024 * 1024
