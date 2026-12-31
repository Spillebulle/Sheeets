"""Rolls and trills written as a wave over the notes, tied to those notes.

A roll is written with strokes across the stem (`strokes`), or as "tr" with a
wavy line after it, or in a hand as the wavy line alone.  Neither engine reads
either: of eleven on one timpani part none came back, and one "tr" was read as
an octave line (2026-12-31).  For a percussionist that is one stroke for a
held sound, and nothing said so.

`detect.wavy` finds the lines, `as_printed` gives each to the notes it stands
over: the staff nearest to it, the first engine's own heads between its ends,
and each bar's heads paired one for one with the file's notes
(`noteheads.pair`).  Written as printed: `<trill-mark/>` only where a sign
stands before the line, `<wavy-line>` from the first note to the last.  What
cannot be tied to notes is an open `roll-not-written` doubt.

Figures: `NOTES.md`, "Rolls written as a wave".
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np

from . import frame, noteheads, rhythm, witness
from .detect import wavy
from .detect.projection import binarise, space_from_runs

RESOLVED = "rolls written as the original draws them, as a wavy line"
#: How far from the nearest line of its staff a wave may stand, in spaces.
NEAR = 8.0
#: The room "tr" takes before the line, and what a bare line may start late, in spaces.
SIGN, LATE = 3.2, 0.9
#: The widest gap between two pieces of one line, in spaces.
CUT = 6.0
INK = 160


def _heads(reading: dict) -> list[dict]:
    return [t for t in (reading.get("tokens") or {}).values()
            if isinstance(t, dict) and "box" in t
            and str(witness._value(t, "cls") or "").startswith("note_")
            and witness._real(t) >= witness.REAL
            and witness._value(t, "grace") in (None, "none")]


def _space(page: np.ndarray, heads: Sequence[dict]) -> float:
    """Pixels between two staff lines: as the page's own ink has it, or a
    head's height where that is nowhere near one (a page of one-line staves)."""
    tall = float(np.median([t["box"][3] - t["box"][1] for t in heads]))
    space = space_from_runs(binarise(page, INK))
    return float(space) if space and 0.6 * tall <= space <= 1.3 * tall else tall


def _middle(token: dict) -> float:
    return (token["box"][0] + token["box"][2]) / 2


def _foot(token: dict, space: float) -> float:
    """The bottom line of the staff a head stands on: `pos` counts half
    spaces up from the middle one."""
    return (token["box"][1] + token["box"][3]) / 2 + (rhythm._place(token) + 4) * space / 2


def _signed(ink: np.ndarray, wave: wavy.Wave, space: float) -> bool:
    """Whether a sign, "tr", stands at the head of the line: ink nearly a
    space tall and as wide that ends within a space of it (a word before a
    hand's bare wave ends further off), or runs into it, the line's own ink
    being half as tall again there."""
    from scipy import ndimage

    y0, y1 = max(0, int(wave.y - 1.3 * space)), int(wave.y + 1.1 * space)
    x0 = max(0, int(wave.x0))

    def tall(part: np.ndarray) -> int:
        rows = np.nonzero(part.any(axis=1))[0]
        return int(rows[-1] - rows[0] + 1) if rows.size else 0

    crop = ink[y0:y1, x0:int(wave.x1)]
    labels, _count = ndimage.label(crop, structure=np.ones((3, 3), dtype=int))
    if labels.size and labels.max():
        line = labels == max(range(1, labels.max() + 1),
                             key=lambda k: int((labels == k).any(axis=0).sum()))
        head = int(1.8 * space)
        if tall(line[:, :head]) >= max(0.75 * space, 1.5 * tall(line[:, head:])):
            return True
    begin = max(0, int(wave.x0 - 2.3 * space))
    before = ink[y0:y1, begin:x0]
    columns = np.nonzero(before.any(axis=0))[0]
    return bool(columns.size and x0 - begin - columns[-1] <= space
                and columns.size >= 0.7 * space and tall(before) >= 0.7 * space)


def _joined(waves: Sequence[wavy.Wave], ink: np.ndarray, space: float
            ) -> list[tuple[wavy.Wave, bool]]:
    """(wave, whether a sign stands before it), with the pieces of one line
    that a barline or a poor print has cut put together again: on one level,
    the later with no sign of its own."""
    out: list[tuple[wavy.Wave, bool]] = []
    for wave in sorted(waves, key=lambda w: w.x0):
        signed = _signed(ink, wave, space)
        near = next((k for k, (w, _s) in enumerate(out) if not signed
                     and abs(w.y - wave.y) <= 0.6 * space
                     and 0 <= wave.x0 - w.x1 <= CUT * space), None)
        if near is None:
            out.append((wave, signed))
        else:
            held, sign = out[near]
            out[near] = (replace(held, x1=wave.x1), sign)
    return sorted(out, key=lambda one: (one[0].y, one[0].x0))


