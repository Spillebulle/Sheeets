"""Edits that keep a bar full, and edits of a whole passage.

`edits` changes one note and leaves the bar as long as that makes it, which
is what putting a misread bar right needs.  Music somebody writes is the other
way round: a note takes the place of what it lies over, and what is left is
rests.  The same is what it takes to lay a passage copied from one place, or
from another piece, over another.

A passage (`copied`) is plain data: for each staff the voices, each note and
rest with where it begins and how long it is, as its own MusicXML, and the
signs that stand among them.  Its times are counted from its own beginning,
so it can be laid anywhere; a note that then crosses a barline is tied over.

Registered in `edits`: an operation here is in the same list, refused the
same way and undone the same way as any other.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, front_matter, staff_text, streams, texts
from .edits import Done, Refused
from .streams import ZERO, Slot

MOST_BARS = 2000


def _fraction(value, what: str = "place") -> Fraction:
    try:
        made = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise Refused(f"There is no such {what} in the bar.") from None
    if made < 0 or made > 1000 or made.denominator > 100_000:
        raise Refused(f"There is no such {what} in the bar.")
    return made


def staves(tree: ET.ElementTree) -> list[tuple[ET.Element, int]]:
    """Every staff of the score from the top: (part, staff of the part)."""
    out = []
    for part in edits._parts(tree):
        count = max([edits._int(n.text, 1) or 1 for n in part.iter("staves")] or [1])
        out += [(part, staff) for staff in range(1, count + 1)]
    return out


def _voices(part: ET.Element) -> set[tuple[str, int]]:
    """Every voice of a part's staves, as `edits._voice` reads a note's: each
    spelling of one is read once, not every note's (12,000 notes twice a
    press on the 1,313-bar stress part)."""
    return {((voice or "1").strip(), edits._int(staff, 1) or 1)
            for voice, staff in {(note.findtext("voice"), note.findtext("staff")) for note in part.iter("note")}}


def layers(part: ET.Element) -> dict[tuple[str, int], int]:
    """Which voice of its staff each voice of a part is: the first, the second."""
    held: dict[int, set[str]] = {}
    for voice, staff in sorted(_voices(part)):
        held.setdefault(staff, set()).add(voice)
    return {(voice, staff): n for staff, voices in held.items()
            for n, voice in enumerate(sorted(voices, key=streams._rank), start=1)}


def voice_key(part: ET.Element, staff: int, layer: int) -> tuple[str, int]:
    """The name the file has for a staff's first, second, ... voice; a new
    one where it has no such voice."""
    if not isinstance(layer, int) or not 1 <= layer <= 4:
        raise Refused("A staff has from one to four voices.")
    mine, every = set(), set()
    for voice, at in _voices(part):
        every.add(voice)
        if at == staff:
            mine.add(voice)
    order = sorted(mine, key=streams._rank)
    while len(order) < layer:
        fresh = (staff - 1) * 4 + len(order) + 1
        while str(fresh) in every:
            fresh += 1
        every.add(str(fresh))
        order.append(str(fresh))
    return order[layer - 1], staff


# ------------------------------------------------------------- spanning signs

_ON_NOTES = ("slur", "glissando", "slide", "wavy-line")
_BESIDE = ("wedge", "octave-shift", "pedal", "bracket")
_BEGINS = {"start", "crescendo", "diminuendo", "up", "down"}


def _spans(element: ET.Element):
    """The spanning signs on a note or in a direction: (tag, number, begins, node)."""
    for node in element.iter():
        if node.tag in _ON_NOTES or node.tag in _BESIDE:
            kind = node.get("type") or ""
            if kind in _BEGINS or kind == "stop":
                yield node.tag, node.get("number") or "1", kind in _BEGINS, node


def _timed(part: ET.Element, first: int, last: int) -> list[tuple[int, Fraction, ET.Element]]:
    """The notes and directions of some bars in the order they come."""
    out = []
    made = edits.frames(part)
    for k, measure in enumerate(part.findall("measure")):
        if not first <= k <= last:
            continue
        bar = streams.read(measure, made[k])
        out += [(k, ZERO, e) for e in bar.head if e.tag == "direction"]
        out += [(k, h.at, h.element) for h in bar.hung if h.element.tag == "direction"]
        out += [(k, s.at, n) for v in bar.voices.values() for s in v for n in [*s.graces, *s.notes]]
    return sorted(out, key=lambda x: (x[0], x[1]))


def _without(element: ET.Element, node: ET.Element) -> None:
    """Take a spanning sign off the note or out of the direction it is in."""
    for parent in element.iter():
        if any(child is node for child in parent):
            parent.remove(node)
            break
    if element.tag == "note":
        edits._tidy(element)
    for found in element.findall("direction-type"):
        if not len(found):
            element.remove(found)


def _drop_empty(part: ET.Element, element: ET.Element) -> None:
    if element.tag == "direction" and element.find("direction-type") is None:
        for measure in part.findall("measure"):
            if any(child is element for child in measure):
                measure.remove(element)
                return


def unhook(part: ET.Element, gone: list[ET.Element], at: int) -> None:
    """Take out the other end of every slur, hairpin or line whose one end was
    on something no longer in the file, and ties to notes that are gone.
    `at`: the bar it was taken from."""
    measures = part.findall("measure")
    here = {(tag, number, begins) for child in measures[at] for tag, number, begins, _ in _spans(child)}
    loose = {(tag, number, begins) for element in gone for tag, number, begins, _ in _spans(element)} - here
    for tag, number, begins in loose:
        if (tag, number, not begins) in loose:
            continue
        around = _timed(part, at, at + 60) if begins else list(reversed(_timed(part, max(0, at - 60), at)))
        for _k, _t, element in around:
            found = next(((b, n) for t, m, b, n in _spans(element) if (t, m) == (tag, number)), None)
            if found is None:
                continue
            if found[0] != begins:
                _without(element, found[1])
                _drop_empty(part, element)
            break
    mend_ties(part, at - 1, at + 1)


def mend_ties(part: ET.Element, first: int, last: int) -> None:
    """A tie between two notes that are no longer beside each other is none."""
    made = edits.frames(part)
    measures = part.findall("measure")
    for k in range(max(0, first), min(last, len(measures) - 1) + 1):
        bar = streams.read(measures[k], made[k])
        for key, slots in bar.voices.items():
            slots = [s for s in slots if s.notes]
            for n, slot in enumerate(slots):
                after = slots[n + 1] if n + 1 < len(slots) else _edge(measures, made, k + 1, key, 0)
                before = slots[n - 1] if n else _edge(measures, made, k - 1, key, -1)
                for note in slot.notes:
                    if _tied(note, "start") and not _meets(note, after, "stop"):
                        streams.tie(note, start=False, stop=None)
                    if _tied(note, "stop") and not _meets(note, before, "start"):
                        streams.tie(note, start=None, stop=False)


def _tied(note: ET.Element, which: str) -> bool:
    return any(t.get("type") == which for t in note.findall("tie"))


def _meets(note: ET.Element, slot: Slot | None, which: str) -> bool:
    return slot is not None and any(
        edits._spelled(n) == edits._spelled(note) and _tied(n, which) for n in slot.notes)


def _edge(measures, made, k: int, key, which: int) -> Slot | None:
    if not 0 <= k < len(measures):
        return None
    slots = [s for s in streams.read(measures[k], made[k]).voices.get(key, []) if s.notes]
    return slots[which] if slots else None


# ------------------------------------------------------------------- laying down


def lay(tree: ET.ElementTree, part: ET.Element, measure: int, at: Fraction, key: tuple[str, int],
        slots: list[Slot], length: Fraction, ratio: tuple[int, int] | None = None
        ) -> list[tuple[int, Fraction]]:
    """Put a voice's slots (their times counted from their own beginning) over
    what is at a place, for `length` quarters, on into the bars after.  Where
    the bars end before the music does, bars are added.  Returns where each
    piece went: (bar, place in the bar)."""
    done, put, lost = ZERO, [], []
    while done < length:
        measures = part.findall("measure")
        if measure >= len(measures):
            if len(measures) >= MOST_BARS * 5:
                raise Refused("That is more bars than a piece can hold.")
            edits._op_insert_bar(tree, {"measure": len(measures) - 1, "where": "after"})
            measures = part.findall("measure")
        frame = edits.frames(part)[measure]
        bar = streams.read(measures[measure], frame)
        if at >= bar.length:
            if done or at > bar.length:
                raise Refused("There is no such place in the bar.")
            measure, at = measure + 1, ZERO
            continue
        size = min(bar.length - at, length - done)
        alone = not any(k != key and k[1] == key[1] and v for k, v in bar.voices.items())
        if not alone and not bar.voices.get(key):
            for note in measures[measure].findall("note"):      # two voices: stems go apart
                if edits._voice(note)[1] == key[1]:
                    edits._drop(note, "stem")
        kept, gone = streams.take(bar.voices.get(key, []), at, at + size, key, frame, ratio)
        fresh: list[Slot] = []
        for slot in slots:
            if slot.length == 0:
                if done <= slot.at < done + size:
                    fresh.append(Slot(at + slot.at - done, ZERO, slot.notes, slot.graces))
                continue
            begin, end = max(slot.at, done), min(slot.end, done + size)
            if begin >= end:
                continue
            place = at + begin - done
            if (begin, end) == (slot.at, slot.end):
                fresh.append(Slot(place, slot.length, slot.notes, slot.graces))
            elif slot.ratio:
                raise Refused("A tuplet would cross a barline there.")
            elif slot.rest:
                fresh += streams.rests(place, place + end - begin, key, frame)
            else:
                cut = Slot(slot.at, slot.length, slot.notes, slot.graces if begin == slot.at else [])
                pieces = streams.valued_slots(cut, place, end - begin, frame, tied_on=end < slot.end)
                if begin > slot.at:
                    for note in pieces[0].notes:
                        streams._continued(note)
                        streams.tie(note, start=None, stop=True)
                fresh += pieces
        for slot in fresh:
            for note in [*slot.graces, *slot.notes]:
                _belong(note, key, frame)
        if alone:
            # What the passage leaves open is rest, not nothing.
            edge = at
            for slot in [*sorted(fresh, key=lambda s: s.at), Slot(at + size, ZERO, [])]:
                if slot.at > edge:
                    kept += streams.rests(edge, slot.at, key, frame)
                edge = max(edge, slot.end)
        put += [(measure, s.at) for s in fresh if s.notes]
        bar.voices[key] = sorted([*kept, *fresh], key=lambda s: (s.at, s.length > 0))
        streams.emptied(bar, key, frame)
        streams.write(part, bar)
        _finish(part, measure)
        lost.append(([n for s in gone for n in [*s.notes, *s.graces]
                      if not any(child is n for child in measures[measure])], measure))
        done += size
        measure, at = measure + 1, ZERO
    for notes, index in lost:
        unhook(part, notes, index)
    return put


def _finish(part: ET.Element, index: int) -> None:
    """What follows from other notes in a bar: its beams and accidentals."""
    measure, frame = part.findall("measure")[index], edits.frames(part)[index]
    edits.rebeam(measure, frame)
    streams.accidentals(measure, frame)


def _belong(note: ET.Element, key: tuple[str, int], frame) -> None:
    edits._set(note, "voice", key[0])
    edits._drop(note, "staff")
    if frame.staves > 1:
        edits._place(note, ET.Element("staff")).text = str(key[1])


def _found(tree: ET.ElementTree, op: dict):
    """The part, bar, voice and slot of the note an operation names."""
    part, index, measure, notes, picked = edits._targets(tree, {**op, "notes": [op.get("note")]})
    note = notes[picked[0]]
    if edits._is_grace(note):
        raise Refused("A grace note has no length of its own.")
    frame = edits.frames(part)[index]
    bar = streams.read(measure, frame)
    key = edits._voice(note)
    for slot in bar.voices[key]:
        if any(n is note for n in slot.notes):
            return part, index, key, slot, frame, bar
    raise Refused("The bar has no such note.")


def _selected(part, put: list[tuple[int, Fraction]], key) -> list[tuple[str, int, int]]:
    out = []
    for index, at in put:
        measure = part.findall("measure")[index]
        bar = streams.read(measure, edits.frames(part)[index])
        for slot in bar.voices.get(key, []):
            if slot.at == at and slot.notes:
                out.append((part.get("id"), index, next(
                    k for k, n in enumerate(measure.findall("note")) if n is slot.notes[0])))
                break
    return out


def _done(part, said: str, put, key) -> Done:
    return Done(said, [(part.get("id"), m) for m in sorted({m for m, _ in put})],
                _selected(part, put, key)[:1])


def _value(op: dict, ratio) -> Fraction:
    kind, dots = op.get("type", "quarter"), op.get("dots", 0) or 0
    if kind not in edits.TYPES or dots not in (0, 1, 2):
        raise Refused("There is no such note value.")
    length = edits.TYPES[kind] * (2 - Fraction(1, 2 ** dots))
    return length * ratio[1] / ratio[0] if ratio else length


def _op_write(tree, op) -> Done:
    """Write a note or a rest at a place in a bar, over what is there."""
    part = edits._part(tree, op.get("part"))
    index = op.get("measure")
    measure = edits._measure(part, index)
    frame = edits.frames(part)[index]
    staff = op.get("staff") or 1
    if not isinstance(staff, int) or not 1 <= staff <= frame.staves:
        raise Refused("The part has no such staff.")
    key = voice_key(part, staff, op.get("layer") or 1)
    at = _fraction(op.get("onset", 0))
    bar = streams.read(measure, frame)
    under = next((s for s in bar.voices.get(key, []) if s.at <= at < s.end), None)
    ratio = under.ratio if under is not None else None
    if op.get("plain"):                     # over a tuplet, not in it
        ratio = None
    kind, dots = op.get("type", "quarter"), op.get("dots", 0) or 0
    length = _value(op, ratio)
    note = streams.blank(key, frame)
    note.insert(0, ET.Element("rest"))
    streams.valued(note, kind, dots, ratio)
    if ratio:                               # the bracket is the place's
        for mark in [m for s in bar.voices[key] if at <= s.at < at + length and s.notes
                     for m in s.notes[0].iter("tuplet")]:
            edits._notations(note).append(copy.deepcopy(mark))
    if not op.get("rest"):
        step, octave = op.get("step"), op.get("octave")
        if step not in edits.STEPS or not isinstance(octave, int):
            raise Refused("A pitch is a letter from A to G and an octave.")
        head = op.get("head") or "normal"
        if head not in edits.HEADS:
            raise Refused("There is no such notehead.")
        above = edits.raised(part, index).get(id(under.notes[0]), 0) if under and under.notes else 0
        _pitched(note, (octave + above) * 7 + edits.STEPS.index(step), frame, staff, op.get("alter"))
        if head != "normal":
            edits._place(note, ET.Element("notehead")).text = head
    if op.get("cue"):
        edits.set_cue(note, True)
    put = lay(tree, part, index, at, key, [Slot(ZERO, length, [note])], length, ratio)
    return _done(part, f"a {'rest' if op.get('rest') else 'note'} written in "
                 f"{edits._bar_name(measure, index)}", put, key)


def _pitched(note: ET.Element, position: int, frame, staff: int, alter=None) -> None:
    """Make a rest with a value the note at a place on the staff."""
    if not 0 <= position <= 63:
        raise Refused("That is off the staff by further than any music is written.")
    rest = note.find("rest")
    at = list(note).index(rest)
    note.remove(rest)
    step, octave = edits.STEPS[position % 7], str(position // 7)
    if (frame.clefs.get(staff) or ("G", 2, 0))[0] == "percussion":
        head = ET.Element("unpitched")
        ET.SubElement(head, "display-step").text = step
        ET.SubElement(head, "display-octave").text = octave
    else:
        head = ET.Element("pitch")
        ET.SubElement(head, "step").text = step
        alter = alter if alter in edits.ACCIDENTALS else edits._key_alters(frame.keys.get(staff, 0))[step]
        if alter:
            ET.SubElement(head, "alter").text = str(alter)
        ET.SubElement(head, "octave").text = octave
    note.insert(at, head)


def _op_length(tree, op) -> Done:
    """Give a note or rest another length over what follows it; what it lets
    go of is rest."""
    part, index, key, slot, _frame, _bar = _found(tree, op)
    ratio = slot.ratio
    kind = op.get("type") or (slot.notes[0].findtext("type") or "").strip()
    dots = op.get("dots")
    dots = len(slot.notes[0].findall("dot")) if dots is None else dots
    if kind not in edits.TYPES:
        raise Refused("A whole-bar rest has no dots. Give it a length first.")
    length = _value({"type": kind, "dots": dots}, ratio)
    for note in slot.notes:
        rest = note.find("rest")
        if rest is not None:
            rest.attrib.pop("measure", None)
        streams.valued(note, kind, dots, ratio)
    put = lay(tree, part, index, slot.at, key, [Slot(ZERO, length, slot.notes, slot.graces)], length, ratio)
    mend_ties(part, index - 1, index + 1)
    return _done(part, f"a length set in {edits._bar_name(part.findall('measure')[index], index)}", put, key)


def _plain(note: ET.Element) -> None:
    """Take a note out of its tuplet."""
    edits._drop(note, "time-modification", "tie")
    for notations in note.findall("notations"):
        for mark in [*notations.findall("tuplet"), *notations.findall("tied")]:
            notations.remove(mark)
    edits._tidy(note)


def _op_divide(tree, op) -> Done:
    """Divide a note or rest into a tuplet: the note and rests in its place.
    With no number, a tuplet made one plain note again."""
    part, index, key, slot, frame, bar = _found(tree, op)
    name = edits._bar_name(part.findall("measure")[index], index)
    slots = bar.voices[key]
    group = next(((a, b) for a, b in streams.tuplets(slots) if any(s is slot for s in slots[a:b])), None)
    actual = op.get("actual") or 0
    if not actual:
        if group is None:
            raise Refused("This is not in a tuplet.")
        begin, end = slots[group[0]].at, slots[group[1] - 1].end
        for note in slot.notes:
            _plain(note)
        made = streams.shortened(Slot(begin, end - begin, slot.notes, slot.graces), end - begin, key, frame)
        for one in made:
            one.at -= begin
        put = lay(tree, part, index, begin, key, made, end - begin)
        return _done(part, f"a tuplet in {name} written as a plain note", put, key)
    normal = op.get("normal") or edits._NORMAL.get(actual)
    if not isinstance(actual, int) or not isinstance(normal, int) or not 2 <= actual <= 15 or \
            not 1 <= normal <= 15:
        raise Refused("A tuplet is a number of notes in the time of another number.")
    if group is not None:
        raise Refused("This is in a tuplet already.")
    # A length with a dot is three of something: 4 in the time of 3, 2 in the
    # time of 3.
    normal = next((n for n in (normal, 3, 6, 2, 4, 1) if edits._as_type(slot.length / n) is not None), 0)
    written = edits._as_type(slot.length / normal) if normal else None
    if written is None or normal == actual:
        raise Refused("That length cannot be divided so.")
    ratio, size, made = (actual, normal), slot.length / actual, []
    for k in range(actual):
        notes = slot.notes
        if k:
            notes = [streams.blank(key, frame)]
            notes[0].insert(0, ET.Element("rest"))
        for note in notes:
            rest = note.find("rest")
            if rest is not None:
                rest.attrib.pop("measure", None)
            streams.valued(note, *written, ratio)
        if k in (0, actual - 1):
            # Its bracket follows its beams (`edits.rebeam`).
            mark = ET.Element("tuplet", {"type": "stop" if k else "start", "number": "1"})
            edits._notations(notes[0]).append(mark)
        made.append(Slot(size * k, size, notes, slot.graces if not k else []))
    put = lay(tree, part, index, slot.at, key, made, slot.length)
    mend_ties(part, index - 1, index + 1)
    return _done(part, f"a length in {name} divided in {actual}", put, key)


# ---------------------------------------------------------------- a range of music


def _range(tree: ET.ElementTree, op: dict):
    """What an operation over a range names: the staves, where it begins and
    where it ends as (bar, place in the bar), and whether it is whole bars."""
    every = staves(tree)
    if not every:
        raise Refused("The reading has no music.")
    lead = op.get("part", every[0][0].get("id"))

    def staff_of(part_id, staff) -> int:
        part = edits._part(tree, part_id)
        found = next((k for k, (p, s) in enumerate(every) if p is part and s == (staff or 1)), None)
        if found is None:
            raise Refused("The part has no such staff.")
        return found

    top, bottom = sorted((staff_of(lead, op.get("staff")),
                          staff_of(op.get("to_part", lead), op.get("to_staff", op.get("staff")))))
    first, last = op.get("measure"), op.get("to_measure", op.get("measure"))
    part = every[top][0]
    edits._measure(part, first)
    edits._measure(part, last)
    start = _fraction(op.get("onset") or 0)
    length = _length(part, last)
    end = length if op.get("to_onset") is None else min(_fraction(op["to_onset"]), length)
    if (last, end) <= (first, start):
        raise Refused("There is nothing between those two places.")
    return every[top:bottom + 1], (first, start), (last, end), start == 0 and end == length


def _length(part: ET.Element, index: int) -> Fraction:
    return streams.read(part.findall("measure")[index], edits.frames(part)[index]).length


_PLACES = {"tempo", texts.REHEARSAL}
_SENDS = ("dacapo", "dalsegno", "tocoda", "fine", "segno", "coda")


def _belongs_to_place(element: ET.Element) -> bool:
    """Whether a direction is about the place in the piece and not about the
    notes: a tempo, a rehearsal mark, a movement's heading, a sign that sends
    the player somewhere."""
    if edits._movement_mark(element) or texts.kind_of(element) in _PLACES:
        return True
    if any(element.find(f"direction-type/{tag}") is not None for tag in ("segno", "coda")):
        return True
    sound = element.find("sound")
    return sound is not None and any(sound.get(word) is not None for word in _SENDS)


def _signs(bar: streams.Bar, staff: int, start: Fraction, end: Fraction) -> list[tuple[Fraction, ET.Element]]:
    """The directions and chord symbols of a staff between two places."""
    held = [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]
    return [(at, e) for at, e in held if e.tag in ("direction", "harmony")
            and (edits._int(e.findtext("staff"), 1) or 1) == staff
            and start <= at and (at < end or (at == end and _ends(e)))]


def _ends(element: ET.Element) -> bool:
    found = list(_spans(element))
    return bool(found) and not any(begins for _, _, begins, _ in found)


def cleared(tree: ET.ElementTree, op: dict) -> list[tuple[str, int]]:
    """Every note of a range made rest, and its signs taken out.  What is
    about the place (a tempo, a rehearsal mark) stays."""
    over, (first, start), (last, end), _ = _range(tree, op)
    touched = []
    for part, staff in over:
        usual = voice_key(part, staff, 1)
        for index in range(first, last + 1):
            measure = part.findall("measure")[index]
            frame = edits.frames(part)[index]
            bar = streams.read(measure, frame)
            a, b = (start if index == first else ZERO), (end if index == last else bar.length)
            gone: list[ET.Element] = []
            mine = sorted((k for k in bar.voices if k[1] == staff), key=lambda k: streams._rank(k[0])) or [usual]
            left = {}
            for key in mine:
                kept, out = streams.take(bar.voices.pop(key, []), a, b, key, frame)
                gone += [n for s in out for n in [*s.notes, *s.graces]]
                if any(not s.rest for s in kept):
                    left[key] = sorted([*kept, *streams.rests(a, b, key, frame)], key=lambda s: s.at)
            if not any(streams.fills(v, bar.length) for v in left.values()):
                left[mine[0]] = left.get(mine[0]) or [streams.whole_rest(mine[0], bar.length, frame)]
            bar.voices.update(left)
            out = [e for _, e in _signs(bar, staff, a, b) if not _belongs_to_place(e)]
            bar.head = [e for e in bar.head if not any(e is o for o in out)]
            bar.hung = [h for h in bar.hung if not any(h.element is o for o in out)]
            streams.write(part, bar)
            _finish(part, index)
            unhook(part, [*gone, *out], index)
            touched.append((part.get("id"), index))
    staff_text.mend_lines(tree)
    return touched


def _bars(measures, first: int, last: int) -> str:
    one, two = (measures[k].get("number") or str(k + 1) for k in (first, last))
    return f"bar {one}" if first == last else f"bars {one} to {two}"


def _op_clear(tree, op) -> Done:
    over, (first, _), (last, _), _ = _range(tree, op)
    touched = cleared(tree, op)
    part = over[0][0]
    return Done(f"{_bars(part.findall('measure'), first, last)} emptied", touched, [(part.get("id"), first, 0)])


def _op_delete_bars(tree, op) -> Done:
    first, last = op.get("measure"), op.get("to_measure", op.get("measure"))
    parts = edits._even(tree, first)
    edits._even(tree, last)
    first, last = sorted((first, last))
    measures = parts[0].findall("measure")
    if last - first + 1 >= len(measures):
        raise Refused("That is every bar of the piece; a file has to keep one.")
    said = _bars(measures, first, last)
    gone = [[c for m in part.findall("measure")[first:last + 1] for c in m] for part in parts]
    for _ in range(first, last + 1):
        edits._op_delete_bar(tree, {"measure": first})
    at = min(first, len(parts[0].findall("measure")) - 1)
    for part, out in zip(parts, gone):
        _cut(part, out, first)
    return Done(f"{said} taken out", [], [(parts[0].get("id"), at, 0)])


def _cut(part: ET.Element, gone: list[ET.Element], at: int) -> None:
    """Take out the ends left of slurs and hairpins that began or ended in
    bars taken out before bar `at`."""
    inside: dict[tuple, int] = {}
    ends, begins_ = set(), set()            # what closes in there, what opens in there
    for element in gone:
        if element.tag not in ("note", "direction"):
            continue
        for tag, number, begins, _ in sorted(_spans(element), key=lambda s: s[2]):
            if begins:
                inside[tag, number] = inside.get((tag, number), 0) + 1
                begins_.add((tag, number))
            elif inside.get((tag, number), 0):
                inside[tag, number] -= 1
            else:
                ends.add((tag, number))
    count = len(part.findall("measure"))
    for wanted, around in ((ends, list(reversed(_timed(part, max(0, at - 60), at - 1))) if at else []),
                           ({k for k, n in inside.items() if n > 0}, _timed(part, at, min(count - 1, at + 60)))):
        before = wanted is ends
        for key in wanted:
            for _k, _t, element in around:
                found = next(((b, n) for t, m, b, n in _spans(element) if (t, m) == key), None)
                if found is None:
                    continue
                if found[0] == before:
                    _without(element, found[1])
                    _drop_empty(part, element)
                break
    mend_ties(part, at - 1, at)


# ------------------------------------------------------------------ copy and paste


def copied(tree: ET.ElementTree, op: dict) -> dict:
    """The music of a range as a passage: plain data to be kept anywhere and
    laid down by `paste`, in this piece or another.

    With `only`, notes by name (`edits.note_id`), it is those and nothing
    between them, and `paste` leaves alone what lies between them there."""
    over, (first, start), (last, end), whole = _range(tree, op)
    only = op.get("only")
    if only is not None and (not isinstance(only, list) or not only):
        raise Refused("There is no note in what is selected.")
    number = {id(p): k for k, p in enumerate(edits._parts(tree))}
    lead = over[0][0]
    made = {id(p): edits.frames(p) for p, _ in over}
    bars, begins, now = [], {}, -start
    for index in range(first, last + 1):
        length = _length(lead, index)
        begins[index] = now
        frame = made[id(lead)][index]
        bars.append({"length": str(length), "time": list(frame.time) if frame.time else None,
                     "barlines": [ET.tostring(b, encoding="unicode").strip()
                                  for b in lead.findall("measure")[index].findall("barline")]})
        now += length
    out = []
    for part, staff in over:
        frame = made[id(part)][first]
        voices: dict[tuple, list[Slot]] = {}
        signs: list[tuple[Fraction, ET.Element]] = []
        for index in range(first, last + 1):
            bar = streams.read(copy.deepcopy(part.findall("measure")[index]), made[id(part)][index])
            if only is not None:
                _keep_only(bar, {i for i in range(len(bar.measure.findall("note")))
                                 if edits.note_id(number[id(part)], index, i) in only})
            a, b = (start if index == first else ZERO), (end if index == last else bar.length)
            for key, slots in bar.voices.items():
                if key[1] != staff:
                    continue
                for x, y in streams.tuplets(slots):
                    if slots[x].at < b and a < slots[y - 1].end and not (
                            a <= slots[x].at and slots[y - 1].end <= b):
                        raise Refused("The selection begins or ends inside a tuplet.")
                for slot in slots:
                    if slot.length == 0:
                        pieces = [slot] if a <= slot.at <= b else []
                    elif slot.end <= a or slot.at >= b:
                        pieces = []
                    elif slot.at < a:
                        raise Refused("The selection begins inside a note.")
                    else:
                        pieces = [slot] if slot.end <= b else streams.shortened(
                            slot, b - slot.at, key, made[id(part)][index])
                    for piece in pieces:
                        piece.at += begins[index]
                    if pieces:
                        voices.setdefault(key, []).extend(pieces)
            signs += [(at + begins[index], e) for at, e in _signs(bar, staff, a, b)
                      if only is None and not edits._movement_mark(e)]
        _balanced(voices, signs)
        clef = frame.clefs.get(staff) or ("G", 2, 0)

        def text(element: ET.Element) -> str:
            element.attrib.pop("id", None)
            return ET.tostring(element, encoding="unicode").strip()

        out.append({
            "clef": list(clef), "top": edits.top_line(clef) - 2 * (5 - frame.lines.get(staff, 5)),
            "voices": [[{"at": str(s.at), "length": str(s.length), "notes": [text(n) for n in s.notes],
                         "graces": [text(n) for n in s.graces]} for s in voices[key]]
                       for key in sorted(voices, key=lambda k: streams._rank(k[0]))],
            "signs": [{"at": str(at), "xml": text(e)} for at, e in signs]})
    return {"format": 1, "length": str(begins[last] + end), "whole": whole and only is None, "bars": bars, "staves": out,
            **({"loose": True} if only is not None else {})}


def _keep_only(bar: streams.Bar, picked: set[int]) -> None:
    """A bar with nothing but the picked notes in it; the rest of a tuplet one
    of them is in are rests, as a tuplet is whole or it is nothing."""
    notes = bar.measure.findall("note")
    wanted = {id(notes[i]) for i in picked}
    for key, slots in bar.voices.items():
        groups = [slots[x:y] for x, y in streams.tuplets(slots)]
        kept = []
        for slot in slots:
            mine = [n for n in slot.notes if id(n) in wanted]
            slot.graces = [n for n in slot.graces if id(n) in wanted or mine]
            if mine:
                if mine[0] is not slot.notes[0]:
                    edits._drop(mine[0], "chord")
                slot.notes = mine
            elif any(slot in g and any(id(n) in wanted for s in g for n in s.notes) for g in groups):
                slot.graces, slot.notes = [], slot.notes[:1]
                if slot.notes and not slot.rest:
                    edits.silence(slot.notes[0])
            elif not slot.graces:
                continue
            elif slot.length:
                slot = Slot(slot.at, ZERO, [], slot.graces)
            kept.append(slot)
        bar.voices[key] = kept


def _balanced(voices: dict[tuple, list[Slot]], signs: list[tuple[Fraction, ET.Element]]) -> None:
    """A passage without the slurs, hairpins and ties that have one end in it."""
    every = [(s.at, n) for v in voices.values() for s in v for n in [*s.graces, *s.notes]] + signs
    every.sort(key=lambda x: x[0])
    opened: dict[tuple, tuple[ET.Element, ET.Element]] = {}
    loose = []
    for _at, element in every:
        for tag, number, begins, node in sorted(_spans(element), key=lambda s: s[2]):
            if begins:
                if (tag, number) in opened:
                    loose.append(opened[tag, number])
                opened[tag, number] = (element, node)
            elif (tag, number) in opened:
                del opened[tag, number]
            else:
                loose.append((element, node))
    for element, node in [*loose, *opened.values()]:
        _without(element, node)
    signs[:] = [(at, e) for at, e in signs if e.tag != "direction" or e.find("direction-type") is not None]
    for slots in voices.values():
        slots.sort(key=lambda s: s.at)
        played = [s for s in slots if s.notes]
        for k, slot in enumerate(played):
            for note in slot.notes:
                if not _meets(note, played[k + 1] if k + 1 < len(played) else None, "stop"):
                    streams.tie(note, start=False, stop=None)
        for k, slot in enumerate(played):
            for note in slot.notes:
                if not _meets(note, played[k - 1] if k else None, "start"):
                    streams.tie(note, start=None, stop=False)


def _passage(data) -> dict:
    """A passage as it was copied, checked: it has been on a device."""
    if not isinstance(data, dict) or data.get("format") != 1:
        raise Refused("There is no music to paste.")

    def element(text, *tags) -> ET.Element:
        made = ET.fromstring(text)
        if made.tag not in tags:
            raise ValueError(made.tag)
        return made

    try:
        made = {"length": Fraction(str(data["length"])), "whole": bool(data.get("whole")), "loose": bool(data.get("loose")),
                "bars": [{"time": b.get("time"), "barlines": [element(x, "barline") for x in b.get("barlines", [])]}
                         for b in data["bars"]],
                "staves": [{
                    "clef": tuple(s["clef"]), "top": int(s["top"]),
                    "voices": [[Slot(Fraction(x["at"]), Fraction(x["length"]),
                                     [element(n, "note") for n in x["notes"]],
                                     [element(n, "note") for n in x["graces"]])
                                for x in v] for v in s["voices"]],
                    "signs": [(Fraction(x["at"]), element(x["xml"], "direction", "harmony"))
                              for x in s["signs"]]}
                    for s in data["staves"]]}
    except (KeyError, TypeError, ValueError, ZeroDivisionError, AttributeError, ET.ParseError):
        raise Refused("The copied music cannot be read.") from None
    if not made["staves"] or not made["bars"] or made["length"] <= 0 or len(made["bars"]) > MOST_BARS:
        raise Refused("There is no music to paste.")
    return made


def _op_paste(tree, op) -> Done:
    """Lay a passage over the music at a place, or put it in as new bars
    before or after one (`new`: "before", "after").  The staves from the one
    named down take its staves."""
    passage = _passage(op.get("passage"))
    part = edits._part(tree, op.get("part"))
    index = op.get("measure")
    edits._measure(part, index)
    every = staves(tree)
    top = next((k for k, (p, s) in enumerate(every) if p is part and s == (op.get("staff") or 1)), None)
    if top is None:
        raise Refused("The part has no such staff.")
    over = every[top:top + len(passage["staves"])]
    if len(over) < len(passage["staves"]):
        raise Refused(f"The copied music has {len(passage['staves'])} staves, and there are only "
                      f"{len(over)} from here down.")
    at, new = _fraction(op.get("onset") or 0), op.get("new")
    if new:
        at, index = ZERO, index + (new == "after")
        _new_bars(tree, index, passage)
    touched: set[tuple[str, int]] = set()
    laid = []
    for (into, staff), held in zip(over, passage["staves"]):
        _as_written(held, edits.frames(into)[index], staff)
        _numbered(into, index, held)
        for layer, slots in enumerate(held["voices"] or [[]], start=1):
            key = voice_key(into, staff, layer)
            runs = _runs(slots) if passage["loose"] else [(ZERO, slots, passage["length"])]
            for begin, run, length in runs:
                k, place = _walk(into, index, at, begin)
                put = lay(tree, into, k, place, key, run, length)
                if put:
                    laid.append((into, put, key))
                touched |= {(into.get("id"), m) for m, _ in put}
        if passage["loose"]:
            continue
        _other_voices(into, index, at, passage["length"], staff, max(1, len(held["voices"])))
        touched |= _lay_signs(into, index, at, staff, held["signs"], passage["length"], bool(new))
        last, _ = _walk(into, index, at, passage["length"])
        touched |= {(into.get("id"), k) for k in range(index, last)}
    staff_text.mend_lines(tree)
    staff_text.renumber(tree)
    name = edits._bar_name(part.findall("measure")[index], index)
    if passage["loose"]:
        picked = [one for each in laid for one in _selected(*each)]
        return Done(f"{edits._count(len(picked), 'note')} pasted at {name}", sorted(touched), picked)
    count = edits._count(len(passage["bars"]), "bar")
    return Done(f"{count} put in at {name}" if new else f"a passage of {count} pasted at {name}",
                sorted(touched), _selected(*laid[0])[:1] if laid else [])


def _runs(slots: list[Slot]) -> list[tuple[Fraction, list[Slot], Fraction]]:
    """Single notes as the runs of them with nothing between: (where it begins,
    its notes counted from there, how long it is)."""
    out: list[tuple[Fraction, list[Slot], Fraction]] = []
    for slot in sorted((s for s in slots if s.length), key=lambda s: s.at):
        if out and out[-1][0] + out[-1][2] == slot.at:
            begin, run, length = out.pop()
        else:
            begin, run, length = slot.at, [], ZERO
        run.append(Slot(slot.at - begin, slot.length, slot.notes, slot.graces))
        out.append((begin, run, length + slot.length))
    return out


def _new_bars(tree, first: int, passage: dict) -> None:
    """Empty bars for a passage, the first as bar `first`.  Where its time
    signature is another than the one here, the new bars say it and the bar
    after them says this one's."""
    parts = edits._even(tree, max(0, first - 1))
    lead, count = parts[0], len(passage["bars"])
    here = edits.frames(lead)[max(0, first - 1)].time
    for k in range(count):
        edits._op_insert_bar(tree, {"measure": first + k - 1, "where": "after"} if first + k else
                             {"measure": 0, "where": "before"})
    if not passage["whole"]:
        return
    now, said = here, False
    for k, bar in enumerate(passage["bars"]):
        time = bar["time"]
        if isinstance(time, (list, tuple)) and len(time) == 2 and tuple(time) != now:
            edits._op_time(tree, {"measure": first + k, "beats": time[0], "beat_type": time[1]})
            now, said = tuple(time), True
    measures = lead.findall("measure")
    if said and here and now != here and first + count < len(measures) and not any(
            a.find("time") is not None for a in measures[first + count].findall("attributes")):
        edits._op_time(tree, {"measure": first + count, "beats": here[0], "beat_type": here[1]})
    for k, bar in enumerate(passage["bars"]):
        for into in parts:
            measure = into.findall("measure")[first + k]
            for line in bar["barlines"]:
                left = line.get("location", "right") == "left"
                measure.insert(0 if left else len(measure), copy.deepcopy(line))


