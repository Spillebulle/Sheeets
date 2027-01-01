"""A PDF's own drawing of a page: its glyphs, lines and boxes, where it has them.

A scan is a picture and nothing else can be asked of it.  A part exported
from a notation program and never printed is different: the PDF still holds
every sign as a character of a music font at a place, every hairpin as two
lines, every rehearsal box as a rectangle.  That is not a reading of the
page, it *is* the page, and where it exists it is the strongest witness
there is to what the page prints.

What this module does and does not know:

- It hands out what is drawn, in the pixels of the picture the engines read
  (`Layer`).  It knows nothing about music.
- A page that is a scan (a picture over the page, with or without a hidden
  layer of recognised text) has no layer: `read` returns None.  Measured on
  the fleet's ten real PDFs (2026-12-02): two are drawn, both from the same
  notation program, one of them printed to PDF again by a browser; eight are
  pictures, two of those with a few characters of text over them.
- **A character's code is not a sign's name.**  The browser that printed one
  of the two real parts moved 21 of its music font's 38 characters into
  private codes, so the code a program wrote is not the code in the file.
  Another had the same font numbered anew on every page: one code was a flat
  on one page, a head on the next and a rest on the third (2026-12-04), and
  there the outline says which characters are one (`same_signs`).
  Nothing here looks a code up in a table.  What a glyph *is* gets decided by
  whoever uses the layer, from what the first engine's detector called the
  ink at the same place (`glyph_classes`): the layer says "these 557 marks
  are one character", the detector says "540 of them are accents", and the
  two together are worth more than either.
- A layer is only used on a picture it lies on (`registered`): its long
  lines are looked for as ink.

`read` touches the file; everything else is pure.
"""

from __future__ import annotations

import html
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

# A page with a picture over more than this much of it is a scan.
PICTURE_MOST = 0.2
# Fewer things drawn than this and the page is not a drawn page of music.
FEWEST = 40
# The plus sign is there in the file and not always in the name the library
# gives: one browser's PDF came back as "ZRSCPZ", three odd characters, the name.
_SUBSET = re.compile(r"^[A-Z]{6}(?:\+|[^\x00-\x7f]{1,3})")


@dataclass(frozen=True)
class Glyph:
    """One character: `font` without its subset tag, `code` as the file has
    it, the pen's place (`x`, `y`: the baseline's left end) and the height of
    the font, all in pixels of the picture."""

    font: str
    code: int
    x: float
    y: float
    size: float
    right: float = 0.0     # where the pen stood after it
    outline: str = field(default="", compare=False, repr=False)
    #: The character's name in the font's own table of glyphs ("rests.2"), where
    #: the font is in the file and names it; "" otherwise.
    name: str = field(default="", compare=False, repr=False)

    @property
    def key(self) -> tuple[str, int]:
        return (self.font, self.code)

    @property
    def text(self) -> str:
        return chr(self.code)


@dataclass(frozen=True)
class Stroke:
    """A straight line as drawn, left end first."""

    x0: float
    y0: float
    x1: float
    y1: float
    width: float = 0.0
    dashed: bool = False

    @property
    def length(self) -> float:
        return float(np.hypot(self.x1 - self.x0, self.y1 - self.y0))


@dataclass(frozen=True)
class Box:
    """A rectangle as drawn: `filled` (a stem, a beam, a thick line) or an outline."""

    x0: float
    y0: float
    x1: float
    y1: float
    filled: bool = False


@dataclass(frozen=True)
class Curve:
    """A bow from one place to another (a tie, a slur), left end first; `y` is
    the height its middle reaches."""

    x0: float
    y0: float
    x1: float
    y1: float
    y: float


@dataclass(frozen=True)
class Slab:
    """A filled bar with upright ends, level or slanted: a beam, a piece of
    one, or a roll's stroke.  `left` and `right` are the heights of its
    middle at either end, `thick` how thick it is, measured upright."""

    x0: float
    x1: float
    left: float
    right: float
    thick: float

    @property
    def x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def y(self) -> float:
        return (self.left + self.right) / 2

    def at(self, x: float) -> float:
        """The height of its middle at `x`, its own line carried on past its ends."""
        wide = self.x1 - self.x0
        return self.left if wide <= 0 else \
            self.left + (self.right - self.left) * (x - self.x0) / wide


