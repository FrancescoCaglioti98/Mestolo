"""Import from a URL (T12): ``POST /api/recipes/import``, duplicates and the imported image.

The pages are the hand-written fixtures of ``tests/fixtures/pages/`` (never downloaded
from a real site), one for each site the owner uses (D8), served by a fake fetcher that
replaces the network.
"""

from __future__ import annotations

import datetime as dt
import io
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.recipe_import import fetcher_dependency
from app.config import get_settings
from app.domain.ingredient_parser import SectionKind, split_sections
from app.main import create_app
from app.services import recipe_import
from app.services.url_fetch import Fetched, FetchError, FetchLimits, FetchProblem
from tests.recipes_helpers import Q, TODAY

PAGES = Path(__file__).parent / "fixtures" / "pages"


class FakeWeb:
    """URL → page; records the requests and the limits they were made with."""

    def __init__(self) -> None:
        self.pages: dict[str, tuple[str, bytes] | FetchError] = {}
        self.requests: list[tuple[str, FetchLimits]] = []

    def page(self, url: str, fixture: str) -> None:
        self.pages[url] = ("text/html", (PAGES / fixture).read_bytes())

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
COOKIST_URL = "https://www.cookist.it/pasta-alla-norma/"
COOKIST_IMAGE = "https://static.cookist.it/wp-content/uploads/norma.jpg"
BENEDETTA_URL = "https://www.fattoincasadabenedetta.it/ricetta/torta-di-mele-soffice/"
BENEDETTA_IMAGE = "https://www.fattoincasadabenedetta.it/wp-content/uploads/torta-mele.jpg"
BB_URL = "https://www.budgetbytes.com/one-pot-chili-mac/"
BB_IMAGE = "https://www.budgetbytes.com/wp-content/uploads/2026/01/chili-mac.jpg"
NO_RECIPE_URL = "https://blog.example.it/dispensa"


def _import(api: TestClient, url: str) -> Any:
    return api.post("/api/recipes/import", json={"url": url})


def _ok(api: TestClient, url: str) -> dict[str, Any]:
    resp = _import(api, url)
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


def _sections(text: str, kind: SectionKind = "ingredients") -> list[tuple[str, str]]:
    return [(line.group, line.text) for line in split_sections(text, kind)]


