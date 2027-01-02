"""Rhythm slashes: a plain stroke on each beat, "keep playing", "fill in".

A drum kit part prints them for whole bars.  Neither engine has a class for
one: Copisteria boxes each as a quarter note on whatever line it takes the
middle of the stroke to be, or misses it, or calls it a bar-repeat sign and
writes the bar before; on the 153 allowed server pieces 16 held such bars,
and the player saw, and heard, notes that are not there (`NOTES.md`, "Rhythm
slashes").

The ink is the witness, as for `repeat_shape`: a stroke rising to the right
across the middle of the staff, about two spaces high, with nothing by it.
Two things are written:

* A bar that holds strokes and nothing else, as many as fill it with one
  value under the metre in force (four in 4/4, three in 3/4, two dotted
  quarters in 6/8), is written as that many: a slash head on the middle line
  for each, no stem.
* In any other bar a note whose box is exactly such a stroke gets the slash
  head and stands on the middle line; its value is left.

`beats` and `is_stroke` work on arrays; `as_printed` changes the tree it is
given and returns what it did.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Callable, Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import noteheads, repeat_ink, repeat_shape, repeat_signs, witness

KIND = "written-as-printed"
WRITTEN = "rhythm slashes, written as the original prints them"
HEAD = "slash"
# A stroke's height and the offset of its middle from the staff's (spaces).
HIGH = (1.1, 2.8)
MIDDLE = 0.55
# Strokes of beats stand further apart than those of a sign over several bars
# (1.4 at most), and not wildly unevenly.
APART = 1.6
UNEVEN = 3.0
# Ink beside a stroke's own (spaces), and the most of all the ink in the bar
# that may be anything but strokes.
BESIDE = 0.15
ELSE = 0.12
# A note is the stroke where their boxes are this much one box.
SAME_BOX = 0.45
# Straightness of one stroke: its ink's x and y go together, and no ink is
# further than this from its line (spaces).
STRAIGHT = 0.85
OFF_LINE = 0.75     # a heavy stroke is as wide as that: 0.5 left 20 slashes of 284 on two parts ordinary notes
JOIN = 0.4          # how long a cut in a stroke is mended, in spaces
# `levelled`: how far a staff's end may stand from its rows, in spaces; how dark
# its lines are then, and how much darker than unlevelled
LEAN = 0.9
ON_LINES = 0.8
GAIN = 0.15
# What is printed at the head of a line, before its first beat.
_OPENING = ("clef", "keySig", "meterSig", "accid")
_VALUES = {Fraction(4): ("whole", 0), Fraction(2): ("half", 0), Fraction(3, 2): ("quarter", 1),
           Fraction(1): ("quarter", 0), Fraction(3, 4): ("eighth", 1), Fraction(1, 2): ("eighth", 0)}
_MIDDLE_LINE = {"G2": ("B", "4"), "F4": ("D", "3"), "C3": ("C", "4"), "C4": ("A", "3")}


def _ink(gray: np.ndarray, left: float, right: float, top: float, bottom: float
         ) -> tuple[np.ndarray, int, int, float] | None:
    """(the ink on the staff without its lines, its left and top on the
    picture, the staff's middle in it)."""
    space = (bottom - top) / 4
    if space < 4 or right - left < 2 * space:
        return None
    y0, x0 = max(int(round(top - 0.1 * space)), 0), max(int(round(left + 0.2 * space)), 0)
    ink = gray[y0:int(round(bottom + 0.1 * space)) + 1,
               x0:int(round(right - 0.2 * space))] < repeat_shape.DARK
    if not ink.size:
        return None
    middle = (top + bottom) / 2 - y0
    return repeat_shape._off_the_lines(ink, middle, space), x0, y0, middle


def levelled(gray: np.ndarray, left: float, right: float, top: float, bottom: float
             ) -> tuple[np.ndarray, Callable[[float], float]] | None:
    """(the page with this bar's piece of staff set level between `top` and
    `bottom`, how far down it stood at each x); None where it is level, or no
    five lines are found near.

    Curled paper: a staff can fall most of a space within one bar, and a slash
    then reaches over the height a slash may have (a bar of four was taken for
    the repeat signs the detector had called three of them, 2027-01-02)."""
    space = (bottom - top) / 4
    a, b = max(int(left), 0), min(int(right), gray.shape[1])
    room = int(round(LEAN * space))
    y0, y1 = int(round(top)) - 2 * room, int(round(bottom)) + 2 * room + 1
    if space < 4 or b - a < 2 * space or y0 < 0 or y1 > gray.shape[0]:
        return None
    xs = np.arange(a, b, 3)
    dark = gray[y0:y1, xs] < repeat_shape.DARK
    dark[1:-1] |= dark[:-2] | dark[2:]      # a thin line need not be on its very row
    lines = [int(round(top + k * space)) - y0 for k in range(5)]
    along = (xs - a) / max(b - a - 1, 1)
    column = np.arange(len(xs))

    def on_lines(at_left: int, at_right: int) -> float:
        down = np.rint(at_left + along * (at_right - at_left)).astype(int)
        return float(np.mean([dark[y + down, column].mean() for y in lines]))

    flat = on_lines(0, 0)
    step = max(room // 6, 1)
    wide = range(-room, room + 1, step)
    _best, p, q = max((on_lines(p, q), p, q) for p in wide for q in wide)
    near = range(-step + 1, step)
    best, p, q = max((on_lines(p + i, q + j), p + i, q + j) for i in near for j in near
                     if abs(p + i) <= room and abs(q + j) <= room)
    if best < ON_LINES or best - flat < GAIN:
        return None
    out = gray.copy()
    for x in range(a, b):
        down = int(round(p + (x - a) / max(b - a - 1, 1) * (q - p)))
        out[y0 + room:y1 - room, x] = gray[y0 + room + down:y1 - room + down, x]
    return out, lambda x: p + (min(max(x, a), b) - a) / max(b - a - 1, 1) * (q - p)


def _straight(ys: np.ndarray, xs: np.ndarray, space: float) -> bool:
    """The ink is one straight stroke rising to the right."""
    if np.ptp(xs) < 0.5 * space or not np.ptp(ys) or np.corrcoef(xs, -ys)[0, 1] < STRAIGHT:
        return False
    fit = np.polyval(np.polyfit(-ys, xs, 1), -ys)
    return float(np.abs(xs - fit).max()) <= OFF_LINE * space


def beats(gray: np.ndarray, left: float, right: float, top: float, bottom: float) -> list[float]:
    """Where each stroke stands in a bar that holds two strokes or more and
    nothing else; [] where it holds anything else."""
    found = _ink(gray, left, right, top, bottom)
    if found is None:
        return []
    ink, x0, _y0, middle = found
    space = (bottom - top) / 4
    ys, xs = np.nonzero(ink)
    if not len(ys):
        return []
    strokes, slope = repeat_shape._strokes(ink, middle, space)
    if len(strokes) < 2:
        return []
    middles = [(a + b) / 2 for a, b in strokes]
    gaps = np.diff(middles)
    if gaps.min() < APART * space or gaps.max() > UNEVEN * gaps.min():
        return []
    off = xs - (middle - ys) * slope
    mine = np.zeros(len(ys), bool)
    for a, b in strokes:
        here = (off >= a - BESIDE * space) & (off <= b + BESIDE * space)
        rows = ys[here]
        if not HIGH[0] * space <= np.ptp(rows) + 1 <= HIGH[1] * space \
                or abs((rows.min() + rows.max()) / 2 - middle) > MIDDLE * space:
            return []
        if not _straight(rows, xs[here], space):
            return []
        mine |= here
    if (~mine).sum() > ELSE * len(ys):
        return []
    return [x0 + m for m in middles]


def strokes(gray: np.ndarray, left: float, right: float, top: float, bottom: float
            ) -> list[tuple[float, float, float, float]]:
    """The box of each piece of ink in the bar that is one plain stroke."""
    from scipy import ndimage

    found = _ink(gray, left, right, top, bottom)
    if found is None:
        return []
    ink, x0, y0, middle = found
    space = (bottom - top) / 4
    # Taking the staff's lines away cuts a stroke where it crosses one.
    whole = ink | ndimage.binary_closing(ink, np.ones((max(int(JOIN * space), 3), 1)))
    named, _count = ndimage.label(whole, structure=np.ones((3, 3)))
    out = []
    for n, where in enumerate(ndimage.find_objects(named), 1):
        rows, cols = where
        if not HIGH[0] * space <= rows.stop - rows.start <= HIGH[1] * space \
                or cols.stop - cols.start < 0.6 * space \
                or abs((rows.start + rows.stop) / 2 - middle) > MIDDLE * space:
            continue
        ys, xs = np.nonzero(named[where] == n)
        if _straight(ys, xs, space):
            out.append((x0 + cols.start, y0 + rows.start, x0 + cols.stop, y0 + rows.stop))
    return out


def _one_box(a: Sequence[float], b: Sequence[float]) -> float:
    wide, high = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if wide <= 0 or high <= 0:
        return 0.0
    both = wide * high
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def _after_opening(tokens: Sequence[dict], left: float) -> float:
    return max([left] + [t["box"][2] for t in tokens if "box" in t
                         and witness._real(t) >= witness.REAL
                         and repeat_ink._family(t) in _OPENING])


def _slash(note: ET.Element, clef: str | None) -> None:
    """The note as a slash: on the staff's middle line, no stem."""
    step, octave = _MIDDLE_LINE.get(clef or "", ("B", "4"))
    for tag in ("pitch", "unpitched"):
        found = note.find(tag)
        if found is not None:
            at = list(note).index(found)
            note.remove(found)
            place = ET.Element("unpitched")
            ET.SubElement(place, "display-step").text = step
            ET.SubElement(place, "display-octave").text = octave
            note.insert(at, place)
    for tag in ("accidental", "stem", "beam", "tie"):
        for child in note.findall(tag):
            note.remove(child)
    noteheads._set_head(note, HEAD)
    stem = ET.Element("stem")
    stem.text = "none"
    note.insert(list(note).index(note.find("notehead")), stem)


def _written(measure: ET.Element, count: int, value: Fraction, divisions: int,
             clef: str | None) -> bool:
    """Write `count` slashes of `value` (in quarters) into a one-staff bar in
    place of its notes; what else stands in it keeps its place.  False where
    the divisions cannot hold the value."""
    ticks = value * divisions
    if ticks.denominator != 1:
        return False
    kind, dots = _VALUES[value]
    fresh = []
    for _ in range(count):
        note = ET.Element("note")
        place = ET.SubElement(note, "unpitched")
        ET.SubElement(place, "display-step").text = "B"
        ET.SubElement(note, "duration").text = str(int(ticks))
        ET.SubElement(note, "voice").text = "1"
        ET.SubElement(note, "type").text = kind
        for _dot in range(dots):
            ET.SubElement(note, "dot")
        _slash(note, clef)
        fresh.append(note)
    # Each thing that is not a note goes before the slash it stood before.
    out: list[ET.Element] = []
    cursor, placed = 0, 0
    for child in list(measure):
        measure.remove(child)
        if child.tag == "note":
            if child.find("chord") is None and child.find("grace") is None:
                cursor += noteheads._ticks(child)
        elif child.tag == "backup":
            cursor -= noteheads._ticks(child)
        elif child.tag == "forward":
            cursor += noteheads._ticks(child)
        elif child.tag == "barline" and child.get("location", "right") != "left":
            out.extend(fresh[placed:])
            placed = count
            out.append(child)
        else:
            while placed < count and placed * ticks < cursor:
                out.append(fresh[placed])
                placed += 1
            out.append(child)
    out.extend(fresh[placed:])
    measure.extend(out)
    return True


def as_printed(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]],
               doubts: list) -> set[tuple[int, int]]:
    """Write the slashes the pages print; returns the bars written anew,
    (staff from 0, measure index).  `doubts` is changed in place: one says
    each bar changed, and what was said of the notes that stood in a bar
    written anew is answered."""
    from . import notes as notes_mod
    from .transcribe import Doubt

    staves = witness._staves(tree)
    if not staves:
        return set()
    bars_of = [staff.bars for staff in notes_mod.staves(tree)]
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    alone = {id(part) for part, _n in staves if sum(1 for p, _ in staves if p is part) == 1}
    done: set[tuple[int, int]] = set()
    among: list[tuple] = []

    def say(page: int, row: int, index: int, detail: str) -> None:
        part, number = staves[row]
        doubts.append(Doubt(KIND, detail, page=page, part=part.get("id"),
                            staff=None if id(part) in alone else number, measure=index,
                            number=part.findall("measure")[index].get("number"),
                            resolved=WRITTEN))

    for span in spans:
        if span.page not in pages:
            continue
        reading, gray = pages[span.page]
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        found = witness.tokens_by_bar(reading, len(staves), printed,
                                      witness.staves_on(staves, span))
        for (row, index), tokens in sorted((found or {}).items()):
            at = repeat_ink.place(reading, tokens)
            if at is None:
                continue
            left, right, top, bottom = at
            left = _after_opening(tokens, left)
            part, number = staves[row]
            measure = part.findall("measure")[index]
            bar = next((b for b in bars_of[row] if b.source == index), None)
            if bar is None or measure.find("attributes/measure-style/multiple-rest") is not None:
                continue
            ticks = divisions[id(part)][index]
            held = len(beats(gray, left, right, top, bottom))
            bent = None
            if not held and any(repeat_ink._family(t) in ("mRpt", "multiRpt") for t in tokens):
                bent = levelled(gray, left, right, top, bottom)
            if bent is not None:
                held = len(beats(bent[0], left, right, top, bottom))
            # A note the reader kept over or under the staff is the bar's too.
            if any(repeat_ink._family(t) in ("note", "rest") and "box" in t
                   and witness._real(t) >= witness.REAL
                   and not top <= (t["box"][1] + t["box"][3]) / 2 <= bottom for t in tokens):
                held = 0
            value = Fraction(4 * bar.time[0], bar.time[1] * held) if held and bar.time else None
            detail = None
            if value in _VALUES and id(part) in alone \
                    and _written(measure, held, value, ticks, bar.clef):
                done.add((row, index))
                detail = (f"the original prints {held} rhythm slashes in this bar and nothing else "
                          "(keep playing, a beat each): written as slashes")
                for doubt in doubts:
                    if doubt.measure == index and doubt.part in (None, part.get("id")) \
                            and not doubt.resolved and doubt.kind in _OF_NOTES:
                        doubt.resolved = "the bar holds rhythm slashes, not notes"
                        doubt.suggestions = []
            else:
                among.append((span.page, row, index, bar.clef,
                              _among_notes(gray, tokens, at, measure, number, ticks, bent)))
            if detail:
                say(span.page, row, index, detail)
    # A stroke alone among notes is believed only in a part that prints
    # slashes: a roll's stroke by a head was one on a part that has none.
    printing = {row for row, _index in done} | {row for _p, row, _i, _c, notes in among
                                                if len(notes) > 1}
    for page, row, index, clef, notes in among:
        if not notes or row not in printing:
            continue
        for note in notes:
            _slash(note, clef)
        say(page, row, index, f"{len(notes)} of the notes in this bar "
            + ("is a rhythm slash" if len(notes) == 1 else "are rhythm slashes")
            + " in the original (keep playing): written as slashes, their values as read")
    return done


