"""What a page's own drawing prints, written into the file.

Where a PDF was exported from a notation program and never printed, the page
is not only a picture: `vector.read` hands out its lines, boxes and
characters.  This module turns some of them into music and writes it:

- **rehearsal marks**: an outlined box with one to three letters or digits
  in it, over a staff, put on the bar that starts under it;
- **hairpins**: two lines from one point, or two lines that open, with the
  pieces of one hairpin broken over a line end joined again;
- **noteheads**: one character of a music font is one head, so every head
  drawn with the character of a cross is a cross;
- **fermatas**: a character the first engine's detector calls a fermata,
  over a rest as well as over a note;
- **double and final barlines** (`drawn_lines`): two thin lines of one
  height side by side, or a thin one and a thick one;
- **a clef read as a repeat**: a repeat the file opens where the page draws
  a clef is taken out.

Each is a thing the first engine's file gets wrong in ways nothing counts:
its detector has no class for a rehearsal mark (they are found in the
picture by shape and placed by counting barlines, `marks.py`), it boxes a
hairpin but not the open piece that carries one on to the next line, it has
one class for a black head of any shape, and its file keeps a fermata only
over a note.

The rule is the project's: what the page certainly prints is written and
listed.  A drawing is as certain as a page gets, so these are written, each
as a resolved doubt that says what the file held before.  Two things are
*not* certain, and are checked every time.  What a drawn thing is: no table
of fonts is kept (one program's characters arrive renumbered by whatever
printed the PDF), so a character or a pair of lines is believed only where
the detector's own boxes lie on it (`vector.glyph_classes`, `confirmed`).
And the bar: a mark or a hairpin end over a place the file has no known bar
for (`places`) is not written and is an open doubt.

A scan has no drawing.  Two things are done for one: the boxed rehearsal
letters `marks.py` finds in the picture are put on the bar that starts under
each (`place_letters`: the same `places`, in place of counting barlines), and
a fermata the detector saw and its file lacks is an open doubt.

`layers` touches files; the rest are pure functions over a tree, the pages'
readings and their layers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Collection, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn_lines, marks as marks_mod, places, vector, witness

KIND = "written-as-printed"
MARKS = "rehearsal-marks"
MARKS_DRAWN = "rehearsal marks put where the original draws them"
HAIRPINS_DRAWN = "hairpins written as the original draws them"

POINT = 1.0   # a PDF point, in the layer's own unit before scaling; see `_pt`


def _pt(layer: vector.Layer, points: float) -> float:
    return points * layer.scale


def layers(source, spans: Sequence, images: Mapping[int, object]) -> dict[int, vector.Layer]:
    """page -> the drawing of that page of `source`, for the pages that have
    one that lies on the picture the first engine read (`images`: a file or
    an array per page)."""
    import numpy as np

    out: dict[int, vector.Layer] = {}
    if not isinstance(source, (str, Path)) or Path(source).suffix.lower() != ".pdf":
        return out
    for span in spans:
        image = images.get(span.page)
        if image is None:
            continue
        if not isinstance(image, np.ndarray):
            from PIL import Image

            with Image.open(image) as picture:
                image = np.asarray(picture.convert("L"))
        layer = vector.read(source, span.page, image.shape[1], image.shape[0])
        if layer is not None and vector.registered(layer, image < 128):
            out[span.page] = layer
    vector.same_signs(out)
    series = marks_mod.lettered(text for layer in out.values() for _box, text, _round in _framed(layer))
    for layer in out.values():
        layer.lettered = series
    return out


# ---------------------------------------------------------------- rehearsal marks

@dataclass(frozen=True)
class Mark:
    text: str
    x: float       # the box's middle
    y: float
    width: float
    height: float
    round: bool = False        # in a circle
    run: int = 0               # which run of letters: each movement has its own


def _framed(layer: vector.Layer) -> list[tuple[vector.Box, str, bool]]:
    """Each frame that holds one to three letters or digits and nothing
    else, what it holds and whether it is a circle: an outlined rectangle no
    wider than three times its height, or a circle."""
    out = []
    rings = {id(box) for box in layer.rings}
    for box in [*layer.boxes, *layer.rings]:
        width, height = box.x1 - box.x0, box.y1 - box.y0
        if box.filled or height < _pt(layer, 6) or height > _pt(layer, 30) \
                or width > 3 * height or width < 0.4 * height:
            continue
        inside = sorted((g for g in layer.glyphs
                         if box.x0 <= g.x <= box.x1 and box.y0 <= g.y <= box.y1 + 0.1 * height),
                        key=lambda g: g.x)
        text = "".join(g.text for g in inside)
        if 1 <= len(text) <= 3 and text.isalnum() and text.isascii():
            out.append((box, text, id(box) in rings))
    return out


def rehearsal_marks(layer: vector.Layer) -> list[Mark]:
    """The framed marks a page draws (`_framed`), in reading order left to
    right.  A box holds what has the shape of a mark (`marks.shaped`; a boxed
    "BD" is a change of instrument).  A circle holds a number: on four pieces
    of two sets, one publisher's, every circled text was a bar's number, and
    none was written or said before 2027-01-01."""
    out: list[Mark] = []
    for box, text, ring in _framed(layer):
        if not (text.isdigit() if ring else marks_mod.shaped(text) or text in layer.lettered):
            continue
        mark = Mark(text, (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2,
                    box.x1 - box.x0, box.y1 - box.y0, ring)
        if not (ring and any(m.round and m.text == text and abs(m.x - mark.x) + abs(m.y - mark.y)
                             < 0.2 * mark.width for m in out)):     # a circle drawn twice
            out.append(mark)
    return out


def bar_under(mark: Mark, bars: Sequence[places.Bar]) -> places.Bar | None:
    """The bar a rehearsal mark is drawn for, or None where the file has no
    known bar there.  A mark belongs to a barline: it is the bar whose left
    end is within two staff spaces and half the box of the mark's middle.
    At the head of a line there is no barline to stand over and the mark is
    drawn over the clef, or pushed right by a word beside it: there it is
    the line's first bar, where the box starts no more than ten staff spaces
    into it.  (Further in, it is over the middle of what the file holds as
    one bar and the page as two: 2 marks of a part's 30, both over a bar the
    file had run into the one before.)"""
    row = places.line_at(bars, mark.y, above=True)
    if not row:
        return None
    space = places.space(row)
    reach = 2 * space + mark.width / 2
    near = places.bar_starting_at(row, mark.x, reach)
    if near is not None:
        return near
    first = row[0]
    left = mark.x - mark.width / 2
    if first.x0 - 12 * space <= mark.x and left <= first.x0 + 10 * space \
            and mark.x < first.x1 - reach:
        return first
    return None


# ---------------------------------------------------------------- hairpins

@dataclass(frozen=True)
class Piece:
    """Two lines that open or close: `left` and `right` are how far apart
    they are at each end (0 where they meet)."""

    x0: float
    x1: float
    y: float
    left: float
    right: float

    @property
    def grows(self) -> bool:
        return self.right > self.left


@dataclass(frozen=True)
class Hairpin:
    """A crescendo (`grows`) or diminuendo from one place to another; each
    place is (page, x, y).  Several pieces where a line end broke it."""

    grows: bool
    start: tuple[int, float, float]
    stop: tuple[int, float, float]
    pieces: int = 1
    niente: bool = False      # a small circle at its closed end


def hairpin_pieces(layer: vector.Layer) -> list[Piece]:
    """Each pair of drawn lines that is a hairpin or a piece of one, top to
    bottom, left to right: two lines over the same stretch (ends within a
    point), at least six points long, never crossing, no further apart than
    twelve points, and at least a point further apart at one end than at the
    other (staff lines, and the two lines of a tuplet bracket, are parallel).

    A shorter pair (two points at least) is one only where it is open at
    both ends and drawn with the pen of a longer one on the page: the end of
    a hairpin whose tip is hidden behind the dynamic before it, with a
    barline close after."""
    near, out = _pt(layer, 1.0), []
    pens: list[float] = []
    short: list[tuple[Piece, float]] = []
    lines = sorted((s for s in layer.strokes if s.x1 - s.x0 >= _pt(layer, 2)
                    and abs(s.y1 - s.y0) < 0.3 * (s.x1 - s.x0)), key=lambda s: (s.x0, s.x1))
    used: set[int] = set()
    for i, a in enumerate(lines):
        if i in used:
            continue
        for j in range(i + 1, len(lines)):
            b = lines[j]
            if b.x0 - a.x0 > near:
                break
            if j in used or abs(b.x1 - a.x1) > near:
                continue
            left, right = b.y0 - a.y0, b.y1 - a.y1
            if abs(left) < near / 2:           # they meet, give or take the pen
                left = 0.0
            if abs(right) < near / 2:
                right = 0.0
            if left * right < 0:               # they cross
                continue
            left, right = abs(left), abs(right)
            if max(left, right) > _pt(layer, 12) or max(left, right) < _pt(layer, 1.5) \
                    or abs(left - right) < _pt(layer, 1.0):
                continue
            piece = Piece(a.x0, a.x1, (a.y0 + a.y1 + b.y0 + b.y1) / 4, left, right)
            if a.x1 - a.x0 < _pt(layer, 6):
                if min(left, right) > _pt(layer, 1.0) and abs(a.width - b.width) < near / 10:
                    used.update((i, j))
                    short.append((piece, a.width))
                    break
                continue
            used.update((i, j))
            out.append(piece)
            pens.append(a.width)
            break
    out += [piece for piece, pen in short if any(abs(pen - width) < near / 10 for width in pens)]
    return sorted(out, key=lambda p: (p.y, p.x0))


def hairpins(drawn: Mapping[int, vector.Layer], order=None) -> list[Hairpin]:
    """The hairpins of the pages, pieces joined: a crescendo whose lines are
    already apart where it starts is the rest of the one before it, and a
    diminuendo whose lines have not met where it ends runs on into the one
    after -- on another line of music: one further right at the same height is
    another hairpin, its tip hidden behind a dynamic, and starts where its
    lines would meet.  `order` puts a page's pieces in reading order (default: top to
    bottom by their height on the page)."""
    out: list[Hairpin] = []
    running = None       # index in `out` of a hairpin the next piece may carry on
    for page in sorted(drawn):
        layer = drawn[page]
        shut = _pt(layer, 0.5)
        pieces = hairpin_pieces(layer)
        if order is not None:
            pieces = order(page, pieces)
        for piece in pieces:
            start, stop = (page, piece.x0, piece.y), (page, piece.x1, piece.y)
            beside = running is not None and out[running].stop[0] == page \
                and abs(out[running].stop[2] - piece.y) < _pt(layer, 10) \
                and piece.x0 > out[running].stop[1]
            if piece.grows:
                carries = piece.left > shut and running is not None and out[running].grows \
                    and not beside
                if beside and piece.left > shut:
                    tip = piece.x0 - piece.left * (piece.x1 - piece.x0) / (piece.right - piece.left)
                    start = (page, max(tip, piece.x0 - _pt(layer, 15)), piece.y)
            else:
                carries = running is not None and not out[running].grows and not beside
            if carries:
                held = out[running]
                out[running] = Hairpin(held.grows, held.start, stop, held.pieces + 1)
            else:
                out.append(Hairpin(piece.grows, start, stop))
                running = len(out) - 1
            if not piece.grows and piece.right <= shut:
                running = None             # a diminuendo that has closed is over
    return out


def _rehearsal(text: str, round: bool = False) -> ET.Element:
    direction = ET.Element("direction", {"placement": "above"})
    kind = ET.SubElement(direction, "direction-type")
    ET.SubElement(kind, "rehearsal", {"enclosure": "circle" if round else "rectangle"}).text = text
    return direction


def _only(direction: ET.Element, tag: str) -> bool:
    kinds = direction.findall("direction-type")
    return bool(kinds) and all(len(kind) and all(child.tag == tag for child in kind)
                               for kind in kinds)


def _page_measures(part: ET.Element, span) -> list[ET.Element]:
    return part.findall("measure")[span.first_measure:span.first_measure + span.measures]


def place_rehearsal_marks(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                          drawn: Mapping[int, vector.Layer]) -> list[dict]:
    """Put each page's drawn rehearsal marks on the bars they are drawn
    over, in place of any the file has on that page.  Changes `tree`;
    returns the fields of one doubt per page that draws any: resolved where
    marks were put in, open (and naming them) for those whose bar the file
    does not have.

    A page's marks are all refused, and the file left as it was, if two
    would share a bar or come out of order: marks ascend through a piece,
    and a mapping that breaks that is wrong however good each place looked
    (`retype._place_marks` has the history).
    """
    staves = witness._staves(tree)
    out: list[dict] = []
    for span in spans:
        layer = drawn.get(span.page)
        if layer is None:
            continue
        marks = rehearsal_marks(layer)
        if not marks:
            continue
        bars = places.on_page(tree, span, readings.get(span.page))
        rows = places.lines(bars)

        def order(mark: Mark) -> tuple:
            row = places.line_at(bars, mark.y, above=True)
            at = next((k for k, r in enumerate(rows) if row and r[0] is row[0]), len(rows))
            return (at, mark.x)

        marks.sort(key=order)
        placed = [(mark, bar_under(mark, bars)) for mark in marks]
        known = [(mark, bar) for mark, bar in placed if bar is not None]
        lost = [mark.text for mark, bar in placed if bar is None]
        said = " ".join(mark.text for mark in marks)
        tangled = any(b[1].index <= a[1].index for a, b in zip(known, known[1:])
                      if a[1].row == b[1].row)
        if tangled or not known:
            why = ("would share a bar or come out of order" if tangled
                   else "are drawn over places the reading has no known bar for")
            out.append({"kind": MARKS, "page": span.page, "resolved": "",
                        "detail": f"the original draws {len(marks)} rehearsal mark(s) ({said}) "
                                  f"and they {why}; none was moved or put in",
                        "suggestions": [f"write in the rehearsal marks {said}"]})
            continue
        had: dict[int, list[str]] = {}
        parts = {id(part): part for part, _n in staves}
        for part in parts.values():
            for index, measure in enumerate(_page_measures(part, span), span.first_measure):
                for direction in list(measure.findall("direction")):
                    if _only(direction, "rehearsal"):
                        had.setdefault(index, []).append(
                            "".join(direction.itertext()).strip())
                        measure.remove(direction)
        same = 0
        for mark, bar in known:
            part = staves[bar.row][0]
            measure = part.findall("measure")[bar.index]
            same += mark.text in had.get(bar.index, ())
            at = 0
            for k, child in enumerate(measure):
                if child.tag in ("print", "attributes"):
                    at = k + 1
            measure.insert(at, _rehearsal(mark.text, mark.round))
        before = sum(len(v) for v in had.values())
        detail = (f"the original draws {len(marks)} rehearsal mark(s) ({said}); {len(known)} put on "
                  f"the bar each is drawn over.  The reading had {before} on this page, placed "
                  f"by counting barlines in the picture, {same} of them on that bar")
        if lost:
            detail += (f"; {' '.join(lost)} stand(s) over a place the reading has no known bar "
                       "for and is not written")
        out.append({"kind": MARKS, "page": span.page, "resolved": MARKS_DRAWN, "detail": detail,
                    "suggestions": []})
        if lost:
            out.append({"kind": MARKS, "page": span.page, "resolved": "",
                        "detail": f"rehearsal mark(s) {' '.join(lost)} are drawn on this page "
                                  "over a place the reading has no known bar for (a bar may be "
                                  "missing there); not written",
                        "suggestions": [f"write in the rehearsal mark(s) {' '.join(lost)}"]})
    return out


def _wedge(kind: str, niente: bool = False) -> ET.Element:
    direction = ET.Element("direction", {"placement": "below"})
    said = {"type": kind, "niente": "yes"} if niente else {"type": kind}
    ET.SubElement(ET.SubElement(direction, "direction-type"), "wedge", said)
    return direction


def _ticks(note: ET.Element) -> int:
    text = (note.findtext("duration") or "").strip()
    try:
        return int(float(text)) if text else 0
    except ValueError:
        return 0


def _sounds(measure: ET.Element, number: int) -> list[ET.Element]:
    """The notes and rests of one staff that take time, in the file's order:
    no grace note, no second note of a chord."""
    return [n for n in measure.findall("note")
            if n.find("grace") is None and n.find("chord") is None
            and (n.findtext("staff") or "1").strip() == str(number)]


def _signs(bar: places.Bar, furthest: bool = False) -> list[float]:
    """The middle of each note column and rest the reader kept in a bar,
    left to right; heads within half a head of each other are one column,
    and its middle its first head's (its last one's, where `furthest`)."""
    boxes = sorted((t["box"] for t in bar.tokens if "box" in t
                    and witness._real(t) >= witness.REAL
                    and witness._value(t, "grace") in (None, "none")
                    and str(witness._value(t, "cls") or "").startswith(("note_", "rest_"))),
                   key=lambda box: box[0])
    out: list[float] = []
    width = 0.0
    for box in boxes:
        middle = (box[0] + box[2]) / 2
        if out and middle - out[-1] < 0.5 * max(width, box[2] - box[0]):
            if furthest:
                out[-1] = max(out[-1], middle)
            continue
        out.append(middle)
        width = box[2] - box[0]
    return out


def _starts(measure: ET.Element, sounds: Sequence[ET.Element]) -> list[ET.Element]:
    """One note or rest for each time one of `sounds` starts, in order of
    time: the first in the file of those that start together."""
    out: dict[int, ET.Element] = {}
    at = 0
    for child in measure:
        if child.tag == "note" and child.find("grace") is None and child.find("chord") is None:
            if any(child is note for note in sounds):
                out.setdefault(at, child)
            at += _ticks(child)
        elif child.tag in ("backup", "forward"):
            at += _ticks(child) * (1 if child.tag == "forward" else -1)
    return [out[time] for time in sorted(out)]


def slot(measure: ET.Element, number: int, bar: places.Bar, x: float, lean: float
         ) -> ET.Element | None:
    """The note or rest of `measure` a place `x` in its bar comes before:
    the first whose sign on the page stands right of `x - lean`; None for
    the end of the bar.  The page's signs and the file's are paired in order
    where they are as many (one voice, or the first of two, or all of them
    together, one sign to each time something starts: two voices' signs at
    one time stand at one place); where they are not, the place is read off
    the bar's width against the file's time."""
    sounds = _sounds(measure, number)
    first_voice = []
    for child in measure:
        if child.tag == "backup":
            break
        if any(child is note for note in sounds):
            first_voice.append(child)
    signs = _signs(bar)
    for voice in (sounds, first_voice):
        if signs and len(signs) == len(voice):
            for middle, note in zip(signs, voice):
                if middle > x - lean:
                    return note
            return None
    together = _starts(measure, sounds)
    if signs and len(signs) == len(together):
        return next((note for middle, note in zip(_signs(bar, furthest=True), together)
                     if middle > x - lean), None)
    if not first_voice:
        return None
    total = sum(_ticks(n) for n in first_voice)
    left = signs[0] if signs else bar.x0
    if total <= 0 or bar.x1 <= left:
        return first_voice[0] if x - lean <= left else None
    wanted = (x - lean - left) / (bar.x1 - left) * total
    at = 0
    for note in first_voice:
        if at >= wanted:
            return note
        at += _ticks(note)
    return None


def _put(measure: ET.Element, before: ET.Element | None, direction: ET.Element,
         ahead: bool = False) -> None:
    """Insert `direction` before a note (at the end of the bar for None);
    `ahead` puts it before a dynamic that stands at that note too, so that a
    hairpin stops and then the dynamic it leads to is stated."""
    children = list(measure)
    for at, child in enumerate(children):
        if child is before:
            while ahead and at and children[at - 1].tag == "direction" \
                    and _only(children[at - 1], "dynamics"):
                at -= 1
            measure.insert(at, direction)
            return
    measure.insert(_end_of(measure), direction)


def _end_of(measure: ET.Element) -> int:
    """Where in a measure the time is its end: before a closing barline, or,
    where the last voice written stops sooner than another, after the last
    thing of the one that goes furthest."""
    last = len(measure)
    while last and measure[last - 1].tag == "barline" \
            and measure[last - 1].get("location", "right") == "right":
        last -= 1
    time = furthest = end = 0
    for index, child in enumerate(list(measure)[:last]):
        if child.tag == "note" and child.find("grace") is None and child.find("chord") is None:
            time += _ticks(child)
        elif child.tag in ("backup", "forward"):
            time += _ticks(child) * (1 if child.tag == "forward" else -1)
        if time >= furthest:
            furthest, end = time, index + 1
    return last if time >= furthest else end


def _bar_for(bars: Sequence[places.Bar], x: float, y: float
             ) -> tuple[places.Bar | None, bool]:
    """The bar a hairpin's end is under (or over), and whether it is known:
    on the nearest staff, the bar that holds the place.  Where the place is
    in the margin, or over a stretch of the line the file has no known bar
    for, the nearest bar of that line, and False: a hairpin does not leave
    its line, so it is at most the bars of that stretch out."""
    row = places.line_at(bars, y)
    if not row:
        return None, False
    found = places.bar_at(row, x)
    if found is not None:
        return found, True
    nearest = min(row, key=lambda bar: min(abs(bar.x0 - x), abs(bar.x1 - x)))
    away = min(abs(nearest.x0 - x), abs(nearest.x1 - x))
    margin = x < row[0].x0 or x > row[-1].x1
    # between two bar boxes that do not quite meet is in one of them
    return nearest, away <= (4 if margin else 1) * places.space(row)


def _index(measure: ET.Element, child: ET.Element) -> int:
    return next(at for at, found in enumerate(measure) if found is child)


# How much of what the detector called a hairpin must lie on drawn pieces.
CONFIRMED = 0.8


def confirmed(drawn: Mapping[int, vector.Layer],
              seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> tuple[int, int]:
    """(hairpins the first engine's detector boxed on the drawn pages, how
    many of those lie on a drawn piece).  A program may draw a hairpin some
    other way than as two lines -- then the layer shows none, and taking the
    file's own out on its word would lose every one of them.  So the pieces
    are believed only when the detector's boxes lie on them."""
    boxes = lying = 0
    for page, layer in drawn.items():
        pieces = hairpin_pieces(layer)
        for name, box in seen.get(page) or ():
            if not name.startswith("hairpin"):
                continue
            boxes += 1
            width, middle = box[2] - box[0], (box[1] + box[3]) / 2
            for piece in pieces:
                shared = min(box[2], piece.x1) - max(box[0], piece.x0)
                if shared >= 0.5 * min(width, piece.x1 - piece.x0) \
                        and abs(piece.y - middle) <= max(box[3] - box[1], _pt(layer, 6)):
                    lying += 1
                    break
    return boxes, lying


