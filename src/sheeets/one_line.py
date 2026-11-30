"""A one-line staff, read off a page with four lines drawn round it, written
back on the one line it prints.

`render`'s `oneline` preparation draws a five-line staff round each single
line so that Copisteria can read it (`detect.single` finds them).  What comes
back is five-line music: every note on the drawn staff's middle line, under
whatever clef the reader guessed, since none is printed -- a treble clef and
B4 on two of the engraved one-line pieces, a bass clef and D3 on the third.
This writes it as the page prints it and as every one of the eight engraved
answer keys spells it: `<staff-lines>1</staff-lines>` under a percussion
clef, each note unpitched, its place counted from the middle line of the
drawn staff to E4 (MusicXML counts a staff's lines up from the bottom of five,
so the one line is the bottom line, E4 under a percussion clef).

It moves notes on the staff only by the lines that were drawn, never by what
is heard; a note a step off the drawn middle line stays a step off the one
line.  Clefs read inside the one-line stretch were read off drawn lines and
go.  Pure functions over the tree.
"""

from __future__ import annotations

import copy
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

ONE_LINE = "one-line-staff"

STEPS = "CDEFGAB"
LINE = 4 * 7 + STEPS.index("E")   # E4: the one line, under a percussion clef

# The pitch on a clef's own line, as a step count, and the line it sits on.
_CLEF_PITCH = {"G": 4 * 7 + STEPS.index("G"), "F": 3 * 7 + STEPS.index("F"),
               "C": 4 * 7 + STEPS.index("C"), "percussion": 4 * 7 + STEPS.index("G")}
_CLEF_LINE = {"G": 2, "F": 4, "C": 3, "percussion": 2}

# MusicXML's order inside <attributes>.
_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol",
          "instruments", "clef", "staff-details", "transpose", "for-part", "directive",
          "measure-style"]


def middle_of(clef: ET.Element | None) -> int:
    """The step count of the middle line under `clef` (B4 when unknown)."""
    if clef is None:
        return 4 * 7 + STEPS.index("B")
    sign = (clef.findtext("sign") or "G").strip()
    if sign not in _CLEF_PITCH:
        sign = "G"
    try:
        line = int(clef.findtext("line") or _CLEF_LINE[sign])
    except ValueError:
        line = _CLEF_LINE[sign]
    try:
        octave = int(clef.findtext("clef-octave-change") or 0)
    except ValueError:
        octave = 0
    return _CLEF_PITCH[sign] + 2 * (3 - line) + 7 * octave


def _place(step: str, octave: str) -> int | None:
    try:
        return int(octave) * 7 + STEPS.index(step.strip().upper())
    except (ValueError, AttributeError):
        return None


