"""Part of a bar in which the reading has nothing, no note and no rest.

Copisteria places the notes after something it did not see at their beats and
writes a `<forward>` over the rest, or a rest marked not to be drawn: that
much of the bar was not read.  `gap_fill` mends what its second reading can;
what was left had a doubt only where the two readings happened to differ.  In
the server's pieces some 280 bars had such a hole and nothing said so
(2027-01-01; a bass drum part printing the same bar eleven times had it five
times, and four of the others were holes).

Measured against the drawing of pieces read as pictures (clean and damaged,
2027-01-01): of 122 bars with a hole that could be judged, **none** was right,
and half had no open doubt.  So a bar with a hole always has one.

Often the piece prints the same bar elsewhere.  Where other bars under the
same clef and time hold every note and rest of this one, at its beat, and fill
the hole exactly, and all of them hold the same there, that was the bar printed
17 times of 17.  It is written in; the doubt stays open, for it is another bar's
music and nobody has seen it in this one.  A bar that could not be right as it
was loses nothing by it.  Where the like bars differ, nothing is written.

And a hole `gap_fill` filled with nothing but a rest (right 32 times of 32 on
those pictures, wrong twice in the bass drum part) is asked about where a like
bar of the piece has a note in that place.

Before either, the original is looked at: where a hole holds nothing but
rests shaped as the page's own, they are written and nothing is asked
(`hole_rests`).

A hole is a stretch of a bar that no note and no drawn rest of *any* voice on
the staff covers: a second voice that begins late is no hole.  A bar under a
bar-repeat sign, one filled because a part is shorter than the others, and
one nothing at all was read in (`empty_bars` has those) are left.

Pure functions over a tree and the doubts.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from fractions import Fraction
from typing import Iterator, Sequence
from xml.etree import ElementTree as ET

from . import drawn_bars, empty_bars, frame, gap_fill
from . import notes as notes_mod

KIND = empty_bars.KIND
# What a note copied from another bar leaves behind: these join it to a note beside it there.
JOINS = ("slur", "glissando", "slide")


def uncovered(measure: ET.Element, staff: int, divisions: int) -> list[tuple[Fraction, Fraction]]:
    """(start, end) in quarters of each stretch of the bar with nothing on `staff`."""
    at = end = Fraction(0)
    covered: list[tuple[Fraction, Fraction]] = []
    for child in measure:
        if child.tag == "attributes":
            text = (child.findtext("divisions") or "").strip()
            divisions = int(text) if text.isdigit() and int(text) > 0 else divisions
        if child.tag not in ("note", "forward", "backup"):
            continue
        if child.tag == "note" and (child.find("chord") is not None or child.find("grace") is not None):
            continue
        length = Fraction(frame._ticks(child), divisions)
        if child.tag == "backup":
            at -= length
            continue
        mine = (child.findtext("staff") or "1").strip() == str(staff)
        if child.tag == "note" and mine and not (
                child.find("rest") is not None and child.get("print-object") == "no"):
            covered.append((at, at + length))
        at += length
        end = max(end, at)
    out, reached = [], Fraction(0)
    for start, stop in sorted(covered):
        if start > reached:
            out.append((reached, start))
        reached = max(reached, stop)
    if covered and end > reached:
        out.append((reached, end))
    return out


def of_part(part: ET.Element, staff: int = 1) -> Iterator[tuple[int, list[tuple[Fraction, Fraction]]]]:
    """(measure index, its holes) of every bar of a staff that has one."""
    signs = empty_bars.under_signs(part)
    divisions = 1
    for index, measure in enumerate(part.findall("measure")):
        text = (measure.findtext("attributes/divisions") or "").strip()
        now = int(text) if text.isdigit() and int(text) > 0 else divisions
        if index not in signs and not (measure.get("id") or "").startswith("filled-"):
            found = uncovered(measure, staff, divisions)
            if found:
                yield index, found
        divisions = now


def _wrote(bar: notes_mod.Bar, gaps: Sequence[tuple[Fraction, Fraction]] = ()) -> Counter:
    """What a bar holds outside its gaps (a rest not drawn is no reading)."""
    return Counter(gap_fill._key(e) for e in bar.events if not e.grace
                   and not any(start <= e.onset < start + length for start, length in gaps))


def _like(bars: dict[int, notes_mod.Bar], index: int, wrote: Counter,
          gaps: Sequence[tuple[Fraction, Fraction]], leave: set[int]) -> dict[tuple, list[int]]:
    """What the bars of a staff that hold all of `wrote` have in the gaps
    (start, length), each with the bars that have it.  Nothing tied: that is
    half of something in the bar beside."""
    here, out = bars[index], {}
    for other, bar in bars.items():
        if other == index or other in leave or (bar.clef, bar.time) != (here.clef, here.time):
            continue
        if wrote - _wrote(bar):
            continue
        left, put = wrote.copy(), []
        for event in bar.events:
            if event.grace:
                continue
            if left[gap_fill._key(event)] > 0:
                left[gap_fill._key(event)] -= 1
            else:
                put.append(event)
        if put and not any(e.tied for e in put) and gap_fill._fits(list(gaps), put):
            out.setdefault(tuple(sorted(map(gap_fill._key, put), key=str)), []).append(other)
    return out


def _fill(measure: ET.Element, other: ET.Element, staff: int, mine: int, theirs: int,
          gaps: Sequence[tuple[Fraction, Fraction]]) -> bool:
    """The notes `other` has in the gaps of `measure`, put in; False, and
    nothing done, where either is more than one voice or a length is not whole."""
    here, there = (gap_fill.one_voice(bar, staff, step) for bar, step in ((measure, mine), (other, theirs)))
    if not here or not there or there[0]:
        return False
    ratio = Fraction(mine, theirs)
    wanted = []
    for start, length in gaps:
        inside = [note for onset, note in there[1] if start <= onset < start + length]
        empty = [node for at, _long, node in here[0] if start <= at < start + length] + [
            note for onset, note in here[1] if start <= onset < start + length]
        if not inside or not empty or any((frame._ticks(n) * ratio).denominator != 1 for n in inside):
            return False
        wanted.append((empty, inside))
    for empty, inside in wanted:
        at = list(measure).index(empty[0])
        for node in empty:
            measure.remove(node)
        for k, note in enumerate(inside):
            fresh = gap_fill._restated(note, ratio)
            for notations in fresh.findall("notations"):
                for node in [n for n in notations if n.tag in JOINS]:
                    notations.remove(node)
            measure.insert(at + k, fresh)
    drawn_bars._mend_beams(measure)
    return True


def _beats(gaps: Sequence[tuple[Fraction, Fraction]]) -> str:
    return " and ".join(f"beat {float(a) + 1:g} to {float(a + n) + 1:g}" for a, n in gaps)


def _numbers(measures: Sequence[ET.Element], bars: Sequence[int]) -> str:
    named = [measures[k].get("number") or str(k + 1) for k in bars]
    more = f" and {len(named) - 4} more" if len(named) > 4 else ""
    return ("bar " if len(named) == 1 else "bars ") + ", ".join(named[:4]) + more


def _rests_put_in(doubt) -> list[tuple[Fraction, Fraction]]:
    """(start, length) of each rest `gap_fill` put in a bar where it put in
    nothing else; [] otherwise."""
    found = re.search(r"nothing written where (.*?) stand", doubt.detail or "")
    if doubt.resolved != gap_fill.RESOLVED or not found:
        return []
    each = [re.fullmatch(r"rest@([\d.]+)\+([\d.]+)", text) for text in found.group(1).split()]
    return [(Fraction(m.group(1)).limit_denominator(96), Fraction(m.group(2)).limit_denominator(96))
            for m in each] if all(each) else []


def _no_rest_there(pictures, part: ET.Element, staff: int, index: int, put: tuple,
                   gaps: Sequence[tuple[Fraction, Fraction]]) -> bool:
    """Whether a quarter rest like bars have would be put where the picture
    has none: a half note, or a repeat sign, taken for two quarters' rest."""
    return pictures is not None and any(
        str(key[2]) == "rest" and key[1] == 1 and start <= key[0] < start + length
        and pictures.absent(part, staff, index, start, length)
        for key in put for start, length in gaps)