def _as_written(held: dict, frame, staff: int) -> None:
    """Notes of a pitched staff on a drum staff stand on the same lines, and
    the other way round.  Between two pitched staves a note keeps its pitch."""
    clef = frame.clefs.get(staff) or ("G", 2, 0)
    here, there = clef[0] == "percussion", held["clef"][0] == "percussion"
    delta = edits.top_line(clef) - 2 * (5 - frame.lines.get(staff, 5)) - held["top"]
    if here == there and not (here and delta):
        return
    for note in [n for slots in held["voices"] for s in slots for n in [*s.graces, *s.notes]]:
        where = edits._position(note)
        if where is None:
            continue
        old = note.find("pitch") if note.find("pitch") is not None else note.find("unpitched")
        at = list(note).index(old)
        note.remove(old)
        edits._drop(note, "accidental", "instrument")
        note.insert(at, ET.Element("rest"))
        _pitched(note, where + delta, frame, staff)


def _numbered(part: ET.Element, index: int, held: dict) -> None:
    """Give the passage's slurs and hairpins numbers nothing near uses."""
    used = {(tag, number) for _k, _t, e in _timed(part, max(0, index - 8), index + 40)
            for tag, number, _b, _n in _spans(e)}
    names: dict[tuple, str] = {}
    for element in [n for v in held["voices"] for s in v for n in [*s.graces, *s.notes]] + [
            e for _, e in held["signs"]]:
        for tag, number, _b, node in _spans(element):
            if (tag, number) not in names:
                taken = {v for (t, _), v in names.items() if t == tag} | {n for t, n in used if t == tag}
                names[tag, number] = next((str(k) for k in range(1, 17) if str(k) not in taken), number)
            node.set("number", names[tag, number])


