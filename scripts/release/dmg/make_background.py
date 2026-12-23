"""Draw the DMG window's background picture (G182): the website's green light behind Cicada, and an arrow to Applications.

    uv run --no-project --with pillow==11.3.0 python scripts/release/dmg/make_background.py

Writes background.png (660x400) and background@2x.png (1320x800) beside this file; both are committed, so a release
build needs neither Pillow nor the network. Rerun after changing the art or the layout in settings.py (the icon
centres must match). Our own art only: the site's near-black, its one green, and its ordered dither (the light behind
the cicada's head on cicada.rorosaga.com, app/sections/dither.ts and assistants-demo.tsx), on the site's 4-point cells.

The names. Finder draws every icon's name itself, and over a picture it always draws it black: a custom background pins
the icon view to the light appearance, in Dark Mode too, and no window setting changes that. So the white names are
drawn here, in the band between each icon and Finder's own name (FINDER_NAME, at the smallest size Finder allows). The
light leaves a gap just around the two. The ground under Finder's names is darker, so its black letters do not show, and
returns to the site's so slowly that on a bright screen the darker ground does not show either.
There is no caption: the arrow and the two names already say it.
"""

from __future__ import annotations

import hashlib
import io
import math
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent

W, H = 660, 400                          # points
APP, FOLDER = (165, 184), (495, 184)     # the icon centres (settings.py)
BG = (10, 10, 11)                        # the site's --bg, #0a0a0b
GREEN = (172, 236, 98)                   # the site's --worm, #acec62
WHITE = (255, 255, 255)

CELL = 4                                 # the site's --px: one dither cell
BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
RADIUS = 136                             # the light; the site's is 112 behind a head two thirds the icon's width
ALPHA = 0.85                             # as on the site

# What each icon has under it, from the icon's centre: half its width, top and bottom (measured on the real window).
NAME_SIZE, NAME_BASELINE = 13, 72
NAMES = {APP: "Cicada", FOLDER: "Applications"}
WHITE_NAME = {APP: (22, 62, 73), FOLDER: (39, 62, 76)}
FINDER_NAME = {APP: (17, 78, 87), FOLDER: (31, 78, 88)}   # at text_size 10 (settings.py)
# The ground under Finder's names, as a share of BG, and how far around it runs back up. Among the light's dots black
# does not show, so Cicada's goes all the way; on the open ground Applications' stops short and takes longer.
GROUND = {APP: (0.0, 14), FOLDER: (0.1, 70)}
# Geist, the site's sans (SIL OFL 1.1), fetched only to redraw the picture.
FONT_URL = "https://cdn.jsdelivr.net/npm/geist@1.9.2/dist/fonts/geist-sans/Geist-Medium.ttf"
FONT_SHA256 = "e9099e006d4934cae4a8c7d14a1ca2ea724ee2f69f9bdd5b2ffe715baf5524fc"


def mix(a, b, t: float):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def box_distance(x: float, y: float, box) -> float:
    half, top, bottom = box
    return math.hypot(max(0.0, abs(x) - half), max(0.0, top - y, y - bottom))


def light_cells():
    """The site's ordered dither of a round light: a cell is lit when the cover there beats its Bayer threshold."""
    n = math.ceil(RADIUS / CELL)
    for j in range(-n, n):
        for i in range(-n, n):
            x, y = (i + 0.5) * CELL, (j + 0.5) * CELL
            d = math.hypot(x, y) / RADIUS
            if d >= 1:
                continue
            cover = 1.15 * (1 - d)                     # the site's straight falloff, let run down to nothing
            gap = min(box_distance(x, y, WHITE_NAME[APP]), box_distance(x, y, FINDER_NAME[APP]))
            cover *= smooth((gap - 1) / 8)             # and leaving the names room to be read
            if cover > (BAYER[(j % 4) * 4 + i % 4] + 0.5) / 16:
                yield APP[0] + i * CELL, APP[1] + j * CELL


def arrow_cells():
    """The site's dotted line, in its 4-point squares, with a head built from the same squares."""
    y = APP[1] - CELL // 2
    tip = 408
    for x in range(312, tip - 2 * CELL, 3 * CELL):
        yield x, y
    for k in range(5):
        yield tip - k * CELL, y - k * CELL
        if k:
            yield tip - k * CELL, y + k * CELL


def shade(px, scale: int) -> None:
    """Darken the ground a little under Finder's names. The few levels are dithered, so the ramp has no steps to see."""
    for centre, box in FINDER_NAME.items():
        low, reach = GROUND[centre]
        for y in range((centre[1] + 5) * scale, min(H, centre[1] + 160) * scale):
            for x in range((centre[0] - 105) * scale, (centre[0] + 105) * scale):
                t = smooth(box_distance((x + 0.5) / scale - centre[0], (y + 0.5) / scale - centre[1], box) / reach)
                threshold = (BAYER[(y % 4) * 4 + x % 4] + 0.5) / 16
                px[x, y] = tuple(int(c * (low + (1 - low) * t) + threshold) for c in BG)


def font_file() -> bytes:
    with urllib.request.urlopen(FONT_URL, timeout=30) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != FONT_SHA256:
        raise SystemExit("the font is not the pinned file")
    return data


def draw(scale: int, font: bytes) -> Image.Image:
    img = Image.new("RGB", (W * scale, H * scale), BG)
    shade(img.load(), scale)
    d = ImageDraw.Draw(img)

    def cell(x: int, y: int, colour) -> None:
        d.rectangle((x * scale, y * scale, (x + CELL) * scale - 1, (y + CELL) * scale - 1), fill=colour)

    for x, y in light_cells():
        cell(x, y, mix(BG, GREEN, ALPHA))
    for x, y in arrow_cells():
        cell(x, y, GREEN)
    face = ImageFont.truetype(io.BytesIO(font), NAME_SIZE * scale)
    for (cx, cy), name in NAMES.items():
        d.text((cx * scale, (cy + NAME_BASELINE) * scale), name, font=face, fill=WHITE, anchor="ms")
    return img


def main() -> None:
    font = font_file()
    draw(1, font).save(HERE / "background.png", optimize=True)
    draw(2, font).save(HERE / "background@2x.png", optimize=True)


if __name__ == "__main__":
    main()