def _save(api: TestClient, draft: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Save the draft as the editor does (``POST /api/recipes``), with a category."""
    body = {
        "title": draft["title"],
        "category": "first_course",
        "language": draft["language"],
        "servings": draft["servings"],
        "prep_min": draft["prep_min"],
        "cook_min": draft["cook_min"],
        "tags": draft["tags"],
        "source_url": draft["source_url"],
        "ingredients_text": draft["ingredients_text"],
        "steps_text": draft["steps_text"],
        **changes,
    }
    resp = api.post(f"/api/recipes?{Q}", json=body)
    assert resp.status_code == 201, resp.text
    saved: dict[str, Any] = resp.json()
    return saved


# --- the owner's sites (D8) ------------------------------------------------------------


def test_giallozafferano_sections_photo_numbers_and_image(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.raw(GZ_IMAGE, _png(), "image/png")
    draft = _ok(api, GZ_URL)

    assert draft["title"] == "Lasagne alla bolognese"
    assert draft["source_url"] == GZ_URL
    assert draft["language"] == "it"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (8, 60, 180)
    # Generic words, the title and the site name are not tags; tags in lower case.
    assert draft["tags"] == ["primi piatti", "forno"]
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
    # The image (og:image, relative) was downloaded with the image limits and can be previewed.
    assert draft["image_token"] and draft["image_preview_url"].endswith(draft["image_token"])
    image_limits = next(limits for url, limits in web.requests if url == GZ_IMAGE)
    assert image_limits.max_bytes == 10 * 1024 * 1024
    preview = api.get(draft["image_preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(preview.content)).format == "WEBP"
    assert draft["duplicates"] == []


def test_cookist_graph_html_sections_and_html_in_the_steps(api: TestClient, web: FakeWeb) -> None:
    web.page(COOKIST_URL, "import-cookist-norma.html")
    web.raw(COOKIST_IMAGE, _png(), "image/png")
    draft = _ok(api, COOKIST_URL)
    assert draft["title"] == "Pasta alla Norma"
    # "4 persone"; only the total time is known: it goes to cooking.
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (4, None, 45)
    assert draft["tags"] == ["melanzane", "primi", "siciliana"]
    assert _sections(draft["ingredients_text"]) == [
        ("Per il sugo", "400 g di pomodori pelati"),
        ("Per il sugo", "1 spicchio di aglio"),
        ("Per il sugo", "basilico q.b."),
        ("Per le melanzane", "2 melanzane"),
        ("Per le melanzane", "olio di semi di arachide q.b."),
        ("Per le melanzane", "sale q.b."),
        ("Per completare", "320 g di maccheroni"),
        ("Per completare", "100 g di ricotta salata"),
    ]
    steps = _sections(draft["steps_text"], "steps")
    assert [g for g, _ in steps] == ["Il sugo", "Le melanzane", "Le melanzane", "Impiattamento"]
    # The HTML of the JSON-LD text is gone, no word lost.
    assert steps[1][1] == "Tagliate le melanzane a cubetti e friggetele in olio caldo."
    assert draft["image_token"] is not None


def test_fatto_in_casa_da_benedetta_steps_from_the_page(api: TestClient, web: FakeWeb) -> None:
    web.page(BENEDETTA_URL, "import-benedetta-torta-mele.html")
    web.raw(BENEDETTA_IMAGE, _png(), "image/png")
    draft = _ok(api, BENEDETTA_URL)
    assert draft["title"] == "Torta di mele soffice"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (8, 20, 45)
    # The author's name is not a tag.
    assert draft["tags"] == ["torta di mele", "dolci facili", "merenda", "dolci"]
    assert _sections(draft["ingredients_text"])[0] == ("Per l'impasto", "3 uova")
    assert _sections(draft["ingredients_text"])[-2:] == [
        ("Per la copertura", "3 mele"),
        ("Per la copertura", "zucchero a velo q.b."),
    ]
    # No "recipeInstructions" in the JSON-LD: the steps come from the page (div.step).
    steps = [t for _, t in _sections(draft["steps_text"], "steps")]
    assert len(steps) == 5
    assert steps[0] == "In una ciotola sbattete le uova con lo zucchero per 5 minuti."
    assert steps[3].endswith("cuocete a 180° per 45 minuti.")
    assert draft["image_token"] is not None


def test_budget_bytes_english_us_units_without_prices(api: TestClient, web: FakeWeb) -> None:
    web.page(BB_URL, "import-budgetbytes-chili-mac.html")
    web.raw(BB_IMAGE, _png(), "image/png")
    draft = _ok(api, BB_URL)
    assert draft["title"] == "One Pot Chili Mac"
    assert draft["language"] == "en"
    assert (draft["servings"], draft["prep_min"], draft["cook_min"]) == (6, 10, 25)
    assert draft["tags"] == ["chili mac", "one pot", "main course", "american"]
    lines = _sections(draft["ingredients_text"])
    assert [g for g, _ in lines] == ["Chili"] * 9 + ["Topping"] * 2
    # The cost of every ingredient ("($0.32)") is gone, the US units stay as written.
    assert [t for _, t in lines][:4] == [
        "1 Tbsp olive oil",
        "1 yellow onion",
        "2 cloves garlic",
        "1 lb. ground beef",
    ]
    assert not any("$" in text for _, text in lines)
    assert draft["image_token"] is not None

    # Saved, the US quantities are read by the parser like any recipe (Lezioni §6.1).
    saved = _save(api, draft, category="single_course")
    assert saved["language"] == "en"
    by_text = {line["raw_text"]: line for line in saved["ingredients"]}
    beef = by_text["1 lb. ground beef"]
    assert (beef["quantity"], beef["unit"]) == (453.6, "g")
    broth = by_text["2 cups beef broth"]
    assert (broth["quantity"], broth["unit"]) == (480.0, "ml")
    macaroni = by_text["8 oz. elbow macaroni"]
    assert macaroni["unit"] == "g" and macaroni["quantity"] == pytest.approx(226.8)
    assert by_text["1 Tbsp olive oil"]["unit"] == "tbsp"


def test_budget_bytes_cups_and_cans_are_readable_in_the_recipe_and_the_list(
    api: TestClient, web: FakeWeb
) -> None:
    """FIX-22 (collaudo finale): "Cheddar · circa 40 ml" and "Polpa di pomodoro · serve 1"."""
    web.page(BB_URL, "import-budgetbytes-chili-mac.html")
    web.raw(BB_IMAGE, _png(), "image/png")
    saved = _save(api, _ok(api, BB_URL), category="single_course")
    by_text = {line["raw_text"]: line for line in saved["ingredients"]}
    cheddar = by_text["1 cup shredded cheddar"]
    assert (cheddar["ingredient_id"], cheddar["quantity"], cheddar["unit"]) == ("cheddar", 1, "cup")
    tomatoes = by_text["1 15oz. can diced tomatoes"]
    assert tomatoes["ingredient_id"] == "chopped_tomatoes"
    assert tomatoes["unit"] == "g" and tomatoes["quantity"] == pytest.approx(425.25)

    # The recipe page for 3 (the recipe is for 6): half a cup, never millilitres.
    page = api.get(f"/api/recipes/{saved['id']}?{Q}&servings=3").json()
    shown = {line["raw_text"]: line for line in page["ingredients"]}["1 cup shredded cheddar"]
    assert shown["display"]["unit"] == "cup" and shown["display"]["fraction"] == "1/2"
    assert shown["split"]["label"] == "shredded cheddar"

    # Planned for one on Wednesday: the list shows grams for both.
    monday = TODAY - dt.timedelta(days=TODAY.weekday())
    wednesday = monday + dt.timedelta(days=2)
    slots = api.get(f"/api/plan?{Q}&week={monday}").json()["slots"]
    slot = next(s for s in slots if s["date"] == wednesday.isoformat() and s["meal"] == "dinner")
    body = {"recipe_id": saved["id"], "people": 1, "servings": 1}
    assert api.patch(f"/api/plan/slots/{slot['id']}?{Q}", json=body).status_code == 200
    data = api.get(f"/api/shopping?{Q}").json()
    quantities = {item["key"]: item["quantity"] for g in data["aisles"] for item in g["items"]}
    quantities |= {item["key"]: item["needed"] for item in data["check"]}
    shown_units = {
        key: [(q["kind"], q["display"]["amount"], q["display"]["unit"]) for q in quantities[key]]
        for key in ("cheddar", "chopped_tomatoes")
    }
    assert shown_units == {
        "cheddar": [("about", 20.0, "g")],  # 1 cup = 120 g for 6
        "chopped_tomatoes": [("about", 75.0, "g")],  # 425 g for 6 = 70.9 g, rounded up
    }


# --- errors → the empty editor ---------------------------------------------------------


def test_page_without_recipe_is_import_failed(api: TestClient, web: FakeWeb) -> None:
    web.page(NO_RECIPE_URL, "import-no-recipe.html")
    resp = _import(api, NO_RECIPE_URL)
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"code": "import_failed", "params": {"reason": "no_recipe"}}}


@pytest.mark.parametrize(
    ("error", "status", "params"),
    [
        (FetchError(FetchProblem.connection), 502, {"reason": "connection"}),
        (FetchError(FetchProblem.timeout), 502, {"reason": "timeout"}),
        (FetchError(FetchProblem.dns), 502, {"reason": "dns"}),
        (FetchError(FetchProblem.too_large), 502, {"reason": "too_large"}),
        (FetchError(FetchProblem.too_many_redirects), 502, {"reason": "too_many_redirects"}),
        (FetchError(FetchProblem.http_status, 403), 502, {"reason": "http_status", "status": 403}),
        # An address of the LAN (or a host not allowed): the server may not read it.
        (FetchError(FetchProblem.blocked_address), 400, {"reason": "blocked_address"}),
    ],
)
def test_network_errors_are_import_failed(
    api: TestClient, web: FakeWeb, error: FetchError, status: int, params: dict[str, object]
) -> None:
    web.error("https://sito.example/r", error)
    resp = _import(api, "https://sito.example/r")
    assert resp.status_code == status
    assert resp.json() == {"detail": {"code": "import_failed", "params": params}}


def test_not_html_and_binary_garbage_are_import_failed(api: TestClient, web: FakeWeb) -> None:
    web.raw("https://sito.example/r.pdf", b"%PDF-1.7", "application/pdf")
    resp = _import(api, "https://sito.example/r.pdf")
    assert resp.status_code == 422
    assert resp.json()["detail"] == {"code": "import_failed", "params": {"reason": "not_html"}}
    web.raw("https://sito.example/x", bytes(range(256)) * 50, "text/html")
    resp = _import(api, "https://sito.example/x")
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "import_failed"


def test_real_host_names_are_never_resolved_in_the_tests(web: FakeWeb) -> None:
    # Without the fake fetcher the real (safe) fetcher runs: no DNS in the tests.
    with TestClient(create_app()) as client:
        resp = client.post("/api/recipes/import", json={"url": "https://www.cookist.it/x"})
    assert resp.status_code == 502
    assert resp.json()["detail"] == {"code": "import_failed", "params": {"reason": "dns"}}


@pytest.mark.parametrize(
    ("url", "problem"),
    [
        ("", "empty"),
        ("ftp://sito.example/r", "scheme"),
        ("javascript:alert(1)", "scheme"),
        ("www.sito.example/r", "scheme"),
        ("http://utente:pw@sito.example/", "credentials"),
        ("http://sito .example/", "malformed"),
    ],
)
def test_invalid_url(api: TestClient, web: FakeWeb, url: str, problem: str) -> None:
    resp = _import(api, url)
    assert resp.status_code == 400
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
    assert api.get(f"/api/recipes?{Q}").json()["items"] == []


# --- duplicates -----------------------------------------------------------------------


def test_duplicates_on_the_normalized_url(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    saved = _save(api, _ok(api, GZ_URL))
    assert saved["source_url"] == GZ_URL
    variant = "http://www.ricette.giallozafferano.it/Lasagne-alla-Bolognese.html/?utm_source=x#top"
    web.page(variant, "import-gz-lasagne.html")
    draft = _ok(api, variant)
    assert draft["duplicates"] == [{"id": saved["id"], "title": "Lasagne alla bolognese"}]
    # Signalled, never refused: the same page can be saved again.
    again = _save(api, draft)
    assert _ok(api, GZ_URL)["duplicates"] == [
        {"id": saved["id"], "title": "Lasagne alla bolognese"},
        {"id": again["id"], "title": "Lasagne alla bolognese"},
    ]
    other = "https://ricette.giallozafferano.it/Carbonara.html"
    web.page(other, "import-gz-lasagne.html")
    assert _ok(api, other)["duplicates"] == []


def test_duplicates_follow_source_url_and_skip_deleted_recipes(
    api: TestClient, web: FakeWeb
) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    draft = _ok(api, GZ_URL)
    first = _save(api, draft)
    second = _save(api, draft)
    # Another address in the editor: no longer a duplicate.
    body = {"title": first["title"], "category": "first_course", "servings": 8}
    resp = api.put(
        f"/api/recipes/{first['id']}?{Q}", json={**body, "source_url": "https://altro.example/x"}
    )
    assert resp.status_code == 200
    assert [d["id"] for d in _ok(api, GZ_URL)["duplicates"]] == [second["id"]]
    # A deleted recipe is not a duplicate (FIX-8: only the active recipes).
    assert api.delete(f"/api/recipes/{second['id']}?{Q}").status_code == 204
    assert _ok(api, GZ_URL)["duplicates"] == []


# --- image ----------------------------------------------------------------------------


def test_attach_imported_image(api: TestClient, web: FakeWeb, data_dir: Path) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.raw(GZ_IMAGE, _png(), "image/png")
    draft = _ok(api, GZ_URL)
    saved = _save(api, draft)
    resp = api.put(f"/api/recipes/{saved['id']}/photo/import", json={"token": draft["image_token"]})
    assert resp.status_code == 200, resp.text
    photo_url = resp.json()["photo_url"]
    assert api.get(f"/api/recipes/{saved['id']}?{Q}").json()["photo_url"] == photo_url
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
    created = _save(api, {**_EMPTY_DRAFT, "title": "Prova"})
    resp = api.put(f"/api/recipes/{created['id']}/photo/import", json={"token": token})
    assert resp.status_code == 404
    # "../" is resolved by the client into another route: never a file.
    assert api.get(f"/api/recipes/import/images/{token or 'x'}").status_code in {404, 422}


_EMPTY_DRAFT: dict[str, Any] = {
    "title": "",
    "language": "it",
    "servings": 2,
    "prep_min": None,
    "cook_min": None,
    "tags": [],
    "source_url": None,
    "ingredients_text": "",
    "steps_text": "",
}


def test_attach_to_a_missing_or_deleted_recipe(api: TestClient) -> None:
    resp = api.put("/api/recipes/999/photo/import", json={"token": "0" * 32})
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "recipe_not_found"
    deleted = _save(api, {**_EMPTY_DRAFT, "title": "Prova"})
    assert api.delete(f"/api/recipes/{deleted['id']}?{Q}").status_code == 204
    resp = api.put(f"/api/recipes/{deleted['id']}/photo/import", json={"token": "0" * 32})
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
    assert draft["image_token"] is None and draft["image_preview_url"] is None


def test_image_that_cannot_be_downloaded_is_skipped(api: TestClient, web: FakeWeb) -> None:
    web.page(GZ_URL, "import-gz-lasagne.html")
    web.error(GZ_IMAGE, FetchError(FetchProblem.blocked_address))
    draft = _ok(api, GZ_URL)
    assert draft["image_token"] is None
    assert draft["title"] == "Lasagne alla bolognese"  # the recipe is still imported


def test_old_temporary_images_are_removed(api: TestClient, web: FakeWeb, data_dir: Path) -> None:
    folder = data_dir / "imports"
    folder.mkdir(parents=True)
    old = folder / ("a" * 32 + ".webp")
    old.write_bytes(b"x")
    os.utime(old, (1_000_000, 1_000_000))
    fresh = folder / ("b" * 32 + ".webp")
    fresh.write_bytes(b"y")
    web.page(COOKIST_URL, "import-cookist-norma.html")
    _ok(api, COOKIST_URL)
    assert not old.exists() and fresh.exists()


def test_real_fetcher_is_used_by_default() -> None:
    assert fetcher_dependency() is recipe_import.real_fetcher


def test_page_limits_include_allowed_hosts(
    api: TestClient, web: FakeWeb, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MESTOLO_IMPORT_ALLOWED_HOSTS", " 127.0.0.1:18303 , Localhost ")
    get_settings.cache_clear()
    web.page(COOKIST_URL, "import-cookist-norma.html")
    _ok(api, COOKIST_URL)
    assert web.requests[0][1].allowed_hosts == frozenset({"127.0.0.1:18303", "localhost"})
    assert web.requests[0][1].max_bytes == 5 * 1024 * 1024
