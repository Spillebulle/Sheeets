"""The bar whose second voice only rests: every note of the first kept.

Where a staff's other voice has nothing in a bar, parts print a whole-bar
rest under (or over) the notes.  Copisteria's detector boxes that rest and its
reader puts every note of the bar at its beat; its writer then ends the voice
at the rest.  The notes after it are gone, and a hidden rest as long as the
bar stands after the ones before it, so the bar is as good as never right.

The bar is written from the reader's own notes: each has its value, dots,
beat, line, accidental and grace.  What has to hold, or nothing is written:

*   one voice in the file's bar, on the only staff of its part, that ends in
    a hidden rest of the whole bar or more, and one whole-bar rest seen on the page;
*   the reader's notes and rests follow each other without a gap or an
    overlap from the first beat and fill the bar's metre exactly;
*   the file's own notes are the first of them: same order, values, dots and
    places on the staff.  They stay as they are, and say which line is which;
*   a note put in is of no tuplet and no tie, and under a clef with pitches
    it is in the key, with no accidental before it on its line in the bar.

The rest is then written for the second voice, as the original prints it.
Measured 2027-01-02: `NOTES.md`, "The bar whose second voice only rests".
"""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Any, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import frame, rhythm, witness

KIND = frame.KIND
LENGTH = {"whole": 4, "half": 2, "quarter": 1, "eighth": Fraction(1, 2), "16th": Fraction(1, 4),
          "32nd": Fraction(1, 8), "64th": Fraction(1, 16)}


def _whole_rest(note: ET.Element) -> bool:
    return note.find("rest") is not None and note.get("print-object") == "no"


def _read(tokens: Sequence[dict], length: Fraction) -> list[list[dict]] | None:
    """The reader's notes and rests of the bar in order, a chord's together,
    graces each by itself before what they belong to; None where they do not
    fill `length` quarters one after the other."""
    music = []
    for k, token in enumerate(tokens):
        name = str(witness._value(token, "cls") or "")
        if not name.startswith(("note_", "rest_")):
            continue
        onset = token.get("onset")
        if onset is None or name.split("_", 1)[1] not in LENGTH \
                or witness._value(token, "tup") not in (None, "none"):
            return None
        music.append((Fraction(float(onset)).limit_denominator(64), not _grace(token), k, token))
    if len({witness._value(t, "voice") for *_x, t in music}) != 1:
        return None
    out: list[list[dict]] = []
    at = Fraction(0)
    last = None
    for onset, full, _k, token in sorted(music, key=lambda m: m[:3]):
        if not full:
            out.append([token])
            continue
        if last == onset and _is_note(token) and _is_note(out[-1][0]) and not _grace(out[-1][0]):
            if _long(token) != _long(out[-1][0]):
                return None
            out[-1].append(token)
            continue
        if onset != at:
            return None
        out.append([token])
        last, at = onset, onset + _long(token)
    return out if at == length and out and not _grace(out[-1][0]) else None


def _is_note(token: dict) -> bool:
    return str(witness._value(token, "cls") or "").startswith("note_")


def _grace(token: dict) -> bool:
    return witness._value(token, "grace") not in (None, "none")


def _dots(token: dict) -> int:
    return int(witness._value(token, "dots") or 0)


def _name(token: dict) -> str:
    return str(witness._value(token, "cls") or "").split("_", 1)[1]


def _long(token: dict) -> Fraction:
    return Fraction(LENGTH[_name(token)]) * (2 - Fraction(1, 2 ** _dots(token)))


def _groups(notes: Sequence[ET.Element]) -> list[list[ET.Element]]:
    out: list[list[ET.Element]] = []
    for note in notes:
        if note.find("chord") is not None and out:
            out[-1].append(note)
        else:
            out.append([note])
    return out


def _shift(written: Sequence[Sequence[ET.Element]], read: Sequence[Sequence[dict]]) -> int | None:
    """How far the file's heights are over the reader's places, where its
    notes are the first of the reader's; None where they are not."""
    apart: set[int] = set()
    for notes, tokens in zip(written, read):
        first, token = notes[0], tokens[0]
        rest = first.find("rest") is not None
        if rest == _is_note(token) or len(notes) != len(tokens) \
                or (first.find("grace") is not None) != _grace(token) \
                or (first.findtext("type") or "") != _name(token) or len(first.findall("dot")) != _dots(token):
            return None
        if rest:
            continue
        heights = [rhythm._height(note) for note in notes]
        if None in heights:
            return None
        apart |= {h - p for h, p in zip(sorted(heights), sorted(rhythm._place(t) for t in tokens))}
    return apart.pop() if len(apart) == 1 else None