def slab(points: Sequence[tuple[float, float]]) -> Slab | None:
    """The four corners of a filled shape as a `Slab`, or None where it is
    not one: two upright sides of the same length, or two that lean the same
    way by no more than half their length (a stroke turned with the beam of
    its group, as LilyPond draws one)."""
    corners = sorted(set((round(x, 2), round(y, 2)) for x, y in points))
    if len(corners) != 4:
        return None
    (ax, a0), (bx, a1), (cx, b0), (dx, b1) = corners
    width, left, right = cx - ax, abs(a1 - a0), abs(b1 - b0)
    if width <= 0 or not left or abs(left - right) > 0.2 * max(left, right):
        return None
    if abs(ax - bx) <= 0.05 * width and abs(cx - dx) <= 0.05 * width:
        return Slab(ax, cx, (a0 + a1) / 2, (b0 + b1) / 2, (left + right) / 2)
    lean = bx - ax
    if lean > 0.5 * left or abs(lean - (dx - cx)) > 0.1 * left or (a1 > a0) != (b1 > b0) \
            or cx <= bx:
        return None
    start, end = (a0 + a1) / 2, (b0 + b1) / 2
    slope = (end - start) / width
    return Slab((ax + bx) / 2, (cx + dx) / 2, start, end, abs((a1 - a0) - slope * lean))


@dataclass
class Layer:
    """`glyphs` are the characters as text (a code that means a space in text
    is left out, and one program numbers its signs from 0 up, so that a sign
    there can have the code of a tab); `marks` are every character drawn,
    with the same fields, its code the file's own number for the shape where
    the file says no better."""

    glyphs: list[Glyph] = field(default_factory=list)
    strokes: list[Stroke] = field(default_factory=list)
    boxes: list[Box] = field(default_factory=list)
    scale: float = 1.0
    slabs: list[Slab] = field(default_factory=list)
    curves: list[Curve] = field(default_factory=list)
    shapes: list[Box] = field(default_factory=list)    # round each other filled shape
    marks: list[Glyph] = field(default_factory=list)
    rings: list[Box] = field(default_factory=list)     # the box round each drawn circle
    lettered: set[str] = field(default_factory=set)    # the piece's marks such as A1, B2 (`marks.lettered`)


NUMBERED = 0x110000        # added to a shape's number where it has no code of its own


def family(name: str) -> str:
    """A font's name without the tag a subset carries (`ABCDEF+Name`)."""
    return _SUBSET.sub("", name or "")


def _curve(items: Sequence) -> Curve | None:
    """The bow a path is, in its own units: one curve, or the outline of a bow
    with a thick middle (curves there and back, which may be joined by short
    lines).  Wider than it is high, and its ends are the furthest left and
    right it goes; anything else made of curves is another thing."""
    if not any(item[0] == "c" for item in items) or len(items) > 6 \
            or any(item[0] not in "cl" for item in items):
        return None
    on = [point for item in items for point in (item[1], item[-1])]
    left, right = min(on, key=lambda p: p.x), max(on, key=lambda p: p.x)
    middle = [(item[1].y + 3 * item[2].y + 3 * item[3].y + item[4].y) / 8
              for item in items if item[0] == "c"
              and abs(item[4].x - item[1].x) >= 0.7 * (right.x - left.x)]
    if not middle:
        return None
    reach = sum(middle) / len(middle)
    if abs(reach - (left.y + right.y) / 2) > 0.7 * (right.x - left.x):
        return None
    return Curve(left.x, left.y, right.x, right.y, reach)


def _corners(items: Sequence) -> list:
    """The corners of a path of straight lines, or of one rectangle; none
    where the path holds a curve or more than one shape."""
    if len(items) == 1 and items[0][0] == "re":
        r = items[0][1]
        return [r.tl, r.tr, r.bl, r.br]
    if len(items) == 1 and items[0][0] == "qu":
        q = items[0][1]
        return [q.ul, q.ur, q.ll, q.lr]
    if 3 <= len(items) <= 5 and all(item[0] == "l" for item in items):
        return [p for item in items for p in (item[1], item[2])]
    return []


