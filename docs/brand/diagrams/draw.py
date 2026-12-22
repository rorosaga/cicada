# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools[woff]==4.60.1", "pillow==12.0.0"]
# ///
"""Draws the README's top picture and the diagrams of how Cicada works.

    uv run docs/brand/diagrams/draw.py                 # the README's files, beside this script
    uv run docs/brand/diagrams/draw.py --site DIR      # the website's files (dark), into DIR

One drawing, several files: wide and narrow (a phone), light and dark. Words are drawn as outlines, so a picture looks
the same wherever it is shown and loads nothing. Everything sits on a transparent sheet. The words in a drawing are
made up. What the drawings claim is in docs/architecture: when that changes, change it here and draw again.
"""
import argparse
import functools
import math
from pathlib import Path

from fontTools.misc.transform import Transform
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SPRITES = HERE.parents[2] / "app/CicadaApp/Sources/CicadaApp/Resources/sprites"

THEMES = {
    "dark": dict(ink="#ecebe6", dim="#b4b3ad", mute="#8d8c86", line="#4a4a52", edge="#3a3a42", card="#16181c",
                 green="#acec62", word="#acec62", wash="#2c3b1c", head="#090707"),
    "light": dict(ink="#1f2328", dim="#4d5560", mute="#69717b", line="#a9b0b8", edge="#c3c9d0", card="#f7f8fa",
                  green="#7fc43a", word="#3d7a0c", wash="#dcf3c2", head="#090707"),
}

# ---------------------------------------------------------------- pixel art: one letter, one colour

HEAD = """
........oooooo....
.......oggggggo...
......oggggggggo..
..ooooggggoooooo..
.oggggoggogggggo..
oggggggoogggggggo.
ogggoggoogggogggo.
oggooogooggoooggoo
ogggoggoogggogggoo
.oggggoggogggggo..
..oooo.oggooooo...
........oggggo....
.........ogggo....
.........oggggo...
..........oggggo..
...........oooo...
""".split()

LETTERS = {
    "C": ".####### ######## ##...... ##...... ##...... ##...... ##...... ##...... ######## .#######".split(),
    "I": ["##"] * 10,
    "A": ".######. ######## ##....## ##....## ######## ######## ##....## ##....## ##....## ##....##".split(),
    "D": "#######. ######## ##....## ##....## ##....## ##....## ##....## ##....## ######## #######.".split(),
}
WORDMARK = ["..".join(LETTERS[c][y] for c in "CICADA") for y in range(10)]


def box(w, h, inside=lambda x, y: "."):
    """A frame with its corners missing, and something in it."""
    def cell(x, y):
        ex, ey = x in (0, w - 1), y in (0, h - 1)
        return "." if ex and ey else "o" if ex or ey else inside(x, y)
    return ["".join(cell(x, y) for x in range(w)) for y in range(h)]


def lines(rows, green=()):
    """Lines of writing: {row: length}."""
    return lambda x, y: ("g" if y in green else "d") if y in rows and 2 < x < 3 + rows[y] else "."


TALK = box(22, 12, lines({3: 14, 5: 16, 7: 9}, green=(3,)))[:11] + [".oooo.ooooooooooooooo.", "....ooo...............", "....o................."]
PAGE = box(15, 19, lines({4: 9, 7: 9, 10: 9, 13: 5}))
PAGE_G = box(15, 19, lines({4: 9, 7: 9, 10: 9, 13: 5}, green=(7,)))
MARK = ["ooooooooooo", *["o.........o"] * 9, "o....o....o", "o...o.o...o", "o..o...o..o", "o.o.....o.o", "oo.......oo"]
MIC = ["....ooo....", "...o...o...", "...o...o...", "...o...o...", "...o...o...", "o..o...o..o", "o...ooo...o", ".o.......o.",
       "..ooooooo..", ".....o.....", ".....o.....", "...ooooo..."]
ARROW_R = ["o....", ".o...", "..o..", "...o.", "..o..", ".o...", "o...."]
ARROW_D = ["o.....o", ".o...o.", "..o.o..", "...o..."]
ASKS = [".ooooo.", "oo...oo", ".....oo", "...ooo.", "...oo..", ".......", "...oo.."]


def runs(rows, wanted):
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x] != wanted:
                x += 1
                continue
            w = 1
            while x + w < len(row) and row[x + w] == wanted:
                w += 1
            yield x, y, w
            x += w


