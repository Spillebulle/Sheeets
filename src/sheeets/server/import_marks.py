"""Another app's annotations as Sheeets markings on the original's pages.

Pure functions.  A marking on a scan page (`app/src/lib/marks.ts`) is
anchored at x and y as fractions of the page's *width* (y too), and its own
shape is in units of `SCAN_UNIT` page widths; a colour is a named ink
(`app/src/lib/viewer.ts`).  MobileSheets keeps an annotation in the page's
own units (PDF points, `SourcePageWidth` x `SourcePageHeight`, top left, y
down), its colours as Android ARGB.  So each axis is divided by the size the
annotation was drawn on, and y is then put in widths of the page as Sheeets
shows it.  Measured on the owner's backup: every annotation was drawn on a
page of the size its PDF page has, to the point (`NOTES.md`, "Bringing a
MobileSheets library in").

What has no equivalent is said, never dropped quietly: each conversion
returns what it made and, where it could not, why.
"""

from __future__ import annotations

import math
import secrets
from dataclasses import dataclass

from ..imports.mobilesheets import Annotation

# `SCAN_UNIT` in `app/src/lib/marks.ts` (a test reads both).
SCAN_UNIT = 0.032
# The inks a marking can name (`INKS`, `HIGHLIGHTS`, `COVERS` in
# `app/src/lib/viewer.ts`) with their light-theme colours.
INKS = {"red": 0xC8102E, "blue": 0x1B4FBF, "green": 0x0F7B3A, "black": 0x2A2A2E, "orange": 0xC85A00}
HIGHLIGHTS = {"yellow": 0xFFD400, "pink": 0xFF5FA2, "cyan": 0x3CC3F0, "lime": 0x7DDB3C}
# MobileSheets' pens are any colour; these are the colours its palette offers
# (seen in the owner's backup) and the ink each is closest to by eye.  A grey
# is a pencil, never white: white covers the print (correction).
NAMED = {0xFF0000: "red", 0x000000: "black", 0x0000FF: "blue", 0x00C000: "green",
         0x00BF00: "green", 0x03A9F4: "blue", 0xFFC107: "orange", 0xFFFFFF: "white"}
# Text markings are this size by default (`TEXT_SIZE` in Stand.svelte).
TEXT_SIZE = 0.8

# MobileSheets' stamps are characters of a music font laid out as the
# Sonata/Maestro fonts are (`docs/import-formats.md`): the character, and
# the Sheeets stamp that draws the same sign.  A character not here is kept
# as a text marking showing it, and said.
# Only characters whose sign two sources agree on (that layout and the
# kabakakao reader's table), or the owner's own pages bear out (an "F"
# stamped over a whited-out mp; an "n" beside a note's name), are here.
# "∑", "Ï", "/" and "’" are in the owner's backup and are not: kept as their
# character and said, until someone looks at them on the tablet.
STAMPS = {
    "p": "dyn-p", "f": "dyn-f", "P": "dyn-mp", "F": "dyn-mf", "π": "dyn-pp", "ƒ": "dyn-ff",
    "#": "sharp", "b": "flat", "n": "natural",
    "q": "note-quarter", "e": "note-eighth", "h": "note-half", "w": "note-whole",
    "U": "fermata", "u": "fermata", ">": "accent", ".": "staccato",
}


@dataclass
class Made:
    markings: list[dict]
    left_out: str = ""          # why nothing (or not all) was made, in a few words


def new_id() -> str:
    return secrets.token_urlsafe(9)


def _rgb(argb: int) -> tuple[int, int, int]:
    return (argb >> 16) & 255, (argb >> 8) & 255, argb & 255


def ink_for(argb: int, highlighter: bool = False) -> str:
    """The named ink nearest an Android colour."""
    rgb = argb & 0xFFFFFF
    if highlighter:
        palette = HIGHLIGHTS
    else:
        if rgb in NAMED:
            return NAMED[rgb]
        r, g, b = _rgb(argb)
        if min(r, g, b) >= 0xF0:
            return "white"
        if max(r, g, b) - min(r, g, b) < 40:
            return "black"              # a grey: pencil
        palette = {k: v for k, v in INKS.items() if k != "black"}
    r, g, b = _rgb(argb)
    return min(palette, key=lambda k: sum((x - y) ** 2 for x, y in zip(_rgb(palette[k]), (r, g, b))))


def hex_of(argb: int) -> str:
    return "#%06X" % (argb & 0xFFFFFF)


class Page:
    """Where a MobileSheets annotation lands on a page Sheeets shows
    `width` x `height` (any unit): x and y in page widths."""

    def __init__(self, width: float, height: float, number: int) -> None:
        self.width, self.height, self.number = float(width), float(height), number

    def frame(self, a: Annotation) -> tuple[float, float, str]:
        """The size the annotation's numbers are in, and a word on how sure."""
        w, h = a.page_size
        if a.version and w > 0 and h > 0:
            return w, h, ""
        # Drawn before MobileSheets 3: screen pixels at the zoom it was drawn at.
        zx, zy = a.zoom
        return self.width * (zx or 1), self.height * (zy or zx or 1), "old"

    def at(self, a: Annotation, x: float, y: float) -> tuple[float, float]:
        w, h, _ = self.frame(a)
        return x / w, (y / h) * (self.height / self.width)

    def across(self, a: Annotation, length: float) -> float:
        """A length in the annotation's units, in page widths."""
        return length / self.frame(a)[0]