def _rounded(items: Sequence) -> bool:
    """Whether a path is one rectangle with rounded corners: four level or
    upright lines and a curve between each two."""
    kinds = [item[0] for item in items]
    return len(kinds) in (8, 9) and kinds.count("c") == 4 and all(
        a != b for a, b in zip(kinds[:8], kinds[1:8])) and all(
        min(abs(item[2].x - item[1].x), abs(item[2].y - item[1].y)) < 0.1
        for item in items if item[0] == "l")


def ring(items: Sequence, rect) -> bool:
    """Whether a path is one circle: four curves, as wide as it is high."""
    return [item[0] for item in items] == ["c"] * 4 and abs(rect.width - rect.height) < 0.1 * rect.height


def _blank(text: str) -> bool:
    """Whether a character puts nothing on the paper.  A font cut down to the
    characters used can number them from 0, and what would be a tab or a line
    feed is then a flag or a rest."""
    return not text or text.isspace() and ord(text[0]) >= 32


def _sideways(direction: Sequence[float], code: int) -> bool:
    """A letter or a digit of words set upright along the edge of the page: a
    publisher's order number, whose digits were bar numbers of the lines they
    ran past (2026-12-04).  A sign of a music font may be turned and is not."""
    return abs(direction[0]) < 0.1 and 33 <= code <= 126