def _with_niente(found: Sequence[Hairpin], drawn: Mapping[int, vector.Layer],
                 by_page: Mapping[int, Sequence[places.Bar]], look) -> list[Hairpin]:
    """The hairpins, those with a small circle at their closed end marked."""
    from dataclasses import replace

    from .drawn_rolls import page_space

    tips = [(*(h.start if h.grows else h.stop), h.grows) for h in found]
    spaces = {page: page_space(by_page.get(page) or [], layer) for page, layer in drawn.items()}
    circled = drawn_lines.rings(drawn, tips, spaces, look)
    return [replace(h, niente=n in circled) for n, h in enumerate(found)]


def _dynamic_before(bar: places.Bar, hairpin: Hairpin) -> float | None:
    """The middle of the dynamic a hairpin leads on from: the one the reader
    boxed in its first bar, on the hairpin's own height, that ends within a
    space and a half of its tip.  (`pp` and a crescendo after it are one
    instruction, from one note; the wider the dynamic the further right the
    tip, and 21 pixels of `pp` put the tip past the note it is under.)"""
    _page, x, y = hairpin.start
    found = [t["box"] for t in bar.tokens if "box" in t
             and str(witness._value(t, "cls") or "").startswith("dynam_")
             and t["box"][1] - bar.space <= y <= t["box"][3] + bar.space
             and t["box"][0] < x and abs(t["box"][2] - x) <= 1.5 * bar.space]
    return max((box[0] + box[2]) / 2 for box in found) if found else None