def _spell(count: int) -> tuple[str, str]:
    return STEPS[count % 7], str(count // 7)


def _insert(attributes: ET.Element, element: ET.Element) -> None:
    """Put `element` in `attributes` where MusicXML's order wants it."""
    rank = _ORDER.index(element.tag) if element.tag in _ORDER else len(_ORDER)
    at = len(attributes)
    for k, child in enumerate(attributes):
        if (_ORDER.index(child.tag) if child.tag in _ORDER else len(_ORDER)) > rank:
            at = k
            break
    attributes.insert(at, element)


def _attributes(measure: ET.Element) -> ET.Element:
    found = measure.find("attributes")
    if found is not None:
        return found
    found = ET.Element("attributes")
    at = 0
    while at < len(measure) and measure[at].tag == "print":
        at += 1
    measure.insert(at, found)
    return found


def _staff_of(element: ET.Element) -> str:
    return (element.get("number") if element.tag in ("clef", "staff-details")
            else element.findtext("staff")) or "1"


def _set_staff(attributes: ET.Element, staff: str, staves: int, lines: int,
               clef: ET.Element | None) -> None:
    clef_out = ET.Element("clef")
    if clef is None:
        ET.SubElement(clef_out, "sign").text = "percussion"
        ET.SubElement(clef_out, "line").text = "2"
    else:
        for child in clef:
            clef_out.append(copy.deepcopy(child))
    details = ET.Element("staff-details")
    ET.SubElement(details, "staff-lines").text = str(lines)
    if staves > 1:
        clef_out.set("number", staff)
        details.set("number", staff)
    _insert(attributes, clef_out)
    _insert(attributes, details)


def write(tree: ET.ElementTree, spans: Sequence, prepared: Mapping[int, int]) -> list[dict]:
    """Write the bars of the pages in `prepared` (page from 1 -> how many
    one-line staves were found on it) on one line, in place, and return one
    resolved doubt a page, as `Doubt` fields."""
    if not prepared:
        return []
    bars = {index for span in spans if span.page in prepared
            for index in range(span.first_measure, span.first_measure + span.measures)}
    if not bars:
        return []
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        clefs: dict[str, ET.Element] = {}
        staves = 1
        inside = False
        for index, measure in enumerate(measures):
            attributes = measure.find("attributes")
            read: dict[str, ET.Element] = {}
            if attributes is not None:
                try:
                    staves = int(attributes.findtext("staves") or staves)
                except ValueError:
                    pass
                for clef in attributes.findall("clef"):
                    read[_staff_of(clef)] = clef
            clefs.update(read)
            now = index in bars
            if now:
                for note in measure.findall("note"):
                    middle = middle_of(clefs.get(_staff_of(note)))
                    _move(note, middle)
                if attributes is not None:
                    for clef in attributes.findall("clef"):
                        attributes.remove(clef)
                    for details in attributes.findall("staff-details"):
                        attributes.remove(details)
                    if not len(attributes):
                        measure.remove(attributes)
                if not inside:
                    target = _attributes(measure)
                    for staff in range(1, staves + 1):
                        _set_staff(target, str(staff), staves, 1, None)
            elif inside:
                target = _attributes(measure)
                for staff in range(1, staves + 1):
                    if str(staff) not in read:
                        _set_staff(target, str(staff), staves, 5, clefs.get(str(staff)))
                    _put_lines(target, str(staff), staves)
            inside = now
    return [{"kind": ONE_LINE, "page": page,
             "detail": (("1 staff on this page prints" if count == 1 else
                         f"{count} staves on this page print") + " one line, which neither "
                        "engine reads; four lines were drawn round each for the reading, "
                        "and its notes are written back on the one line, moved by as many "
                        "steps as they sat from the drawn staff's middle line"),
             "resolved": "read with four lines drawn, written on one line",
             "suggestions": ["check each note is on the line, or above or below it, as printed"]}
            for page, count in sorted(prepared.items())]


def _put_lines(attributes: ET.Element, staff: str, staves: int) -> None:
    """Five lines again after a one-line stretch, where the clef was read."""
    for details in attributes.findall("staff-details"):
        if staves == 1 or details.get("number") == staff:
            return
    details = ET.Element("staff-details")
    ET.SubElement(details, "staff-lines").text = "5"
    if staves > 1:
        details.set("number", staff)
    _insert(attributes, details)


def _move(note: ET.Element, middle: int) -> None:
    pitch = note.find("pitch")
    if pitch is not None:
        count = _place(pitch.findtext("step") or "", pitch.findtext("octave") or "")
        if count is None:
            return
        step, octave = _spell(LINE + count - middle)
        unpitched = ET.Element("unpitched")
        ET.SubElement(unpitched, "display-step").text = step
        ET.SubElement(unpitched, "display-octave").text = octave
        position = list(note).index(pitch)
        note.remove(pitch)
        note.insert(position, unpitched)
        for accidental in note.findall("accidental"):
            note.remove(accidental)
        return
    for holder in (note.find("unpitched"), note.find("rest")):
        if holder is None or holder.find("display-step") is None:
            continue
        count = _place(holder.findtext("display-step") or "",
                       holder.findtext("display-octave") or "")
        if count is None:
            continue
        step, octave = _spell(LINE + count - middle)
        holder.find("display-step").text = step
        if holder.find("display-octave") is not None:
            holder.find("display-octave").text = octave