def _under(wave: wavy.Wave, heads: Sequence[dict], space: float, signed: bool) -> list[dict]:
    """The heads of the staff nearest to a wave that stand between its ends."""
    left = wave.x0 - (SIGN if signed else LATE) * space
    within = [t for t in heads if left <= _middle(t) <= wave.x1 + 0.3 * space]

    def away(foot: float) -> float:
        return max(foot - 4 * space - wave.y, wave.y - foot)

    # the staff by its notes a little further on too: a staff over this one may
    # have a note between the ends where this one has none
    feet = [_foot(t, space) for t in heads
            if left - 15 * space <= _middle(t) <= wave.x1 + 15 * space]
    if not feet:
        return []
    nearest = min((foot for foot in feet if away(foot) >= 0), key=away, default=None)
    if nearest is None:
        return []
    if away(nearest) > NEAR * space:
        return []
    return sorted((t for t in within if abs(_foot(t, space) - nearest) <= 1.5 * space),
                  key=_middle)


def _one_voice(found: list[tuple[int, object, ET.Element]], over: bool) -> list:
    """Of (bar, onset, note) under a wave, those of the voice it belongs to:
    where two voices share the staff a line over it is the upper one's, a
    line under it the lower one's."""
    voices = {(n.findtext("voice") or "1").strip() for _b, _o, n in found}
    if len(voices) < 2:
        return found
    first = min((bar, onset) for bar, onset, _n in found)
    here = [n for bar, onset, n in found if (bar, onset) == first]
    pick = max if over else min
    mine = pick(here, key=lambda n: noteheads._height(noteheads._line(n)) or 0)
    voice = (mine.findtext("voice") or "1").strip()
    return [one for one in found if (one[2].findtext("voice") or "1").strip() == voice]


def _ornaments(note: ET.Element) -> ET.Element:
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        after = [k for k, child in enumerate(note) if child.tag in ("lyric", "play", "listen")]
        note.insert(after[0] if after else len(note), notations)
    ornaments = notations.find("ornaments")
    return ornaments if ornaments is not None else ET.SubElement(notations, "ornaments")


def _tied(note: ET.Element, kind: str) -> bool:
    return any(t.get("type") == kind for t in note.iterfind("tie"))


def _octave_undone(part: ET.Element, index: int, number: int) -> int:
    """Take the one octave line that begins in bar `index` out of the file,
    and its notes back to the octave they are printed in; how many notes, 0
    where there is not one such line with an end."""
    measures = part.findall("measure")
    lines = [(m, measure, d) for m, measure in enumerate(measures[index:], index)
             for d in measure.findall("direction")
             if d.find("direction-type/octave-shift") is not None
             and (d.findtext("staff") or "1").strip() == str(number)]
    kinds = [d.find("direction-type/octave-shift").get("type") for _m, _b, d in lines]
    if len(lines) < 2 or lines[0][0] != index or kinds[0] not in ("up", "down") \
            or kinds[1] != "stop" or sum(m == index and k != "stop" for (m, _b, _d), k
                                         in zip(lines, kinds)) != 1:
        return 0
    size = lines[0][2].find("direction-type/octave-shift").get("size", "8")
    by = {"8": 1, "15": 2}.get(size, 0) * (-1 if kinds[0] == "down" else 1)
    (first, _b, start), (last, _e, stop) = lines[:2]
    inside, moved = False, 0
    for measure in measures[first:last + 1]:
        for element in list(measure):
            if element is start:
                inside = True
            elif element is stop:
                inside = False
            elif inside and element.tag == "note" \
                    and (element.findtext("staff") or "1").strip() == str(number):
                octave = element.find("pitch/octave")
                if octave is not None and (octave.text or "").strip().isdigit():
                    octave.text = str(int(octave.text) + by)
                    moved += 1
    for _m, measure, direction in lines[:2]:
        measure.remove(direction)
    return moved


