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
where none fits nothing is changed.  A movement that opens with a bar shorter
than its metre opens with a pickup, which a page does not count: its numbers
then run from the bar after it.

Only the numbers are changed, and the barline before the new beginning is made
a final one where the file has a plain one.  Two bars of one part may then have
one number, which the app has to bear first: it is done only where
`SHEEETS_MOVEMENT_NUMBERS` is set.

`not_counted` is for a whole first bar the page does not count.
`first_bar` is the other way round and always on: the first engine calls a
first bar it read too short a pickup and numbers it 0, and a part whose lines
print 5 and 12 was numbered 4 and 11 from end to end (a bar of four slashes
read as three, 2027-01-01).
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Sequence

from . import dropped_bars, rest_counts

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
          bars: int, short: Callable[[int], bool] = lambda _at: False) -> list[tuple[int, int]]:
    """Which of the headed bars `starts` the page numbers from 1 again, and
    what each is itself: 1, or 0 for a pickup (`short`: a bar not as long as
    its metre)."""
    printed = sorted((lines[key], value) for key, value in numbers.items() if key in lines)
    out = []
    ends = [*starts[1:], bars]
    for start, end in zip(starts, ends):
        before = [value for at, value in printed if at < start]
        after = [(at - start, value) for at, value in printed if start < at < end]
        if len(after) < LINES or before and after[0][1] >= before[-1]:
            continue
        # a number misread in one line (18 as 8) says nothing of the others
        fits = {first: sum(counted + first == value for counted, value in after)
                for first in ((1, 0) if short(start) else (1,))}
        first = max(fits, key=fits.get)
        if fits[first] >= LINES and 2 * fits[first] >= len(after):
            out.append((start, first))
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
    measures = parts[0].findall("measure")
    lengths = rest_counts._bar_durations(parts[0])
    begins = where(sorted(headed), lines, printed_numbers(source, spans), bars,
                   lambda at: _length(measures[at]) < lengths[at])
    found = []
    was = [m.get("number") or "" for m in measures]
    for part in parts:
        measures = part.findall("measure")
        for (start, first), end in zip(begins, [*(at for at, _n in begins[1:]), len(measures)]):
            for at in range(start, end):
                measures[at].set("number", str(at - start + first))
            if not first:
                measures[start].set("implicit", "yes")
                for rest in _padding(measures[start]):
                    measures[start].remove(rest)
            _closed(measures[start - 1])
    if len(set(was)) == len(was):
        dropped_bars.retell(doubts, {old: m.get("number") for old, m in zip(was, parts[0].findall("measure"))})
    for doubt in doubts:
        if doubt.measure is not None and begins and doubt.measure >= begins[0][0]:
            start, first = max(b for b in begins if b[0] <= doubt.measure)
            doubt.number = str(doubt.measure - start + first)
    for start, first in begins:
        page = next((s.page for s in spans if s.first_measure <= start < s.first_measure + s.measures), None)
        found.append({"kind": "written-as-printed", "detail": "the original numbers its bars from 1 again here"
                      + (f", at {headed[start]!r}" if headed[start] else ""), "page": page,
                      "part": parts[0].get("id"), "measure": start, "number": str(first),
                      "resolved": "numbered from 1 again, after a final barline"
                                  + ("" if first else "; its first bar is a pickup and not counted")})
    if begins:
        say(f"the bar numbers begin again at {len(begins)} place(s), as printed")
    return found


def _padding(measure: ET.Element) -> list[ET.Element]:
    """The hidden rests a bar ends with: the engine fills a pickup up with one."""
    out = []
    for node in reversed([n for n in measure if n.tag in ("note", "backup", "forward")]):
        if node.tag != "note" or node.find("rest") is None or node.get("print-object") != "no":
            break
        out.append(node)
    return out


def _length(measure: ET.Element) -> int:
    """How long what is printed in a bar is, in its divisions: its first voice's."""
    hidden = _padding(measure)
    notes = [n for n in measure.findall("note") if n.find("chord") is None and n.find("grace") is None]
    voice = notes[0].findtext("voice") if notes else None
    return sum(int(float(n.findtext("duration") or 0)) for n in notes
               if n.findtext("voice") == voice and n not in hidden)