def _walk(part: ET.Element, index: int, at: Fraction, offset: Fraction) -> tuple[int, Fraction]:
    """The place `offset` quarters after another."""
    place, count = at + offset, len(part.findall("measure"))
    while index + 1 < count:
        length = _length(part, index)
        if place < length:
            break
        place -= length
        index += 1
    return index, place


def _other_voices(part, index: int, at: Fraction, length: Fraction, staff: int, kept: int) -> None:
    """The voices of the place that the passage does not have: gone where it
    lies, as the notes under it are."""
    last, end = _walk(part, index, at, length)
    mine = [voice_key(part, staff, n) for n in range(1, kept + 1)]
    for k in range(index, last + 1):
        measure = part.findall("measure")[k]
        frame = edits.frames(part)[k]
        bar = streams.read(measure, frame)
        a, b = (at if k == index else ZERO), (end if k == last else bar.length)
        extra = [key for key in bar.voices if key[1] == staff and key not in mine]
        if a >= b or not extra:
            continue
        gone = []
        for key in extra:
            left, out = streams.take(bar.voices.pop(key), a, b, key, frame)
            gone += [n for s in out for n in [*s.notes, *s.graces]]
            if any(not s.rest for s in left):
                bar.voices[key] = left
        streams.write(part, bar)
        _finish(part, k)
        unhook(part, gone, k)