@functools.cache
def worm():
    """The bookworm asleep, one frame of the app's own sprite sheet: its size and {colour: rows}, cropped to what is drawn."""
    im = Image.open(SPRITES / "bookworm-sleeping.png").convert("RGBA").crop((5 * 64, 2 * 48, 6 * 64, 3 * 48))
    im = im.crop(im.getbbox())
    colours = {c[:3] for _, c in im.getcolors(4096) if c[3]}
    px = im.load()
    return im.size, {"#%02x%02x%02x" % c: ["".join("#" if px[x, y][3] and px[x, y][:3] == c else "." for x in range(im.width))
                                          for y in range(im.height)] for c in sorted(colours)}


BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]


def dithered(radius, cell, cover, squash=1.0):
    """An ordered dither of a round light: the cells (column, row) lit. The website's own (app/sections/dither.ts)."""
    cols, rows = math.ceil(radius / cell), math.ceil(radius / squash / cell)
    for j in range(-rows, rows):
        for i in range(-cols, cols):
            d = math.hypot((i + .5) * cell, (j + .5) * cell * squash) / radius
            if d < 1 and cover(d) > (BAYER[(j % 4) * 4 + i % 4] + .5) / 16:
                yield i, j


# ---------------------------------------------------------------- the sheet

FONTS = {"pixel": "GeistPixel-Square", "sans": "Geist-Medium", "mono": "GeistMono-Regular"}


@functools.cache
def font(name):
    f = TTFont(HERE / "fonts" / f"{FONTS[name]}.woff2")
    return f, f.getBestCmap(), f.getGlyphSet(), f["head"].unitsPerEm


def measure(text, size, face="sans"):
    f, cmap, _, em = font(face)
    return sum(f["hmtx"][cmap[ord(c)]][0] for c in text) * size / em