def write_hairpins(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                   drawn: Mapping[int, vector.Layer],
                   seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
                   look=None) -> list[dict]:
    """Write the hairpins the pages draw in place of the file's, on the
    pages that have a drawing.  Changes `tree` (only `<direction>`s that
    hold a `<wedge>` and nothing else); returns the fields of one resolved
    doubt per page that says what was drawn and what the file had, and an
    open one for any hairpin an end of which stands where the file has no
    known bar.

    Nothing is done unless the drawing is shown to draw hairpins as two
    lines: `seen` is each page's detections as (class, box), and at least
    one of the detector's hairpins, and four in five of them, must lie on a
    drawn piece (`confirmed`).

    A hairpin starts at the first note or rest whose sign stands right of a
    point one and a half staff spaces left of its tip; one that starts close
    after a dynamic (`_dynamic_before`) starts where the dynamic does, at the
    sign no more than three quarters of a space left of the dynamic's middle.
    It stops before the first that stands right of its end.  One with the small circle
    of niente at its tip (`drawn_lines.rings`; `look` draws a piece of a page
    large) says so.
    """
    staves = witness._staves(tree)
    if not staves or not drawn:
        return []
    boxes, lying = confirmed(drawn, seen)
    if not lying or lying < CONFIRMED * boxes:
        return []
    by_page = {span.page: places.on_page(tree, span, readings.get(span.page))
               for span in spans if span.page in drawn}
    span_of = {span.page: span for span in spans}

    def order(page: int, pieces: Sequence[Piece]) -> list[Piece]:
        rows = places.lines(by_page.get(page) or [])

        def key(piece: Piece) -> tuple:
            row = places.line_at(by_page.get(page) or [], piece.y)
            at = next((k for k, r in enumerate(rows) if row and r[0] is row[0]), len(rows))
            return (at, piece.x0)
        return sorted(pieces, key=key)

    found = _with_niente(hairpins(drawn, order), drawn, by_page, look)
    held: dict[int, int] = {}
    for page in drawn:
        if page not in span_of:
            continue
        for part in {id(p): p for p, _n in staves}.values():
            for measure in _page_measures(part, span_of[page]):
                for direction in list(measure.findall("direction")):
                    if _only(direction, "wedge"):
                        kind = direction.find("direction-type/wedge").get("type")
                        held[page] = held.get(page, 0) + (kind != "stop")
                        measure.remove(direction)
    written: dict[int, list[str]] = {}
    lost: dict[int, list[str]] = {}
    near: dict[int, int] = {}
    for hairpin in found:
        name = "crescendo" if hairpin.grows else "diminuendo"
        placed = [_bar_for(by_page.get(page) or [], x, y)
                  for page, x, y in (hairpin.start, hairpin.stop)]
        ends = [bar for bar, _known in placed]
        page = hairpin.start[0]
        if ends[0] is None or ends[1] is None or ends[1].index < ends[0].index \
                or ends[0].row != ends[1].row:
            lost.setdefault(page, []).append(name)
            continue
        part, number = staves[ends[0].row]
        measures = part.findall("measure")
        first, last = measures[ends[0].index], measures[ends[1].index]
        space = max(ends[0].space, ends[1].space)
        led = _dynamic_before(ends[0], hairpin)
        begin = slot(first, number, ends[0], *((hairpin.start[1], 1.5 * space) if led is None
                                               else (led, 0.75 * space)))
        end = slot(last, number, ends[1], hairpin.stop[1], 0.5 * space)
        if begin is None and end is None and first is last:     # under the bar's last sound
            begin = next(iter(_starts(first, _sounds(first, number))[::-1]), None)
        opening = _wedge(name, hairpin.niente and hairpin.grows)
        closing = _wedge("stop", hairpin.niente and not hairpin.grows)
        _put(first, begin, opening)
        _put(last, end, closing, ahead=True)
        if first is last and _index(first, closing) < _index(first, opening):
            # it would stop before it starts: after the note it starts on, then
            first.remove(closing)
            at = _index(first, opening) + 1
            while at < len(first) and first[at].tag != "note":
                at += 1
            while at + 1 < len(first) and first[at + 1].tag == "note" \
                    and first[at + 1].find("chord") is not None:
                at += 1
            first.insert(min(at + 1, len(first)), closing)
        numbers = (first.get("number"), last.get("number"))
        unsure = not all(known for _bar, known in placed)
        near[page] = near.get(page, 0) + unsure
        written.setdefault(page, []).append(
            f"{name} bar {numbers[0]}" + (f" to {numbers[1]}" if numbers[1] != numbers[0] else "")
            + ((" from nothing" if hairpin.grows else " to nothing") if hairpin.niente else "")
            + (" (nearest bar)" if unsure else ""))
    out = []
    for page in sorted(drawn):
        if not written.get(page) and not lost.get(page) and not held.get(page):
            continue
        count = len(written.get(page, [])) + len(lost.get(page, []))
        detail = (f"the original draws {count} hairpin(s) that start on it; "
                  f"{len(written.get(page, []))} written where they are drawn "
                  f"({', '.join(written.get(page, [])) or 'none'}), in place of the "
                  f"{held.get(page, 0)} the reading had on this page")
        if near.get(page):
            detail += (f"; {near[page]} of them has an end over a stretch of its line the "
                       "reading has no known bar for, and is put at the nearest bar it has")
        out.append({"kind": KIND, "page": page, "resolved": HAIRPINS_DRAWN, "detail": detail,
                    "suggestions": []})
        if lost.get(page):
            out.append({"kind": KIND, "page": page, "resolved": "",
                        "detail": f"{len(lost[page])} hairpin(s) drawn on this page "
                                  f"({', '.join(lost[page])}) have an end where the reading has "
                                  "no known bar; not written",
                        "suggestions": ["write the hairpin(s) in from the original"]})
    return out