def _lay_signs(part, index: int, at: Fraction, staff: int, signs, length: Fraction, new: bool) -> set:
    """Take out the signs a passage lies over and put in its own."""
    last, end = _walk(part, index, at, length)
    touched = set()
    for k in range(index, last + 1) if not new else ():
        measure = part.findall("measure")[k]
        bar = streams.read(measure, edits.frames(part)[k])
        a, b = (at if k == index else ZERO), (end if k == last else bar.length)
        out = [e for _, e in _signs(bar, staff, a, b) if a < b and not _belongs_to_place(e)]
        for element in out:
            measure.remove(element)
        if out:
            unhook(part, out, k)
    many = edits.frames(part)[index].staves > 1
    for offset, element in signs:
        # Over other music a passage brings what is about its notes.  As new
        # bars it brings its tempo too, and never a letter: that names one
        # place of one piece.
        if _belongs_to_place(element) and (not new or texts.kind_of(element) == texts.REHEARSAL):
            continue
        k, place = _walk(part, index, at, offset)
        if place == 0 and _ends(element) and k > index:
            k, place = k - 1, _length(part, k - 1)
        staffed(element, staff if many else None)
        hang(part, k, place, staff, element)
        touched.add((part.get("id"), k))
    return touched


_DIRECTION = ("direction-type", "root", "numeral", "function", "kind", "inversion", "bass", "degree", "frame",
              "offset", "footnote", "level", "voice", "staff", "sound", "listening")


