#!/usr/bin/env python3
"""Draw the app icons of the web manifest (T60): ``frontend/public/icons/*.png``.

Run once from ``backend/`` with its virtual environment (Pillow is already a dependency):
``uv run python ../scripts/make_icons.py``. The PNG files are committed; run it again only
to change the drawing. A ladle on the terracotta of the theme (``--primary`` in
``frontend/src/index.css``); the "maskable" icon keeps the drawing inside the safe zone
(the central 80%) because Android crops it to a circle or a squircle.
"""

from __future__ import annotations

import colorsys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "icons"


def hsl(hue: float, saturation: float, lightness: float) -> tuple[int, int, int]:
    red, green, blue = colorsys.hls_to_rgb(hue / 360, lightness / 100, saturation / 100)
    return round(red * 255), round(green * 255), round(blue * 255)


PRIMARY = hsl(16, 75, 42)  # --primary
WHITE = (255, 255, 255)


def draw(size: int, *, maskable: bool) -> Image.Image:
    """The icon at ``size`` px; ``maskable`` fills the square and shrinks the drawing."""
    scale = 4  # draw large, then downsample: smooth edges without anti-aliasing support
    big = size * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    if maskable:
        pen.rectangle((0, 0, big, big), fill=PRIMARY)
    else:
        pen.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.22, fill=PRIMARY)
    # The drawing lives in a box: the whole icon, or its safe zone when maskable.
    box = big * (0.62 if maskable else 0.74)
    left = (big - box) / 2
    top = (big - box) / 2

    def at(x: float, y: float) -> tuple[float, float]:
        return left + x * box, top + y * box

    # Handle: a thick line from the top right to the bowl.
    width = round(box * 0.09)
    pen.line((*at(0.86, 0.06), *at(0.46, 0.56)), fill=WHITE, width=width)
    pen.ellipse((*at(0.80, 0.0), *at(0.92, 0.12)), fill=WHITE)
    # Bowl: the lower half of a circle with a flat rim.
    bowl = (*at(0.06, 0.30), *at(0.66, 0.90))
    pen.pieslice(bowl, start=0, end=180, fill=WHITE)
    rim = round(box * 0.05)
    x0, y0 = at(0.04, 0.60)
    x1, _ = at(0.68, 0.60)
    pen.rounded_rectangle((x0, y0 - rim, x1, y0 + rim), radius=rim, fill=WHITE)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        draw(size, maskable=False).save(OUT / f"icon-{size}.png", optimize=True)
    draw(512, maskable=True).save(OUT / "icon-maskable-512.png", optimize=True)
    print(f"icons written to {OUT}")


if __name__ == "__main__":
    main()
