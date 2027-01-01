"""The first engine's second reading put under the file's clef, where the staff
has no pitch to lose: under a percussion clef, and on a staff of one line.

There a note is its place on the staff and nothing else, and which clef a
reader takes the sign at the line's head for is no opinion on any note.  One
published set of three percussion parts (2027-01-01): a part of bass drums
read the second time under a bass clef, 12 lines and spaces lower, and two
one-line parts with a clef that changed from line to line, each time at
random.  Every bar differed, a doubt on each of them, and since no bar held a
note of the other reading the bars were paired wrongly as well: fourteen were
said to have "no bar at all" in a reading that held them.

Only the second reading is changed, which is never the file.  A bar with a
clef change inside it is left.  Pure functions over two trees.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from typing import Collection

from . import notes as notes_mod
from .one_line import _CLEF_LINE, _CLEF_PITCH, _insert, _place, _spell, _staff_of

B4 = _place("B", "4")


def middle(name: str | None) -> int:
    """The step count of the middle line under a clef named as `notes.Bar.clef`
    names it ("G2", "F4", "C3", "percussion", "G2-1"); B4 where it says nothing."""
    found = re.fullmatch(r"(G|F|C|percussion)(\d?)([+-]\d)?", name or "")
    if not found:
        return B4
    sign, line, octave = found.groups()
    return _CLEF_PITCH[sign] + 2 * (3 - int(line or _CLEF_LINE[sign])) + 7 * int(octave or 0)


def _on_the_staff(staves: list[list[notes_mod.Bar]]) -> list[list[notes_mod.Bar]]:
    """The same bars, each note named by its place, as under a treble clef."""
    def named(event: notes_mod.Event, by: int) -> notes_mod.Event:
        found = re.fullmatch(r"(?:x:)?([A-G])[^0-9-]*(-?\d+)", event.pitch)
        at = _place(found[1], found[2]) if found else None
        return event if at is None else replace(event, pitch="".join(_spell(at + by)))

    return [[replace(bar, events=[named(e, B4 - middle(bar.clef)) for e in bar.events]) for bar in staff]
            for staff in staves]


def put_under(tree: ET.ElementTree, again: ET.ElementTree, single: Collection[int] = ()
              ) -> dict[tuple[str, int, int], int]:
    """Give the bars of `again` that stand beside a bar of `tree` without
    pitch that bar's clef, every note kept at its place on the staff, in place.

    `single` is the indexes of the measures whose staff is printed with one
    line.  Returns (part id, staff number, measure's index in `tree`) of each
    bar moved -> how many lines and spaces lower its notes stood before.
    Nothing is done where the two hold different numbers of staves."""
    mine, twice = notes_mod.staves(tree), notes_mod.staves(again)
    if not mine or len(mine) != len(twice):
        return {}
    a, b = [s.bars for s in mine], [s.bars for s in twice]

    def free(bar: notes_mod.Bar) -> bool:
        return bar.clef == "percussion" or bar.source in single

    if not any(free(bar) and bar.notes for bars in a for bar in bars):
        return {}
    pairs = [(i, j) for i, j in notes_mod.pair_bars(_on_the_staff(a), _on_the_staff(b))
             if i is not None and j is not None]
    parts = {part.get("id", ""): part for part in again.getroot().findall("part")}
    moved: dict[tuple[str, int, int], int] = {}
    for staff, other in zip(mine, twice):
        measures = parts[other.part].findall("measure")
        want: dict[int, str] = {}                      # index in `again` -> the clef it gets
        for i, j in pairs:
            if i >= len(staff.bars) or j >= len(other.bars):
                continue
            bar, there = staff.bars[i], other.bars[j]
            measure = measures[there.source]
            if not free(bar) or _changes_inside(measure, other.number):
                continue
            unpitched = bar.clef == "percussion"
            by = middle(bar.clef) - middle(there.clef)
            for note in measure.findall("note"):
                if int(_staff_of(note)) == other.number:
                    _to(note, by, unpitched)
            want[there.source] = bar.clef or "percussion"
            if by:
                moved[(staff.part, staff.number, bar.source)] = by
        _write_clefs(measures, other, want)
    return moved


def _changes_inside(measure: ET.Element, staff: int) -> bool:
    """Does a clef stand behind a note of the bar on this staff?"""
    begun = False
    for child in measure:
        if child.tag == "note":
            begun = True
        elif child.tag == "attributes" and begun and any(_numbered(clef) == staff for clef in child.findall("clef")):
            return True
    return False


def _numbered(clef: ET.Element) -> int:
    return int(clef.get("number") or 1)


def _to(note: ET.Element, by: int, unpitched: bool) -> None:
    """Move the note `by` lines and spaces, and write it with a pitch or without."""
    holder = note.find("pitch") if note.find("pitch") is not None else note.find("unpitched")
    if holder is None:
        rest = note.find("rest")
        if rest is None or rest.find("display-step") is None or rest.find("display-octave") is None:
            return
        at = _place(rest.findtext("display-step") or "", rest.findtext("display-octave") or "")
        if at is not None:
            rest.find("display-step").text, rest.find("display-octave").text = _spell(at + by)
        return
    was = holder.tag == "unpitched"
    at = _place(holder.findtext("display-step" if was else "step") or "",
                holder.findtext("display-octave" if was else "octave") or "")
    if at is None or (was == unpitched and not by):
        return
    fresh = ET.Element("unpitched" if unpitched else "pitch")
    step, octave = _spell(at + by)
    ET.SubElement(fresh, "display-step" if unpitched else "step").text = step
    ET.SubElement(fresh, "display-octave" if unpitched else "octave").text = octave
    note[list(note).index(holder)] = fresh
    if unpitched:
        for accidental in note.findall("accidental"):
            note.remove(accidental)


def _write_clefs(measures: list[ET.Element], staff: notes_mod.Staff, want: dict[int, str]) -> None:
    """State each bar's clef where it is not the one in force: `want`'s, or
    the one the bar had."""
    now: str | None = None
    for bar in staff.bars:
        measure = measures[bar.source]
        if not _changes_inside(measure, staff.number):
            due = want.get(bar.source, bar.clef)
            for attributes in measure.findall("attributes"):
                for clef in attributes.findall("clef"):
                    if _numbered(clef) == staff.number:
                        attributes.remove(clef)
            if due is not None and due != now:
                _insert(_at_start(measure), _clef(due, staff.number))
            now = due
        else:
            now = None                                 # stated again in the next bar


def _at_start(measure: ET.Element) -> ET.Element:
    """The measure's attributes before its first note, made where there are none."""
    at = 0
    for child in measure:
        if child.tag == "attributes":
            return child
        if child.tag in ("note", "forward", "backup"):
            break
        at += child.tag == "print"
    made = ET.Element("attributes")
    measure.insert(at, made)
    return made


def _clef(name: str, number: int) -> ET.Element:
    found = re.fullmatch(r"([A-Za-z]+?)(\d?)([+-]\d)?", name)
    clef = ET.Element("clef", {"number": str(number)} if number > 1 else {})
    sign, line, octave = found.groups() if found else (name, "", None)
    ET.SubElement(clef, "sign").text = sign
    if line:
        ET.SubElement(clef, "line").text = line
    if octave:
        ET.SubElement(clef, "clef-octave-change").text = str(int(octave))
    return clef
