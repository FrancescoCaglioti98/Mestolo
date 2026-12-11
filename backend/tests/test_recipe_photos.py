"""Recipe photos (T10): upload converted to WebP, limits, files only where the server says.

From riuso/05 (``test_recipe_photos.py`` of the v2), adapted to the v3 models and routes.
"""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session

from app.db import get_engine
from app.models.recipes import Recipe
from app.services import recipe_photos
from app.services.recipe_photos import PhotoError, PhotoErrorKind, convert_photo
from tests.recipes_helpers import Q, create_recipe


def _image(fmt: str, size: tuple[int, int] = (64, 48), mode: str = "RGB", **save: object) -> bytes:
    image = Image.new(mode, size, (200, 30, 30) if mode == "RGB" else None)
    out = io.BytesIO()
    image.save(out, format=fmt, **save)
    return out.getvalue()


def _jpeg_with_exif(size: tuple[int, int], orientation: int) -> bytes:
    image = Image.new("RGB", size, (10, 120, 10))
    exif = Image.Exif()
    exif[0x0112] = orientation  # Orientation
    exif[0x010F] = "Phone maker"  # Make
    exif[0x8825] = {1: "N", 2: (45.0, 28.0, 0.0)}  # GPS info
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def _photos(data_dir: Path) -> list[Path]:
    folder = data_dir / "photos"
    return sorted(folder.iterdir()) if folder.exists() else []


def _stored_photo(recipe_id: int) -> str | None:
    with Session(get_engine()) as session:
        recipe = session.get(Recipe, recipe_id)
        assert recipe is not None
        return recipe.photo


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP", "GIF"])
def test_upload_converts_to_webp_in_the_data_folder(
    client: TestClient, data_dir: Path, fmt: str
) -> None:
    recipe = create_recipe(client)
    response = client.put(
        f"/api/recipes/{recipe['id']}/photo",
        content=_image(fmt),
        headers={"Content-Type": "application/octet-stream"},  # the type comes from the content
    )
    assert response.status_code == 200, response.text
    url = response.json()["photo_url"]
    assert url.startswith(f"/api/recipes/{recipe['id']}/photo?v=")

    files = _photos(data_dir)
    assert len(files) == 1 and files[0].suffix == ".webp"
    assert _stored_photo(recipe["id"]) == f"photos/{files[0].name}"

    served = client.get(url)
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/webp"
    assert "immutable" in served.headers["cache-control"]
    with Image.open(io.BytesIO(served.content)) as image:
        assert image.format == "WEBP"
        assert image.size == (64, 48)
    assert client.get(f"/api/recipes/{recipe['id']}?{Q}").json()["photo_url"] == url
    listed = client.get(f"/api/recipes?{Q}").json()["items"][0]
    assert listed["photo_url"] == url


def test_large_photo_is_shrunk_and_exif_is_applied_then_removed(
    client: TestClient, data_dir: Path
) -> None:
    recipe = create_recipe(client)
    # 3200x1000 rotated by EXIF orientation 6 (90°) becomes 1000x3200 → 500x1600.
    response = client.put(
        f"/api/recipes/{recipe['id']}/photo", content=_jpeg_with_exif((3200, 1000), 6)
    )
    assert response.status_code == 200, response.text
    with Image.open(_photos(data_dir)[0]) as image:
        assert image.size == (500, 1600)
        assert len(image.getexif()) == 0
        assert "exif" not in image.info and "xmp" not in image.info


def test_small_photo_is_never_enlarged_and_keeps_transparency(
    client: TestClient, data_dir: Path
) -> None:
    recipe = create_recipe(client)
    png = _image("PNG", (20, 10), mode="RGBA")
    assert client.put(f"/api/recipes/{recipe['id']}/photo", content=png).status_code == 200
    with Image.open(_photos(data_dir)[0]) as image:
        assert image.size == (20, 10)
        assert image.mode == "RGBA"


def test_new_photo_replaces_the_old_file(client: TestClient, data_dir: Path) -> None:
    recipe = create_recipe(client)
    first = client.put(f"/api/recipes/{recipe['id']}/photo", content=_image("PNG")).json()
    second = client.put(f"/api/recipes/{recipe['id']}/photo", content=_image("JPEG")).json()
    assert first["photo_url"] != second["photo_url"]
    assert len(_photos(data_dir)) == 1
    assert client.get(second["photo_url"]).status_code == 200


