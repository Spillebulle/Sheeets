"""Bars the reading holds nothing in, no note and no rest.

Copisteria leaves a bar empty (a measure with only a `<forward>`) where its
detector saw nothing.  On a page with bar-repeat signs such a bar was a doubt
already (`repeat_signs`); anywhere else nothing was said, and 2027-01-01 that
was some 190 bars of 35 pieces.  Most print a bar's rest that was not seen.
Some print the old signs for a rest of two, four or six bars, so bars are
missing; the rest may hold music.

So the picture is looked at again, in each such bar whose place is known:

- one whole rest hanging from its line, in the middle part of the bar and
  nothing else on the staff (`rest_signs.count`): a bar's rest is written in,
  and a doubt that only said the bar was empty is answered;
- the old signs for more bars than one: an open doubt with the count.  The
  bars are not put in: on a part of one staff `rest_counts` does that, and
  what is left here is a score's;
- anything else, or a place that is not known: listed, in one open doubt for
  the part.

A bar under a repeat sign holds nothing by rights and is left alone.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Iterable, Mapping, Sequence

from . import places, rest_counts, rest_signs, witness
from .repeat_signs import UNREAD as SIGN_UNREAD

KIND = "nothing-read"
WRITTEN = "written-as-printed"
RESOLVED = "a bar's rest written in"
MIDDLE = (0.2, 0.8)      # of the clear part of a bar: where its rest stands
NOTE = 0.1               # a head the engine was this sure of is not looked past


def under_signs(part: ET.Element) -> set[int]:
    """The bars a bar-repeat sign stands for."""
    out: set[int] = set()
    on = False
    for index, measure in enumerate(part.findall("measure")):
        for sign in measure.iter("measure-repeat"):
            on = sign.get("type") == "start"
        if on:
            out.add(index)
    return out


def empty(part: ET.Element) -> list[int]:
    """The bars with no note and no rest that no sign accounts for.  A bar an
    earlier step named (`filled-`: a part shorter than the others) is its."""
    signs = under_signs(part)
    return [index for index, measure in enumerate(part.findall("measure"))
            if index not in signs and measure.find("note") is None
            and not (measure.get("id") or "").startswith("filled-")]


def look(gray, bar: places.Bar, tokens: Iterable[dict] = ()) -> tuple[int, tuple] | None:
    """(bars, box) of the rest the picture shows in a bar and nothing else;
    None where it shows anything else or nothing that can be told.  `tokens`:
    all the engine saw on the page, what it set aside as well."""
    space = bar.space
    boxed = [(witness._detected(t), t["box"], witness._confidence(t)) for t in tokens
             if isinstance(t, dict) and "box" in t
             and bar.x0 <= (t["box"][0] + t["box"][2]) / 2 <= bar.x1
             and bar.top - 4 * space <= (t["box"][1] + t["box"][3]) / 2 <= bar.bottom + 4 * space]
    if any(cls.startswith("note") and real >= NOTE for cls, _box, real in boxed):
        return None
    known = [box for cls, box, _real in boxed if cls.startswith(rest_signs.BESIDE)]
    found = rest_signs.count(gray, bar.x0 + 0.3 * space, bar.x1 - 0.3 * space,
                             bar.top, space, known, least=1)
    if found is None:
        return None
    count, box = found
    if count > 1 and not (_closed(gray, bar.x0, bar) or any(k[0] < bar.x0 + 3 * space for k in known)) \
            or count > 1 and not _closed(gray, bar.x1, bar):
        return None        # the box ends inside the bar: a sign of the rest may stand outside it
    clear = max([bar.x0, *(k[2] for k in known if k[2] < (bar.x0 + bar.x1) / 2)])
    at = ((box[0] + box[2]) / 2 - clear) / max(bar.x1 - clear, 1.0)
    return found if count > 1 or MIDDLE[0] <= at <= MIDDLE[1] else None


def _closed(gray, x: float, bar: places.Bar) -> bool:
    """Whether a barline stands at an end of a bar's box."""
    reach = 0.8 * bar.space
    piece = gray[int(bar.top + 0.1 * bar.space):int(bar.bottom - 0.1 * bar.space),
                 max(0, int(x - reach)):int(x + reach) + 1]
    return bool(piece.size) and bool(((piece < rest_signs.INK).mean(axis=0) >= 0.9).any())


def _shared(at: Mapping[tuple[int, int], tuple[int, places.Bar]]) -> set[tuple[int, int]]:
    """The bars of the file that stand where another one stands too: the
    original prints one bar there, and one of the two is not on it."""
    out: set[tuple[int, int]] = set()
    keys = sorted(at)
    for one, two in zip(keys, keys[1:]):
        (page, a), (other, b) = at[one], at[two]
        if one[0] == two[0] and page == other and abs(a.top - b.top) < a.space \
                and min(a.x1, b.x1) - max(a.x0, b.x0) > 0.5 * min(a.x1 - a.x0, b.x1 - b.x0):
            out |= {one, two}
    return out


