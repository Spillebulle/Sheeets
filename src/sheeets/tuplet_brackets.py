"""Whether a tuplet's figure is printed in a bracket, read off the picture,
and the reading's tuplets written so (`bracket="yes|no"`).

Nothing wrote a reading's `bracket`, so Verovio decided: a bracket unless the
tuplet's notes are exactly one beam of their own.  A part that prints the
number alone over triplets inside a longer beam then showed a bracket on each
(the owner, 2026-12-11: "What decides if there should be brackets or not?").

The detector boxes the number (`tupletNum`) and not reliably its bracket, so
the bracket is looked for in the ink beside the number (`framed`): a thin,
nearly level line on each side at the number's middle, beginning within a
head of it, at least a head long, ending well before a staff line would, with
a hook down or up at one of its ends at least.  Nothing level with the number
on either side is no bracket.  Anything else (a line on one side only, a
thick stroke, a line that runs on like a staff line) is not known.

`as_printed` pairs each bar's figures with the file's tuplets of that staff
in order, only where there are as many of each, and writes what was seen.
A drawn page says it exactly (`drawn_notes`, after this); this is for the
picture.  Presentation only: no note's time changes.

Pure functions over a picture and a tree.
"""

from __future__ import annotations

from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import witness

KIND = "written-as-printed"
BRACKETED = "tuplet brackets written as the original prints them"
GAP = 1.0           # heads: from the number's edge to where its line may begin
LEAST = 0.8         # heads: the shortest half of a bracket
MOST = 25.0         # heads: a line that runs on this far is a staff line or a rule
THIN = 0.3          # heads: thicker than this is a beam or a head, not a bracket's line
HOOK = 0.3          # heads: a bracket's end tick is at least this long
SKIP = 0.15         # heads: the figure's own ink past its box
BAND = 0.45         # of the number's height, either side of its middle


def _thickness(ink: np.ndarray, x: int, y: int) -> int:
    top = bottom = y
    while top > 0 and ink[top - 1, x]:
        top -= 1
    while bottom + 1 < ink.shape[0] and ink[bottom + 1, x]:
        bottom += 1
    return bottom - top + 1


