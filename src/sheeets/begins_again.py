"""Bar numbers that begin again at a new movement or tune, as the page prints them.

A part of several movements numbers each from its own bar 1.  The reading
counted through, so the page's 5 was the file's 36 from the second movement on
(four pieces of the owner's, 2027-01-01).  The owner's rule: "yes, as the page
prints them, beginning again at a new tune or movement; that follows from
'ingest as is'".

Two witnesses are asked for.  A heading that was read and written over a line
(`front_read`'s movements), and the numbers printed at the heads of the lines
from there on: the first of them is smaller than the last before the heading,
they climb, and they say what the file's own bars counted from the heading say.
Bars that were lost before a line make its number differ, so a line or two may;
where none fits nothing is changed.

Only the numbers are changed, and the barline before the new beginning is made
a final one where the file has a plain one.  Two bars of one part may then have
one number, which the app has to bear first: it is done only where
`SHEEETS_MOVEMENT_NUMBERS` is set.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import Callable, Sequence

SWITCH = "SHEEETS_MOVEMENT_NUMBERS"
AT_HEAD = 1.5        # a line's own number begins within this many spaces of its left end
LINES = 2            # at least so many numbered lines after the heading


def wanted() -> bool:
    return os.environ.get(SWITCH, "").strip().lower() in ("1", "yes", "on", "true")


def lines_of(part: ET.Element, spans: Sequence) -> dict[tuple[int, int], int]:
    """(page, its system, from 0) -> the first bar of that line in the file."""
    measures = part.findall("measure")
    out = {}
    for span in spans:
        system = 0
        for at in range(span.first_measure, min(span.first_measure + span.measures, len(measures))):
            printing = measures[at].find("print")
            if at == span.first_measure:
                out[(span.page, 0)] = at
            elif printing is not None and "yes" in (printing.get("new-system"), printing.get("new-page")):
                system += 1
                out[(span.page, system)] = at
    return out


def printed_numbers(source, spans: Sequence) -> dict[tuple[int, int], int]:
    """(page, its system) -> the number printed at the head of that line."""
    from . import barnum
    from .pipeline import analyse

    _source, detected, _dpi = analyse(source, pages=sorted({span.page - 1 for span in spans}), dpi=300.0)
    out = {}
    for page in detected:
        for k, system in enumerate(page.systems):
            staff = system.staves[0]
            at_head = [c.value for c in barnum.read_candidates(page.image, staff.x0, int(staff.top), staff.space)
                       if abs(c.x - staff.x0) <= AT_HEAD * staff.space and 1 < c.value < 1000]
            if len(at_head) == 1:
                out[(page.page.index + 1, k)] = at_head[0]
    return out


def where(starts: Sequence[int], lines: dict[tuple[int, int], int], numbers: dict[tuple[int, int], int],
          bars: int) -> list[int]:
    """Which of the headed bars `starts` the page numbers 1 again."""
    printed = sorted((lines[key], value) for key, value in numbers.items() if key in lines)
    out = []
    ends = [*starts[1:], bars]
    for start, end in zip(starts, ends):
        before = [value for at, value in printed if at < start]
        after = [(at - start + 1, value) for at, value in printed if start < at < end]
        climbs = [value for _at, value in after]
        if len(after) >= LINES and climbs == sorted(set(climbs)) and (not before or climbs[0] < before[-1]) \
                and 2 * sum(counted == value for counted, value in after) >= len(after) > 0:
            out.append(start)
    return out


def as_printed(tree: ET.ElementTree, spans: Sequence, front: dict | None, source, doubts: list,
               say: Callable[[str], None]) -> list[dict]:
    """Number the bars from 1 again where the page does; the doubts that say so."""
    headed = {m["measure"]: m.get("title") or m.get("number") or "" for m in (front or {}).get("movements") or []
              if m.get("written") and not m.get("first") and isinstance(m.get("measure"), int) and m["measure"] > 0}
    parts = tree.getroot().findall("part")
    if not wanted() or not headed or not parts:
        return []
    bars = len(parts[0].findall("measure"))
    lines = lines_of(parts[0], spans)
    begins = where(sorted(headed), lines, printed_numbers(source, spans), bars)
    found = []
    for part in parts:
        measures = part.findall("measure")
        for start, end in zip(begins, [*begins[1:], len(measures)]):
            for at in range(start, end):
                measures[at].set("number", str(at - start + 1))
            _closed(measures[start - 1])
    for doubt in doubts:
        if doubt.measure is not None and begins and doubt.measure >= begins[0]:
            doubt.number = str(doubt.measure - max(b for b in begins if b <= doubt.measure) + 1)
    for start in begins:
        page = next((s.page for s in spans if s.first_measure <= start < s.first_measure + s.measures), None)
        found.append({"kind": "written-as-printed", "detail": "the original numbers its bars from 1 again here"
                      + (f", at {headed[start]!r}" if headed[start] else ""), "page": page,
                      "part": parts[0].get("id"), "measure": start, "number": "1",
                      "resolved": "numbered from 1 again, after a final barline"})
    if begins:
        say(f"the bar numbers begin again at {len(begins)} place(s), as printed")
    return found


def _closed(measure: ET.Element) -> None:
    """A final barline at the end of this bar, where it has a plain one."""
    barline = next((b for b in measure.findall("barline") if b.get("location", "right") == "right"), None)
    if barline is None:
        barline = ET.SubElement(measure, "barline", location="right")
    if barline.find("repeat") is not None:
        return
    style = barline.find("bar-style")
    if style is None:
        style = ET.Element("bar-style")
        barline.insert(0, style)
    if style.text in (None, "regular", "light-light"):
        style.text = "light-heavy"