def test_delete_photo_and_recipe_remove_the_files(client: TestClient, data_dir: Path) -> None:
    recipe = create_recipe(client)
    client.put(f"/api/recipes/{recipe['id']}/photo", content=_image("PNG"))
    assert client.delete(f"/api/recipes/{recipe['id']}/photo").status_code == 204
    assert _photos(data_dir) == []
    assert client.get(f"/api/recipes/{recipe['id']}?{Q}").json()["photo_url"] is None
    response = client.get(f"/api/recipes/{recipe['id']}/photo")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "photo_not_found", "params": {"id": recipe["id"]}}
    assert client.delete(f"/api/recipes/{recipe['id']}/photo").status_code == 204  # idempotent

    client.put(f"/api/recipes/{recipe['id']}/photo", content=_image("PNG"))
    assert len(_photos(data_dir)) == 1
    assert client.delete(f"/api/recipes/{recipe['id']}?{Q}").status_code == 204
    assert _photos(data_dir) == []
    assert client.get(f"/api/recipes/{recipe['id']}/photo").status_code == 404


@pytest.mark.parametrize(
    "content",
    [b"", b"not an image at all", b"%PDF-1.4\n", b"<svg xmlns='http://www.w3.org/2000/svg'/>"],
)
def test_non_images_are_refused(client: TestClient, data_dir: Path, content: bytes) -> None:
    recipe = create_recipe(client)
    response = client.put(
        f"/api/recipes/{recipe['id']}/photo", content=content, headers={"Content-Type": "image/png"}
    )
    assert response.status_code == 415
    assert response.json()["detail"] == {
        "code": "unsupported_photo_type",
        "params": {"allowed": "jpeg,png,webp,gif"},
    }
    assert _photos(data_dir) == []
    assert _stored_photo(recipe["id"]) is None


def test_other_image_formats_are_refused(client: TestClient) -> None:
    recipe = create_recipe(client)
    bmp = _image("BMP")
    response = client.put(f"/api/recipes/{recipe['id']}/photo", content=bmp)
    assert response.status_code == 415


def test_truncated_image_is_invalid(client: TestClient, data_dir: Path) -> None:
    recipe = create_recipe(client)
    png = _image("PNG", (400, 400))
    response = client.put(f"/api/recipes/{recipe['id']}/photo", content=png[: len(png) // 2])
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "invalid_photo", "params": {}}
    assert _photos(data_dir) == []


def test_too_many_bytes_are_refused(
    client: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = create_recipe(client)
    big = b"\x89PNG" + b"0" * (recipe_photos.MAX_PHOTO_BYTES + 10)
    response = client.put(f"/api/recipes/{recipe['id']}/photo", content=big)
    assert response.status_code == 413
    assert response.json()["detail"] == {
        "code": "photo_too_large",
        "params": {"max_bytes": 10 * 1024 * 1024, "max_pixels": 40_000_000},
    }

    def chunks() -> object:
        yield b"0" * (6 * 1024 * 1024)
        yield b"0" * (6 * 1024 * 1024)

    # Without a Content-Length (chunked upload) the stream is cut at the limit.
    response = client.put(f"/api/recipes/{recipe['id']}/photo", content=chunks())  # type: ignore[arg-type]
    assert response.status_code == 413
    assert _photos(data_dir) == []


def test_too_many_pixels_are_refused_before_decoding(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = create_recipe(client)
    monkeypatch.setattr(recipe_photos, "MAX_PHOTO_PIXELS", 100)
    response = client.put(f"/api/recipes/{recipe['id']}/photo", content=_image("PNG", (20, 20)))
    assert response.status_code == 413


def test_decompression_bomb_is_too_large() -> None:
    # 10000x10000 PNG of a single colour: tiny file, 100 MP (above Pillow's warning limit).
    bomb = _image("PNG", (10_000, 10_000), mode="L", optimize=True)
    assert len(bomb) < recipe_photos.MAX_PHOTO_BYTES
    with pytest.raises(PhotoError) as error:
        convert_photo(bomb)
    assert error.value.kind is PhotoErrorKind.too_large


def test_photo_of_a_missing_recipe(client: TestClient) -> None:
    assert client.put("/api/recipes/999/photo", content=_image("PNG")).status_code == 404
    assert client.get("/api/recipes/999/photo").status_code == 404
    assert client.delete("/api/recipes/999/photo").status_code == 404


def test_stored_path_outside_the_photos_folder_is_never_served_or_deleted(
    client: TestClient, data_dir: Path
) -> None:
    recipe = create_recipe(client)
    secret = data_dir / "mestolo.db"
    assert secret.exists()
    for bad in ("mestolo.db", "photos/../mestolo.db", "/etc/passwd", "photos/x.png"):
        with Session(get_engine()) as session:
            row = session.get(Recipe, recipe["id"])
            assert row is not None
            row.photo = bad
            session.add(row)
            session.commit()
        assert client.get(f"/api/recipes/{recipe['id']}/photo").status_code == 404
        assert client.delete(f"/api/recipes/{recipe['id']}/photo").status_code == 204
        assert secret.exists()
