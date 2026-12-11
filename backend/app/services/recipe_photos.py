"""Recipe photos (T10): conversion to WebP and files in the data folder.

- The upload is checked by **content** (Pillow), never by the client's
  ``Content-Type``: JPEG (also MPO, the multi-picture JPEG of many phones), PNG,
  WebP or GIF (first frame). At most ``MAX_PHOTO_BYTES`` bytes and
  ``MAX_PHOTO_PIXELS`` pixels (decompression bombs are refused before decoding).
- The image is rotated as its EXIF orientation says, shrunk so that the longest
  side is at most ``MAX_PHOTO_SIDE`` pixels (never enlarged) and saved as WebP
  **without metadata** (no EXIF, so no GPS position, no XMP).
- Files live in ``$MESTOLO_DATA_DIR/photos/`` with a name chosen by the server
  (``recipe-<id>-<random>.webp``); ``recipe.photo`` stores the path relative to
  the data folder. No path ever comes from the client, and a stored path is
  used only if it resolves inside the photos folder.
"""

from __future__ import annotations

import io
import logging
import os
import secrets
import warnings
from enum import StrEnum
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings
from app.models.recipes import Recipe

logger = logging.getLogger(__name__)

PHOTOS_DIRNAME = "photos"
MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 40_000_000
MAX_PHOTO_SIDE = 1600
WEBP_QUALITY = 82
#: Pillow format names accepted (``MPO`` is a JPEG with extra pictures).
ALLOWED_FORMATS = frozenset({"JPEG", "MPO", "PNG", "WEBP", "GIF"})
#: The same, as shown to the client in ``unsupported_photo_type``.
ALLOWED_TYPES_PARAM = "jpeg,png,webp,gif"
PHOTO_MEDIA_TYPE = "image/webp"


class PhotoErrorKind(StrEnum):
    too_large = "photo_too_large"
    unsupported = "unsupported_photo_type"
    invalid = "invalid_photo"


class PhotoError(Exception):
    """The upload cannot become a photo (``kind`` is the API error code)."""

    def __init__(self, kind: PhotoErrorKind) -> None:
        super().__init__(kind.value)
        self.kind = kind


def photos_dir() -> Path:
    """The photos folder inside the data folder (not created here)."""
    return get_settings().data_dir / PHOTOS_DIRNAME


def convert_photo(data: bytes) -> bytes:
    """Check an uploaded image and return it as a WebP without metadata.

    Raises ``PhotoError`` (``too_large``, ``unsupported`` or ``invalid``).
    """
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoError(PhotoErrorKind.too_large)
    if not data:
        raise PhotoError(PhotoErrorKind.unsupported)
    with warnings.catch_warnings():
        # Pillow only warns between its own limit and twice it: make it an error.
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            image = Image.open(io.BytesIO(data))
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise PhotoError(PhotoErrorKind.too_large) from None
        except UnidentifiedImageError:
            raise PhotoError(PhotoErrorKind.unsupported) from None
        except (OSError, ValueError, SyntaxError):
            raise PhotoError(PhotoErrorKind.invalid) from None
    with image:
        if image.format not in ALLOWED_FORMATS:
            raise PhotoError(PhotoErrorKind.unsupported)
        width, height = image.size
        if width * height > MAX_PHOTO_PIXELS:
            raise PhotoError(PhotoErrorKind.too_large)
        try:
            image.seek(0)
            image.load()
            upright = ImageOps.exif_transpose(image)
        except (OSError, ValueError, SyntaxError, EOFError):
            raise PhotoError(PhotoErrorKind.invalid) from None
        has_alpha = upright.mode in {"RGBA", "LA", "PA"} or (
            upright.mode == "P" and "transparency" in upright.info
        )
        clean = upright.convert("RGBA" if has_alpha else "RGB")
        clean.thumbnail((MAX_PHOTO_SIDE, MAX_PHOTO_SIDE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        # A fresh image (convert) carries no EXIF/XMP; pass empty ones explicitly anyway.
        clean.save(out, format="WEBP", quality=WEBP_QUALITY, method=4, exif=b"", xmp=b"")
        return out.getvalue()


def _resolve_inside(relative: str) -> Path | None:
    """The absolute path of a stored photo, only if it lies inside the photos folder."""
    base = photos_dir().resolve()
    candidate = (get_settings().data_dir / relative).resolve()
    if candidate.parent != base or candidate.suffix != ".webp":
        return None
    return candidate


def photo_path(recipe: Recipe) -> Path | None:
    """The file of the recipe's photo, if it has one and the file exists."""
    if not recipe.photo:
        return None
    path = _resolve_inside(recipe.photo)
    if path is None or not path.is_file():
        return None
    return path


def photo_version(recipe: Recipe) -> str | None:
    """The random part of the photo file name (changes with every new photo)."""
    if not recipe.photo:
        return None
    return Path(recipe.photo).stem.rsplit("-", 1)[-1]


def write_photo_file(recipe_id: int, webp: bytes) -> str:
    """Write a converted photo atomically; return its path relative to the data folder."""
    folder = photos_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"recipe-{recipe_id}-{secrets.token_hex(8)}.webp"
    target = folder / name
    temporary = folder / f".{name}.tmp"
    temporary.write_bytes(webp)
    os.replace(temporary, target)
    return f"{PHOTOS_DIRNAME}/{name}"


def remove_photo_file(relative: str | None) -> None:
    """Delete a stored photo file (missing files and foreign paths are ignored)."""
    if not relative:
        return
    path = _resolve_inside(relative)
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("could not delete the photo file %s", path)
