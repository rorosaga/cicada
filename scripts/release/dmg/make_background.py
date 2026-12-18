"""Draw the DMG window's background picture (G182): the bookworm's room, in the website's pixel style.

    uv run --no-project --with pillow==11.3.0 python scripts/release/dmg/make_background.py

Writes background.png (660x400) and background@2x.png (1320x800) beside this file; both are committed, so a release
build needs no Pillow. Rerun after changing the art or the layout in settings.py (the icon centres must match).

Everything is drawn on a grid of 2-point "art pixels" (330x200), then scaled up without smoothing. Our own art only:
the bookworm is frame 0 of the app's reading sprite. Finder draws the two icon labels itself, white in Dark Mode and
black in Light Mode, so they sit on a wood floor whose tone keeps both readable (about 4:1 either way); the caption is
ours and sits on the dark wall.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SPRITE = HERE.parents[2] / "app/CicadaApp/Sources/CicadaApp/Resources/sprites/bookworm-reading.png"

W, H = 330, 200          # art pixels; one art pixel is 2 points
WALL = (20, 21, 23)      # the site's pane colour
WALL_EDGE = (34, 35, 36)
INK = (245, 245, 246)
DIM = (138, 138, 138)
ACCENT = (10, 132, 255)
FLOOR_TOP = 134          # art y where the floor starts (268 pt): icons stand on it, labels sit on it
FLOOR = (130, 108, 86)   # relative luminance ~0.17: white and black labels both read at about 4:1
FLOOR_DARK = (114, 94, 74)
FLOOR_LIGHT = (146, 123, 99)
SKIRTING = (64, 52, 42)

# 5x9 glyphs (7 above the baseline, 2 below), only the letters the caption uses.
GLYPHS = {
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110", "00000", "00000"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110", "00000", "00000"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001", "00000", "00000"],
    "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000", "00000", "00000"],
    "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111", "00000", "00000"],
    "g": ["00000", "00000", "01111", "10001", "10001", "10001", "01111", "00001", "01110"],
    "i": ["00100", "00000", "01100", "00100", "00100", "00100", "01110", "00000", "00000"],
    "c": ["00000", "00000", "01110", "10000", "10000", "10001", "01110", "00000", "00000"],
    "d": ["00001", "00001", "01101", "10011", "10001", "10001", "01111", "00000", "00000"],
    "n": ["00000", "00000", "10110", "11001", "10001", "10001", "10001", "00000", "00000"],
    "t": ["01000", "01000", "11100", "01000", "01000", "01001", "00110", "00000", "00000"],
    "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110", "00000", "00000"],
    "p": ["00000", "00000", "11110", "10001", "10001", "10001", "11110", "10000", "10000"],
    "l": ["01100", "00100", "00100", "00100", "00100", "00100", "01110", "00000", "00000"],
    "s": ["00000", "00000", "01111", "10000", "01110", "00001", "11110", "00000", "00000"],
    " ": ["000"] * 9,
}
CAPTION = "Drag Cicada into Applications"


def text_width(s: str) -> int:
    return sum(len(GLYPHS[ch][0]) + 1 for ch in s) - 1


def draw_text(d: ImageDraw.ImageDraw, s: str, x: int, y: int, colour) -> None:
    for ch in s:
        rows = GLYPHS[ch]
        for j, row in enumerate(rows):
            for i, bit in enumerate(row):
                if bit == "1":
                    d.point((x + i, y + j), fill=colour)
        x += len(rows[0]) + 1


def draw_arrow(d: ImageDraw.ImageDraw, x0: int, x1: int, cy: int) -> None:
    """A trail of 3x3 squares, fainter to the left, ending in a chevron: the site's pixel bars, pointing right."""
    head = 9
    squares = list(range(x0, x1 - head, 5))
    for k, x in enumerate(squares):
        t = (k + 1) / len(squares)
        colour = tuple(round(WALL[c] + (ACCENT[c] - WALL[c]) * (0.35 + 0.65 * t)) for c in range(3))
        d.rectangle((x, cy - 1, x + 2, cy + 1), fill=colour)
    tip = x1
    for k in range(head):
        x = tip - k
        d.rectangle((x - 2, cy - k - 1, x, cy - k + 1), fill=ACCENT)
        d.rectangle((x - 2, cy + k - 1, x, cy + k + 1), fill=ACCENT)


def draw_floor(d: ImageDraw.ImageDraw) -> None:
    d.rectangle((0, FLOOR_TOP, W - 1, H - 1), fill=FLOOR)
    d.rectangle((0, FLOOR_TOP - 3, W - 1, FLOOR_TOP - 1), fill=SKIRTING)   # skirting board
    d.line((0, FLOOR_TOP - 4, W - 1, FLOOR_TOP - 4), fill=WALL_EDGE)
    # Planks: horizontal seams every 11 rows, staggered end joints, a highlight under each seam. The rows the
    # labels sit on (about y 136-146) carry no seam, so nothing crosses the text.
    seams = list(range(FLOOR_TOP + 15, H, 11))
    for y in seams:
        d.line((0, y, W - 1, y), fill=FLOOR_DARK)
        d.line((0, y + 1, W - 1, y + 1), fill=FLOOR_LIGHT)
    for n, top in enumerate(seams):
        bottom = seams[n + 1] - 1 if n + 1 < len(seams) else H - 1
        for x in range((n * 47 + 20) % 90, W, 90):
            d.line((x, top + 2, x, bottom), fill=FLOOR_DARK)


def draw() -> Image.Image:
    img = Image.new("RGB", (W, H), WALL)
    d = ImageDraw.Draw(img)
    draw_floor(d)

    tw = text_width(CAPTION)
    draw_text(d, CAPTION, (W - tw) // 2, 24, INK)

    # Icons are centred at (165, 196) and (495, 196) pt (settings.py): the arrow runs between them on the wall.
    draw_arrow(d, 132, 200, 98)

    sheet = Image.open(SPRITE).convert("RGBA")
    worm = sheet.crop((0, 0, 64, 48))
    img = img.convert("RGBA")
    img.alpha_composite(worm, ((W - 64) // 2, FLOOR_TOP + 2))   # clear of a Finder path bar, if shown
    return img.convert("RGB")


def main() -> None:
    art = draw()
    art.resize((W * 2, H * 2), Image.NEAREST).save(HERE / "background.png", optimize=True)
    art.resize((W * 4, H * 4), Image.NEAREST).save(HERE / "background@2x.png", optimize=True)
    # Contrast of each label colour on the floor, for the record.
    def lum(c):
        def ch(v):
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (ch(v) for v in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    floor = lum(FLOOR)
    print(f"floor luminance {floor:.3f}: white {1.05 / (floor + 0.05):.1f}:1, black {(floor + 0.05) / 0.05:.1f}:1")


if __name__ == "__main__":
    main()