def _read_as_octave(wave: wavy.Wave, tokens: Sequence[dict], space: float) -> dict | None:
    """The octave sign the first engine saw where the wave's own "tr" stands."""
    for token in tokens:
        if str(witness._value(token, "cls") or "").startswith("octave_") and "box" in token:
            x0, y0, x1, y1 = token["box"]
            if wave.x0 - 3.5 * space <= (x0 + x1) / 2 <= wave.x0 + 2 * space \
                    and y0 - 0.5 * space <= wave.y <= y1 + 0.5 * space:
                return token
    return None


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               images: Mapping[int, object]) -> list[dict]:
    """Write each roll the original draws as a wavy line on its notes.
    Changes `tree` (ornaments of notes, nothing else); returns the fields of
    one resolved doubt a wave written, and an open one for each that could
    not be."""
    staves = witness._staves(tree)
    if not staves:
        return []
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    out: list[dict] = []
    before: ET.Element | None = None        # the note the last line ended on
    for span in sorted(spans, key=lambda s: s.page):
        reading, image = readings.get(span.page), images.get(span.page)
        heads = _heads(reading) if reading else []
        if not heads or image is None:
            continue
        page = noteheads._picture(image)
        space = _space(page, heads)
        waves = wavy.find(page, space, INK)
        if not waves:
            continue
        ink = page < INK
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)) or {}
        where = {id(t): key for key, tokens in bars.items() for t in tokens}
        every = [t for t in reading["tokens"].values() if isinstance(t, dict)]
        for wave, signed in _joined(waves, ink, space):
            under = _under(wave, heads, space, signed)
            if not under:
                continue            # no staff by it, or no note: no roll
            keys = {where.get(id(t)) for t in under}
            open_ = {"page": span.page, "part": None, "staff": None, "measure": None,
                     "number": None, "kind": rhythm.ROLL_UNPLACED, "resolved": "",
                     "suggestions": ["mark the rolled notes by hand"]}
            if None in keys or len({row for row, _i in keys}) != 1:
                out.append({**open_, "detail": "the original draws a roll or trill as a wavy "
                            "line on this page, in a bar where what was seen could not be lined "
                            "up with the reading's; it was not written"})
                continue
            row = next(iter(keys))[0]
            part, number = staves[row]
            measures = part.findall("measure")
            several = sum(1 for which, _n in staves if which is part) > 1
            first = min(index for _r, index in keys)
            at = {**open_, "part": part.get("id"), "staff": number if several else None,
                  "measure": first, "number": measures[first].get("number")
                  if first < len(measures) else None}
            lowered = 0
            octave = _read_as_octave(wave, every, space) if signed else None
            if octave is not None and (where.get(id(octave)) or (row, None))[0] == row:
                begun = where.get(id(octave), (row, first))[1]
                lowered = _octave_undone(part, begun, number)
            found, whole = [], True
            for _row, index in sorted(keys):
                paired = noteheads.pair(bars[row, index], noteheads._staff_notes(
                    measures[index], number, divisions[id(part)][index])) \
                    if index < len(measures) else None
                if not paired:
                    whole = False
                    break
                mine = {id(t) for t in under}
                found += [(index, onset, note) for token, (onset, note) in paired
                          if id(token) in mine]
            if not whole or not found:
                out.append({**at, "detail": "the original draws a roll or trill as a wavy line "
                            "over notes from this bar on, and the bar's heads could not be "
                            "paired one for one with the reading's notes; it was not written"})
                continue
            over = wave.y < _foot(under[0], space) - 2 * space
            found = sorted(_one_voice(found, over), key=lambda one: one[:2])
            begin, end = found[0], found[-1]
            begin = _leader(measures[begin[0]], begin[2])
            end = _leader(measures[end[0]], end[2])
            last = found[-1][0]
            goes_on = before is not None and _tied(begin, "stop") and _follows(
                part, before, begin)
            if goes_on:             # the same line, broken by the end of a staff
                for node in before.findall("notations/ornaments/wavy-line"):
                    if node.get("type") == "stop":
                        before.find("notations/ornaments").remove(node)
            else:
                ornaments = _ornaments(begin)
                if signed and ornaments.find("trill-mark") is None:
                    ET.SubElement(ornaments, "trill-mark")
                if ornaments.find("wavy-line") is None:
                    ET.SubElement(ornaments, "wavy-line", {"type": "start", "number": "1"})
            if not any(n.get("type") == "stop" for n in end.iterfind(
                    "notations/ornaments/wavy-line")):
                ET.SubElement(_ornaments(end), "wavy-line", {"type": "stop", "number": "1"})
            before = end
            to = measures[last].get("number")
            out.append({**at, "kind": frame.KIND, "resolved": RESOLVED, "suggestions": [],
                        "detail": "the original draws a "
                                  + ('"tr" and a wavy line' if signed else "wavy line")
                                  + (f" from this bar to bar {to}" if last != first
                                     else " in this bar")
                                  + " (neither engine reads one); written on the "
                                  f"{len({(b, o) for b, o, _n in found})} note(s) it stands over"
                                  + (f"; its sign had been read as an octave line, and {lowered} "
                                     "note(s) are back in the octave they are printed in"
                                     if lowered else "")})
    return out


def _leader(measure: ET.Element, note: ET.Element) -> ET.Element:
    """The first note of the chord a note is in: MusicXML writes what the
    whole chord has on that one."""
    notes = measure.findall("note")
    at = notes.index(note)
    while at and notes[at].find("chord") is not None:
        at -= 1
    return notes[at]


def _follows(part: ET.Element, before: ET.Element, note: ET.Element) -> bool:
    """Whether `note` is the next of its voice after `before`, tied to it."""
    if not _tied(before, "start"):
        return False
    voice = (note.findtext("voice") or "1").strip()
    line = [n for measure in part.findall("measure") for n in measure.findall("note")
            if n.find("chord") is None and (n.findtext("voice") or "1").strip() == voice]
    at = next((k for k, n in enumerate(line) if n is note), 0)
    return at > 0 and line[at - 1] is before
