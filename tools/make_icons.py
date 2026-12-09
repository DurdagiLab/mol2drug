#!/usr/bin/env python3
"""Generate the app icon and splash artwork.

Kept as a script rather than binary-only assets so the marks stay reproducible and can be adjusted
without a design tool. Run from the repository root:

    python tools/make_icons.py

Geometry: a benzene ring drawn the way the app itself draws structures — a hexagon with an inner
aromatic circle — on the app's own dark surface colour. Nothing is rotated or beveled; the mark has
to stay legible at 29 pt (Settings) and in the monochrome Android treatment.

Platform rules honoured here:
  * iOS icon: 1024x1024, fully opaque, square. The system applies the rounded mask, so baking in
    corners produces a double-rounded icon.
  * Android adaptive icon: foreground art on transparency, with the outer 1/3 treated as a safe
    margin because the launcher may mask it to a circle, squircle or rounded square.
  * Monochrome (themed icons, Android 13+): the same art flattened to white on transparency.
"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(__file__), "..", "frontend", "assets")

BG = (11, 16, 27)        # theme surface.base (dark)
ACCENT = (56, 189, 248)  # theme accent
INK = (241, 245, 249)    # theme content.primary

SIZE = 1024


def _hexagon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    # Flat-top hexagon: how a six-membered ring is conventionally drawn in chemistry.
    return [
        (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        for a in range(0, 360, 60)
    ]


def draw_mark(size: int, fg: tuple[int, int, int], accent: tuple[int, int, int],
              scale: float, bg: tuple[int, int, int] | None) -> Image.Image:
    """`scale` is the ring radius as a fraction of the canvas, so every target can set its own
    safe margin without redrawing the geometry."""
    img = Image.new("RGBA", (size, size), (*bg, 255) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    r = size * scale
    stroke = max(2, int(size * 0.035))

    pts = _hexagon(c, c, r)
    d.line([*pts, pts[0]], fill=(*fg, 255), width=stroke, joint="curve")
    # Inner circle = aromaticity, the same cue the depictions use.
    inset = r * 0.46
    d.ellipse([c - inset, c - inset, c + inset, c + inset], outline=(*accent, 255), width=stroke)
    # Vertices, so the mark still reads as a structure when it is 29 pt tall.
    dot = stroke * 0.95
    for (x, y) in pts:
        d.ellipse([x - dot, y - dot, x + dot, y + dot], fill=(*accent, 255))
    return img


def save(img: Image.Image, name: str, opaque: bool = False) -> None:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.normpath(os.path.join(OUT, name))
    (img.convert("RGB") if opaque else img).save(path)
    print("wrote", path, img.size, "opaque" if opaque else "alpha")


def main() -> None:
    # iOS / general: opaque, art at 0.30 of the canvas so it sits comfortably inside the mask.
    save(draw_mark(SIZE, INK, ACCENT, 0.30, BG), "icon.png", opaque=True)
    # Android adaptive foreground: smaller, because the launcher crops up to a third of each edge.
    save(draw_mark(SIZE, INK, ACCENT, 0.22, None), "android-icon-foreground.png")
    save(Image.new("RGBA", (SIZE, SIZE), (*BG, 255)), "android-icon-background.png")
    save(draw_mark(SIZE, (255, 255, 255), (255, 255, 255), 0.22, None), "android-icon-monochrome.png")
    # Splash: the same mark on transparency; the background colour comes from app.json.
    save(draw_mark(SIZE, INK, ACCENT, 0.26, None), "splash-icon.png")
    save(draw_mark(96, INK, ACCENT, 0.30, BG), "favicon.png", opaque=True)


if __name__ == "__main__":
    main()