# ---------------------------------------------------------------- noteheads

HEADS = "noteheads-as-printed"        # `noteheads.WRITTEN`: the kind heads are listed under
HEADS_DRAWN = "noteheads written as the original draws them"
DIAMOND = "diamond"
# A character is given a shape when this much of its heads have it, of at least this many.
SAME_SHAPE, FEWEST_HEADS = 0.8, 3
POINTED = frozenset({"diamond", "triangle", "inverted triangle"})


def diamond(page, box: Sequence[float]) -> str | None:
    """"hollow" or "filled" for a head that is a diamond (`noteheads.diamond`)."""
    from . import noteheads

    return noteheads.diamond(page, box)


def _picture(image):
    import numpy as np

    if isinstance(image, np.ndarray):
        return image
    from PIL import Image

    with Image.open(image) as picture:
        return np.asarray(picture.convert("L"))


def _box_of(glyph: vector.Glyph, offsets: Sequence[float]) -> list[float]:
    return [glyph.x + offsets[0], glyph.y + offsets[1], glyph.x + offsets[2], glyph.y + offsets[3]]


def head_characters(drawn: Mapping[int, vector.Layer],
                    seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
                    images: Mapping[int, object]) -> dict[tuple[str, int], tuple[str, str | None]]:
    """What head each notehead character of the drawing is: character ->
    (MusicXML's name for it, "no" where it is hollow on purpose).

    A character is a notehead where the detector boxed its glyphs as notes
    (`vector.glyph_classes`).  Its shape is read off every one of its glyphs
    together (`noteheads.shape`, `diamond`), each in the box the detector
    draws round such a head, and it is given a name when four in five of at
    least three agree: an ordinary head, a cross, a triangle point down or
    up, a diamond, each of the last three black or hollow
    (`noteheads.triangle`: a drawn part's 57 triangles point up, black and
    hollow, came back ordinary until 2026-12-20).  One glyph alone can be misjudged -- a thin cross under a beam,
    a head on a staff line; the same character 1,257 times cannot be 43 times
    another head.  A character none of that names (a circle with a cross in
    it) is left out."""
    from collections import Counter

    from . import noteheads

    classes = vector.glyph_classes(drawn, seen)
    heads = {key: offsets for key, (name, offsets) in classes.items()
             if vector.kind(name) == "note"}
    votes: dict[tuple[str, int], Counter] = {key: Counter() for key in heads}
    for page, layer in drawn.items():
        image = images.get(page)
        if image is None:
            continue
        picture = _picture(image)
        for glyph in layer.glyphs:
            if glyph.key not in heads:
                continue
            box = _box_of(glyph, heads[glyph.key])
            found = diamond(picture, box)
            if found:
                votes[glyph.key][(DIAMOND, "no" if found == "hollow" else None)] += 1
                continue
            pointed = noteheads.triangle(picture, box)
            if pointed:
                votes[glyph.key][(pointed[0], "no" if pointed[1] == noteheads.HOLLOW else None)] += 1
                continue
            votes[glyph.key][(noteheads.shape(picture, box, "quarter"), None)] += 1
    out = {}
    for key, counted in votes.items():
        total = sum(counted.values())
        if total < FEWEST_HEADS:
            continue
        (shape, filled), n = counted.most_common(1)[0]
        # A tie or a stem through a diamond's or a triangle's corner makes
        # that glyph a shape of no name, never another named one: a drawn
        # part's black diamonds were 6 diamonds and 2 "other" of 8.  Those
        # are left out of the count for these shapes only (a circled cross is
        # a cross 24 times and "other" 10, and is no cross).
        if shape in POINTED:
            total -= counted[(noteheads.OTHER, None)]
        if n >= SAME_SHAPE * total and n * 2 > sum(counted.values()) \
                and shape in (noteheads.ROUND, *noteheads.SHAPES):
            out[key] = (shape, filled)
    return out


def _by_character(bar, glyphs: Sequence, placed: Sequence[tuple]) -> list[tuple]:
    """(character, (onset, note)) of each note of a bar whose heads the reader
    did not box one for one, or [].  In a triplet the engine boxes the middle
    head as the figure 3, so a bar of crosses kept one ordinary head and
    nothing said so (2027-01-01).  Only where the page draws as many named
    heads in the bar as the file has notes, one after another, and each
    stands as high as its note beside the others."""
    from . import noteheads

    room = 3 * bar.space
    here = sorted((g for g in glyphs if bar.x0 <= g.x <= bar.x1
                   and bar.top - room <= g.y <= bar.bottom + room), key=lambda g: g.x)
    placed = sorted(placed, key=lambda one: one[0])
    heights = [noteheads._height(noteheads._line(note)) for _onset, note in placed]
    if not here or len(here) != len(placed) or None in heights \
            or len({onset for onset, _note in placed}) != len(placed) \
            or any(b.x - a.x < bar.space for a, b in zip(here, here[1:])):
        return []
    apart = [(bar.bottom - g.y) / (bar.space / 2) - h for g, h in zip(here, heights)]
    return list(zip(here, placed)) if max(apart) - min(apart) < 0.8 else []


def write_heads(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                drawn: Mapping[int, vector.Layer],
                seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
                images: Mapping[int, object]) -> tuple[list[dict], set[tuple[str, int]]]:
    """Give each note the head its character is (`head_characters`), where
    the file has another.  Changes `tree` (`<notehead>` only); returns the
    fields of a resolved doubt for each bar changed, and the bars (part id,
    measure index) every head of which is now a named character -- an
    earlier doubt that a head there may be another shape is answered.

    A note the reader boxed and paired with it (`noteheads.pair`) is touched
    where it has a black value, or a hollow one (half, whole) and the
    character is a hollow diamond or triangle: a half note's ordinary head is
    another character than a quarter's and says nothing, but on a drawn part
    the hollow diamonds and triangles were all half notes and were all left
    ordinary.
    """
    from . import noteheads

    names = head_characters(drawn, seen, images)
    if not names:
        return [], set()
    staves = witness._staves(tree)
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    out: list[dict] = []
    settled: set[tuple[str, int]] = set()
    counts = {key: sum(1 for layer in drawn.values() for g in layer.glyphs if g.key == key)
              for key in names}
    for span in spans:
        layer = drawn.get(span.page)
        if layer is None:
            continue
        glyphs = [g for g in layer.glyphs if g.key in names]
        for bar in places.on_page(tree, span, readings.get(span.page)):
            part, number = staves[bar.row]
            measure = part.findall("measure")[bar.index]
            placed = noteheads._staff_notes(measure, number, divisions[id(part)][bar.index])
            paired = [([g for g in glyphs if token["box"][0] - 3 <= g.x <= token["box"][2]
                        and token["box"][1] <= g.y <= token["box"][3]], note)
                      for token, note in noteheads.pair(bar.tokens, placed) or ()] \
                or [([glyph], note) for glyph, note in _by_character(bar, glyphs, placed)]
            if not paired:
                continue
            changed: dict[str, list] = {}
            every = True
            for inside, (onset, note) in paired:
                if len(inside) != 1:
                    every = False
                    continue
                name, filled = names[inside[0].key]
                black = (note.findtext("type") or "").strip() in noteheads.BLACK
                if not black and (name == noteheads.ROUND or not filled):
                    continue
                if noteheads._head(note) == name:
                    continue
                noteheads._set_head(note, name)
                head = note.find("notehead")
                head.attrib.pop("filled", None)
                if filled and black:
                    head.set("filled", filled)
                said = ("hollow " if filled == "no" else "") + \
                    {noteheads.CROSS: "cross", noteheads.ROUND: "ordinary",
                     **noteheads._SAID}.get(name, name)
                changed.setdefault(f"{said}, drawn {counts[inside[0].key]} times in the piece",
                                   []).append((onset, noteheads._line(note)))
            if every:
                settled.add((part.get("id"), bar.index))
            if changed:
                several = sum(1 for p, _n in staves if p is part) > 1
                what = "; ".join(f"{len(at)} head(s) at {noteheads._say(at)} with the "
                                 f"character of a {said}" for said, at in changed.items())
                out.append({"kind": HEADS, "page": span.page, "part": part.get("id"),
                            "staff": number if several else None, "measure": bar.index,
                            "number": measure.get("number"), "suggestions": [],
                            "resolved": HEADS_DRAWN,
                            "detail": f"the original draws {what}, and the reading had another head "
                                      "there; written as drawn"})
    return out, settled