def closer(pdf: str | Path, scale: float, zoom: float = 4.0):
    """A function that draws a piece of a page again, `zoom` times as large
    as the layer's pixels: (page, x0, y0, x1, y1) -> array of greys.  A
    small sign is a few pixels on the picture the engines read (a staff
    space was 14 on one part), too few to say what shape it is.  The file
    is opened once and closed with the function's `close`."""
    import pymupdf

    document = pymupdf.open(pdf)

    def look(page: int, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
        sheet = document[page - 1]
        clip = pymupdf.Rect(x0 / scale, y0 / scale, x1 / scale, y1 / scale)             + (sheet.rect.x0, sheet.rect.y0) * 2
        picture = sheet.get_pixmap(matrix=pymupdf.Matrix(scale * zoom, scale * zoom),
                                   clip=clip, colorspace=pymupdf.csGRAY)
        return np.frombuffer(picture.samples, np.uint8).reshape(
            picture.height, picture.stride)[:, :picture.width].copy()

    look.close = document.close
    return look


_OUTLINE = re.compile(r'<path id="(font_\d+_\d+)" d="([^"]*)"')
_PLACED = re.compile(r'<use data-text="([^"]*)" xlink:href="#(font_\d+_\d+)" '
                     r'transform="matrix\(([^)]*)\)"')


def _outlines(sheet) -> dict[tuple[float, float], list[tuple[int, str]]]:
    """Where each character of a page stands, in the page's points -> (its
    code, its outline in the font's own units).  The library gives outlines
    only with the page as SVG; 30 ms a page."""
    svg = sheet.get_svg_image(text_as_path=1)
    shapes = dict(_OUTLINE.findall(svg))
    out: dict[tuple[float, float], list[tuple[int, str]]] = defaultdict(list)
    for text, which, matrix in _PLACED.findall(svg):
        text = html.unescape(text)
        numbers = matrix.split(",")
        if len(numbers) == 6 and shapes.get(which):
            out[(round(float(numbers[4]), 1), round(float(numbers[5]), 1))].append(
                (ord(text[0]) if text else 0, shapes[which]))
    return out


def _outline_at(placed: Mapping, x: float, y: float, code: int) -> str:
    """The outline of the character with its pen at a place; "" where none or
    more than one stands there."""
    near = {found for dx in (0, -0.1, 0.1) for dy in (0, -0.1, 0.1)
            for found in placed.get((round(round(x, 1) + dx, 1), round(round(y, 1) + dy, 1)), ())}
    same = {shape for other, shape in near if other == code} or {shape for _o, shape in near}
    return same.pop() if len(same) == 1 else ""


OWN = 0xF0000              # a private plane: the codes `same_signs` hands out


def same_signs(layers: Mapping[int, Layer]) -> list[str]:
    """Give each sign one code on every page, in place, in the fonts where one
    code is different signs on different pages; returns those fonts.

    A font cut down page by page can be numbered from the start on each.
    What tells the characters apart is then their outline, which is the same
    wherever the font is.  A code that is a letter or a digit is left: it is
    what the character says, and two cuts of one text font may differ."""
    def private(code: int) -> bool:
        return code <= 32 or 0x7F <= code < 0xA0 or 0xE000 <= code <= 0xF8FF or code >= OWN

    drawn: dict[tuple[str, int], set[str]] = defaultdict(set)
    for layer in layers.values():
        for mark in layer.marks:
            if mark.outline and private(mark.code):
                drawn[mark.key].add(mark.outline)
    fonts = sorted({font for (font, _code), shapes in drawn.items() if len(shapes) > 1})
    given: dict[tuple, int] = {}
    for page, layer in layers.items():
        def one(glyph: Glyph) -> Glyph:
            if glyph.font not in fonts or not private(glyph.code):
                return glyph
            sign = (glyph.font, glyph.outline) if glyph.outline else (*glyph.key, page)
            return replace(glyph, code=given.setdefault(sign, OWN + len(given)))

        layer.marks[:] = [one(mark) for mark in layer.marks]
        layer.glyphs[:] = [one(glyph) for glyph in layer.glyphs]
    return fonts


def _glyph_names(document, sheet) -> dict[str, dict[int, str]]:
    """Font (without its subset tag) -> glyph number -> the glyph's name in the
    font's own table, for the fonts the page carries in the file.  A music font
    whose characters have no code of their own still names them: LilyPond's
    says "rests.2" and "dots.dot".  A family carried twice with different
    names for one number is left out; so is anything the library cannot read."""
    import pymupdf
    from pymupdf import mupdf

    out: dict[str, dict[int, str]] = {}
    broken: set[str] = set()
    for xref, ext, _kind, base, *_rest in sheet.get_fonts(full=True):
        if ext in ("", "n/a") or not xref:
            continue
        try:
            program = document.extract_font(xref)[3]
            font = pymupdf.Font(fontbuffer=program) if program else None
            named = {gid: mupdf.fz_get_glyph_name2(font.this, gid)
                     for gid in range(font.glyph_count)} if font is not None else {}
        except Exception:   # a font the library cannot open names nothing
            continue
        have = out.setdefault(family(base), {})
        if any(have.get(gid, name) != name for gid, name in named.items()):
            broken.add(family(base))
        have.update(named)
    return {font: named for font, named in out.items() if font not in broken}


def read(pdf: str | Path, page: int, width: int, height: int) -> Layer | None:
    """The layer of one page (`page` from 1) in the pixels of a picture
    `width` by `height` of the whole page; None where the page has none worth
    the name: not a PDF, a page turned on its side, a picture over the page,
    hardly anything drawn, or a picture of another shape than the page."""
    path = Path(pdf)
    if path.suffix.lower() != ".pdf" or not path.exists():
        return None
    import pymupdf

    with pymupdf.open(path) as document:
        if not 1 <= page <= document.page_count:
            return None
        sheet = document[page - 1]
        if sheet.rotation:
            return None
        area = abs(sheet.rect)
        if not area or not width or not height:
            return None
        scale, down = width / sheet.rect.width, height / sheet.rect.height
        if abs(scale - down) > 0.01 * scale:
            return None
        covered = sum(abs(pymupdf.Rect(info["bbox"]) & sheet.rect)
                      for info in sheet.get_image_info())
        if covered > PICTURE_MOST * area:
            return None
        layer = Layer(scale=scale)
        left, top = sheet.rect.x0, sheet.rect.y0
        placed = _outlines(sheet)
        for block in sheet.get_text("rawdict").get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    name, size = family(span.get("font", "")), float(span.get("size", 0))
                    for char in span.get("chars", []):
                        text = char.get("c", "")
                        if _blank(text) or _sideways(line.get("dir", (1, 0)), ord(text[0])):
                            continue
                        x, y = char["origin"]
                        layer.glyphs.append(Glyph(
                            name, ord(text[0]), (x - left) * scale, (y - top) * scale,
                            size * scale, (char["bbox"][2] - left) * scale,
                            _outline_at(placed, x - left, y - top, ord(text[0]))))
        names = _glyph_names(document, sheet)
        for span in sheet.get_texttrace():
            name, size = family(span.get("font", "")), float(span.get("size", 0))
            for code, shape, (x, y), box in span.get("chars", ()):
                if code == 0x20 or _sideways(span.get("dir", (1, 0)), code):
                    continue
                layer.marks.append(Glyph(
                    name, code if code != 0xFFFD else NUMBERED + shape, (x - left) * scale,
                    (y - top) * scale, size * scale, (box[2] - left) * scale,
                    _outline_at(placed, x - left, y - top, code),
                    names.get(name, {}).get(shape, "")))
        for path_drawn in sheet.get_drawings():
            filled = path_drawn.get("type") == "f"
            thick = float(path_drawn.get("width") or 0) * scale
            # "[ 1.7 9.2 ] 0": so much drawn, so much left out.
            dashed = bool(re.search(r"\[\s*[\d.]", path_drawn.get("dashes") or ""))
            items = path_drawn.get("items", [])
            bow = _curve(items)
            if bow is not None:
                bow = Curve(*(v for x, y in ((bow.x0, bow.y0), (bow.x1, bow.y1))
                              for v in ((x - left) * scale, (y - top) * scale)),
                            (bow.y - top) * scale)
                # (drawn twice, once for the line and once for the middle filled in)
                if not any(abs(bow.x0 - c.x0) + abs(bow.x1 - c.x1) < 0.5 * scale
                           and abs(bow.y0 - c.y0) + abs(bow.y - c.y) < 1.5 * scale
                           for c in layer.curves):
                    layer.curves.append(bow)
            elif "f" in (path_drawn.get("type") or "") and items and all(
                    item[0] == "l" for item in items):
                r = path_drawn["rect"]
                layer.shapes.append(Box((r.x0 - left) * scale, (r.y0 - top) * scale,
                                        (r.x1 - left) * scale, (r.y1 - top) * scale, True))
            if "f" in (path_drawn.get("type") or ""):
                corners = [((p.x - left) * scale, (p.y - top) * scale)
                           for p in _corners(path_drawn.get("items", []))]
                bar = slab(corners)
                if bar is not None:
                    layer.slabs.append(bar)
            if _rounded(items):     # a frame with rounded corners: one publisher's rehearsal marks
                r = path_drawn["rect"]
                layer.boxes.append(Box((r.x0 - left) * scale, (r.y0 - top) * scale,
                                       (r.x1 - left) * scale, (r.y1 - top) * scale, filled))
                continue
            if not filled and ring(items, path_drawn["rect"]):
                r = path_drawn["rect"]
                layer.rings.append(Box((r.x0 - left) * scale, (r.y0 - top) * scale,
                                       (r.x1 - left) * scale, (r.y1 - top) * scale))
                continue
            for item in path_drawn.get("items", []):
                if item[0] == "l":
                    if filled:      # an edge of a filled shape (a beam), not a line
                        continue
                    a, b = item[1], item[2]
                    ends = sorted([((a.x - left) * scale, (a.y - top) * scale),
                                   ((b.x - left) * scale, (b.y - top) * scale)])
                    layer.strokes.append(Stroke(*ends[0], *ends[1], thick, dashed))
                elif item[0] == "re":
                    r = item[1]
                    layer.boxes.append(Box((r.x0 - left) * scale, (r.y0 - top) * scale,
                                           (r.x1 - left) * scale, (r.y1 - top) * scale, filled))
    if len(layer.glyphs) + len(layer.strokes) + len(layer.boxes) < FEWEST:
        return None
    return layer


def registered(layer: Layer, ink: np.ndarray, least: float = 0.9) -> bool:
    """Whether the layer lies on the picture: at least `least` of its long
    strokes have ink at three points along them (`ink` is True where the
    picture is dark).  A layer that fails is of another page, or the picture
    was turned or cut after it was made."""
    height, width = ink.shape[:2]
    longest = sorted(layer.strokes, key=lambda s: -s.length)[:200]
    longest = [s for s in longest if s.length >= 20]
    if len(longest) < 5:
        return False
    hit = 0
    for stroke in longest:
        on = 0
        for part in (0.25, 0.5, 0.75):
            x = int(round(stroke.x0 + part * (stroke.x1 - stroke.x0)))
            y = int(round(stroke.y0 + part * (stroke.y1 - stroke.y0)))
            if 2 <= x < width - 2 and 2 <= y < height - 2 and ink[y - 2:y + 3, x - 2:x + 3].any():
                on += 1
        hit += on == 3
    return hit >= least * len(longest)


# Boxes that hold a whole bar or line of other signs: never what a glyph is.
HOLDERS = ("measure", "staff", "system", "grpSym")


def kind(name: str) -> str:
    """The sort of sign a detector class is: `note_16th` and `note_quarter`
    are both a `note`, `meterSig_3_4` a `meterSig`."""
    return name.split("_", 1)[0]


def glyph_classes(layer_by_page: Mapping[int, Layer],
                  boxes_by_page: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
                  least: int = 3, pure: float = 0.8
                  ) -> dict[tuple[str, int], tuple[str, tuple[float, float, float, float]]]:
    """What each character is, by what was detected where it stands.

    `boxes_by_page` holds, per page, (class, box) of every detection.  A
    glyph votes for the class of the smallest box its pen stands in (a little
    slack either side: a pen stands at a sign's left edge); boxes round a
    whole bar do not count.  A character is given a class when at least
    `least` of its glyphs voted and `pure` of the votes are that class --
    or, failing that, are of one sort (`kind`: a black notehead is boxed as
    `note_16th` here and `note_quarter` there, and is a `note`) -- with the
    middle offsets of those boxes from the pen: (class or sort, (left, top,
    right, bottom)).  So a character the detector saw four times in five says
    where the fifth is and what it is.
    """
    votes: dict[tuple[str, int], Counter] = defaultdict(Counter)
    offsets: dict[tuple[str, int], list] = defaultdict(list)
    pages = []
    for page, layer in layer_by_page.items():
        boxes = [(cls, box) for cls, box in (boxes_by_page.get(page) or ())
                 if not cls.startswith(HOLDERS)]
        if not boxes:
            continue
        array = np.array([list(box) for _cls, box in boxes], dtype=float).reshape(-1, 4)
        names = [cls for cls, _box in boxes]
        areas = (array[:, 2] - array[:, 0]) * (array[:, 3] - array[:, 1])
        pages.append((layer, array, names, areas))
        for glyph in layer.glyphs:
            slack = 0.08 * glyph.size
            inside = np.nonzero((array[:, 0] - slack <= glyph.x) & (glyph.x <= array[:, 2])
                                & (array[:, 1] - slack <= glyph.y)
                                & (glyph.y <= array[:, 3] + slack))[0]
            if not len(inside):
                continue
            best = inside[np.argmin(areas[inside])]
            votes[glyph.key][names[best]] += 1
            offsets[glyph.key].append((names[best], array[best] - [glyph.x, glyph.y] * 2))
    # A character whose pen stands in no box anywhere may be a rest drawn
    # off its pen: a rest's box a quarter of the font's height from the pen,
    # over its middle, is then its box (as `confirm._over` looks with `wide`).
    # The whole-bar rest of one notation program's font stands 7 px over its
    # pen (55 px font), and with no class the bars of rest the first engine
    # dropped at the end of a line were not put in (the owner's new part A,
    # bars 167-168).
    seen = set(votes)
    for layer, array, names, areas in pages:
        rests = np.array([name.startswith(("mRest", "rest")) for name in names])
        for glyph in layer.glyphs:
            if glyph.key in seen:
                continue
            middle = (glyph.x + glyph.right) / 2
            inside = np.nonzero(rests & (array[:, 0] <= middle) & (middle <= array[:, 2])
                                & (array[:, 1] - 0.25 * glyph.size <= glyph.y)
                                & (glyph.y <= array[:, 3] + 0.25 * glyph.size))[0]
            if not len(inside):
                continue
            best = inside[np.argmin(areas[inside])]
            votes[glyph.key][names[best]] += 1
            offsets[glyph.key].append((names[best], array[best] - [glyph.x, glyph.y] * 2))
    out = {}
    for key, counted in votes.items():
        total = sum(counted.values())
        name, n = counted.most_common(1)[0]
        if n < pure * total:
            sorts = Counter()
            for cls, votes_for in counted.items():
                sorts[kind(cls)] += votes_for
            name, n = sorts.most_common(1)[0]
        if n >= least and n >= pure * total:
            mine = [offset for cls, offset in offsets[key] if cls == name or kind(cls) == name]
            middle = np.median(np.array(mine), axis=0)
            out[key] = (name, tuple(float(v) for v in middle))
    return out