def _line(ink: np.ndarray, box: Sequence[float], head: float, step: int):
    """The level line beside the number on one side (`step` 1: right, -1:
    left): (length, the end column, the row at the end, thickest), or None
    where nothing is level with the number within `GAP`."""
    height, width = ink.shape
    x1, y1, x2, y2 = box
    middle = (y1 + y2) / 2
    half = BAND * (y2 - y1)
    rows = range(max(0, int(middle - half)), min(height, int(middle + half) + 1))
    # An italic figure's ink runs a little past its box.
    skip = int(round(SKIP * head)) + 1
    edge = int(round(x2)) + skip if step > 0 else int(round(x1)) - skip
    start = None
    for dx in range(int(GAP * head) + 1):
        x = edge + step * dx
        if not 0 <= x < width:
            return None
        hits = [y for y in rows if ink[y, x]]
        if hits:
            start = (x, min(hits, key=lambda y: abs(y - middle)))
            break
    if start is None:
        return None
    x, y = start
    thick, gap, length, end = [], 0, 0, start
    while 0 <= x < width and length <= MOST * head:
        found = next((y + d for d in (0, -1, 1) if 0 <= y + d < height and ink[y + d, x]), None)
        if found is None:
            gap += 1
            if gap > 2:
                break
        else:
            gap, y = 0, found
            thick.append(_thickness(ink, x, y))
            end = (x, y)
        length += 1
        x += step
    return abs(end[0] - start[0]) + 1, end[0], end[1], (sorted(thick)[len(thick) // 2] if thick else 0)


def _hooked(ink: np.ndarray, x: int, y: int, head: float) -> bool:
    """A tick up or down from a line's end."""
    height, width = ink.shape
    want = int(HOOK * head)
    for col in range(max(0, x - 2), min(width, x + 3)):
        down = up = 0
        while y + down + 1 < height and ink[y + down + 1, col]:
            down += 1
        while y - up - 1 >= 0 and ink[y - up - 1, col]:
            up += 1
        if max(down, up) >= want:
            return True
    return False


def framed(ink: np.ndarray, box: Sequence[float], head: float) -> bool | None:
    """Whether the number in `box` of the page `ink` (True where dark) is
    printed in a bracket: True, False, or None where it cannot be told.
    `head` is the width of a notehead on the page."""
    if head <= 0:
        return None
    sides = [_line(ink, box, head, step) for step in (-1, 1)]
    if sides == [None, None]:
        return False
    if None in sides:
        return None
    ok = [length >= LEAST * head and length <= MOST * head and thick <= THIN * head
          for length, _x, _y, thick in sides]
    if not all(ok):
        return None
    if abs(sides[0][2] - sides[1][2]) > 0.8 * head + 0.15 * abs(sides[1][1] - sides[0][1]):
        return None                       # not one line through the number
    if not any(_hooked(ink, x, y, head) for _length, x, y, _thick in sides):
        return None
    return True


def mark(reading: dict, ink: np.ndarray) -> None:
    """Each tuplet number of `reading` (tokens with boxes) gets `bracket`
    where `framed` can tell.  In place."""
    tokens = [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)]
    widths = sorted(t["box"][2] - t["box"][0] for t in tokens if "box" in t
                    and str(witness._value(t, "cls") or "").startswith("note_"))
    if not widths:
        return
    head = widths[len(widths) // 2]
    for token in tokens:
        if "box" in token and witness._detected(token) == "tupletNum" \
                and witness._real(token) >= witness.REAL:
            seen = framed(ink, token["box"], head)
            if seen is not None:
                token["bracket"] = seen


def drawn(strokes: Sequence, middle: float, y: float, size: float, space: float) -> bool | None:
    """Whether a number a page draws (its middle, its baseline `y`, the size
    of the numbers) stands in a bracket, from the page's drawn strokes: a
    level line ending within 2.5 spaces of it on each side at its height, one
    on each side (as `stems._bracket`), True; no level line at its height on
    either side or through it, False; anything else None."""
    centre = y - 0.35 * size
    near = [s for s in strokes if abs(s.y1 - s.y0) <= 0.5 * (s.x1 - s.x0)
            and s.x1 - s.x0 >= 0.3 * space and abs((s.y0 + s.y1) / 2 - centre) <= 0.8 * space]
    level = [s for s in near if s.x1 - s.x0 <= 60 * space]
    left = [s for s in level if 0 < middle - s.x1 <= 2.5 * space]
    right = [s for s in level if 0 < s.x0 - middle <= 2.5 * space]
    if not left and not right:
        if any(s.x0 <= middle <= s.x1 for s in near):
            return None                       # a line through the number
        return False
    if not left or not right:
        return None
    if len({round(s.x0) for s in left}) != 1 or len({round(s.x1) for s in right}) != 1:
        return None
    return True


# ------------------------------------------------------------- into the file

def _figures(tokens: Sequence[dict]) -> list[bool | None] | None:
    """Each tuplet figure of a bar, left to right, and whether it is in a
    bracket (None: not told).  A number and a bracket boxed at one place are
    one figure.  None where the figures cannot be told apart."""
    found = []
    for t in tokens:
        if "box" not in t:
            continue
        name = witness._detected(t)
        if name == "tupletNum" and witness._real(t) >= witness.REAL \
                or witness._TUPLET.match(name) and witness._confidence(t) >= witness.SEEN:
            found.append(((t["box"][0] + t["box"][2]) / 2, t["box"][2] - t["box"][0],
                          t.get("bracket") if name == "tupletNum" else None, name == "tupletNum"))
    found.sort()
    out: list[list] = []
    for x, w, said, number in found:
        if out and x - out[-1][0] <= max(w, out[-1][1]):
            out[-1][2].append((said, number))
            continue
        out.append([x, w, [(said, number)]])
    figures = []
    for _x, _w, seen in out:
        if sum(1 for _s, number in seen if number) > 1:
            return None                    # two numbers at one place: not one figure
        told = {said for said, number in seen if number and said is not None}
        figures.append(told.pop() if len(told) == 1 else None)
    return figures


def _starts(measure: ET.Element, number: int) -> list[ET.Element] | None:
    """The `<tuplet type="start">` of each tuplet of a staff's bar, in the
    order they begin; None where they nest or there is more than one voice
    with tuplets."""
    marks, voices, open_ = [], set(), 0
    for note in measure.findall("note"):
        if (note.findtext("staff") or "1").strip() != str(number) or note.find("grace") is not None:
            continue
        for mark in note.iter("tuplet"):
            if mark.get("type") == "start":
                if open_:
                    return None
                open_ += 1
                marks.append(mark)
                voices.add((note.findtext("voice") or "1").strip())
            elif mark.get("type") == "stop":
                open_ = max(0, open_ - 1)
    return marks if len(voices) <= 1 else None


def write(tree: ET.ElementTree, seen: Mapping[int, Sequence[bool | None]], page_of: Mapping[int, int],
          how: str) -> list[dict]:
    """Each one-staff bar's tuplets given a bracket or none as `seen` says
    (measure index -> the figures left to right), where the bar has as many
    tuplets; one resolved doubt per page (`page_of`: measure index -> page)."""
    parts = tree.getroot().findall("part")
    if len(parts) != 1:
        return []
    measures = parts[0].findall("measure")
    changed: dict[int, list[int]] = {}
    for index, figures in sorted(seen.items()):
        if index >= len(measures):
            continue
        starts = _starts(measures[index], 1)
        if _set(starts, figures):
            changed.setdefault(page_of.get(index, 0), []).append(index)
    return [_record(parts[0], measures, page, indices, how) for page, indices in sorted(changed.items())]


def _paired(starts: Sequence[ET.Element], figures: Sequence[bool | None] | None
            ) -> list[bool | None] | None:
    """What each tuplet's figure says: the figures in order where they are as
    many as the tuplets; where they are not (the reading lost a tuplet or
    made one), the one answer every figure of the bar gives, if each was told
    and all are alike; else None.  On the owner's part two bars printed three
    triplets each with the number alone and the reading held two and one:
    they kept Verovio's bracket."""
    if not starts or not figures:
        return None
    if len(figures) == len(starts):
        return list(figures)
    if None not in figures and len(set(figures)) == 1:
        return [figures[0]] * len(starts)
    return None


def _set(starts: Sequence[ET.Element], figures: Sequence[bool | None] | None) -> bool:
    figures = _paired(starts, figures)
    if figures is None:
        return False
    touched = False
    for mark_, seen in zip(starts, figures):
        if seen is None:
            continue
        want = "yes" if seen else "no"
        if mark_.get("bracket") != want:
            mark_.set("bracket", want)
            touched = True
    return touched


def _record(part: ET.Element, measures: Sequence[ET.Element], page: int, indices: Sequence[int],
            how: str) -> dict:
    numbers = ", ".join(str(measures[i].get("number")) for i in indices)
    return {"kind": KIND, "page": page, "part": part.get("id"), "staff": None,
            "measure": indices[0], "number": measures[indices[0]].get("number"),
            "suggestions": [], "resolved": BRACKETED,
            "detail": f"the tuplets of {len(indices)} bar(s) of this page are written with a "
                      f"bracket where the original {how} one and without where it {how} the "
                      f"number alone: bar(s) {numbers}.  No note's time changes"}


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]) -> list[dict]:
    """Write each tuplet's bracket as the picture prints it (`mark` made the
    readings' `bracket`), where a bar's figures and the file's tuplets of that
    staff are as many.  Changes `tree`; one resolved doubt per page."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return []
    measures = {id(part): part.findall("measure") for part in parts}
    out = []
    for span in spans:
        reading = readings.get(span.page)
        if not reading:
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span))
        if not bars:
            continue
        changed: list[int] = []
        for (row, index), tokens in sorted(bars.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            if row >= len(staves):
                continue
            part, number = staves[row]
            if index >= len(measures[id(part)]):
                continue
            starts = _starts(measures[id(part)][index], number)
            figures = _figures(tokens)
            if _set(starts, figures):
                changed.append(index)
        if changed:
            out.append(_record(parts[0], measures[id(parts[0])], span.page, sorted(set(changed)),
                               "prints"))
    return out