class Sheet:
    def __init__(self, w, h, theme):
        self.w, self.h, self.t, self.out, self.defs = w, h, THEMES[theme], [], {}

    def path(self, d, fill, extra=""):
        self.out.append(f'<path fill="{self.t.get(fill, fill)}" d="{d}"{extra}/>')

    def rects(self, cells, fill, extra=""):
        self.path("".join(f"M{x:g} {y:g}h{w:g}v{h:g}h{-w:g}z" for x, y, w, h in cells), fill, extra)

    def art(self, rows, x, y, c=2, **colours):
        colours = {"o": "dim", "d": "mute", "g": "green"} | colours
        for k, colour in colours.items():
            cells = [(x + a * c, y + b * c, w * c, c) for a, b, w in runs(rows, k)]
            if cells:
                self.rects(cells, colour)

    def text(self, x, y, text, size=15, fill="dim", face="sans", anchor="start"):
        f, cmap, glyphs, em = font(face)
        wide = measure(text, size, face)
        x -= {"start": 0, "middle": wide / 2, "end": wide}[anchor]
        at, uses = 0, []
        for c in text:
            name = cmap[ord(c)]
            key = f"{face[0]}{ord(c)}"
            if key not in self.defs:
                pen = SVGPathPen(glyphs, ntos=lambda v: str(round(v)))
                glyphs[name].draw(TransformPen(pen, Transform(1, 0, 0, -1, 0, 0)))
                self.defs[key] = pen.getCommands()
            if self.defs[key]:
                uses.append(f'<use href="#{key}" x="{at}"/>' if at else f'<use href="#{key}"/>')
            at += f["hmtx"][name][0]
        self.out.append(f'<g fill="{self.t.get(fill, fill)}" transform="translate({x:.1f} {y:g}) scale({size / em:g})">{"".join(uses)}</g>')
        return wide

    def words(self, x, y, text, size=15, fill="dim", lead=1.4, anchor="start", face="sans"):
        for k, line in enumerate(text.split("\n")):
            self.text(x, y + k * size * lead, line, size, fill, face, anchor)

    def card(self, x, y, w, h, fill="card", edge="edge"):
        """A box with square-cut corners, the way the pixel drawings end."""
        e = 2
        self.rects([(x + e, y + e, w - 2 * e, h - 2 * e)], fill)
        self.rects([(x + e, y, w - 2 * e, e), (x + e, y + h - e, w - 2 * e, e), (x, y + e, e, h - 2 * e), (x + w - e, y + e, e, h - 2 * e)], edge)

    def chip(self, x, y, text, size=14, colour="ink", face="sans", edge="edge", pad=9, anchor="start", struck=False):
        w = round(measure(text, size, face) + 2 * pad)
        x = round(x - {"start": 0, "middle": w / 2, "end": w}[anchor])
        h = round(size * 1.9)
        self.card(x, y, w, h, edge=edge)
        self.text(x + pad, y + h / 2 + size * .35, text, size, colour, face)
        if struck:
            self.rects([(x + pad - 3, y + h // 2, w - 2 * pad + 6, 2)], colour)
        return w

    def dots(self, *pts, fill="mute", arrow=None, step=8):
        """A dotted line, 2px squares, along straight parts. `arrow` puts a head on its end."""
        cells = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            n = max(1, round(math.hypot(bx - ax, by - ay) / step))
            cells += [(ax + (bx - ax) * k / n - 1, ay + (by - ay) * k / n - 1, 2, 2) for k in range(n + 1)]
        self.rects(sorted({(round(x), round(y), w, h) for x, y, w, h in cells}), fill)
        if arrow:
            x, y = pts[-1]
            rows = {"r": ARROW_R, "l": [r[::-1] for r in ARROW_R], "d": ARROW_D, "u": ARROW_D[::-1]}[arrow]
            w, h = len(rows[0]) * 2, len(rows) * 2
            ox, oy = {"r": (x - 2, y - h / 2), "l": (x - w + 2, y - h / 2), "d": (x - w / 2, y - 2), "u": (x - w / 2, y - h + 2)}[arrow]
            self.art(rows, ox, oy, 2, o=fill)

    def worm(self, cx, cy, c=2, glow=0):
        if glow:
            self.rects([(cx + i * 4, cy + j * 4, 4, 4) for i, j in dithered(glow, 4, lambda d: .62 * (1 - d) ** 1.1, 1.35)], "green", ' opacity=".55"')
        (w, h), layers = worm()
        x, y = round(cx - w * c / 2), round(cy - h * c / 2)
        for colour, rows in layers.items():
            self.rects([(x + a * c, y + b * c, n * c, c) for a, b, n in runs(rows, "#")], colour)

    def svg(self):
        defs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.defs.items() if d)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'
                f'<defs>{defs}</defs>{"".join(self.out)}</svg>\n')


# ---------------------------------------------------------------- the drawings
# They follow one sentence, "The launch moved to March", and green is always that sentence or what became of it.

def linked(s, cx, cy):
    """Three pages that link to each other."""
    s.dots((cx - 34, cy + 8), (cx - 8, cy - 22)), s.dots((cx + 8, cy - 22), (cx + 34, cy + 8)), s.dots((cx - 26, cy + 18), (cx + 26, cy + 18))
    for x, y, art in ((-49, 0, PAGE), (-15, -52, PAGE_G), (19, 0, PAGE)):
        s.rects([(cx + x + 2, cy + y + 2, 26, 34)], "card")
        s.art(art, cx + x, cy + y, 2)


def talk(s, cx, cy, flip=False, c=3):
    rows = [r[::-1] for r in TALK] if flip else TALK
    s.art(rows, cx - 11 * c, cy - 7 * c, c)


STATIONS = [
    ("Awake", "What you say and save\nis written down as it is.\nNo model runs.", "What you say and save is\nwritten down as it is.\nNo model runs."),
    ("Sleep", "An engine you choose\nreads it and sorts it\ninto pages.", "An engine you choose reads\nit and sorts it into pages."),
    ("Memory", "Markdown files in a\nfolder you own, linked,\nwith their sources.", "Markdown files in a folder\nyou own, linked, with\ntheir sources."),
    ("Your assistants", "The ones you connect\ncan read it, and add\nto it, if you allow it.", "The ones you connect can\nread it, and add to it,\nif you allow it."),
]


def loop(s, wide):
    def picture(k, x, y):
        if k == 0:
            talk(s, x, y)
        elif k == 1:
            s.worm(x, y, 2 if wide else 1.5, glow=76 if wide else 62)
        elif k == 2:
            linked(s, x, y + 7)
        else:
            talk(s, x - 14, y - 12, c=2)
            talk(s, x + 14, y + 18, flip=True, c=2)

    if wide:
        xs, y = [104, 328, 552, 776], 74
        for k, (name, text, _) in enumerate(STATIONS):
            picture(k, xs[k], y)
            s.text(xs[k], 172, name, 24, "ink", "pixel", "middle")
            s.words(xs[k], 200, text, 15, anchor="middle")
        for k, x in enumerate(xs[:3]):
            a, b = x + (56, 88, 66)[k], xs[k + 1] - (90, 66, 58)[k]
            s.dots((a, y), (b, y), arrow="r")
            if k == 2:
                s.dots((a, y), (a + 1, y), arrow="l")   # they add to it too
        s.dots((776, 262), (776, 290), (104, 290), (104, 264), arrow="u")
        label = "the next conversation comes in the same way"
        s.text(440, 316, label, 14, "mute", anchor="middle")
    else:
        for k, (name, _, text) in enumerate(STATIONS):
            y = 58 + k * 134
            picture(k, 66, y)
            s.text(142, y - 14, name, 23, "ink", "pixel")
            s.words(142, y + 12, text, 16.5, lead=1.3)
            if k < 3:
                s.dots((66, y + 56 if k != 1 else y + 48), (66, y + 74), arrow="d")
        s.dots((372, 460), (394, 460), (394, 58), (372, 58), arrow="l")   # the next conversation comes in the same way


STAGES = [
    ("Extract", "It picks out who and\nwhat, and the facts\nabout them.", "Picks out who and what,\nand the facts about them."),
    ("Resolve", "\u201cThe launch\u201d is the\npage you already\nhave, not a new one.", "\u201cThe launch\u201d is the page you\nhave, not a new one."),
    ("Settle", "New replaces old.\nThe old is kept as\nthe past.", "New replaces old. The old is\nkept as the past."),
    ("Patterns", "A habit seen more\nthan once gets a\npage of its own.", "A habit seen more than once\ngets a page of its own."),
    ("Questions", "What it can\u2019t tell,\nit asks you. Then it\nsaves its work in git.", "What it can\u2019t tell, it asks you.\nThen it saves its work in git."),
]


def stage(s, k, cx, cy):
    """The small picture of one stage, about 130 by 92, centred."""
    if k == 0:
        s.chip(cx - 8, cy - 46, "the launch", anchor="middle")
        s.chip(cx + 24, cy - 14, "March", colour="word", anchor="middle")
        s.chip(cx - 14, cy + 18, "the printer", anchor="middle")
    elif k == 1:
        s.chip(cx, cy - 46, "the launch", anchor="middle")
        s.dots((cx, cy - 12), (cx, cy + 6), arrow="d", step=6)
        s.chip(cx, cy + 18, "launch.md", 13, face="mono", anchor="middle")
    elif k == 2:
        s.chip(cx, cy - 46, "February", colour="mute", anchor="middle", struck=True)
        s.dots((cx, cy - 12), (cx, cy + 6), arrow="d", step=6)
        s.chip(cx, cy + 18, "March", colour="word", anchor="middle")
    elif k == 3:
        for x in (-50, -15, 20):
            s.art(PAGE_G, cx + x, cy - 46, 2)
        s.dots((cx, cy - 4), (cx, cy + 6), arrow="d", step=5)
        s.chip(cx, cy + 18, "a skill page", anchor="middle")
    else:
        s.card(cx - 26, cy - 46, 52, 44)
        s.art(ASKS, cx - 10, cy - 38, 3, o="green")
        s.chip(cx, cy + 18, "git commit", 13, face="mono", anchor="middle")


def sleep(s, wide):
    if wide:
        s.worm(88, 66, 2, glow=88)
        s.text(196, 60, "While you sleep, or when you ask", 24, "ink", "pixel")
        s.text(196, 88, "The day\u2019s words go through five stages.", 16)
        for k, (name, text, _) in enumerate(STAGES):
            x = 88 + k * 176
            stage(s, k, x, 200)
            if k < 4:
                s.dots((x + 72, 200), (x + 106, 200), arrow="r")
            s.text(x, 284, f"{k + 1} {name}", 20, "ink", "pixel", "middle")
            s.words(x, 310, text, 14.5, anchor="middle")
    else:
        s.worm(66, 58, 1.5, glow=66)
        s.text(142, 38, "While you sleep,", 22, "ink", "pixel")
        s.text(142, 63, "or when you ask", 22, "ink", "pixel")
        s.words(142, 86, "The day\u2019s words go\nthrough five stages.", 15.5, lead=1.25)
        for k, (name, _, text) in enumerate(STAGES):
            y = 172 + k * 124
            stage(s, k, 66, y)
            s.text(142, y - 14, f"{k + 1} {name}", 21, "ink", "pixel")
            s.words(142, y + 12, text, 16.5, lead=1.3)


def words(s, wide):
    """A fact on a page points at the words it came from."""
    def fact(x, y, w):
        s.card(x, y, w, 116)
        s.text(x + 18, y + 28, "launch.md", 14.5, "mute", "mono")
        at = x + 18 + s.text(x + 18, y + 62, "The launch is in ", 17, "ink")
        s.text(at + s.text(at, y + 62, "March", 17, "word"), y + 62, ".", 17, "ink")
        s.text(x + 18, y + 90, "The printer needs two more weeks.", 16, "dim")

    def said(x, y, w):
        s.card(x, y, w, 116)
        s.text(x + 18, y + 28, "ep_2026-12-18_001.md", 14.5, "mute", "mono")
        first = "The launch moved to "
        full = measure(first + "March", 17)
        s.rects([(round(x + 14), y + 44, round(full + 6), 27)], "wash")
        s.rects([(round(x + 14), y + 71, round(full + 6), 2)], "word")
        at = x + 18 + s.text(x + 18, y + 63, first, 17, "ink")
        s.text(at, y + 63, "March", 17, "word")
        s.text(x + 18 + full + 2, y + 63, ",", 17, "dim")
        s.text(x + 18, y + 96, "the printer needs two more weeks.", 16, "dim")

    if wide:
        s.text(0, 20, "What a page says", 20, "ink", "pixel"), s.text(544, 20, "What you said", 20, "ink", "pixel")
        fact(0, 36, 336), said(544, 36, 336)
        s.dots((354, 94), (526, 94), arrow="r", fill="word")
        s.text(440, 78, "points at", 15, "dim", anchor="middle")
        s.text(440, 122, "said by you", 15, "dim", anchor="middle"), s.text(440, 143, "18 December", 15, "dim", anchor="middle")
    else:
        s.text(0, 20, "What a page says", 20, "ink", "pixel")
        fact(0, 36, 400)
        s.dots((30, 166), (30, 222), arrow="d", fill="word")
        s.text(54, 190, "points at the words", 16), s.text(54, 212, "said by you, 18 December", 16)
        s.text(0, 262, "What you said", 20, "ink", "pixel")
        said(0, 278, 400)


def awake(s, wide):
    rows = [(TALK, 2, "A conversation", "saved as it happens"), (MARK, 2, "A link you save", "from your browser"),
            (PAGE, 2, "A note", "read from your Mac"), (MIC, 2.5, "A meeting", "from its transcript")]
    for k, (art, c, name, how) in enumerate(rows):
        y = 30 + k * 58
        s.art(art, 40 - len(art[0]) * c / 2, y - len(art) * c / 2, c)
        s.text(88, y - 2, name, 17, "ink"), s.text(88, y + 18, how, 15.5, "mute")
        s.dots((250, y), (330, y))
    s.dots((330, 30), (330, 262), arrow="d")
    s.card(0, 276, 400, 112)
    s.text(18, 304, "ep_2026-12-18_001.md", 14.5, "mute", "mono")
    at = 18 + s.text(18, 338, "The launch moved to ", 17, "ink")
    at += s.text(at, 338, "March", 17, "word")
    s.text(at, 338, ",", 17, "dim")
    s.text(18, 366, "the printer needs two more weeks.", 16)
    s.text(0, 416, "One file each: the same words, with a date.", 15.5, "mute")
    s.text(0, 436, "No model has read them yet.", 15.5, "mute")


def pages(s, wide):
    """The graph: pages, typed links, and a name said once that has no page yet."""
    nodes = {"launch": (200, 160), "printer": (74, 62), "studio": (326, 62), "posters": (84, 272), "fair": (316, 272)}
    says = [("printer", "depends on"), ("studio", "takes place in"), ("posters", "requires"), ("fair", "part of")]
    for to, why in says:
        (ax, ay), (bx, by) = nodes["launch"], nodes[to]
        up = by < ay
        s.dots((ax + (bx - ax) * .27, ay + (by - ay) * (.42 if up else .42)), (ax + (bx - ax) * .62, ay + (by - ay) * (.66 if up else .74)))
        side = -1 if bx < ax else 1
        s.text(ax + (bx - ax) * .5 + side * 8, ay + (by - ay) * .5 + (12 if up else -2), why, 15, "mute", anchor="end" if side < 0 else "start")
    for key, name in (("printer", "The printer"), ("studio", "The studio"), ("posters", "Posters"), ("fair", "The fair")):
        x, y = nodes[key]
        s.art(PAGE, x - 15, y - 38, 2)
        s.text(x, y + 20, name, 16.5, "ink", anchor="middle")
    s.rects([(200 + i * 4, 140 + j * 4, 4, 4) for i, j in dithered(64, 4, lambda d: .55 * (1 - d)) if j < 8], "green", ' opacity=".5"')
    s.rects([(180, 116, 41, 53)], "card")
    s.art(PAGE_G, 177, 114, 3)
    s.chip(200, 176, "The launch", 15, anchor="middle")
    s.dots((0, 326), (400, 326), fill="line")
    s.dots((14, 344), (46, 344), (46, 384), (14, 384), (14, 344), fill="mute", step=6)
    s.text(66, 360, "A caf\u00e9 you named once", 16, "dim"), s.text(66, 381, "has no page yet. It waits to come up again.", 15.5, "mute")


def agents(s, wide):
    """One assistant reads what another was told; one adds, and signs it."""
    def bubble(y, text, mine):
        w = round(measure(text, 15) + 26)
        x = 400 - w if mine else 0
        s.card(x, y, w, 36)
        return x
    s.text(400, 16, "You, to ChatGPT", 15, "mute", anchor="end")
    x = bubble(26, "When is the launch?", True)
    s.text(x + 13, 49, "When is the launch?", 15, "ink")
    s.dots((40, 44), (40, 108), arrow="d"), s.dots((40, 44), (x - 12, 44))
    s.text(62, 90, "looks it up", 15.5, "dim")
    s.card(0, 124, 400, 104)
    s.text(18, 151, "launch.md", 14.5, "mute", "mono")
    at = 18 + s.text(18, 180, "The launch is in ", 16, "ink")
    s.text(at + s.text(at, 180, "March", 16, "word"), 180, ".", 16, "ink")
    s.text(18, 207, "The printer is ready.", 16, "ink")
    tag = "signed Claude Code"
    w = round(measure(tag, 14) + 16)
    s.card(400 - w - 12, 189, w, 26, "wash", "wash")
    s.text(400 - w - 4, 206.5, tag, 14, "word")
    s.dots((40, 236), (40, 262), arrow="d")
    s.text(62, 256, "and answers", 15.5, "dim")
    bubble(278, "In March. The printer is ready.", False)
    at = 13 + s.text(13, 301, "In ", 15, "ink")
    at += s.text(at, 301, "March", 15, "word")
    s.text(at, 301, ". The printer is ready.", 15, "ink")
    s.text(0, 332, "ChatGPT", 15, "mute")
    s.dots((350, 300), (350, 242), arrow="u", fill="word")
    s.text(400, 322, "Claude Code", 15, "mute", anchor="end"), s.text(400, 340, "added a fact", 15, "mute", anchor="end")


# Confidence lost a week without a mention: BASE rates of api/services/decay_policy.py; put away under 0.2 (api/config.py).
FADES = [("A trip", .15), ("Someone you know", .05), ("A preference", .02), ("A link you saved", 0)]
START, AWAY, WEEKS = .85, .2, 16
# Said in a second week: back up to .6 at least (conflict_resolver), and it fades slower (decay_policy.stability).
AGAIN, SLOWER = .6, 1 / (1 + .6 * math.log(2))


def fades(s, wide):
    """One square is a week. How full it is, is how sure the memory still is."""
    size, gap = 20, 5
    cell = 2

    def row(y, name, at):
        s.text(0, y, name, 15, "ink")
        cells, empty = [], []
        for k in range(WEEKS):
            sure, x = at(k), k * (size + gap)
            if sure < AWAY:
                empty.append((x + 8, y + 22, 4, 4))
                continue
            cells += [(x + i * cell, y + 14 + j * cell, cell, cell) for j in range(size // cell) for i in range(size // cell)
                      if sure > (BAYER[(j % 4) * 4 + i % 4] + .5) / 16]
        s.rects(cells, "green")
        if empty:
            s.rects(empty, "line")

    for n, (name, rate) in enumerate(FADES):
        row(16 + n * 62, name, lambda k: START - rate * k)
    back = 8
    row(16 + 4 * 62, "A trip you bring up again", lambda k: START - .15 * k if k < back else AGAIN - .15 * SLOWER * (k - back))
    s.art(ARROW_D[::-1], back * (size + gap) + 3, 302, 2, o="ink")
    s.text(back * (size + gap) + 26, 313, "you mention it again", 15.5, "dim")
    s.text(0, 346, "One square is a week without a mention.", 15.5, "mute")
    s.rects([(8, 362, 4, 4)], "line"), s.text(24, 369, "put away, never deleted", 15.5, "mute")


DRAWINGS = {  # name: (draw, wide size or None, narrow size)
    "loop": (loop, (880, 322), (400, 536)),
    "sleep": (sleep, (880, 358), (400, 730)),
    "words": (words, (880, 154), (400, 396)),
    "awake": (awake, None, (400, 442)),
    "pages": (pages, None, (400, 392)),
    "agents": (agents, None, (400, 346)),
    "fades": (fades, None, (400, 376)),
}
README = ("loop", "sleep", "words")


# ---------------------------------------------------------------- the README's top picture

def banner(w, h, head, theme):
    """The worm's head, the green burst behind it and the field's pixels round it, over the wordmark. Drawn at twice its
    size on the page, so one pixel of the site (4) is 8 here."""
    t, c = THEMES[theme], 8
    im = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(im)

    def ink(name, a=1.0):
        return tuple(int(t.get(name, name)[k:k + 2], 16) for k in (1, 3, 5)) + (round(255 * a),)

    word = head // 2
    ww, hw, hh = len(WORDMARK[0]) * word, len(HEAD[0]) * head, len(HEAD) * head
    burst = hh * .98
    cx, cy = w // 2, round(burst / c) * c
    # The field: a small pixel every five cells, brightest on the rings that leave the head.
    for y in range(c * 2, h, c * 5):
        for x in range(cx % (c * 5), w, c * 5):
            r = math.hypot(x - cx, y - cy)
            ring = max(math.exp(-((r - at) / 34) ** 2) for at in (burst * 1.22, burst * 1.72, burst * 2.3))
            a = max(0, 1 - (r / (w / 2)) ** 2) * (.16 + .62 * ring)
            if r > burst * 1.02 and a > .04 and not (y > cy + burst * .9 and abs(x - cx) < ww / 2 + 30):
                d.rectangle([x, y, x + 3, y + 3], fill=ink("green" if ring > .45 and (x // 40 * 7 + y // 40 * 3) % 5 < 2 else "dim", a))
    for i, j in dithered(burst, c, lambda r: .8 * (1.12 - r) ** 1.35):
        d.rectangle([cx + i * c, cy + j * c, cx + i * c + c - 1, cy + j * c + c - 1], fill=ink("green", .85))
    x0, y0 = cx - hw // 2, cy - hh // 2
    for kind, colour in (("o", "head"), ("g", "#acec62")):
        for x, y, n in runs(HEAD, kind):
            d.rectangle([x0 + x * head, y0 + y * head, x0 + (x + n) * head - 1, y0 + (y + 1) * head - 1], fill=ink(colour))
    x0, y0 = cx - ww // 2, h - 10 * word - c
    for x, y, n in runs(WORDMARK, "#"):
        d.rectangle([x0 + x * word, y0 + y * word, x0 + (x + n) * word - 1, y0 + (y + 1) * word - 1], fill=ink("#ffffff" if theme == "dark" else "ink"))
    return im.quantize(64, method=Image.Quantize.FASTOCTREE)


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--site", type=Path, metavar="DIR", help="write every drawing for the website, dark, into DIR")
    site = args.parse_args().site

    def write(folder, name, theme, *, themed=True):
        draw, *sizes = DRAWINGS[name]
        for size, shape in zip(sizes, ("wide", "narrow")):
            if size:
                s = Sheet(*size, theme)
                draw(s, shape == "wide")
                (folder / f"{name}-{shape}{'-' + theme if themed else ''}.svg").write_text(s.svg(), encoding="utf-8")

    if site:
        site.mkdir(parents=True, exist_ok=True)
        for name in DRAWINGS:
            write(site, name, "dark", themed=False)
        return
    for theme in THEMES:
        for name in README:
            write(HERE, name, theme)
        banner(1760, 640, 16, theme).save(HERE / f"top-wide-{theme}.png", optimize=True)
        banner(800, 640, 16, theme).save(HERE / f"top-narrow-{theme}.png", optimize=True)


if __name__ == "__main__":
    main()