# ---------------------------------------------------------------- fermatas

FERMATA_DRAWN = "fermata written as the original draws it"
FERMATA_SEEN_THERE = "fermata written where the original prints it"
# How sure the detector has to be of a box for it to count as seen: a half,
# and nine in ten for a fermata.
SEEN, FERMATA_SEEN = 0.5, 0.9


def sure_of(name: str) -> float:
    """The least confidence at which a detection of class `name` is one of
    the boxes this module is given as seen.

    A fermata is held to 0.9: the detector also calls the count over a
    multi-bar rest one.  On the 44 engraved pieces its fermata boxes were
    0.96 and more for the 20 printed; two lower ones (0.69 and 0.51 clean,
    0.39 and 0.36 photocopied) are where nothing is printed as one: the 0.69
    was looked at and is the 2 over a rest, the 0.51 was not looked at.  On
    eight real parts 0.98 to 1.0 for three, and of fourteen lower ones the
    six at a half or more (0.56 to 0.84), looked at one by one, are rest
    counts and the ends of ties."""
    return FERMATA_SEEN if name == "fermata" else SEEN
SEEN_NOT_WRITTEN = "detections-differ"     # `witness.KIND`: the reader saw what its file lacks
# What stands before <notations> in a <note>, in the order MusicXML requires.
_BEFORE_NOTATIONS = {"grace", "cue", "chord", "pitch", "rest", "unpitched", "duration", "tie",
                     "instrument", "footnote", "level", "voice", "type", "dot", "accidental",
                     "time-modification", "stem", "notehead", "notehead-text", "staff", "beam"}


def _under(measure: ET.Element, number: int, bar: places.Bar, x: float) -> ET.Element | None:
    """The note or rest of `measure` whose sign stands nearest `x`: the only
    one a bar has, or by the page's signs paired with the file's in order
    (as `slot` pairs them); None where they cannot be paired."""
    sounds = _sounds(measure, number)
    if len(sounds) == 1:
        return sounds[0]
    first_voice = []
    for child in measure:
        if child.tag == "backup":
            break
        if any(child is note for note in sounds):
            first_voice.append(child)
    signs = _signs(bar)
    for voice in (sounds, first_voice):
        if signs and len(signs) == len(voice):
            return min(zip(signs, voice), key=lambda pair: abs(pair[0] - x))[1]
    return None


def _drawn_alone_in(box: Sequence[float], layer: vector.Layer) -> bool:
    """One character of the drawing stands in the middle of a fermata's box
    and is no letter of a word: the page draws a sign there, in a font too
    rare for the vote to have named (a real part drew one fermata of its 600
    bars in a second music font, 2026-12-05)."""
    w, h = box[2] - box[0], box[3] - box[1]
    inside = [g for g in layer.glyphs
              if box[0] + 0.2 * w <= (g.x + g.right) / 2 <= box[2] - 0.2 * w
              and box[1] - 0.2 * h <= g.y <= box[3] + 0.6 * h]
    if len(inside) != 1:
        return False
    one = inside[0]
    return not any(o is not one and o.font == one.font and abs(o.y - one.y) < 0.1 * h
                   and min(abs(o.x - one.right), abs(one.x - o.right)) < 0.5 * w
                   for o in layer.glyphs)


def _rest_under(measure: ET.Element, number: int, bar: places.Bar, x: float,
                layer: vector.Layer, classes: Mapping) -> ET.Element | None:
    """In a bar of rests only, the rest under `x` by the page's own drawn
    rests, paired in order with the file's where there are as many.  A real
    part held a fermata over the second of two rests in a 9/8 bar, and the
    detector's boxes for that bar did not pair (2026-12-05).  A rest the file
    does not print (the first engine fills a bar's end with one) is no rest
    of the page's."""
    sounds = [n for n in _sounds(measure, number) if n.get("print-object") != "no"]
    if not sounds or any(n.find("rest") is None for n in sounds):
        return None
    drawn = sorted((g.x + offsets[0] + g.x + offsets[2]) / 2 for g in layer.glyphs
                   for name, offsets in [classes.get(g.key, ("", None))]
                   if name.startswith("rest_") and offsets is not None
                   and bar.x0 <= (g.x + offsets[0] + g.x + offsets[2]) / 2 <= bar.x1
                   and bar.top - bar.space <= g.y <= bar.bottom + bar.space)
    if len(drawn) != len(sounds):
        return None
    return min(zip(drawn, sounds), key=lambda pair: abs(pair[0] - x))[1]


def _stands_over(measure: ET.Element, bar: places.Bar, x: float) -> bool:
    """A fermata boxed at `x` stands over a note or rest of the bar and not
    over a barline, which three of 71 on real scans do, or over a rest of
    several bars."""
    if measure.find("attributes/measure-style/multiple-rest") is not None:
        return False
    signs = _signs(bar) or [(t["box"][0] + t["box"][2]) / 2 for t in bar.tokens if "box" in t
                            and str(witness._value(t, "cls") or "").startswith("mRest")]
    nearest = min((abs(sign - x) for sign in signs), default=None)
    if nearest is not None and nearest <= 0.6 * bar.space:
        return True
    return bar.x0 + bar.space < x < bar.x1 - bar.space and (
        nearest is not None and nearest <= (1.5 if len(signs) > 1 else 6) * bar.space)


def _has_fermata(note: ET.Element) -> bool:
    return note.find("notations/fermata") is not None


def _add_fermata(note: ET.Element, below: bool = False) -> None:
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        note.insert(sum(1 for child in note if child.tag in _BEFORE_NOTATIONS), notations)
    ET.SubElement(notations, "fermata", {"type": "inverted" if below else "upright"})