def staffed(element: ET.Element, staff: int | None) -> ET.Element:
    """Say which staff of its part a direction or chord symbol is at."""
    for node in element.findall("staff"):
        element.remove(node)
    if staff is not None:
        node = ET.Element("staff")
        node.text = str(staff)
        at = sum(1 for c in element if c.tag in _DIRECTION[:_DIRECTION.index("staff")])
        element.insert(at, node)
    return element


def hang(part: ET.Element, index: int, at: Fraction, staff: int, element: ET.Element) -> None:
    """Put a direction at a time in a bar, among the notes of a staff."""
    measure = part.findall("measure")[index]
    bar = streams.read(measure, edits.frames(part)[index])
    if at == 0:
        bar.head.append(element)
    else:
        keys = sorted((k for k in bar.voices if k[1] == staff), key=lambda k: streams._rank(k[0]))
        bar.hung.append(streams.Hung(at, element, keys[0] if keys else None))
    streams.write(part, bar)


def _op_repeat(tree, op) -> Done:
    """Write the selected music once more straight after itself."""
    over, (first, start), (last, _), _ = _range(tree, op)
    passage = copied(tree, op)
    part, staff = over[0]
    said = _bars(part.findall("measure"), first, last)
    index, at = _walk(part, first, start, Fraction(passage["length"]))
    if at >= _length(part, index):
        edits._op_insert_bar(tree, {"measure": index, "where": "after"})
        index, at = index + 1, ZERO
    done = _op_paste(tree, {"part": part.get("id"), "staff": staff, "measure": index, "onset": str(at),
                            "passage": passage})
    return Done(f"{said} written once more", done.bars, done.select)


