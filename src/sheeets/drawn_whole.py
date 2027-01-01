"""A bar the page's own drawing contradicts, written again as it is drawn.

`confirm` reads every bar of a drawn page from its heads, stems, beams, flags,
dots, accidentals and rests alone, and says which bars of the finished file
are another bar.  Until 2026-12-05 that was only said.  On a real part of 600
bars it was said of sixty and the page was right in every one that was looked
at: an accidental of one note of a chord given to the next note, one note lost
of two that are side by side, half the notes of every bar of small notes.

A bar is written here where

*   the drawing was read whole (`confirm.read_bar` raised nothing),
*   its notes are one voice and fill the metre in exactly one way
    (`confirm.lay`), beside at most the whole rest of the player who is silent
    through a cue,
*   and the bar as written is then held against the drawing again and agrees.
    One that does not is put back as it was.

What the engines read that the drawing is not asked about stays with the note
it was on: ties, articulations, fermatas, the shape of a head, a word.  Small
heads are a cue (`<cue/>`) where they and the rests among them fill the bar.

Also the clef a bar stands under, where it is certain and the file has
another: a clef in the middle of a line that `drawn_notes` had to leave because
a head of its first bar was not in the file.

One part; where it has several staves (a marimba on two), each staff's bars
are held and written on their own and the clefs are left alone.  Pure
functions over a tree, layers and boxes.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import confirm, drawn_notes, edits, frame, rhythm, ruled, stems, streams, vector, witness

KIND = frame.KIND
WRITTEN = "the bar is written as the original draws it"
CLEF = drawn_notes.CLEF
#: A detections-differ doubt about a clef mid-line, as `drawn_notes` writes it.
CLEF_MOVED = " clef in the middle of the line"

MAIN, OTHER = ("1", 1), ("2", 1)
_CLEFS = {"percussion": drawn_notes.PERCUSSION}


def _clef(name: str) -> frame.Clef:
    return _CLEFS.get(name) or (name[0], int(name[1]), int(name[2:] or 0))


def _height(name: str, place: int, lines: int = 5) -> int:
    """`place` counts from the middle line, which on a staff of one line is
    the line itself (`confirm._ONE_LINE`)."""
    return (confirm._ONE_LINE if lines == 1 else confirm._MIDDLE[name]) + place


# ---------------------------------------------------------------- one bar

def _note(head: confirm.Head, event: confirm.Event, chord: bool, cue: bool, key: tuple[str, int],
          old: ET.Element | None, lines: int = 5) -> ET.Element:
    note = ET.Element("note")
    if cue:
        ET.SubElement(note, "cue")
    if chord:
        ET.SubElement(note, "chord")
    drawn_notes._pitch(note, _height(head.clef, head.place, lines),
                       None if head.clef == "percussion" else head.alter or 0, head.accidental is not None)
    accidental = note.find("accidental")
    if accidental is not None:
        note.remove(accidental)
    elif head.clef == "percussion" and head.accidental is not None:
        # A small head of another player's on the percussion staff with a
        # sign of its own (`confirm._alters`): drawn as printed.
        accidental = ET.Element("accidental")
        accidental.text = drawn_notes._NAMES[head.accidental]
    ET.SubElement(note, "duration").text = "0"
    for tie in old.findall("tie") if old is not None else ():
        note.append(copy.deepcopy(tie))
    ET.SubElement(note, "voice").text = key[0]
    ET.SubElement(note, "type").text = event.value
    for _dot in range(event.dots):
        ET.SubElement(note, "dot")
    if accidental is not None:
        note.append(accidental)
    if event.stem is not None:
        ET.SubElement(note, "stem").text = "up" if event.stem.up else "down"
    if old is not None:
        for child in old:
            if child.tag == "notehead":
                note.append(copy.deepcopy(child))
    return note


def _grace(event: confirm.Event, old: list[ET.Element], key: tuple[str, int] = MAIN,
           lines: int = 5) -> list[ET.Element]:
    """A small note before another: the file's own where it has it, else one
    with the slash nearly all have.  (`drawn_signs.graces` looks at the slash
    and the flag afterwards.)"""
    out = []
    for k, head in enumerate(sorted(event.heads, key=lambda h: h.place)):
        height = _height(head.clef, head.place, lines)
        mine = next((note for note in old if edits._position(note) == height), None)
        if mine is not None:
            old.remove(mine)
            for child in mine.findall("chord"):
                mine.remove(child)
            if k:
                mine.insert(1, ET.Element("chord"))
            drawn_notes._pitch(mine, height, None if head.clef == "percussion" else head.alter or 0,
                               head.accidental is not None)
            out.append(mine)
            continue
        note = _note(head, event, k > 0, False, key, None, lines)
        note.remove(note.find("duration"))
        note.insert(0, ET.Element("grace", {"slash": "yes"}))
        note.find("type").text = "eighth" if event.value == "quarter" else event.value
        out.append(note)
    return out


def _notations(note: ET.Element, old: ET.Element | None, strokes: int) -> None:
    """What the old note carried, without its tuplet, and the roll as drawn."""
    kept = [copy.deepcopy(n) for n in old.findall("notations")] if old is not None else []
    for notations in kept:
        for child in list(notations):
            if child.tag == "tuplet":
                notations.remove(child)
            elif child.tag == "ornaments":
                for mark in child.findall("tremolo"):
                    if mark.get("type", "single") == "single":
                        child.remove(mark)
                if not len(child):
                    notations.remove(child)
        if len(notations):
            note.append(notations)
    if strokes:
        held = note.find("notations")
        held = held if held is not None else ET.SubElement(note, "notations")
        ornaments = held.find("ornaments")
        ornaments = ornaments if ornaments is not None else ET.SubElement(held, "ornaments")
        mark = ET.Element("tremolo", {"type": "single"})
        mark.text = str(strokes)
        ornaments.insert(0, mark)
    if old is not None:
        for child in old:
            if child.tag in ("lyric", "play"):
                note.append(copy.deepcopy(child))


def _rest(event: confirm.Event, key: tuple[str, int]) -> ET.Element:
    note = ET.Element("note")
    ET.SubElement(note, "rest")
    ET.SubElement(note, "duration").text = "0"
    ET.SubElement(note, "voice").text = key[0]
    ET.SubElement(note, "type").text = event.value
    for _dot in range(event.dots):
        ET.SubElement(note, "dot")
    return note


def _beams(row: Sequence[tuple[confirm.Event, list[ET.Element]]]) -> None:
    """The beams drawn, from which slabs two stems that follow one another share."""
    sounding = [(e, notes[0]) for e, notes in row if not e.rest]

    def shared(a, b) -> int:
        return len(set(a.stem.slabs) & set(b.stem.slabs)) if a.stem is not None and b.stem is not None else 0

    for k, (event, note) in enumerate(sounding):
        count = len(event.stem.slabs) if event.stem is not None else 0
        left = shared(sounding[k - 1][0], event) if k else 0
        right = shared(event, sounding[k + 1][0]) if k + 1 < len(sounding) else 0
        said = []
        for level in range(1, count + 1):
            if level <= left and level <= right:
                said.append("continue")
            elif level <= left:
                said.append("end")
            elif level <= right:
                said.append("begin")
            elif left or right:
                said.append("backward hook" if left >= right else "forward hook")
            else:
                said = []
                break
        drawn_notes._set_beams(note, said)


def _old_of(bar: streams.Bar, wanted: list[tuple[Fraction, int]]) -> list[ET.Element | None]:
    """The file's note each head drawn is: at the same time and height, else the
    nearest in time that nothing else is."""
    old = [(slot.at, edits._position(note), note) for slots in bar.voices.values() for slot in slots
           if not slot.rest for note in slot.notes]
    out: list[ET.Element | None] = [None] * len(wanted)
    for near in (Fraction(0), Fraction(1, 4), Fraction(1)):
        for k, (at, height) in enumerate(wanted):
            if out[k] is not None:
                continue
            found = [o for o in old if abs(o[0] - at) <= near and o[1] == height]
            if found:
                best = min(found, key=lambda o: abs(o[0] - at))
                out[k] = best[2]
                old.remove(best)
    return out


def _tuplet(note: ET.Element, kind: str, above: bool, bracket: bool) -> None:
    mark = ET.Element("tuplet", {"type": kind})
    if kind == "start":
        mark.set("bracket", "yes" if bracket else "no")
        mark.set("placement", "above" if above else "below")
    drawn_notes._notations(note).insert(0, mark)


_UNITS = {length: name for name, length in frame._QUARTERS.items()}


def _rest_fermatas(written: Sequence[tuple[confirm.Event, list[ET.Element]]], one: confirm.Printed,
                   classes: Mapping[ruled.Key, str], most: int) -> None:
    """The fermatas the file's rests carried, over the rests drawn under a
    fermata.  A fermata the drawing shows over a rest was written on the
    file's rest (`drawn`); written again from the drawing, the bar lost it
    with the old rest while its doubt still said it was written (the owner's
    second part, bar 343, and the first, bar 511).  By time it went on the
    wrong rest: bar 511 was one bar of rest, drawn as a whole rest and a
    quarter rest with the fermata over the quarter."""
    space = one.page.space if one.page is not None else 0.0
    rests = [(event, notes[0]) for event, notes in written if event.rest]
    for g in sorted((g for g in one.bar.glyphs if classes.get(g.key) == "fermata"), key=lambda g: g.x):
        if not most or not rests:
            return
        away, event, note = min(((abs(stems.near(g) - e.x), e, notes[0]) for e, notes in written),
                                key=lambda found: found[0])
        if event.rest and away <= 1.2 * space and note.find("notations/fermata") is None:
            drawn_notes._notations(note).append(ET.Element("fermata", {"type": "upright"}))
            most -= 1


def _keys(staff: int) -> tuple[tuple[str, int], tuple[str, int]]:
    """The voice a staff's notes are written in, and its silent rest's: 1 and
    2 on the first staff, 5 and 6 on the second, as a file has them."""
    first = 4 * (staff - 1) + 1
    return (str(first), staff), (str(first + 1), staff)


# What stands before a note's <staff>.
_BEFORE_STAFF = tuple(tag for tag in drawn_notes._STEM if tag != "staff")


def _write(part: ET.Element, measure: ET.Element, held: "edits.Frame", one: confirm.Printed,
           classes: Mapping[ruled.Key, str] | None = None, staff: int = 1, staffed: bool = False) -> bool:
    """Write one bar of one staff as it is drawn; False, and nothing changed,
    where it is not one voice that fills the metre in one way.  The other
    staves' voices stay as they are; `staffed` gives each note written its
    staff."""
    page = one.page
    if page is None or one.metre is None:
        return False
    length = Fraction(one.metre[0] * 4, one.metre[1])
    played = [e for e in page.events if e.heads and not e.small]
    small = sorted((e for e in page.events if e.small), key=lambda e: e.x)
    if any(e.rest for e in small) or small and (not played or small[-1].x > max(e.x for e in played)):
        return False
    silent = [e for e in page.events if confirm._silent(e)] if played else []
    if len(silent) > 1:
        return False
    rest_too = [e for e in page.events if not any(e is s for s in silent)]
    row = confirm.lay(rest_too, page.numbers, length, page.space)
    if row is None and silent:                       # it is this voice's after all
        row, silent = confirm.lay(page.events, page.numbers, length, page.space), []
    if row is None and not played and len(page.events) == 1 and confirm._silent(page.events[0]):
        row = [(page.events[0], Fraction(0), length, None)]
    lower = None
    if row is None and not small and not silent and one.line is not None:
        row, lower = _two_voices(page, length, one.line.y) or (None, None)
    if row is None:
        return False
    bar = streams.read(measure, held)
    others = {k: v for k, v in bar.voices.items() if k[1] != staff}
    bar.voices = {k: v for k, v in bar.voices.items() if k[1] == staff}
    main, other = _keys(staff)
    rows = [(row, main)] + ([(lower, other)] if lower is not None else [])
    places = [(at, _height(h.clef, h.place, held.lines.get(staff, 5))) for one_row, _key in rows for event, at, _long, _group in one_row
              for h in sorted(event.heads, key=lambda h: h.place)]
    old = iter(_old_of(bar, places))
    held_over = sum(1 for slots_ in bar.voices.values() for slot in slots_
                    if slot.rest for note in slot.notes if note.find("notations/fermata") is not None)
    graces = [note for slots_ in bar.voices.values() for slot in slots_ for note in slot.graces]
    voices, everything = {}, []
    for one_row, key in rows:
        slots, written = [], []
        for event, at, long, group in one_row:
            before = [e for e in small if e.x < event.x]
            small = small[len(before):]
            if event.rest:
                notes = [_rest(event, key)]
                if not played and len(one_row) == 1:
                    notes[0].find("rest").set("measure", "yes")
            else:
                notes = []
                for k, head in enumerate(sorted(event.heads, key=lambda h: h.place)):
                    mine = next(old)
                    notes.append(_note(head, event, k > 0, page.cue, key, mine, held.lines.get(staff, 5)))
                    _notations(notes[-1], mine, event.strokes if k == 0 else 0)
            slots.append(streams.Slot(at, long, notes, [note for e in before for note in _grace(e, graces, key,
                                                                                         held.lines.get(staff, 5))]))
            written.append((event, notes))
        _tuplets(page, one_row, written)
        if staffed:
            for slot in slots:
                for note in [*slot.notes, *slot.graces]:
                    rhythm._set(note, "staff", str(staff), _BEFORE_STAFF)
        _beams(written)
        voices[key] = slots
        everything += written
    if held_over and one.bar is not None:
        _rest_fermatas(sorted(everything, key=lambda w: w[0].x), one, classes or {}, held_over)
    bar.voices = {**others, **voices}
    if silent:
        rest = _rest(silent[0], other)
        rest.find("rest").set("measure", "yes")
        if staffed:
            rhythm._set(rest, "staff", str(staff), _BEFORE_STAFF)
        bar.voices[other] = [streams.Slot(Fraction(0), length, [rest])]
    # What hangs between the notes (a dynamic, a hairpin's start) at a time no
    # note written now starts at goes to the note it fell in: written where
    # it was, it stood behind a <backup> in the middle of a note, which reads
    # as a second voice (the owner's second part, bar 598, whose triplets had
    # been plain eighths when its "p" was hung).  One the old notes had put
    # past the bar's end stands at its end (a <forward> past it made bar 599
    # add up to 25/16 of a whole note in 6/4).
    starts = sorted({slot.at for slot in voices.get(main, ())})
    for one_ in bar.hung:
        if one_.voice is None or one_.voice[1] == staff:
            one_.voice = main
            if one_.at > length:
                one_.at = length
            if starts and one_.at not in starts and one_.at < length:
                one_.at = max((at for at in starts if at <= one_.at), default=starts[0])
    streams.write(part, bar)
    return True


def _tuplets(page: confirm.DrawnBar, row, written: Sequence[tuple[confirm.Event, list[ET.Element]]]) -> None:
    """The tuplets `confirm.lay` found in one voice, with the number drawn."""
    for group in sorted({g for *_rest_, g in row if g is not None}):
        mine = [k for k, r in enumerate(row) if r[3] == group]
        total = sum((row[k][0].length for k in mine), Fraction(0))
        ratio = sum((row[k][2] for k in mine), Fraction(0)) / total
        number = next(n for n in sorted({*confirm._PLAYED, *stems.OTHER})
                      if ratio in confirm._ratios(n, True)
                      and confirm._power_of_two(total / n) and _numbered(page, row, mine, n))
        unit = _UNITS.get(total / number)
        for k in mine:
            for note in written[k][1]:
                node = ET.Element("time-modification")
                ET.SubElement(node, "actual-notes").text = str(number)
                ET.SubElement(node, "normal-notes").text = str(int(number * ratio))
                if unit and unit != row[k][0].value:
                    ET.SubElement(node, "normal-type").text = unit
                at = max([i + 1 for i, child in enumerate(note) if child.tag in drawn_notes._TIME] or [0])
                note.insert(at, node)
        first, last = row[mine[0]][0], row[mine[-1]][0]
        joined = first.stem is not None and last.stem is not None and set(first.stem.slabs) & set(last.stem.slabs)
        above = not any(e.stem is not None and not e.stem.up for e in (first, last))
        _tuplet(written[mine[0]][1][0], "start", above, not joined)
        _tuplet(written[mine[-1]][1][0], "stop", above, not joined)


#: How far over or under the middle line a rest stands, in spaces, to be the
#: upper or the lower voice's: an engraver moves a voice's rests out of the way
#: of the other voice's notes.  One at the middle line is either voice's.
_REST_AWAY = 0.75


def _two_voices(page: confirm.DrawnBar, length: Fraction, middle: float):
    """A bar of two voices as drawn: the notes with their stems up and the
    rests over the middle line one voice, those with their stems down and the
    rests under it the other, each filling the bar in one way (`confirm.lay`).
    (upper, lower) as `lay` gives them, or None where anything is not certain:
    a head with no stem (a whole note is either voice's), a rest at the middle
    line, a tuplet's number (whose voice it counts is not drawn), a voice that
    does not fill the bar, or either empty.  A drum-kit part writes its hands
    stems up and its feet stems down, and a head lost from either voice left
    the bar as the first engine read it (`NOTES.md`, "A fourth reading
    round")."""
    if page.numbers:
        return None
    space = page.space
    upper, lower = [], []
    for event in page.events:
        if event.rest:
            if event.y is None or abs(event.y - middle) < _REST_AWAY * space:
                return None
            (upper if event.y < middle else lower).append(event)
        elif event.stem is None:
            return None
        else:
            (upper if event.stem.up else lower).append(event)
    if not any(e.heads for e in upper) or not any(e.heads for e in lower):
        return None
    rows = [confirm.lay(voice, (), length, space) for voice in (upper, lower)]
    if any(r is None for r in rows):
        return None
    return rows[0], rows[1]


def _numbered(page: confirm.DrawnBar, row, mine: Sequence[int], number: int) -> bool:
    a, b = row[mine[0]][0], row[mine[-1]][0]
    return any(n == number and min(abs((a.x + b.x) / 2 - x), abs((a.at + b.at) / 2 - x)) <= 0.8 * page.space
               for n, x in page.numbers)


# ---------------------------------------------------------------- the whole of it

def as_drawn(tree: ET.ElementTree, spans: Sequence, layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Write every bar the drawing contradicts and is sure of, in place;
    returns the fields of each doubt, all resolved."""
    parts = tree.getroot().findall("part")
    staves = witness._staves(tree)
    if len(parts) != 1 or not staves or not layers:
        return []
    part = parts[0]
    found = confirm.read(tree, spans, layers, boxes)
    if not any(found.values()):
        return []
    measures = part.findall("measure")
    classes = ruled.classes_of(layers, boxes)
    staffed = len(staves) > 1
    out = [] if staffed else _clefs(part, measures, found.get(0) or [], classes)
    # Staff by staff: a marimba on two staves, each held against its own
    # drawing and written without touching the other.
    for row, (_part, staff) in enumerate(staves):
        printed = found.get(row) or []
        of = {one.indices[0]: one for one in printed if len(one.indices) == 1}
        was = {index: rhythm._say(rhythm._as_written(measure, staff, held.divisions))
               for index, (measure, held) in enumerate(zip(measures, edits.frames(part)))}
        held = confirm.file_bars(part, staff)
        wrong: dict[int, str] = {}
        for index, one in sorted(of.items()):
            if one.count != 1 or one.page is None or one.why or one.turns:
                continue
            what, why = confirm.judge(one, held)
            if what == confirm.DIFFERS or what == confirm.UNCHECKED and why and any(w in why[0] for w in _MAY_BE):
                wrong[index] = why[0]
        # Tried on a copy first: only a bar that agrees with the drawing when
        # it is written is written.
        trial = copy.deepcopy(part)
        tried = [index for index in wrong if _one(trial, index, of[index], classes, staff, staffed)]
        held = confirm.file_bars(trial, staff) if tried else []
        done = set()
        for index in tried:
            one = of[index]
            if confirm.judge(one, held)[0] != confirm.AGREES \
                    or not _one(part, index, one, classes, staff, staffed):
                continue
            done.add(index)
            cue = " (a cue: small notes, with the player's own rest)" if one.page.cue else ""
            voices = {n.findtext("voice") for n in measures[index].findall("note")
                      if n.find("rest") is None and (not staffed or n.findtext("staff") == str(staff))}
            if len(voices) > 1:
                cue += " in two voices, the stems up one and the stems down the other"
            out.append({"page": one.line.page, "part": part.get("id"), "staff": staff if staffed else None,
                        "measure": index, "number": measures[index].get("number"), "kind": KIND,
                        "resolved": WRITTEN, "suggestions": [],
                        "detail": f"the original's own drawing has another bar here than the reading had: "
                                  f"{wrong[index]}; it is written as drawn{cue}.  The reading held {was[index]}"})
        sounded = _sounds(part, measures, [index for index in wrong if index not in done], of, staff, staffed)
        done |= {fields["measure"] for fields in sounded}
        out += sounded
        out += _apart(part, measures, [index for index in of if index not in done], of, staff, staffed)
    return out


def _apart(part: ET.Element, measures: Sequence[ET.Element], indices: Sequence[int],
           of: Mapping[int, confirm.Printed], staff: int, staffed: bool) -> list[dict]:
    """A bar the drawing could not be held against as a whole (its chords
    stand otherwise than the file's, say) whose heads are at the file's
    places and sound otherwise: an open doubt naming what is drawn, so the
    bar is not left unsaid.  Nothing is written: which note of the file is
    which head drawn is not certain.  On glockenspiel-03 (round 5) a bar
    of two voices with a B the file had as B flat had no doubt at all."""
    held = None
    out = []
    for index in indices:
        one = of[index]
        if one.count != 1 or one.page is None or one.why or one.turns or not one.page.events:
            continue
        held = held or confirm.file_bars(part, staff)
        if confirm.judge(one, held)[0] != confirm.UNCHECKED:
            continue
        drawn, file = confirm.sounds_apart(one.page, held[index])
        if not drawn:
            continue
        out.append({"page": one.line.page, "part": part.get("id"), "staff": staff if staffed else None,
                    "measure": index, "number": measures[index].get("number"), "kind": confirm.DRAWN,
                    "resolved": "", "suggestions": [f"{', '.join(drawn)} where the reading has {', '.join(file)}"],
                    "detail": f"the original's own drawing has heads where the reading's notes are, but by the "
                              f"key and the accidentals drawn they sound {', '.join(drawn)} where the reading has "
                              f"{', '.join(file)}; the bar could not be held against the drawing as a whole, so "
                              f"nothing is written"})
    return out


#: A bar whose notes only sounded otherwise than drawn, now as drawn.
SOUNDS = "what each note sounds is written as the original draws it"


def _sounds(part: ET.Element, measures: Sequence[ET.Element], indices: Sequence[int],
            of: Mapping[int, confirm.Printed], staff: int, staffed: bool) -> list[dict]:
    """A bar not written whole whose notes are the ones drawn but for what
    some of them sound (an accidental the file lacks or holds on, or one of
    its own where the drawing has none): each such note given the alter of
    the head drawn at its place, and the sign drawn on it, where the bar then
    agrees with the drawing in everything else (`confirm.sounds_drawn`).  A
    bar `_write` could not lay (two voices, a chord of two values) had its
    pitches held against the drawing and only said; now they are written."""
    if not indices:
        return []
    held = confirm.file_bars(part, staff)
    out = []
    for index in indices:
        one = of[index]
        changed = confirm.sounds_drawn(one.page, held[index], one.metre)
        if not changed:
            continue
        saved, said = copy.deepcopy(measures[index]), []
        for note, alters, signs in changed:
            for node, alter, sign, (_place, old, _clef) in zip(note.nodes, alters, signs, note.heads):
                height = rhythm._height(node)
                if alter == old or height is None:
                    continue
                said.append(f"{_spelled(height, old)} at beat {float(note.onset) + 1:g} is "
                            f"{_spelled(height, alter)}")
                drawn_notes._pitch(node, height, alter, sign is not None)
        if said and confirm.judge(one, confirm.file_bars(part, staff))[0] != confirm.AGREES:
            at = list(part).index(measures[index])      # held against the drawing again: put back
            part.remove(measures[index])
            part.insert(at, saved)
            measures[index] = saved
            continue
        if said:
            out.append({"page": one.line.page, "part": part.get("id"), "staff": staff if staffed else None,
                        "measure": index, "number": measures[index].get("number"), "kind": KIND,
                        "resolved": SOUNDS, "suggestions": [],
                        "detail": "the original's own drawing has the reading's notes in this bar, but by the "
                                  "key and the accidentals drawn " + "; ".join(said) + ": written as drawn"})
    return out


def _spelled(height: int, alter: int) -> str:
    return drawn_notes._STEPS[height % 7] + {1: "#", -1: "b", 2: "##", -2: "bb"}.get(alter, "") \
        + str(height // 7)


# Why a bar could not be held against the drawing, where writing it may settle that.
# Not a tied note whose sharp or flat stands in an earlier bar: written as the
# signs in its own bar have it, four of five were made wrong (2027-01-01).
_MAY_BE = ("a voice of rest", "accidental under a percussion", "the voices could not", "does not fill", "are not the same",
           "as long as its own value", "chord of two values", "counts no tuplet", "does not number")


def _one(part: ET.Element, index: int, one: confirm.Printed,
         classes: Mapping[ruled.Key, str] | None = None, staff: int = 1, staffed: bool = False) -> bool:
    held = edits.frames(part)[index]
    return held.lines.get(staff, 5) in (1, 5) and _write(part, part.findall("measure")[index], held, one, classes,
                                                    staff, staffed)


def _clefs(part: ET.Element, measures: Sequence[ET.Element], printed: Sequence[confirm.Printed],
           classes: Mapping[ruled.Key, str]) -> list[dict]:
    """The clef drawn, where it is certain and the file is under another: set,
    and each note moved to the same place on the staff under it.  What it
    sounds there is then the bar's own to say (`_write`)."""
    want = {index: one for one in printed if one.clef in confirm._MIDDLE for index in one.indices}
    keys, _unpitched = drawn_notes._in_force(measures)
    have, now, out = None, None, []         # what the file says, and what is in force as it is written
    run: list[int] = []

    def tell() -> None:
        if not run:
            return
        one = want[run[0]]
        bars = f"bar {measures[run[0]].get('number')}" if len(run) == 1 else \
            f"bars {measures[run[0]].get('number')}-{measures[run[-1]].get('number')}"
        name = "percussion" if one.clef == "percussion" else frame._clef_name(_clef(one.clef))
        out.append({"page": one.line.page, "part": part.get("id"), "staff": None, "measure": run[0],
                    "number": measures[run[0]].get("number"), "kind": KIND, "resolved": CLEF, "suggestions": [],
                    "detail": f"the original draws a {name} clef for {bars} and the reading had another: the clef is set "
                              "and each note is at the same place on the staff under it"})
        run.clear()

    for index, measure in enumerate(measures):
        node, later = frame._file_clefs(measure, 1, False)
        if node is not None:
            have = drawn_notes._clef_written(node)
        one = want.get(index)
        to = _clef(one.clef) if one is not None and not one.turns and later is None else have
        if to is None or have is None:
            now = have
            continue
        if to != have and drawn_notes._middle(have) is not None:
            steps = drawn_notes._middle(to) - drawn_notes._middle(have)
            if _stand(measure, one, drawn_notes._middle(to), classes):
                steps = 0       # only the clef was wrong: the notes are the ones drawn under this one
            for note in measure.findall("note"):
                height = rhythm._height(note)
                if height is not None and steps:
                    count = height + steps
                    drawn_notes._pitch(note, count, None if to[0] == "percussion" else frame._key_alter(
                        drawn_notes._STEPS[count % 7], keys[index]), False)
            run.append(index)
        else:
            tell()
        if to != now:
            frame._write_clef(measure, 1, False, to)
        elif node is not None and to != have:
            drawn_notes._drop(measure, "clef")
        now = to
        if later is not None:
            have = now = drawn_notes._clef_written(later)
    tell()
    return out


def _stand(measure: ET.Element, one: confirm.Printed, middle: int, classes: Mapping[ruled.Key, str]) -> bool:
    """Whether a bar's notes are at the places of the heads drawn, under the
    clef whose middle line is at a height."""
    heights = {rhythm._height(note) for note in measure.findall("note")} - {None}
    places = {round((one.line.y - g.y) / (one.line.space / 2)) for g in one.bar.glyphs
              if classes.get(g.key, "").startswith("note")}
    return bool(places) and {height - middle for height in heights} == places


def settle(doubts: Sequence, found: Sequence[Mapping]) -> None:
    """Mark the doubts about a clef that this has answered."""
    clefs = [d for d in found if d["resolved"] == CLEF]
    for doubt in doubts:
        if not doubt.resolved and doubt.kind == witness.KIND and CLEF_MOVED in doubt.detail \
                and any(d["measure"] == doubt.measure for d in clefs):
            doubt.resolved = CLEF