def _r(v: float, digits: int = 5) -> float:
    return round(v, digits)


def _ink(points: list[tuple[float, float]], page: Page, a: Annotation, layer: str, tool: str,
         colour: str, width_units: float, source: dict) -> dict:
    spots = [page.at(a, x, y) for x, y in points]
    xs, ys = [p[0] for p in spots], [p[1] for p in spots]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    flat: list[float] = []
    for fx, fy in spots:
        flat += [_r((fx - cx) / SCAN_UNIT, 4), _r((fy - cy) / SCAN_UNIT, 4), 0.5]
    return {"id": new_id(), "kind": "ink", "layer": layer, "tool": tool, "colour": colour,
            "width": _r(width_units, 4), "points": flat,
            "anchor": {"surface": "scan", "page": page.number, "x": _r(cx), "y": _r(cy)},
            "from": source}


def convert(a: Annotation, page: Page, layer: str = "mine", app: str = "MobileSheets") -> Made:
    """One annotation as the markings that draw it on `page`."""
    source = {"app": app, "id": a.id, "kind": a.kind}
    if a.colour:
        source["colour"] = hex_of(a.colour)
    w = lambda length: page.across(a, length) / SCAN_UNIT     # page units -> marking units
    if a.kind in ("pen", "highlighter"):
        tool = "highlighter" if a.kind == "highlighter" else "pen"
        if not a.strokes:
            return Made([], "a drawing with no points")
        colour = ink_for(a.colour, tool == "highlighter")
        width = max(w(a.width or 1.0), 0.01)
        return Made([_ink(stroke, page, a, layer, tool, colour, width, source)
                     for stroke in a.strokes])
    if a.kind == "shape":
        v = a.values
        if len(v) < 4:
            return Made([], "a shape with no points")
        x1, y1, x2, y2 = v[:4]
        colour = ink_for(a.colour)
        width = max(w(a.width or 1.0), 0.01)
        if len(v) >= 5:
            # A hairpin: its point at the first end, open at the second by
            # the height the fifth number gives (the manual: "the vertical
            # distance between the two end points of the lines").
            half = v[4] / 2
            points = [(x2, y2 - half), (x1, y1), (x2, y2 + half)]
            source["shape"] = "crescendo" if x2 >= x1 else "decrescendo"
        elif abs(y2 - y1) < 1e-6 or abs(x2 - x1) < 1e-6:
            points = [(x1, y1), (x2, y2)]
            source["shape"] = "line"
        elif a.draw_mode == 4:
            cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) / 2, abs(y2 - y1) / 2
            points = [(cx + rx * math.cos(t * math.pi / 24), cy + ry * math.sin(t * math.pi / 24))
                      for t in range(49)]
            source["shape"] = "ellipse"
        else:
            points = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
            source["shape"] = "rectangle"
        made = _ink(points, page, a, layer, "pen", colour, width, source)
        filled = (a.fill >> 24) and source["shape"] in ("rectangle", "ellipse")
        return Made([made], "drawn as its outline: Sheeets does not fill a shape" if filled else "")
    if a.kind == "stamp":
        if len(a.values) < 2:
            return Made([], "a stamp with no place")
        if a.stamp_file:
            return Made([], "a stamp made from your own picture")
        x, y = page.at(a, a.values[0], a.values[1])
        anchor = {"surface": "scan", "page": page.number, "x": _r(x), "y": _r(y)}
        symbol = a.symbol.strip()
        source["symbol"] = symbol
        # The stamp's size is its font's, in page units: a glyph's em, which
        # is what a Sheeets stamp of size 1 is drawn on.
        size = max(0.25, min(8.0, w(a.stamp_size or 18.0)))
        colour = ink_for(a.colour or 0xFF000000)
        if symbol in STAMPS:
            return Made([{"id": new_id(), "kind": "stamp", "layer": layer, "colour": colour,
                          "stamp": STAMPS[symbol], "size": _r(size, 3), "anchor": anchor,
                          "from": source}])
        if not symbol:
            return Made([], "a stamp with no sign")
        # The character itself, its middle where the stamp's was.
        text_size = _r(max(0.25, min(8.0, size * 0.9)), 3)
        anchor = {**anchor, "x": _r(x - 0.3 * text_size * SCAN_UNIT),
                  "y": _r(y - 0.6 * text_size * SCAN_UNIT)}
        return Made([{"id": new_id(), "kind": "text", "layer": layer, "colour": colour,
                      "text": symbol, "size": text_size, "anchor": anchor, "from": source}],
                    "a stamp whose sign Sheeets does not have, kept as its character")
    if a.kind == "text":
        if not a.text.strip() or len(a.values) < 2:
            return Made([], "an empty text box")
        x, y = page.at(a, a.values[0], a.values[1])
        size = max(0.25, min(8.0, w(a.font_size) if a.font_size else TEXT_SIZE))
        made = {"id": new_id(), "kind": "text", "layer": layer, "colour": ink_for(a.colour or 0xFF000000),
                "text": a.text[:500], "size": _r(size, 3),
                "anchor": {"surface": "scan", "page": page.number, "x": _r(x), "y": _r(y)},
                "from": source}
        return Made([made], "its box and border are not kept" if (a.fill >> 24) else "")
    return Made([], f"a kind of annotation Sheeets has no equivalent for (MobileSheets type {a.type})")