def _op_transpose(tree, op) -> Done:
    """Move every note of a range by steps of the staff (in the key) or by
    half tones, spelled as the key spells them."""
    over, (first, start), (last, end), _ = _range(tree, op)
    steps, half = op.get("steps"), op.get("semitones")
    if not (isinstance(steps, int) and 0 < abs(steps) <= 28) and not (
            isinstance(half, int) and 0 < abs(half) <= 48):
        raise Refused("Say how far.")
    moved, touched = 0, []
    only, number = op.get("only"), {id(p): k for k, p in enumerate(edits._parts(tree))}
    for part, staff in over:
        for k in range(first, last + 1):
            measure = part.findall("measure")[k]
            names = {id(n): edits.note_id(number[id(part)], k, i) for i, n in enumerate(measure.findall("note"))}
            frame = edits.frames(part)[k]
            bar = streams.read(measure, frame)
            a, b = (start if k == first else ZERO), (end if k == last else bar.length)
            keyed = edits._key_alters(frame.keys.get(staff, 0))
            before = moved
            for note in [n for key, slots in bar.voices.items() if key[1] == staff for s in slots
                         if a <= s.at < b for n in [*s.graces, *s.notes]]:
                where = edits._position(note)
                if where is None or (only is not None and names[id(note)] not in only):
                    continue
                if steps:
                    to, alter = where + steps, keyed[edits.STEPS[(where + steps) % 7]]
                elif note.find("pitch") is None:
                    continue                # a drum has no half tones
                else:
                    to, alter = _half_tones(note, half, frame.keys.get(staff, 0))
                if not 0 <= to <= 63:
                    raise Refused("That is off the staff by further than any music is written.")
                edits._set_position(note, to)
                if alter and note.find("pitch") is not None:
                    edits._child(note.find("pitch"), "alter", ("step", "alter", "octave")).text = str(alter)
                edits._drop(note, "stem")
                moved += 1
            if moved > before:
                streams.accidentals(measure, frame)
                touched.append((part.get("id"), k))
    if not moved:
        raise Refused("There is no note to move there.")
    for part, _ in over:
        mend_ties(part, first - 1, last + 1)
    return Done(f"{edits._count(moved, 'note')} moved", touched, [])