def first_bar(tree: ET.ElementTree, spans: Sequence, source, doubts: list,
              say: Callable[[str], None], numbers: dict[tuple[int, int], int] | None = None) -> list[dict]:
    """A first bar numbered 0 that the page counts as bar 1: where two lines
    or more print the number it then has and none prints the one it has now,
    every bar is given the next number."""
    parts = tree.getroot().findall("part")
    measures = parts[0].findall("measure") if parts else []
    if not measures or measures[0].get("implicit") != "yes" or measures[0].get("number") != "0":
        return []
    lines = lines_of(parts[0], spans)
    numbers = printed_numbers(source, spans) if numbers is None else numbers
    printed = [(lines[key], value) for key, value in numbers.items() if lines.get(key)]
    if sum(at + 1 == value for at, value in printed) < LINES or any(at == value for at, value in printed) \
            or any(m.get("number") != str(k) for k, m in enumerate(measures)):
        return []
    # half a bar or less is a pickup this original counts; more is a bar something was lost from
    short = 2 * _length(measures[0]) <= rest_counts._bar_durations(parts[0])[0]
    for part in parts:
        for k, measure in enumerate(part.findall("measure")):
            measure.set("number", str(k + 1))
            if not short:
                measure.attrib.pop("implicit", None)
    dropped_bars.retell(doubts, {str(k): str(k + 1) for k in range(len(measures))})
    for doubt in doubts:
        if doubt.measure is not None and doubt.number == str(doubt.measure):
            doubt.number = str(doubt.measure + 1)
    say("the first bar is counted, as the numbers printed at the lines do")
    return [{"kind": "written-as-printed", "page": spans[0].page if spans else None, "part": parts[0].get("id"),
             "measure": 0, "number": "1", "resolved": "counted as bar 1" if short else "",
             "detail": "the first engine took this bar for a pickup, which is not counted, and the numbers the "
                       "original prints at its lines count it: it is bar 1, and every bar after it has the "
                       "number printed"
                       + ("" if short else ".  It is shorter than its time signature, so something in it "
                                           "may not have been read")}]


def opening_seen(tree: ET.ElementTree, spans: Sequence, pages: str | Path, doubts: Sequence) -> list[int] | None:
    """The bars of the reading's first line, each rest with its count, where a
    page with no drawing bears them out (`not_counted`'s `opening`): the first
    engine saw as many bars between barlines there, and no rest's count on that
    line is in question.  None where it does not."""
    from . import missing_bars
    from .recognize.engines import page_file, systems_from_detections

    parts = tree.getroot().findall("part")
    if len(parts) != 1 or not spans or missing_bars._staves(tree) != 1:
        return None
    lines = missing_bars.file_lines(parts[0], spans[0].first_measure, spans[0].measures)
    found = page_file(Path(pages), spans[0].page, ".dets_*.json")
    if len(lines) < 2 or found is None:
        return None
    first = lines[0]
    if first[0] != 0 or any(d.measure is not None and d.measure < lines[1][0] and not d.resolved and d.kind in
                            (rest_counts.UNREAD, rest_counts.DIFFERS, missing_bars.KIND) for d in doubts):
        return None
    dets = missing_bars.upright([d for d in json.loads(found.read_text(encoding="utf-8")) if isinstance(d, dict)])
    seen = systems_from_detections(dets, 1)
    if not seen or seen[0] != len(first):
        return None
    return [b - a for a, b in zip(first, [*first[1:], lines[1][0]])]


def not_counted(tree: ET.ElementTree, spans: Sequence, numbers: dict[tuple[int, int], int],
                opening: Sequence[int | None],
                doubts: list, say: Callable[[str], None]) -> list[dict]:
    """A whole first bar the page does not count: bar 0.

    One book of parts has a bar before bar 1 in eight of its movements, as long
    as any other: a rest of 4 opens the part and the next line is numbered 4.
    Every bar of 19 parts had one number too many, and a doubt said that a bar of
    the first line was not printed (2027-01-01).  Two lines or more have to be
    numbered so and none as if that bar counted (a bar missing farther down makes
    it look so: not where the first three numbers all leave it out); and the bars the page's own
    drawing (on a scan: the first engine's barlines, `opening_seen`) has on its
    first line (`opening`: how many each is, None for a rest with no count known) have to be what the reading holds there, or it is the
    reading that has a bar too many."""
    parts = tree.getroot().findall("part")
    measures = parts[0].findall("measure") if parts else []
    if not measures or any(m.get("number") != str(k + 1) for k, m in enumerate(measures)):
        return []
    lines = lines_of(parts[0], spans)
    starts = sorted(at for at in lines.values() if at)
    printed = [(lines[key], value) for key, value in numbers.items() if lines.get(key)]
    if not starts or None in opening or starts[0] != sum(opening) or sum(at == value for at, value in printed) < LINES \
            or any(at + 1 == value for at, value in printed) and not all(
                at == value for at, value in sorted(printed)[:LINES + 1]):
        return []
    for part in parts:
        for k, measure in enumerate(part.findall("measure")):
            measure.set("number", str(k))
        part.find("measure").set("implicit", "yes")
    dropped_bars.retell(doubts, {str(k + 1): str(k) for k in range(len(measures))})
    for doubt in doubts:
        if doubt.measure is not None and doubt.number == str(doubt.measure + 1):
            doubt.number = str(doubt.measure)
    say("the first bar is not counted, as the numbers printed at the lines do not")
    return [{"kind": "written-as-printed", "page": spans[0].page if spans else None, "part": parts[0].get("id"),
             "measure": 0, "number": "0", "resolved": "not counted: bar 0", "suggestions": [],
             "detail": "the original does not count its first bar: the numbers it prints at its lines run from the "
                       "bar after it, which is bar 1, and every bar has the number printed"}]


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