_OF_NOTES = ("engines-differ", "second-reading-differs", "notehead-differs", "bar-length",
             "rhythm-as-printed", repeat_signs.INSIDE, repeat_signs.TWO_BAR, repeat_signs.UNREAD)


def _among_notes(gray: np.ndarray, tokens: Sequence[dict], at: tuple, measure: ET.Element,
                 number: int, divisions: int, bent=None) -> list[ET.Element]:
    """The notes of a bar that are each a plain stroke on the page.  `bent`:
    the page with this bar set level, and how far down it stood (`levelled`)."""
    plain = strokes(gray, *at)
    if bent is not None:
        for x0, y0, x1, y1 in strokes(bent[0], *at):
            down = bent[1]((x0 + x1) / 2)
            plain.append((x0, y0 + down, x1, y1 + down))
    if not plain:
        return []
    paired = noteheads.pair(tokens, noteheads._staff_notes(measure, number, divisions)) or []
    return [note for token, (_onset, note) in paired
            if note.find("chord") is None
            and any(_one_box(token["box"], box) >= SAME_BOX for box in plain)]


def follow(tree: ET.ElementTree, spans: Sequence, signs: Sequence[tuple[int, int]],
           changed: set[tuple[int, int]]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The bars written out from a repeat sign, as they stand after
    `as_printed`: one that is itself a bar of slashes is no longer one of
    them (the detector took a slash for the sign), and one that repeats a bar
    written anew is copied from it again.  Returns the bars still from a
    sign, and those copied again."""
    staves = witness._staves(tree)
    still, again, moved = [], [], set(changed)
    for row, index in sorted(signs, key=lambda bar: (bar[1], bar[0])):
        if (row, index) in changed:
            continue
        still.append((row, index))
        part, number = staves[row]
        measures = part.findall("measure")
        source = repeat_signs.before(measures, number, index,
                                     repeat_signs._page_start(spans, index))
        if source is not None and (row, source) in moved:
            repeat_signs._copy_bar(measures[index], measures[source])
            moved.add((row, index))
            again.append((row, index))
    return still, again