def as_printed(tree: ET.ElementTree, spans: Sequence, doubts: list, pictures=None) -> list[dict]:
    """Write the rests the original prints in a hole (`pictures`, a
    `hole_rests.Pictures`); fill what like bars fill in one way, in place; see
    that every bar with a hole left has an open doubt (`doubts` is changed
    where one is there already) and return the fields of the new ones."""
    from . import hole_rests
    from .transcribe import _describe

    parts = {p.get("id"): p for p in tree.getroot().findall("part")}
    asked = {(d.part, d.measure): d for d in reversed(doubts) if not d.resolved and d.measure is not None}
    out = []

    def page_of(index: int) -> int | None:
        return next((s.page for s in spans
                     if s.first_measure <= index < s.first_measure + s.measures), None)

    for staff in notes_mod.staves(tree):
        part = parts.get(staff.part)
        if part is None:
            continue
        measures = part.findall("measure")
        found = dict(of_part(part, staff.number))
        seen: dict[int, list] = {}
        if found and pictures is not None:
            held = gap_fill._divisions_in_force(part)
            for index, gaps in found.items():
                for start, end in gaps:
                    names = pictures.printed(part, staff.number, index, start, end - start)
                    if names and hole_rests.write(measures[index], staff.number, held[index], start, names):
                        seen.setdefault(index, []).append((start, end - start))
            for index, gaps in seen.items():
                drawn_bars._mend_beams(measures[index])
                out.append({"kind": frame.KIND, "page": page_of(index), "part": staff.part,
                            "staff": staff.number if staff.number > 1 else None, "measure": index,
                            "number": measures[index].get("number"), "suggestions": [],
                            "detail": f"nothing was read from {_beats(gaps)} of this bar; the original prints a "
                                      "rest there, known by the shape of the other rests of its pages",
                            "resolved": "the printed rest written in"})
            found = {k: gaps for k, gaps in dict(of_part(part, staff.number)).items() if k in found}
            bars = {bar.source: bar for bar in next(
                s for s in notes_mod.staves(tree) if (s.part, s.number) == (staff.part, staff.number)).bars}
        else:
            bars = {bar.source: bar for bar in staff.bars}
        rests = {d.measure: (d, gaps) for d in doubts if d.part == staff.part and d.measure is not None
                 for gaps in [_rests_put_in(d)] if gaps}
        if not found and not rests:
            continue
        held = gap_fill._divisions_in_force(part)
        leave = {*found, *rests, *empty_bars.under_signs(part)}
        todo = []
        for index, holes in found.items():
            gaps = [(a, b - a) for a, b in holes]
            wrote = _wrote(bars[index], gaps) if index in bars else Counter()
            todo.append((index, gaps, _like(bars, index, wrote, gaps, leave) if wrote else {}))
        for index, gaps, like in todo:
            doubt = asked.get((staff.part, index))
            said = f"nothing was read from {_beats(gaps)} of this bar, no note and no rest"
            tips: list[str] = []
            texts = [(_describe([e for e in bars[others[0]].events if gap_fill._key(e) in put
                                 and not e.grace]), _numbers(measures, others)) for put, others in like.items()]
            first = next(iter(like.values()))[0] if len(like) == 1 else None
            filled = first is not None and not _no_rest_there(
                pictures, part, staff.number, index, next(iter(like)), gaps) and _fill(measures[index], measures[first], staff.number,
                                                 held[index], held[first], gaps)
            if filled:
                said += (f"; {texts[0][1]} of the piece hold the rest of it and {texts[0][0]} there, and "
                         "that is written in.  Look at it: it was not seen in this bar")
            elif texts:
                tips = [f"{text} there, as in {where}" for text, where in texts[:3]]
            if doubt is None:
                out.append({"kind": KIND, "page": page_of(index), "part": staff.part,
                            "staff": staff.number if staff.number > 1 else None, "measure": index,
                            "number": measures[index].get("number"), "detail": said, "resolved": "",
                            "suggestions": tips})
            elif filled:
                doubt.detail = f"{said}.  Listed before: {doubt.detail}"
        for index, (doubt, gaps) in rests.items():
            if index not in bars or (staff.part, index) in asked:
                continue
            wrote = _wrote(bars[index], gaps)
            notes = {put: others for put, others in _like(bars, index, wrote, gaps, leave).items()
                     if any("rest" not in str(key[2]) for key in put)}
            if not notes or pictures is not None and all(
                    pictures.printed(part, staff.number, index, *gap) for gap in gaps):
                continue
            put, others = max(notes.items(), key=lambda one: len(one[1]))
            text = _describe([e for e in bars[others[0]].events if gap_fill._key(e) in put and not e.grace])
            doubt.resolved = ""
            doubt.suggestions = [f"{text} there, as in {_numbers(measures, others)}"]
            doubt.detail += (f".  A rest was put in, and {_numbers(measures, others)} of the piece, the same "
                             f"otherwise, have {text} in its place: look at it")
    return out
