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

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

# A page with a picture over more than this much of it is a scan.
PICTURE_MOST = 0.2
# Fewer things drawn than this and the page is not a drawn page of music.
FEWEST = 40
_SUBSET = re.compile(r"^[A-Z]{6}\+")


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
class Slab:
    """A filled shape of four corners with two upright sides, or near enough:
    a beam, a stroke across a stem.  `left` and `right` are the heights of its
    middle at either end, `thick` how deep it is there."""

    x0: float
    x1: float
    left: float
    right: float
    thick: float

    def at(self, x: float) -> float:
        """The height of its middle at `x`."""
        wide = self.x1 - self.x0
        return self.left if wide <= 0 else \
            self.left + (self.right - self.left) * (x - self.x0) / wide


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
    marks: list[Glyph] = field(default_factory=list)
    slabs: list[Slab] = field(default_factory=list)


NUMBERED = 0x110000        # added to a shape's number where it has no code of its own


def _slab(points: Sequence[tuple[float, float]]) -> Slab | None:
    """Four corners as a `Slab`; None where they are no such shape."""
    corners = sorted(set((round(x, 3), round(y, 3)) for x, y in points))
    if len(corners) != 4:
        return None
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = corners
    wide = (cx + dx) / 2 - (ax + bx) / 2
    if wide <= 0 or abs(bx - ax) > 0.2 * wide or abs(dx - cx) > 0.2 * wide:
        return None
    return Slab((ax + bx) / 2, (cx + dx) / 2, (ay + by) / 2, (cy + dy) / 2,
                (abs(by - ay) + abs(dy - cy)) / 2)


def family(name: str) -> str:
    """A font's name without the tag a subset carries (`ABCDEF+Name`)."""
    return _SUBSET.sub("", name or "")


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
        for block in sheet.get_text("rawdict").get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    name, size = family(span.get("font", "")), float(span.get("size", 0))
                    for char in span.get("chars", []):
                        text = char.get("c", "")
                        if not text or text.isspace():
                            continue
                        x, y = char["origin"]
                        layer.glyphs.append(Glyph(
                            name, ord(text[0]), (x - left) * scale, (y - top) * scale,
                            size * scale, (char["bbox"][2] - left) * scale))
        for span in sheet.get_texttrace():
            name, size = family(span.get("font", "")), float(span.get("size", 0))
            for code, shape, (x, y), box in span.get("chars", ()):
                if code == 0x20:
                    continue
                layer.marks.append(Glyph(
                    name, code if code != 0xFFFD else NUMBERED + shape, (x - left) * scale,
                    (y - top) * scale, size * scale, (box[2] - left) * scale))
        for path_drawn in sheet.get_drawings():
            filled = path_drawn.get("type") == "f"
            if "f" in (path_drawn.get("type") or ""):
                items = path_drawn.get("items", [])
                corners = []
                if len(items) == 1 and items[0][0] == "re":
                    r = items[0][1]
                    corners = [(r.x0, r.y0), (r.x1, r.y0), (r.x0, r.y1), (r.x1, r.y1)]
                elif len(items) == 1 and items[0][0] == "qu":
                    q = items[0][1]
                    corners = [(p.x, p.y) for p in (q.ul, q.ur, q.ll, q.lr)]
                elif items and all(item[0] == "l" for item in items):
                    corners = [(p.x, p.y) for item in items for p in item[1:3]]
                slab = _slab([((x - left) * scale, (y - top) * scale) for x, y in corners])                     if corners else None
                if slab is not None:
                    layer.slabs.append(slab)
            thick = float(path_drawn.get("width") or 0) * scale
            for item in path_drawn.get("items", []):
                if item[0] == "l":
                    if filled:      # an edge of a filled shape (a beam), not a line
                        continue
                    a, b = item[1], item[2]
                    ends = sorted([((a.x - left) * scale, (a.y - top) * scale),
                                   ((b.x - left) * scale, (b.y - top) * scale)])
                    layer.strokes.append(Stroke(*ends[0], *ends[1], thick))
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
    for page, layer in layer_by_page.items():
        boxes = [(cls, box) for cls, box in (boxes_by_page.get(page) or ())
                 if not cls.startswith(HOLDERS)]
        if not boxes:
            continue
        array = np.array([list(box) for _cls, box in boxes], dtype=float).reshape(-1, 4)
        names = [cls for cls, _box in boxes]
        areas = (array[:, 2] - array[:, 0]) * (array[:, 3] - array[:, 1])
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
