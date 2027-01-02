"""The printed rests that fill a hole in a bar, found by their shape.

Many holes (`holes`) are a plain rest the first engine's detector did not
box, as clear as the rests it read beside it: 49 in the finding scans, every
one looked at on the page (2027-01-02).  The page's own rests,
those the reader was sure of, are held against the picture between the note
before the hole and the note after it.  Rests are written only where

*   those found stand one after another and come to exactly the hole's length;
*   nothing else is printed there: no ink between the staff lines that is not
    one of them or a sign the engine named;
*   the shape is beyond doubt (`SURE`, by value).

What the shape says against a rest is used as well: a quarter rest copied from
the like bars of the piece where the picture has none (`absent`) is not put in.

Pure functions over readings with boxes and grey pictures (`repeat_ink.load`).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import frame, repeat_ink, rest_signs, witness

LENGTH = {"rest_half": Fraction(2), "rest_quarter": Fraction(1), "rest_eighth": Fraction(1, 2),
          "rest_16th": Fraction(1, 4)}
# The likeness asked of each.
SURE = {"rest_half": 0.95, "rest_quarter": 0.75, "rest_eighth": 0.82, "rest_16th": 0.85}
NONE = 0.7             # under this at its best, no quarter rest is printed there
OWN = 0.6              # the confidence of a rest used as a template
MOST = 12              # templates of a value: rests written by hand are not alike
SPILL = 0.5            # staff spaces of other ink a hole may hold
KINDS = ("note", "rest")
# Signs of the music beside a hole that may reach into it.
BESIDE = ("note", "rest", "flag", "accid", "aug", "dot", "barLine", "clef", "keySig", "meterSig", "artic")


@dataclass
class Found:
    """A place where a rest stands by its shape, and how like each value it is."""
    box: tuple[float, float, float, float]
    like: dict[str, float]


def templates(pages: Mapping[int, tuple[dict, np.ndarray]]) -> dict[int, dict[str, list[np.ndarray]]]:
    """page -> value -> the surest rests of that page, for staves as high as
    its own; another page's, scaled, where it has none."""
    own: dict[int, dict[str, list[tuple[float, np.ndarray]]]] = {}
    height = {}
    for page, (reading, gray) in pages.items():
        height[page] = repeat_ink._staff_height(reading)
        mine = own.setdefault(page, {})
        for token in repeat_ink._tokens(reading):
            name = witness._detected(token)
            if name not in LENGTH or "box" not in token or witness._confidence(token) < OWN \
                    or witness._real(token) < witness.REAL:
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in token["box"])
            crop = gray[max(y0, 0):y1, max(x0, 0):x1]
            if min(crop.shape) >= 4 and crop.std() > 1:
                mine.setdefault(name, []).append((witness._confidence(token), crop))
    out: dict[int, dict[str, list[np.ndarray]]] = {}
    for page in pages:
        for name in LENGTH:
            pool = own[page].get(name) or []
            if not pool and height[page]:
                pool = [(conf, repeat_ink._resized(crop, round(crop.shape[1] * height[page] / height[other]),
                                                   round(crop.shape[0] * height[page] / height[other])))
                        for other, held in own.items() if height[other] for conf, crop in held.get(name, ())]
            best = [crop for _conf, crop in sorted(pool, key=lambda item: -item[0])[:MOST]]
            if best:
                out.setdefault(page, {})[name] = best
    return out


def reach(bar, start: Fraction, end: Fraction) -> tuple[float, float] | None:
    """(left, right) of the picture a hole from `start` to `end` has: from what
    the reader has before it to what it has after.  None where the reader has
    something in the hole itself."""
    x0, y0, x1, y1 = bar.box
    space = (y1 - y0) / 4
    left, right = x0 + 0.3 * space, x1 - 0.3 * space
    for token in bar.tokens:
        if "box" not in token or witness._real(token) < witness.REAL \
                or not witness._detected(token).startswith(KINDS) or token.get("onset") is None:
            continue
        at = Fraction(float(token["onset"])).limit_denominator(96)
        if at < start:
            left = max(left, token["box"][2])
        elif at >= end:
            right = min(right, token["box"][0])
        else:
            return None
    return (left, right) if right - left >= space else None


