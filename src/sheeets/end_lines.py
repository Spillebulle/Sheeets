"""A final barline inside a part, held against its ink.

The first engine's detector calls a double barline a final one often (20 of
the 45 that stood inside a part on 37 pieces, at 0.34 to 0.83: as sure as it
was of the true ones), and a part then shows an end where there is none.  The
ink says which it is: a final barline is a thin stroke and a thick one, a
double barline two alike, a plain one a single thin stroke.

A barline whose strokes cannot be told apart is left as it was read, and said:
the app shows an end there.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import witness

KIND = "written-as-printed"
FINAL, DOUBLE = "light-heavy", "light-light"
THICK = 1.7                     # the second stroke of a final barline over the first: 2.2 to 4.5; of a double 0.7 to 1.3
ALONE = 0.45                    # staff spaces: a single stroke no thicker than this is a plain barline
SHORT = 0.7                     # of the staff's height: a barline goes through all of it
DARK = 140


def strokes(gray: np.ndarray, box: Sequence[float], space: float) -> list[float]:
    """The widths of the upright strokes of a barline, left to right, in
    pixels; [] where they cannot be told.  Row by row between the staff
    lines, so that a line that leans is as good as one that does not."""
    x0, y0, x1, y1 = box
    left, right = int(max(0, x0 - 0.3 * space)), int(x1 + 0.3 * space) + 1
    band = gray[int(y0 + 0.15 * space):int(y1 - 0.15 * space), left:right] < DARK
    if band.size == 0 or band.shape[1] < 3:
        return []
    found: dict[int, list[list[int]]] = {}
    for row in band:
        if row.mean() > 0.9:                       # a staff line
            continue
        edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(int), [0]))))
        runs = (edges[1::2] - edges[::2]).tolist()
        found.setdefault(len(runs), []).append(runs)
    rows = sum(len(v) for v in found.values())
    if not rows:
        return []
    count, mine = max(found.items(), key=lambda kv: len(kv[1]))
    if not count or len(mine) < 0.5 * rows:
        return []
    widths = np.array(mine, dtype=float)
    middle = np.median(widths, axis=0)
    # A thick stroke is as wide at its head as at its foot; the figures of a
    # time signature written close to a plain barline are not.
    if count == 2 and middle[1] >= THICK * middle[0]:
        low, high = np.percentile(widths[:, 1], (15, 85))
        if low < 0.6 * middle[1] or high > 1.5 * middle[1]:
            return [float(middle[0])]
    return middle.tolist()


def style(widths: Sequence[float], space: float) -> str | None:
    """`light-heavy`, `light-light`, "" for a plain barline, None for unsure."""
    if len(widths) == 2:
        return FINAL if widths[1] >= THICK * widths[0] else DOUBLE if widths[0] < THICK * widths[1] else None
    if len(widths) == 1:
        return "" if widths[0] <= ALONE * space else None
    return None


def _final(measure: ET.Element) -> ET.Element | None:
    return next((b for b in measure.findall("barline") if b.get("location", "right") == "right"
                 and b.findtext("bar-style") == FINAL and b.find("repeat") is None), None)


def as_printed(tree: ET.ElementTree, spans: Sequence, pictures: Mapping[int, tuple[dict, np.ndarray]]
               ) -> list[dict[str, Any]]:
    """Every final barline of the reading that is a double or a plain one on
    the original written as that, in every part; one resolved doubt says
    which.  `pictures` are `repeat_ink.load`'s."""
    from . import staff_text

    parts = tree.getroot().findall("part")
    staves = witness._staves(tree)
    said: dict[str, list[str]] = {}
    settled: set[int] = set()
    at = page = None
    for span in spans:
        if span.page not in pictures:
            continue
        here = range(span.first_measure, span.first_measure + span.measures)
        if not any(_final(m) is not None for part in parts for m in part.findall("measure")[here.start:here.stop]):
            continue
        reading, gray = pictures[span.page]
        on = witness.staves_on(staves, span)
        judged: dict[int, list[str | None]] = {}
        for bar in staff_text.bars_of(tree, span, reading):
            if bar.measure is None or bar.row is None or bar.row >= len(on):
                continue
            measures = on[bar.row][0].findall("measure")
            if bar.measure >= len(measures) or _final(measures[bar.measure]) is None:
                continue
            boxes = [staff_text._box(token) for token in bar.tokens
                     if str(staff_text._value(token, "cls") or "") in ("barLine_final", "barLine_double")]
            boxes = [box for box in boxes if box is not None]
            if not boxes:
                continue
            box = max(boxes, key=lambda b: b[2])
            space = (box[3] - box[1]) / 4 or 1.0
            if box[3] - box[1] < SHORT * (bar.box[3] - bar.box[1]):      # no barline at all: an old rest's sign
                judged.setdefault(bar.measure, []).append("")
                continue
            judged.setdefault(bar.measure, []).append(style(strokes(gray, box, space), space))
        for index, found in sorted(judged.items()):
            known = {one for one in found if one is not None}
            if len(known) != 1 or known == {FINAL}:
                if known:
                    settled.add(index)
                continue
            settled.add(index)
            is_ = known.pop()
            for part in parts:
                measures = part.findall("measure")
                line = _final(measures[index]) if index < len(measures) else None
                if line is None:
                    continue
                if is_:
                    line.find("bar-style").text = is_
                else:
                    line.remove(line.find("bar-style"))
                    if not len(line):
                        measures[index].remove(line)
                number = measures[index].get("number") or str(index + 1)
                if number not in said.setdefault(is_, []):
                    said[is_].append(number)
                if at is None:
                    at, page = (part, index), span.page
    out = _unsure(parts, spans, pictures, settled)
    if at is None:
        return out
    part, index = at
    named = {DOUBLE: "a double barline", "": "a plain barline"}
    each = "; ".join(f"{named[kind]} at bar{'s' if len(bars) > 1 else ''} {', '.join(bars)}" for kind, bars in said.items())
    return out + [{"kind": KIND, "page": page, "part": part.get("id"), "measure": index,
             "number": part.findall("measure")[index].get("number"),
             "detail": f"a final barline was read where the original draws none: {each}, by the strokes of its ink",
             "suggestions": [], "resolved": "the barlines written as the original draws them"}]


def _unsure(parts: Sequence[ET.Element], spans: Sequence, pictures: Mapping[int, Any],
            settled: set[int]) -> list[dict[str, Any]]:
    """An open doubt for each final barline left inside the music whose ink
    said nothing, on the pages that could be looked at."""
    out: dict[int, dict[str, Any]] = {}
    for part in parts:
        measures = part.findall("measure")
        for index, measure in enumerate(measures[:-1]):
            page = next((s.page for s in spans if s.first_measure <= index < s.first_measure + s.measures), None)
            if index in settled or index in out or page not in pictures or _final(measure) is None:
                continue
            out[index] = {
                "kind": "detections-differ", "page": page, "part": part.get("id"), "measure": index,
                "number": measure.get("number"), "resolved": "", "suggestions": [
                    "if the original has a double or a plain barline here, write that"],
                "detail": "the reading has a final barline here, with more bars after it, and its strokes "
                          "on the original could not be told apart"}
    return [out[index] for index in sorted(out)]
