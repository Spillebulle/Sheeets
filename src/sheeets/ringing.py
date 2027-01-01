"""Let it ring, on a scan: a curve from a note to nothing.

A half note of a cymbal with a curve over the rest after it rings on.  The
first engine's detector sees the curve (18 of 18 on the page that showed it,
0.97 and more), its reader joins curves only from note to note, and so every
one of them was lost and nothing said so (2027-01-01, from a musician with
the page beside the reading).  On a page that is drawn `drawn_signs.ties`
does this from the drawing.

A curve is let ring only where

- it begins at a head: the last one at or before its left end, no further
  than `BESIDE` from it, and as near over or under it as `AWAY`;
- no head stands under it, and none where it ends: that is a tie or a slur;
- a rest stands between that head and its end, or it goes over a barline into
  a bar that holds nothing but rest: a tie whose other note was not read, or
  stands on the next line, is not one.

Nothing but a `<tied type="let-ring">` is written, on a note with no tie.
"""

from __future__ import annotations

from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import noteheads, places, witness
from .drawn_signs import _notations

KIND = "written-as-printed"
RINGS = "let ring, as the curve on the original says"
# In staff spaces: how far a curve begins from its head, sideways and up or down;
# how near its end a head is the note it goes to; the shortest that is one.
BESIDE, AWAY, GOES_TO, SHORTEST = 1.8, 3.5, 1.5, 1.5


def _signs(row: Sequence[places.Bar], what: str) -> list[tuple[Sequence[float], places.Bar, dict]]:
    """(box, bar, token) of each head or rest the reading kept on a line, left to right."""
    out = [(t["box"], bar, t) for bar in row for t in bar.tokens
           if "box" in t and witness._real(t) >= witness.REAL
           and str(witness._value(t, "cls") or "").startswith(what)]
    return sorted(out, key=lambda one: one[0][0])


def begins(curve: Sequence[float], heads: Sequence[tuple], rests: Sequence[tuple], space: float) -> tuple | None:
    """The head, as `_signs` has it, a curve lets ring; None where it is anything else."""
    x0, x1, y = curve[0], curve[2], (curve[1] + curve[3]) / 2
    if x1 - x0 < SHORTEST * space:
        return None
    before = [one for one in heads if one[0][0] <= x0 + 0.5 * space]
    if not before:
        return None
    last = max(before, key=lambda one: one[0][0])[0][0]
    chord = [one for one in before if last - one[0][0] <= space]
    # the nearer end of the curve: its foot, where it is bent up, its top where down
    head = (min if y < sum((b[0][1] + b[0][3]) / 2 for b in chord) / len(chord) else max)(
        chord, key=lambda one: one[0][1])
    middle = (head[0][1] + head[0][3]) / 2
    away = max(curve[1] - middle, middle - curve[3], 0.0)
    if x0 - head[0][2] > BESIDE * space or away > AWAY * space:
        return None
    if any(last + space < one[0][0] <= x1 + GOES_TO * space for one in heads):
        return None
    after = [one for one in rests if (one[0][0] + one[0][2]) / 2 > head[0][2]]
    if any((one[0][0] + one[0][2]) / 2 <= x1 + GOES_TO * space for one in after):
        return head
    into = next((one[1] for one in after if one[1] is not head[1] and one[1].x0 < x1), None)
    return head if into is not None and not any(one[1] is into for one in heads) else None


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]], drawn: Sequence[int] = ()) -> list[dict]:
    """Write every such curve of the pages that are not `drawn`; the fields of
    one resolved doubt for each page with any.  `seen` is each page's
    detections as (class, box), those the detector was sure of."""
    staves = witness._staves(tree)
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    out = []
    for span in spans:
        curves = [box for name, box in seen.get(span.page) or () if name == "curve"]
        if not curves or span.page in drawn:
            continue
        found = places.on_page(tree, span, readings.get(span.page))
        said: list[str] = []
        for row in places.lines(found):
            space, top, bottom = places.space(row), row[0].top, row[0].bottom
            heads, rests = _signs(row, "note_"), sorted(
                [*_signs(row, "rest_"), *_signs(row, "mRest"), *_signs(row, "multiRest")], key=lambda one: one[0][0])
            for curve in curves:
                if not top - 5 * space <= (curve[1] + curve[3]) / 2 <= bottom + 5 * space:
                    continue
                one = begins(curve, heads, rests, space)
                if one is None or not 0 <= one[1].row < len(staves):
                    continue
                part, number = staves[one[1].row]
                measure = part.findall("measure")[one[1].index]
                pairs = noteheads.pair(one[1].tokens, noteheads._staff_notes(
                    measure, number, divisions[id(part)][one[1].index])) or []
                note = next((note for token, (_onset, note) in pairs if token is one[2]), None)
                if note is None or note.find("notations/tied[@type='start']") is not None \
                        or note.find("notations/tied[@type='let-ring']") is not None:
                    continue
                _notations(note).insert(0, ET.Element("tied", {"type": "let-ring"}))
                said.append(measure.get("number") or str(one[1].index + 1))
        if said:
            out.append({"kind": KIND, "page": span.page, "resolved": RINGS, "suggestions": [],
                        "detail": f"{len(said)} note(s) of this page have a curve to nothing, over the rest after them, and "
                                  f"ring on: written so in bar(s) {', '.join(dict.fromkeys(said))}"})
    return out