def fermatas(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
             drawn: Mapping[int, vector.Layer],
             seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Fermatas the page prints and the file lacks.  The first engine's
    detector boxes a fermata wherever it stands, and its file has only those
    over a note: on a drawn part 8 boxed, 1 written, the other 7 over rests.

    On a drawn page a fermata is written (changes `tree`: a `<fermata>` on
    the note or rest it stands over) where a character of the drawing stands
    there that the detector's boxes make a fermata (`vector.glyph_classes`):
    a resolved doubt on its bar.  Anywhere else -- a scan, or a character
    the boxes do not name -- the detector's box is believed where it was nine
    in ten sure (`sure_of`) and a note or rest stands under it
    (`_stands_over`): all 32 such boxes looked at on seven drawn parts and all
    71 on 56 real scans are fermatas (2027-01-02); until then each was a
    question.  One over a barline, or over no note that can be told, still is.
      On 44 engraved pieces that is 20 boxes
    for 20 printed, and the file already had all 20, over notes; on eight
    real parts one doubt, a fermata over a double barline that is there.
    """
    staves = witness._staves(tree)
    if not staves:
        return []
    classes = vector.glyph_classes(drawn, seen) if drawn else {}
    signs = {key: offsets for key, (name, offsets) in classes.items() if name == "fermata"}
    out: list[dict] = []
    for span in spans:
        boxes = [(list(box), False) for name, box in seen.get(span.page) or ()
                 if name == "fermata"]
        layer = drawn.get(span.page)
        for glyph in (layer.glyphs if layer is not None else ()):
            if glyph.key not in signs:
                continue
            mine = _box_of(glyph, signs[glyph.key])
            middle = ((mine[0] + mine[2]) / 2, (mine[1] + mine[3]) / 2)
            boxes = [(box, certain) for box, certain in boxes
                     if not (box[0] <= middle[0] <= box[2] and box[1] <= middle[1] <= box[3])]
            boxes.append((mine, True))
        if layer is not None:
            boxes = [(box, certain or _drawn_alone_in(box, layer)) for box, certain in boxes]
        if not boxes:
            continue
        bars = places.on_page(tree, span, readings.get(span.page))
        for box, certain in sorted(boxes, key=lambda item: (item[0][1], item[0][0])):
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            row = places.line_at(bars, y)
            bar = places.bar_at(row, x) if row else None
            if bar is None:
                continue
            part, number = staves[bar.row]
            measure = part.findall("measure")[bar.index]
            if any(_has_fermata(note) for note in measure.findall("note")) \
                    or measure.find("barline/fermata") is not None:
                continue
            note = _under(measure, number, bar, x)
            if note is None and layer is not None:
                note = _rest_under(measure, number, bar, x, layer, classes)
            several = sum(1 for p, _n in staves if p is part) > 1
            where = {"page": span.page, "part": part.get("id"),
                     "staff": number if several else None, "measure": bar.index,
                     "number": measure.get("number")}
            if certain and note is not None:
                _add_fermata(note, below=y > bar.bottom)
                what = "rest" if note.find("rest") is not None else "note"
                out.append({**where, "kind": KIND, "resolved": FERMATA_DRAWN, "suggestions": [],
                            "detail": f"the original draws a fermata over a {what} of this bar and "
                                      "the reading had none: written on it"})
            elif note is not None and _stands_over(measure, bar, x):
                _add_fermata(note, below=y > bar.bottom)
                what = "rest" if note.find("rest") is not None else "note"
                out.append({**where, "kind": KIND, "resolved": FERMATA_SEEN_THERE, "suggestions": [],
                            "detail": f"copisteria's detector saw a fermata over a {what} of this bar and "
                                      "the reading had none: written on it"})
            else:
                why = ("the original draws a fermata in this bar" if certain else
                       "copisteria's detector saw a fermata in this bar")
                out.append({**where, "kind": SEEN_NOT_WRITTEN, "resolved": "",
                            "detail": f"{why} and the reading has none; not written"
                                      + ("" if note is not None else
                                         ": the note it stands over could not be told"),
                            "suggestions": ["a fermata in this bar"]})
    return out

# ---------------------------------------------------------------- double and final barlines

BARLINES_DRAWN = "double and final barlines written as the original draws them"


def double_barlines(layer: vector.Layer) -> list[tuple[float, float, float]]:
    """(x of the right line, top, bottom) of each double barline a page
    draws (`drawn_lines.endings`, which has the rule)."""
    return [(x, top, bottom) for x, top, bottom, style in drawn_lines.endings(layer)
            if style == drawn_lines.LIGHT_LIGHT]


def _right_barline(measure: ET.Element) -> ET.Element | None:
    for barline in measure.findall("barline"):
        if barline.get("location", "right") == "right":
            return barline
    return None


PLAIN = "regular"


def _style(measure: ET.Element) -> str:
    barline = _right_barline(measure)
    return ((barline.findtext("bar-style") if barline is not None else None) or PLAIN).strip()


def _set_style(measure: ET.Element, style: str) -> str | None:
    """Give a bar's right barline `style`; what it had, or None where it had
    that already or holds a repeat, whose sign is not this rule's."""
    barline = _right_barline(measure)
    if barline is not None and barline.find("repeat") is not None:
        return None
    was = _style(measure)
    if was == style:
        return None
    if barline is None:
        barline = ET.SubElement(measure, "barline", {"location": "right"})
    node = barline.find("bar-style")
    if node is None:
        node = ET.Element("bar-style")
        barline.insert(0, node)
    node.text = style
    return "plain" if was == PLAIN else was


def write_barlines(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                   drawn: Mapping[int, vector.Layer],
                   seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Give each bar that ends at a drawn double or final barline that
    barline (`light-light`, `light-heavy`), where the file has another, and a
    plain one to a bar the file ends with either where the page draws one
    thin line and no more (`drawn_lines.plain_at`).  Changes `tree` (the
    `<bar-style>` of a right `<barline>` that holds no repeat); one resolved
    doubt per page that names the bars.

    As with hairpins, the drawing is believed only where the detector's own
    double barlines lie on the pairs found (four in five, at least one; a
    box over a thick rest's end and the plain barline after it does not
    count, the drawing says what it is).
    """
    staves = witness._staves(tree)
    found = {page: drawn_lines.endings(layer) for page, layer in drawn.items()}
    boxes = lying = 0
    for page, pairs in found.items():
        for name, box in seen.get(page) or ():
            if name != "barLine_double":
                continue
            boxes += 1
            lying += any(box[0] - 4 <= x <= box[2] + 4 and top <= (box[1] + box[3]) / 2 <= bottom
                         for x, top, bottom, _style in pairs)
    if not boxes:
        # Nothing vouches for a pair of thin lines; a thin and a thick one need nobody.
        found = {page: [pair for pair in pairs if pair[3] == drawn_lines.LIGHT_HEAVY]
                 for page, pairs in found.items()}
    if not staves or lying < CONFIRMED * boxes or not any(found.values()):
        return []
    out = []
    parts = {id(p): p for p, _n in staves}.values()
    for span in spans:
        if span.page not in drawn:
            continue
        bars = places.on_page(tree, span, readings.get(span.page))
        changed: dict[str, list[str]] = {}
        ended: set[int] = set()

        def give(index: int, style: str) -> None:
            for part in parts:
                measure = part.findall("measure")[index]
                was = _set_style(measure, style)
                said = f"bar {measure.get('number')} (was {was})"
                if was is not None and said not in changed.setdefault(style, []):
                    changed[style].append(said)

        for x, top, bottom, style in found[span.page]:
            row = places.line_at(bars, (top + bottom) / 2, reach=0.5)
            if not row:
                continue
            bar = min(row, key=lambda b: abs(b.x1 - x))
            # a line's last bar may be boxed no further than the thick rest in it
            reach = 3 if bar is row[-1] and x > bar.x1 else 1.5
            if abs(bar.x1 - x) > reach * places.space(row):
                continue
            ended.add(bar.index)
            give(_last_of_rest(staves[bar.row][0].findall("measure"), bar.index), style)
        for bar in bars if boxes else ():
            measures = staves[bar.row][0].findall("measure")
            last = _last_of_rest(measures, bar.index)
            # a barline on the first of a rest's measures stands inside it
            wrong = [index for index in range(bar.index, last + (bar.index not in ended))
                     if _style(measures[index]) in (drawn_lines.LIGHT_LIGHT,
                                                    drawn_lines.LIGHT_HEAVY)]
            if wrong and (bar.index in ended or drawn_lines.plain_at(
                    drawn[span.page], bar.x1, bar.top, bar.bottom, places.space([bar]))):
                for index in wrong:
                    give(index, PLAIN)
        names = {drawn_lines.LIGHT_LIGHT: "a double barline", drawn_lines.LIGHT_HEAVY:
                 "a final barline", PLAIN: "a plain barline"}
        said = [f"{names[style]} at the end of {', '.join(at)}"
                for style, at in changed.items() if at]
        if said:
            out.append({"kind": KIND, "page": span.page, "resolved": BARLINES_DRAWN,
                        "suggestions": [],
                        "detail": f"the original draws {'; '.join(said)}: written"})
    return out


def _last_of_rest(measures: Sequence[ET.Element], index: int) -> int:
    """The bar itself, or the last of the measures a rest of several bars
    that starts there is held as: its barline is that one's."""
    held = (measures[index].findtext("attributes/measure-style/multiple-rest") or "").strip()
    return min(index + (int(held) - 1 if held.isdigit() else 0), len(measures) - 1)


# ---------------------------------------------------------------- repeats

REPEAT_NOT_DRAWN = "a repeat the original does not draw taken out"
FAINT = 0.5         # a detection below this is not in `seen`, and is not a sighting


def _faint_repeat(bar: places.Bar) -> bool:
    """The reading's detector was less than half sure of every opening repeat
    sign it has in `bar`, or has none there at all (the file's came from a
    bar taken from another reading)."""
    found = [t for t in bar.tokens
             if str(witness._value(t, "cls") or "") == "barLine_repeat_start"]
    return all(
        float((t.get("real") or {}).get("det", 1.0)) < FAINT for t in found)


def _thick_uprights(layer: vector.Layer, space: float) -> list[tuple[float, float, float]]:
    """(x, top, bottom) of each upright line thicker than a point and a half
    and at least twelve points tall, or as tall as a staff of this `space`
    between its lines: the thick stroke of a repeat sign or of a final
    barline.  (Cards printed small have staves of 11 points, and a repeat
    drawn on three of them was taken out as not drawn, 2027-01-01.)"""
    point = _pt(layer, 1.0)
    found = [((b.x0 + b.x1) / 2, b.y0, b.y1) for b in layer.boxes
             if b.filled and 1.5 * point < b.x1 - b.x0 <= 5 * point]
    found += [(s.x0, min(s.y0, s.y1), max(s.y0, s.y1)) for s in layer.strokes
              if abs(s.x1 - s.x0) < 0.5 * point and s.width > 1.5 * point]
    return [u for u in found if u[2] - u[1] >= min(12 * point, 3.5 * space)]


def clefs_read_as_repeats(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                          drawn: Mapping[int, vector.Layer],
                          seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]
                          ) -> list[dict]:
    """Take out a repeat the file opens where the page draws a clef.

    A percussion clef is two thick upright strokes, and so is the thick half
    of a repeat sign.  On a drawn part the first engine's file opened a
    repeat at two bars, each the first of a line, from a detection it was
    0.05 and 0.06 sure of; the detector called the same character a
    percussion clef 53 times.  Where the reading's opening repeat is such a
    faint sighting, a character the detector's boxes make a clef
    (`vector.glyph_classes`) stands at the head of the bar, and the page
    draws no thick upright line there (the thick stroke every repeat sign
    has), the page prints a clef and no repeat: the `<repeat>` is taken out
    (changes `tree`), a resolved doubt on the bar.

    Not done from faintness alone, and so not on a scan: of 48 repeats in
    the files of 44 engraved pieces one was seen below a half clean and two
    photocopied, and the key has all three.
    """
    staves = witness._staves(tree)
    classes = vector.glyph_classes(drawn, seen) if drawn else {}
    clefs = {key: offsets for key, (name, offsets) in classes.items()
             if name.startswith("clef")}
    if not staves or not clefs:
        return []
    out: list[dict] = []
    for span in spans:
        layer = drawn.get(span.page)
        if layer is None:
            continue
        signs = [g for g in layer.glyphs if g.key in clefs]
        for bar in places.on_page(tree, span, readings.get(span.page)):
            if not _faint_repeat(bar):
                continue
            reach = 3 * bar.space
            thick = _thick_uprights(layer, bar.space)
            if not any(abs(g.x - bar.x0) <= 2 * reach
                       and bar.top - bar.space <= g.y <= bar.bottom + bar.space for g in signs) \
                    or any(bar.x0 - reach <= x <= bar.x0 + 2 * reach
                           and top < bar.bottom and bar.top < bottom for x, top, bottom in thick):
                continue
            part, number = staves[bar.row]
            measure = part.findall("measure")[bar.index]
            taken = False
            for barline in list(measure.findall("barline")):
                repeat = barline.find("repeat")
                if repeat is None or repeat.get("direction") != "forward":
                    continue
                barline.remove(repeat)
                style = barline.find("bar-style")
                if style is not None:
                    barline.remove(style)
                if not len(barline):
                    measure.remove(barline)
                taken = True
            if taken:
                several = sum(1 for p, _n in staves if p is part) > 1
                out.append({"kind": KIND, "page": span.page, "part": part.get("id"),
                            "staff": number if several else None, "measure": bar.index,
                            "number": measure.get("number"), "suggestions": [],
                            "resolved": REPEAT_NOT_DRAWN,
                            "detail": "the reading opened a repeat at this bar from no sign its "
                                      "detector was half sure of; the original draws a "
                                      "clef at the head of this bar and no thick line of a "
                                      "repeat sign: the repeat is taken out"})
    return out

# ---------------------------------------------------------------- rehearsal letters on a scan

MARKS_PLACED = "rehearsal letters put on the bar that starts under each"


def _boxes_in_picture(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                      images: Mapping[int, object]) -> list[tuple[int, Mark]]:
    """(page, what it says and where) of every box over a line, in order."""
    if len(tree.getroot().findall("part")) != 1 or len(witness._staves(tree)) != 1:
        return []
    found: list[tuple[int, Mark]] = []
    for span in spans:
        image = images.get(span.page)
        if image is None:
            continue
        picture = _picture(image)
        floor = 0.0
        for row in places.lines(places.on_page(tree, span, readings.get(span.page))):
            tall = max(row, key=lambda bar: bar.bottom - bar.top)
            space = places.space(row)
            if tall.bottom - tall.top < 3 * space:      # a one-line staff: no top line
                floor = tall.bottom
                continue
            # Never past the staff above (`retype._read_boxes`).
            reach = min(12.0, max(1.5, (tall.top - floor) / space - 0.3))
            floor = tall.bottom
            for box in marks_mod.find_marks(picture, int(round(tall.top)), space,
                                            reach_spaces=reach):
                found.append((span.page, Mark(box.text, box.x + box.width / 2,
                                              box.y + box.height / 2, box.width, box.height)))
    return found


def letters_in_picture(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                       images: Mapping[int, object],
                       boxes: Sequence[tuple[int, Mark]] | None = None) -> dict[int, list[Mark]]:
    """page -> the boxed rehearsal letters found in the pictures the first
    engine read, each with the letter the run gives it.

    The boxes are found and read as `retype` finds and reads them
    (`marks.find_marks` above each line, `marks.tidy_runs` over the piece: its rules about a run are not loosened here), but on the picture
    the reading's boxes are measured on, so that a box has a place among the
    bars (`places`).  One part of one staff only: above a staff of a system
    there is another staff.
    """
    if len(tree.getroot().findall("part")) != 1 or len(witness._staves(tree)) != 1:
        return {}
    found = _boxes_in_picture(tree, spans, readings, images) if boxes is None else boxes
    out: dict[int, list[Mark]] = {}
    for run, (letters, kept) in enumerate(
            marks_mod.tidy_runs([mark.text for _page, mark in found])):
        for at, text in zip(kept, letters):
            page, mark = found[at]
            out.setdefault(page, []).append(Mark(text, mark.x, mark.y, mark.width, mark.height,
                                                 run=run))
    return out


NUMBERS_PLACED = "boxed numbers put on the bar that starts under each"
#: So many boxed numbers, each the number of its bar, prove they are marks.
NUMBERS = 3


BOXED_NUMBER = "boxed-number-"            # the id of each until it is proved
APART = BOXED_NUMBER + "apart-"           # one over no barline the reading has
MISREAD = BOXED_NUMBER + "misread-"       # one out of order with the others


def _numbers_in(found: Sequence[tuple[int, Mark]]) -> list[tuple[int, Mark, bool]]:
    """The boxes that hold a number, where there are enough and they ascend,
    each with whether it is in order.  One in five may be out of order, for a
    71 read as 7 took the eight right ones before it with it (2027-01-01)."""
    held = [(page, mark) for page, mark in found if re.fullmatch(r"[1-9]\d{0,2}", mark.text)]
    numbers = [int(mark.text) for _page, mark in held]
    runs: list[list[int]] = []               # the longest ascending run that ends at each
    for k, number in enumerate(numbers):
        runs.append(max((run for run in runs if numbers[run[-1]] < number), key=len, default=[]) + [k])
    best = max(runs, key=len, default=[])
    if len(best) < NUMBERS or len(held) - len(best) > len(held) // 5:
        return []
    return [(page, mark, k in best) for k, (page, mark) in enumerate(held)]


def _bar_near(mark: Mark, bars: Sequence[places.Bar]) -> tuple[places.Bar | None, bool]:
    """The bar a box is for, and whether one starts under it.  Where none does
    the box is over the middle of a bar, or a little off: then the bar whose
    start is no further than a quarter of the bar under it, else that bar."""
    bar = bar_under(mark, bars)
    row = places.line_at(bars, mark.y, above=True)
    if bar is not None or not row:
        return bar, bar is not None
    over = places.bar_at(row, mark.x)
    if over is None:
        return None, False
    near = places.bar_starting_at(row, mark.x, (over.x1 - over.x0) / 4)
    return near or over, near is not None


def numbers_under(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                  found: Sequence[tuple[int, Mark]]) -> None:
    """Put each boxed number on the bar that starts under it, for `numbers_proved`
    to judge once every bar is in its place.  One staff only."""
    held, staves = _numbers_in(found), witness._staves(tree)
    if not held or len(staves) != 1 or next(tree.iter("rehearsal"), None) is not None:
        return
    measures = staves[0][0].findall("measure")
    bars = {span.page: places.on_page(tree, span, readings.get(span.page)) for span in spans}
    for page, mark, ordered in held:
        bar, starts = _bar_near(mark, bars.get(page) or [])
        if bar is None:
            continue
        k = max((n + 1 for n, child in enumerate(measures[bar.index])
                 if child.tag in ("print", "attributes")), default=0)
        made = _rehearsal(mark.text)
        made.set("id", f"{(BOXED_NUMBER if starts else APART) if ordered else MISREAD}{page}-{mark.text}")
        measures[bar.index].insert(k, made)


def numbers_proved(tree: ET.ElementTree) -> list[dict]:
    """Rehearsal marks that are numbers in a frame, read off a scan's picture:
    kept where they prove themselves, else taken out and said.

    Most such marks are the number of their own bar, and that is the proof: at
    least three, and three of every five, have to stand over the bar of that
    number.  One that then stands over another number stays where it is
    printed and is an open doubt, for bars are missing before it, or too many.
    Plain counting numbers, 1, 2, 3 ..., prove themselves as letters do.
    One over the middle of a bar, or one out of order, is not written and is an
    open doubt at that bar: a line of seven bars was read as six, its 63 stood
    over the middle of bar 62, and nothing was said (2027-01-01).
    Until 2027-01-01 boxes that were no run of letters were said to be
    unreadable: seven of seven were read right on the piece that showed it."""
    out: list[dict] = []
    for part in tree.getroot().findall("part"):
        stands = [(measure, direction, "".join(direction.itertext()).strip())
                  for measure in part.findall("measure") for direction in measure.findall("direction")
                  if (direction.get("id") or "").startswith(BOXED_NUMBER)]
        if not stands:
            continue
        measures = part.findall("measure")
        odd = [stand for stand in stands if stand[1].get("id").startswith((APART, MISREAD))]
        on = [stand for stand in stands if stand not in odd]
        at = [next(k for k, m in enumerate(measures) if m is measure) for measure, _d, _t in on]
        numbers = [int(text) for _m, _d, text in stands]
        named = " ".join(text for _m, _d, text in stands)
        right = sum(measure.get("number") == text for measure, _d, text in on)
        counting = numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= NUMBERS
        if at != sorted(set(at)) or not (right >= NUMBERS and right >= 0.6 * len(stands) or counting):
            for measure, direction, _text in stands:
                measure.remove(direction)
            out.append({"kind": MARKS, "page": None, "part": part.get("id"), "resolved": "",
                        "detail": f"{len(stands)} boxed number(s) stand over the staves ({named}), and the "
                                  "bars under them have other numbers in the reading: bars may be missing "
                                  "or too many; none was written",
                        "suggestions": [f"write in the rehearsal marks {named}"]})
            continue
        for measure, direction, text in odd:
            misread = direction.get("id").startswith(MISREAD)
            measure.remove(direction)
            out.append({"kind": MARKS, "page": None, "part": part.get("id"),
                        "measure": next(k for k, m in enumerate(measures) if m is measure),
                        "number": measure.get("number"), "resolved": "",
                        "suggestions": [],
                        "detail": (f"the original has a boxed number over this bar that was read as {text}, "
                                   "out of order with the others: it is not written") if misread else
                                  (f"the original has the boxed number {text} over this bar, and no bar of the "
                                   "reading begins there: a bar is missing or run together with this one; "
                                   "the number is not written")})
        stands = on
        named = " ".join(text for _m, _d, text in stands)
        for index, (measure, direction, text) in zip(at, stands):
            direction.attrib.pop("id")
            if not counting and measure.get("number") != text:
                out.append({"kind": MARKS, "page": None, "part": part.get("id"), "measure": index,
                            "number": measure.get("number"), "resolved": "", "suggestions": [],
                            "detail": f"the original has the boxed number {text} over this bar, and the "
                                      f"reading counts it as bar {measure.get('number')}: bars before it "
                                      "are missing or too many"})
        out.append({"kind": MARKS, "page": None, "part": part.get("id"), "resolved": NUMBERS_PLACED,
                    "suggestions": [],
                    "detail": f"{len(stands)} boxed number(s) were found ({named}), and each is put on the "
                              "bar that starts under its box"})
    return out


NOT_WRITTEN = "write in the rehearsal letter(s) "
#: The letters a doubt names as on its page, as `transcribe._place_letters` writes them;
#: "the page" in a doubt stored before the two names.
LETTERS_NAMED = re.compile(r"\(the (?:page|original) has: ([^)]*)\)")


def refused(found: Sequence[Mapping], page: int | None) -> set[str]:
    """The letters `place_letters` said it did not write on `page`, from the
    doubts it returned."""
    out: set[str] = set()
    for fields in found:
        if fields.get("kind") == MARKS and fields.get("page") == page \
                and not fields.get("resolved"):
            for offer in fields.get("suggestions") or ():
                if offer.startswith(NOT_WRITTEN):
                    out.update(offer[len(NOT_WRITTEN):].split())
    return out


def letters_all_in(tree: ET.ElementTree, detail: str, said: Collection[str] = ()) -> bool:
    """Every letter an earlier doubt names as on its page ("(the original
    has: A B C)", `transcribe._place_letters`; "(the page has: ...)" in a
    doubt stored before the two names) is a rehearsal mark of the file, or
    one of `said`: the letters a new doubt already names as not written."""
    named = LETTERS_NAMED.search(detail or "")
    if not named or not named.group(1).split():
        return False
    held = {(mark.text or "").strip() for mark in tree.getroot().iter("rehearsal")}
    return all(text in held or text in said for text in named.group(1).split())


def letters_now_in(tree: ET.ElementTree, doubts: Sequence) -> None:
    """The open doubts that name letters as not written (`place_letters`),
    once more bars are in the file: the letters it has now are no longer
    named, and a doubt with none left is answered."""
    held = {(mark.text or "").strip() for mark in tree.getroot().iter("rehearsal")}
    for doubt in doubts:
        offers = [s for s in doubt.suggestions or () if s.startswith(NOT_WRITTEN)]
        if doubt.kind != MARKS or doubt.resolved or len(offers) != 1:
            continue
        named = offers[0][len(NOT_WRITTEN):].split()
        left = [text for text in named if text not in held]
        if not left:
            doubt.resolved, doubt.suggestions = MARKS_PLACED, []
        elif len(left) < len(named):
            doubt.detail = doubt.detail.replace(" ".join(named), " ".join(left), 1)
            doubt.suggestions = [NOT_WRITTEN + " ".join(left)]


def _rank(text: str) -> tuple[int, str]:
    """Rehearsal marks in the order they come: A to Z, then AA."""
    return (len(text), text)


def place_letters(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                  found: Mapping[int, Sequence[Mark]]) -> list[dict]:
    """`_place_run` for each run of letters found, within its own bars: from
    the first bar a letter of it stands on to the first of the next run."""
    runs = sorted({mark.run for marks in found.values() for mark in marks})
    if len(runs) < 2:
        return _place_run(tree, spans, readings, found)
    if len(witness._staves(tree)) != 1:
        return []
    of_run = {run: {page: [mark for mark in marks if mark.run == run]
                    for page, marks in found.items()} for run in runs}
    begins = []
    for run in runs:
        at = [bar.index for span in spans for mark in of_run[run].get(span.page) or ()
              for bar in [bar_under(mark, places.on_page(tree, span, readings.get(span.page)))]
              if bar is not None]
        begins.append(min(at, default=None))
    if None in begins or begins != sorted(set(begins)):
        return []
    # What counting barlines put in knew one run only.
    letters = {mark.text for marks in found.values() for mark in marks}
    for measure in witness._staves(tree)[0][0].findall("measure"):
        for direction in measure.findall("direction"):
            if _only(direction, "rehearsal") and "".join(direction.itertext()).strip() in letters:
                measure.remove(direction)
    ends = [*begins[1:], len(witness._staves(tree)[0][0].findall("measure"))]
    return [doubt for run, first, end in zip(runs, [0, *begins[1:]], ends)
            for doubt in _place_run(tree, spans, readings, of_run[run], range(first, end))]


def _place_run(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               found: Mapping[int, Sequence[Mark]], within: range | None = None) -> list[dict]:
    """Put each boxed letter found in a scan's picture (`letters_in_picture`)
    on the bar that starts under its box.  Changes `tree`; one doubt per
    page: resolved where a letter was put in or moved, open for the letters
    whose bar the file does not have.

    Until now a letter's bar was counted: so many barlines along its line
    (`marks.measure_of`), then so many bars into the system as recognised
    (`retype._place_marks`).  A multi-bar rest's end strokes count as
    barlines, and a system whose rests came out wrong cannot be counted
    into at all.  The bar under the box needs neither.  On the pictures of
    a part whose drawing says where its 30 marks are: counted, 18 put in
    and 11 of them on the right bar; by place, 22 on the right bar, none on
    a wrong one, and 2 refused that stand over bars the file lacks.  On two
    real parts every letter counting had placed (18) is on the same bar by
    place, and 7 it had refused have one -- four of them over the multi-bar
    rests of the line `CLAUDE.md` calls system 6, each rest the bar under
    its letter whatever its count.

    A letter the file has that was not found here is left where it is.
    Nothing is changed anywhere if the letters, with those, would not then
    ascend bar by bar through the piece.
    """
    staves = witness._staves(tree)
    if len(staves) != 1:
        return []
    part = staves[0][0]
    measures = part.findall("measure")
    known: dict[str, int] = {}
    lost: dict[str, int] = {}
    pages: dict[int, list[str]] = {}
    for span in spans:
        marks = list(found.get(span.page) or ())
        bars = places.on_page(tree, span, readings.get(span.page)) if marks else []
        for mark in marks:
            bar = bar_under(mark, bars)
            if bar is not None:
                known[mark.text] = bar.index
                pages.setdefault(span.page, []).append(mark.text)
            elif places.line_at(bars, mark.y, above=True):
                # Over a line of known bars and at the start of none of them.
                lost[mark.text] = span.page
                pages.setdefault(span.page, []).append(mark.text)
    if not known:
        return []
    held: dict[str, tuple[int, ET.Element]] = {}
    for index, measure in enumerate(measures):
        if within is not None and index not in within:
            continue
        for direction in measure.findall("direction"):
            if _only(direction, "rehearsal"):
                held["".join(direction.itertext()).strip()] = (index, direction)
    after = {text: index for text, (index, _d) in held.items()}
    after.update(known)
    for text in lost:                      # its bar is not known: it is not left on another
        after.pop(text, None)
    order = sorted(after, key=_rank)
    said = " ".join(sorted([*known, *lost], key=_rank))
    if any(after[b] <= after[a] for a, b in zip(order, order[1:])):
        return [{"kind": MARKS, "resolved": "",
                 "detail": f"{len(known) + len(lost)} boxed rehearsal letter(s) were found "
                           f"({said}); on the bars that start under them they would share a "
                           "bar or come out of order with the letters the reading has, so none "
                           "was moved or put in",
                 "suggestions": [f"write in the rehearsal letters {said}"]}]
    out: list[dict] = []
    for page in sorted(pages):
        moved, fresh, missing = [], [], []
        for text in pages[page]:
            if text in lost:
                missing.append(text)
                if text in held:
                    was, direction = held[text]
                    measures[was].remove(direction)
                    moved.append(f"{text} taken off bar {measures[was].get('number')}")
                continue
            index = known[text]
            if text in held:
                was, direction = held[text]
                if was == index:
                    continue
                measures[was].remove(direction)
                moved.append(f"{text} from bar {measures[was].get('number')} to bar "
                             f"{measures[index].get('number')}")
            else:
                fresh.append(f"{text} at bar {measures[index].get('number')}")
            at = 0
            for k, child in enumerate(measures[index]):
                if child.tag in ("print", "attributes"):
                    at = k + 1
            measures[index].insert(at, _rehearsal(text))
        here = " ".join(pages[page])
        if moved or fresh:
            out.append({"kind": MARKS, "page": page, "resolved": MARKS_PLACED,
                        "suggestions": [],
                        "detail": f"{len(pages[page])} boxed rehearsal letter(s) were found on "
                                  f"this page ({here}), and each is put on the bar that starts "
                                  "under its box"
                                  + (f"; put in: {', '.join(fresh)}" if fresh else "")
                                  + (f"; moved from where counting barlines had put it: "
                                     f"{', '.join(moved)}" if moved else "")})
        if missing:
            out.append({"kind": MARKS, "page": page, "resolved": "",
                        "detail": f"rehearsal letter(s) {' '.join(missing)} stand on this page "
                                  "over a place the reading has no known bar for (a bar may be "
                                  "missing there); not written",
                        "suggestions": [NOT_WRITTEN + " ".join(missing)]})
    return out


# ---------------------------------------------------------------- all of it

def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               drawn: Mapping[int, vector.Layer],
               seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
               images: Mapping[int, object] | None = None, look=None
               ) -> tuple[list[dict], set[tuple[str, int]]]:
    """Everything above, in order: the fields of each doubt, and the bars
    whose noteheads the drawing settles (`write_heads`).  `seen` is each
    page's detections as (class, box), `images` the pictures the detections
    were made on, `look` a function that draws a piece of a page large
    (`vector.closer`).  For a piece none of whose pages is drawn: the boxed
    letters found in the picture are put on the bars under them
    (`place_letters`), and the fermatas the detector saw are doubts."""
    if not drawn:
        boxes = _boxes_in_picture(tree, spans, readings, images or {})
        letters = letters_in_picture(tree, spans, readings, images or {}, boxes)
        if not letters:
            numbers_under(tree, spans, readings, boxes)
        return [*place_letters(tree, spans, readings, letters),
                *fermatas(tree, spans, readings, drawn, seen)], set()
    heads, settled = write_heads(tree, spans, readings, drawn, seen, images or {})
    return [*place_rehearsal_marks(tree, spans, readings, drawn),
            *write_hairpins(tree, spans, readings, drawn, seen, look), *heads,
            *fermatas(tree, spans, readings, drawn, seen),
            *write_barlines(tree, spans, readings, drawn, seen),
            *clefs_read_as_repeats(tree, spans, readings, drawn, seen)], settled