def _rest(measure: ET.Element, duration: int, staves: int) -> None:
    """A bar's rest in each staff of a bar that holds nothing."""
    for node in [n for n in measure if n.tag in ("forward", "backup")]:
        measure.remove(node)
    at = next((k for k, n in enumerate(measure) if n.tag == "barline" and n.get("location") != "left"),
              len(measure))
    for staff in range(1, staves + 1):
        if staff > 1:
            back = ET.Element("backup")
            ET.SubElement(back, "duration").text = str(duration)
            measure.insert(at, back)
            at += 1
        note = ET.Element("note")
        ET.SubElement(note, "rest", measure="yes")
        ET.SubElement(note, "duration").text = str(duration)
        ET.SubElement(note, "voice").text = str(4 * (staff - 1) + 1)
        if staves > 1:
            ET.SubElement(note, "staff").text = str(staff)
        measure.insert(at, note)
        at += 1


def _named(part: ET.Element, bars: Sequence[int]) -> str:
    measures = part.findall("measure")
    numbers = [measures[k].get("number") or str(k + 1) for k in bars]
    return ("bar " if len(numbers) == 1 else "bars ") + ", ".join(numbers)


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               images: Mapping[int, object], doubts: list) -> list[dict]:
    """Write in the bar's rests the pictures show, answer the doubts about
    those bars, in place, and return the fields of the doubts that say what
    was written and what is still unknown."""
    staves = witness._staves(tree)
    parts = []
    for part, _number in staves:
        if not any(part is p for p in parts):
            parts.append(part)
    wanted = {id(part): empty(part) for part in parts}
    if not any(wanted.values()):
        return []
    at: dict[tuple[int, int], tuple[int, places.Bar]] = {}
    for span in spans:
        inside = range(span.first_measure, span.first_measure + span.measures)
        if images.get(span.page) is None or not any(k in inside for bars in wanted.values() for k in bars):
            continue
        for bar in places.on_page(tree, span, readings.get(span.page)):
            at[(bar.row, bar.index)] = (span.page, bar)
    for key in _shared(at):
        del at[key]
    page_of = {k: span.page for span in spans
               for k in range(span.first_measure, span.first_measure + span.measures)}
    out: list[dict] = []
    for part in parts:
        bars = wanted[id(part)]
        if not bars:
            continue
        name, measures = part.get("id"), part.findall("measure")
        rows = [row for row, (p, _n) in enumerate(staves) if p is part]
        durations = rest_counts._bar_durations(part)
        rested, left = [], []
        for index in bars:
            seen = [at.get((row, index)) for row in rows]
            found = [look(images[one[0]], one[1], (readings[one[0]].get("tokens") or {}).values()) if one else None for one in seen]
            counts = {one[0] for one in found if one}
            if None in found or len(counts) != 1:
                left.append(index)
            elif counts == {1}:
                _rest(measures[index], durations[index], len(rows))
                rested.append(index)
            else:
                [count] = counts
                out.append({
                    "kind": rest_counts.UNREAD, "page": page_of.get(index), "part": name,
                    "measure": index, "number": measures[index].get("number"), "resolved": "",
                    "detail": f"the original prints a rest of {count} bars here, in the old signs, and the "
                              "reading has one bar with nothing in it: the bars after it are numbered "
                              f"{count - 1} too low",
                    "suggestions": [f"a rest of {count} bars"]})
        for doubt in doubts:
            if doubt.kind == SIGN_UNREAD and not doubt.resolved and doubt.measure in rested \
                    and doubt.part in (None, name):
                doubt.resolved = RESOLVED
        open_on = {doubt.measure for doubt in doubts if doubt.measure is not None and not doubt.resolved
                   and doubt.part in (None, name)}
        left = [index for index in left if index not in open_on]
        if rested:
            out.append({
                "kind": WRITTEN, "page": page_of.get(rested[0]), "part": name, "measure": rested[0],
                "number": measures[rested[0]].get("number"), "resolved": RESOLVED,
                "detail": f"{_named(part, rested)}: the original prints a bar's rest and nothing was read "
                          "there; the rest is written in", "suggestions": []})
        if left:
            out.append({
                "kind": KIND, "page": page_of.get(left[0]), "part": name, "measure": left[0],
                "number": measures[left[0]].get("number"), "resolved": "",
                "detail": f"nothing was read in {_named(part, left)}, no note and no rest: what the "
                          "original prints there is not known",
                "suggestions": ["look at each of them on the original: music, a rest or nothing"]})
    return out