def _made(token: dict, like: ET.Element, shift: int, fifths: int, divisions: int, chord: bool
          ) -> ET.Element:
    from . import drawn_notes

    note = ET.Element("note")
    if _grace(token):
        ET.SubElement(note, "grace", {"slash": "yes"} if witness._value(token, "grace") == "acc" else {})
    if chord:
        ET.SubElement(note, "chord")
    if _is_note(token):
        height = shift + rhythm._place(token)
        drawn_notes._pitch(note, height, None if like.find("unpitched") is not None
                           else frame._key_alter(rhythm._STEPS[height % 7], fifths), False)
    else:
        ET.SubElement(note, "rest")
    if not _grace(token):
        ET.SubElement(note, "duration").text = str(int(_long(token) * divisions))
    for tag in ("voice", "type", "dot", "stem", "staff"):
        if tag == "type":
            ET.SubElement(note, "type").text = _name(token)
        elif tag == "dot":
            for _dot in range(_dots(token)):
                ET.SubElement(note, "dot")
        elif like.find(tag) is not None and (tag != "stem" or _is_note(token) and _name(token) != "whole"):
            ET.SubElement(note, tag).text = like.findtext(tag)
    return note


def put_back(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]) -> list[dict[str, Any]]:
    """Write such bars whole, in place; one resolved doubt for each, as the
    fields of a doubt.  `readings` are `rhythm.load`'s."""
    from . import edits

    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    out: list[dict[str, Any]] = []
    frames: dict[int, list] = {}
    for span in spans:
        reading = readings.get(span.page)
        if not reading or not parts:
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed, witness.staves_on(staves, span))
        for (row, index), tokens in sorted((bars or {}).items(), key=lambda kv: (kv[0][1], kv[0][0])):
            part, number = staves[row]
            if sum(1 for which, _n in staves if which is part) != 1:
                continue
            measures = part.findall("measure")
            if index >= len(measures):
                continue
            measure = measures[index]
            notes = measure.findall("note")
            if len(notes) < 2 or not _whole_rest(notes[-1]) or any(map(_whole_rest, notes[:-1])) \
                    or measure.find("backup") is not None or measure.find("forward") is not None \
                    or len({n.findtext("voice") for n in notes}) != 1 \
                    or sum(str(witness._value(t, "cls") or "") == "mRest_measure" for t in tokens) != 1:
                continue
            here = frames.setdefault(id(part), edits.frames(part))[index]
            if here.expected is None or frame._ticks(notes[-1]) < here.expected * here.divisions:
                continue
            read = _read(tokens, here.expected)
            written = _groups(notes[:-1])
            if read is None or len(written) > len(read):
                continue
            shift = _shift(written, read)
            like = next((n for n in notes if n.find("rest") is None and n.find("grace") is None), None)
            new = read[len(written):]
            if shift is None or like is None or not _plain(new, notes, shift, like) \
                    or any((_long(t) * here.divisions).denominator != 1 for group in new for t in group):
                continue
            made = [_made(t, like, shift, here.keys.get(1, 0), here.divisions, k > 0)
                    for group in new for k, t in enumerate(group)]
            _write(measure, notes[-1], made, int(here.expected * here.divisions))
            if made:
                edits.rebeam(measure, here)
            heads = sum(n.find("rest") is None for n in made)
            out.append({
                "kind": KIND, "page": span.page, "part": part.get("id"), "staff": None, "measure": index,
                "number": measure.get("number"), "suggestions": [],
                "detail": "the original prints a whole-bar rest beside the notes of this bar, for a second "
                          "voice that is silent; the reading had it after them"
                          + (f", and the {heads} note{'s' if heads != 1 else ''} printed behind it left out" if heads
                             else ""),
                "resolved": "the notes written as the first engine read them, and the rest beside them"})
    return out


def _plain(new: Sequence[Sequence[dict]], notes: Sequence[ET.Element], shift: int, like: ET.Element) -> bool:
    """Whether nothing about the notes to put in is left to guess."""
    pitched = like.find("unpitched") is None
    signed = {rhythm._height(n) for n in notes if n.find("accidental") is not None}
    for token in (t for group in new for t in group if _is_note(t)):
        if float(token.get("tie") or 0) >= 0.5:
            return False
        if pitched and (witness._value(token, "alter") not in (None, "key")
                        or shift + rhythm._place(token) in signed):
            return False
    return True


def _write(measure: ET.Element, rest: ET.Element, made: Sequence[ET.Element], ticks: int) -> None:
    at = list(measure).index(rest)
    measure.remove(rest)
    other = copy.deepcopy(rest)
    other.attrib.pop("print-object", None)
    other.find("rest").set("measure", "yes")
    voice = (rest.findtext("voice") or "1").strip()
    rhythm._set(other, "voice", str(int(voice) + 1) if voice.isdigit() else "2",
                ("rest", "duration", "tie", "instrument"))
    for k, element in enumerate([*made, rhythm._step_back(ticks), other]):
        measure.insert(at + k, element)