_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _half_tones(note: ET.Element, by: int, fifths: int) -> tuple[int, int]:
    """Where a note so many half tones away is written: as the key has it, or
    with a sharp in a sharp key and a flat in a flat one."""
    pitch = note.find("pitch")
    sounds = (edits._int(pitch.findtext("octave"), 4) or 0) * 12 + _SEMITONES[pitch.findtext("step")] + (
        edits._int(pitch.findtext("alter"), 0) or 0) + by
    return spelled(sounds, fifths)


def spelled_key(midi: int, fifths: int) -> tuple[str, int, int]:
    """A key of a keyboard (MIDI 60 is C4) as it is written in a key: (step,
    octave, alter).  The app spells a key pressed with the same rule
    (`app/src/lib/spell.ts`), held to this one by `tests/test_record.py`."""
    position, alter = spelled(midi - 12, fifths)
    return edits.STEPS[position % 7], position // 7, alter


def spelled(sounds: int, fifths: int) -> tuple[int, int]:
    """Where a pitch `sounds` half tones over C0 is written: (place on the
    staff, alter), as the key has it, or with a sharp in a sharp key and a
    flat in a flat one."""
    keyed = edits._key_alters(fifths)
    found = []
    for position in range(sounds // 12 * 7 - 1, sounds // 12 * 7 + 8):
        step = edits.STEPS[position % 7]
        alter = sounds - (position // 7 * 12 + _SEMITONES[step])
        if abs(alter) <= 1:
            found.append(((alter != keyed[step], alter != 0 and (alter > 0) != (fifths >= 0), abs(alter)),
                          position, alter))
    _, position, alter = min(found)
    return position, alter


edits._APPLY.update({
    "write": _op_write, "length": _op_length, "divide": _op_divide, "clear": _op_clear,
    "delete-bars": _op_delete_bars, "paste": _op_paste, "repeat": _op_repeat, "transpose": _op_transpose})

from . import record  # noqa: E402,F401  (registers "record", which writes with `lay`)