def best(gray: np.ndarray, bar, span: tuple[float, float], own: Mapping[str, Sequence[np.ndarray]]
         ) -> list[Found]:
    """Every place in `span` where a rest of the page stands by its shape, left
    to right.  A half rest is a short thick line on a staff line, so much of a
    staff is a little like it: only a sure one counts."""
    _x0, y0, _x1, y1 = bar.box
    space = (y1 - y0) / 4
    top, left = int(max(0, y0 - space)), int(max(0, span[0] - 0.2 * space))
    region = gray[top:int(y1 + space), left:int(span[1] + 0.2 * space)]
    every = []
    for name, crops in own.items():
        for crop in crops:
            like = repeat_ink.correlation(region, crop)
            if like is None:
                continue
            high, wide = crop.shape
            for _ in range(8):
                at = np.unravel_index(int(like.argmax()), like.shape)
                value = float(like[at])
                if value < (SURE[name] if name == "rest_half" else NONE):
                    break
                every.append((value, name, (left + at[1], top + at[0], left + at[1] + wide, top + at[0] + high)))
                like[:, max(0, at[1] - wide // 2):at[1] + wide // 2 + 1] = -1
    out: list[Found] = []
    for value, name, box in sorted(every, reverse=True):
        middle = (box[0] + box[2]) / 2
        known = next((f for f in out if f.box[0] < middle < f.box[2]
                      or box[0] < (f.box[0] + f.box[2]) / 2 < box[2]), None)
        if known is None:
            out.append(Found(box, {name: value}))
        else:
            known.like[name] = max(value, known.like.get(name, 0.0))
    return sorted(out, key=lambda f: f.box[0])


def spill(gray: np.ndarray, bar, span: tuple[float, float], known: Sequence[tuple[float, float]]) -> float:
    """Staff spaces of `span` with ink between the staff lines, `known` aside."""
    _x0, top, _x1, bottom = bar.box
    space = (bottom - top) / 4
    x0, x1 = int(span[0]), int(span[1])
    some = np.zeros(max(0, x1 - x0), dtype=bool)
    for k in range(4):
        y0, y1 = (int(round(top + (k + part) * space)) for part in (0.25, 0.75))
        some |= (gray[y0:y1, x0:x1] < rest_signs.INK).mean(axis=0) > rest_signs.DIRT
    for left, right in known:
        some[max(0, int(left - 0.3 * space) - x0):max(0, int(right + 0.3 * space) - x0)] = False
    return float(some.sum() / space)


def _named(bar) -> list[tuple[float, float]]:
    return [(t["box"][0], t["box"][2]) for t in bar.tokens if "box" in t
            and witness._detected(t).startswith(BESIDE) and witness._real(t) >= witness.REAL]


def printed(gray: np.ndarray, bar, start: Fraction, end: Fraction,
            own: Mapping[str, Sequence[np.ndarray]]) -> list[str] | None:
    """The rests printed in a hole, in order; None where they do not fill it
    exactly, one is not sure, or something else stands there."""
    span = reach(bar, start, end)
    if span is None:
        return None
    found = best(gray, bar, span, own)
    sure = [[name for name, like in one.like.items() if like >= SURE[name]] for one in found]
    fits = [names for names in product(*sure) if sum(LENGTH[name] for name in names) == end - start] \
        if found and len(found) <= 4 else []
    if len(fits) != 1 or spill(gray, bar, span, [(f.box[0], f.box[2]) for f in found] + _named(bar)) > SPILL:
        return None
    return list(fits[0])


def absent(gray: np.ndarray, bar, start: Fraction, end: Fraction,
           own: Mapping[str, Sequence[np.ndarray]]) -> bool:
    """Whether the picture of a hole has no quarter rest at all."""
    span = reach(bar, start, end)
    return span is not None and "rest_quarter" in own and not (
        best(gray, bar, span, {"rest_quarter": own["rest_quarter"]}))


def write(measure: ET.Element, staff: int, divisions: int, start: Fraction, names: Sequence[str]) -> bool:
    """Put the rests in the first voice that only steps over their place (a
    `<forward>`, or a rest marked not to be drawn); False, and nothing done,
    where none does or a length is not whole."""
    at, voice = Fraction(0), None
    need = sum(LENGTH[name] for name in names)
    for child in list(measure):
        if child.tag not in ("note", "forward", "backup") or child.find("chord") is not None \
                or child.find("grace") is not None:
            continue
        ticks = frame._ticks(child)
        length = Fraction(ticks, divisions)
        if child.tag == "backup":
            at -= length
            continue
        mine = (child.findtext("staff") or str(staff)).strip() == str(staff)
        empty = child.tag == "forward" or child.find("rest") is not None and child.get("print-object") == "no"
        if not (mine and empty and at <= start and start + need <= at + length):
            voice = child.findtext("voice") or voice if mine else voice
            at += length
            continue
        pieces = [(start - at, None), *((LENGTH[name], name) for name in names), (at + length - start - need, None)]
        if any((size * divisions).denominator != 1 for size, _name in pieces):
            return False
        place = list(measure).index(child)
        measure.remove(child)
        for size, name in pieces:
            if not size:
                continue
            if name is None:
                node = copy.deepcopy(child)
                node.find("duration").text = str(int(size * divisions))
                if node.tag == "note":          # a part of a hidden rest has no value of its own
                    for gone in [n for n in node if n.tag in ("type", "dot")]:
                        node.remove(gone)
            else:
                node = ET.Element("note")
                ET.SubElement(node, "rest")
                ET.SubElement(node, "duration").text = str(int(size * divisions))
                ET.SubElement(node, "voice").text = child.findtext("voice") or voice or "1"
                ET.SubElement(node, "type").text = name.split("_", 1)[1]
                if child.findtext("staff"):
                    ET.SubElement(node, "staff").text = child.findtext("staff")
            measure.insert(place, node)
            place += 1
        return True
    return False


class Pictures:
    """The pages of a reading, asked about one hole at a time."""

    def __init__(self, tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]]):
        self.tree, self.spans, self.pages = tree, spans, pages
        self.shapes: dict[int, dict[str, list[np.ndarray]]] | None = None
        self.bars: dict[int, dict[tuple[int, int], list]] = {}

    def _at(self, part: ET.Element, staff: int, index: int):
        """(grey picture, the bar, the page's rests), or None."""
        from .staff_text import bars_of

        span = next((s for s in self.spans if s.first_measure <= index < s.first_measure + s.measures), None)
        if span is None or span.page not in self.pages:
            return None
        reading, gray = self.pages[span.page]
        if span.page not in self.bars:
            held = self.bars[span.page] = {}
            for bar in bars_of(self.tree, span, reading):
                if bar.measure is not None and bar.row is not None and bar.box:
                    held.setdefault((bar.row, bar.measure), []).append(bar)
        row = next((k for k, (one, number) in enumerate(witness.staves_on(witness._staves(self.tree), span))
                    if one is part and number == staff), None)
        found = self.bars[span.page].get((row, index), [])
        if self.shapes is None:
            self.shapes = templates(self.pages)
        return (gray, found[0], self.shapes.get(span.page, {})) if len(found) == 1 else None

    def printed(self, part: ET.Element, staff: int, index: int, start: Fraction, length: Fraction) -> list[str] | None:
        at = self._at(part, staff, index)
        return printed(at[0], at[1], start, start + length, at[2]) if at else None

    def absent(self, part: ET.Element, staff: int, index: int, start: Fraction, length: Fraction) -> bool:
        at = self._at(part, staff, index)
        return bool(at) and absent(at[0], at[1], start, start + length, at[2])
