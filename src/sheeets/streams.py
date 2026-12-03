"""A bar as what each voice plays when, and back again.

MusicXML writes a bar as one line of elements with a cursor that is wound
back for every voice.  Taking a note's place, or laying three bars of one
piece over three of another, is a thing done to time, so here a bar is read
into slots (an onset, a length, the notes) and written from them.

`read` and `write` change nothing that is played or printed: what stands
between the notes (a text, a dynamic, a clef in the middle of the bar) keeps
its place in time, and what stands before the first note or after the last
keeps its place in the bar.  Gaps stay gaps (`<forward>`).

Pure functions over elements.  Lengths are quarter notes as fractions.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits
from .edits import Refused

ZERO = Fraction(0)


@dataclass
class Slot:
    """One thing a voice plays: a note, a chord or a rest, and the grace notes
    before it."""
    at: Fraction
    length: Fraction
    notes: list[ET.Element]
    graces: list[ET.Element] = field(default_factory=list)

    @property
    def end(self) -> Fraction:
        return self.at + self.length

    @property
    def rest(self) -> bool:
        return bool(self.notes) and self.notes[0].find("rest") is not None

    @property
    def ratio(self) -> tuple[int, int] | None:
        mod = self.notes[0].find("time-modification") if self.notes else None
        if mod is None:
            return None
        return (edits._int(mod.findtext("actual-notes"), 1) or 1,
                edits._int(mod.findtext("normal-notes"), 1) or 1)


@dataclass
class Hung:
    """Something that is not a note and stands at a time in the bar."""
    at: Fraction
    element: ET.Element
    voice: tuple[str, int] | None       # the voice it is written among


@dataclass
class Bar:
    measure: ET.Element
    divisions: int
    expected: Fraction | None
    head: list[ET.Element] = field(default_factory=list)
    voices: dict[tuple[str, int], list[Slot]] = field(default_factory=dict)
    hung: list[Hung] = field(default_factory=list)
    tail: list[ET.Element] = field(default_factory=list)

    @property
    def length(self) -> Fraction:
        """How long the bar is: what its time signature says, or where there
        is none what is in it.  A pickup bar is as long as its music."""
        held = max((s.end for v in self.voices.values() for s in v), default=ZERO)
        if self.expected is None or self.measure.get("implicit") == "yes":
            return held or self.expected or Fraction(4)
        return self.expected


def read(measure: ET.Element, frame: "edits.Frame") -> Bar:
    bar = Bar(measure, frame.divisions, frame.expected)
    cursor = ZERO
    key: tuple[str, int] | None = None
    begun = False
    graces: list[ET.Element] = []
    waiting: list[Hung] = []

    def ticks(node) -> Fraction:
        return Fraction(edits._int(node.findtext("duration"), 0) or 0, frame.divisions)

    for child in list(measure):
        if child.tag == "note":
            begun = True
            if edits._is_grace(child):
                graces.append(child)
                key = edits._voice(child)
                continue
            if edits._is_chord(child) and key in bar.voices and bar.voices[key]:
                bar.voices[key][-1].notes.append(child)
                continue
            key = edits._voice(child)
            length = ticks(child)
            bar.voices.setdefault(key, []).append(Slot(cursor, length, [child], graces))
            graces = []
            for one in waiting:
                one.voice = key
            waiting = []
            cursor += length
        elif child.tag == "backup":
            begun = True
            if graces and key is not None:          # at the end of the voice, before nothing
                bar.voices.setdefault(key, []).append(Slot(cursor, ZERO, [], graces))
                graces = []
            waiting = []
            cursor = max(ZERO, cursor - ticks(child))
        elif child.tag == "forward":
            begun = True
            cursor += ticks(child)
        elif child.tag == "barline" and child.get("location", "right") != "middle":
            (bar.head if child.get("location", "right") == "left" else bar.tail).append(child)
        elif not begun:
            bar.head.append(child)
        else:
            one = Hung(cursor, child, key)
            bar.hung.append(one)
            waiting.append(one)
    if graces and key is not None:
        bar.voices.setdefault(key, []).append(Slot(cursor, ZERO, [], graces))
    for slots in bar.voices.values():
        slots.sort(key=lambda s: s.at)
    # An empty bar is as long as its time signature says, whatever its rest.
    if frame.expected is not None and measure.get("implicit") != "yes" and all(
            len(v) == 1 and v[0].notes and edits._whole_bar(v[0].notes[0]) for v in bar.voices.values()):
        for slots in bar.voices.values():
            slots[0].at, slots[0].length = ZERO, frame.expected
    return bar


def scale(part: ET.Element, lengths) -> int:
    """Make every one of `lengths` a whole number of ticks in this part, and
    return by how much the part was restated."""
    now = [f.divisions for f in edits.frames(part)]
    need = 1
    for value in lengths:
        for divisions in set(now):
            need = math.lcm(need, (Fraction(value) * divisions).denominator)
    if need > 1:
        if part.find(".//divisions") is None:
            first = edits._attributes(part.find("measure"))
            ET.SubElement(first, "divisions").text = "1"
            edits._sort_attributes(first)
        edits._rescale(part, need)
    return need


def write(part: ET.Element, bar: Bar) -> None:
    """Put a bar back into its measure, which is in `part`."""
    every = [x for slots in bar.voices.values() for s in slots for x in (s.at, s.length)]
    bar.divisions *= scale(part, [*every, *(h.at for h in bar.hung)])

    def ticks(value: Fraction) -> str:
        return str(int(value * bar.divisions))

    out: list[ET.Element] = list(bar.head)
    cursor = ZERO
    # The bar's first staff and voice first, as a file has them.
    order = sorted((k for k, v in bar.voices.items() if v), key=lambda k: (k[1], _rank(k[0])))
    left = list(bar.hung)

    def move(to: Fraction, key) -> None:
        nonlocal cursor
        if to < cursor:
            ET.SubElement(_add(out, "backup"), "duration").text = ticks(cursor - to)
        elif to > cursor:
            gap = _add(out, "forward")
            ET.SubElement(gap, "duration").text = ticks(to - cursor)
            ET.SubElement(gap, "voice").text = key[0]
            if bar.measure.find(".//note/staff") is not None or key[1] > 1:
                ET.SubElement(gap, "staff").text = str(key[1])
        cursor = to

    def hang(key, until: Fraction | None) -> None:
        for one in sorted([h for h in left if h.voice in (key, None)
                           and (until is None or h.at <= until)], key=lambda h: h.at):
            move(one.at, key)
            out.append(one.element)
            left.remove(one)

    for key in order:
        for slot in bar.voices[key]:
            hang(key, slot.at)
            move(slot.at, key)
            out.extend(slot.graces)
            for note in slot.notes:
                edits._set(note, "duration", ticks(slot.length))
                out.append(note)
            cursor = slot.end
        hang(key, None)
    for one in left:                    # the voice it stood among is gone
        one.voice = None
    if left:
        hang(order[-1] if order else ("1", 1), None)
    out.extend(bar.tail)
    for child in list(bar.measure):
        bar.measure.remove(child)
    bar.measure.extend(out)


def _rank(voice: str) -> tuple[int, str]:
    return (int(voice) if voice.isdigit() else 99, voice)


def _add(out: list[ET.Element], tag: str) -> ET.Element:
    out.append(ET.Element(tag))
    return out[-1]


# ------------------------------------------------------------- how it is spelled


def spell(length: Fraction, at: Fraction, frame: "edits.Frame", rest: bool = False
          ) -> list[tuple[str, int]]:
    """The note values that write a length beginning at a place in the bar:
    one where one will do and hides no beat a reader counts by, else as few as
    show the beats.  Raises Refused for a length no plain values add up to."""
    if length <= 0:
        return []
    beat = Fraction(4, frame.time[1]) if frame.time else Fraction(1)
    if frame.time and frame.time[1] == 8 and frame.time[0] % 3 == 0 and frame.time[0] > 3:
        beat = Fraction(3, 2)
    whole = edits._as_type(length)
    inside = at % beat
    # A note may go over beats from a beat, or from an off-beat as syncopes
    # are written.  A rest may not hide one.
    if whole is not None and whole[1] < 2:
        dotted = inside == 0 and length <= beat
        if not rest or dotted or (at % length == 0 and (whole[1] == 0 or beat == Fraction(3, 2))):
            return [whole]
    first = beat - inside
    if inside and first < length:
        return spell(first, at, frame, rest) + spell(length - first, at + first, frame, rest)
    for kind, value in edits.TYPES.items():
        for dots in (1, 0):
            size = value * (2 - Fraction(1, 2 ** dots))
            if size < length and (not rest or (at % size == 0 and (
                    dots == 0 or beat == Fraction(3, 2)))):
                return [(kind, dots), *spell(length - size, at + size, frame, rest)]
    raise Refused("That length cannot be written with plain note values.")


def rests(at: Fraction, end: Fraction, key: tuple[str, int], frame: "edits.Frame",
          ratio: tuple[int, int] | None = None) -> list[Slot]:
    """Rests from one place in the bar to another, as slots.  Inside a tuplet
    they are rests of the tuplet."""
    out = []
    factor = Fraction(ratio[1], ratio[0]) if ratio else Fraction(1)
    if ratio is None:
        values = spell(end - at, at, frame, rest=True)
    else:
        values, left = [], (end - at) / factor
        while left > 0:
            kind = next((k for k, v in edits.TYPES.items() if v <= left), None)
            if kind is None:
                raise Refused("That would leave a piece of a tuplet too short to write.")
            values.append((kind, 0))
            left -= edits.TYPES[kind]
    for kind, dots in values:
        node = blank(key, frame)
        node.insert(0, ET.Element("rest"))
        valued(node, kind, dots, ratio)
        length = edits.TYPES[kind] * (2 - Fraction(1, 2 ** dots)) * factor
        out.append(Slot(at, length, [node]))
        at += length
    return out


def blank(key: tuple[str, int], frame: "edits.Frame") -> ET.Element:
    node = ET.Element("note")
    ET.SubElement(node, "voice").text = key[0]
    if frame.staves > 1:
        ET.SubElement(node, "staff").text = str(key[1])
    return node


def valued(note: ET.Element, kind: str, dots: int, ratio: tuple[int, int] | None) -> ET.Element:
    """Write a note's value on it."""
    edits._set(note, "type", kind)
    edits._drop(note, "dot", "time-modification")
    for _ in range(dots):
        edits._place(note, ET.Element("dot"))
    if ratio:
        mod = edits._place(note, ET.Element("time-modification"))
        ET.SubElement(mod, "actual-notes").text = str(ratio[0])
        ET.SubElement(mod, "normal-notes").text = str(ratio[1])
    return note


def whole_rest(key: tuple[str, int], length: Fraction, frame: "edits.Frame") -> Slot:
    node = blank(key, frame)
    node.insert(0, ET.Element("rest", {"measure": "yes"}))
    return Slot(ZERO, length, [node])


# ---------------------------------------------------------------- taking a place


def tuplets(slots: list[Slot]) -> list[tuple[int, int]]:
    """The tuplets of a voice as (first slot, slot after the last).  A
    bracket says where one ends; without any, a run of one ratio is cut where
    it has come to a length that plain notes have."""
    out, at = [], 0
    while at < len(slots):
        ratio = slots[at].ratio
        if ratio is None:
            at += 1
            continue
        end, total = at, ZERO
        while end < len(slots) and slots[end].ratio == ratio and (
                end == at or slots[end].at == slots[end - 1].end):
            total += slots[end].length
            end += 1
            stop = any(t.get("type") == "stop" for t in slots[end - 1].notes[0].iter("tuplet"))
            marked = any(True for s in slots[at:end] for _ in s.notes[0].iter("tuplet"))
            if stop or (not marked and _plain(total) and
                        (total / Fraction(ratio[1], ratio[0])).denominator in (1, 2, 4, 8, 16)
                        and (total / min(s.length for s in slots[at:end])) >= ratio[0]):
                break
        out.append((at, end))
        at = end
    return out


def _plain(length: Fraction) -> bool:
    return length.denominator in (1, 2, 4, 8, 16, 32) and edits._as_type(length) is not None


def take(slots: list[Slot], start: Fraction, end: Fraction, key: tuple[str, int],
         frame: "edits.Frame", ratio: tuple[int, int] | None = None) -> tuple[list[Slot], list[Slot]]:
    """A voice with nothing between two places, and what was there.

    What began before `start` ends there, what is left over after `end` is a
    rest.  A tuplet is cut only for a note of the same tuplet: half of a
    triplet is nothing a plain note can stand beside."""
    for first, after in tuplets(slots):
        begins, ends = slots[first].at, slots[after - 1].end
        if begins < end and start < ends and not (start <= begins and ends <= end):
            if slots[first].ratio != ratio:
                raise Refused("That would cut a tuplet in two. Take the tuplet out first, or "
                              "write a note that belongs to it.")
    kept, gone = [], []
    for slot in slots:
        if slot.end <= start or slot.at >= end:
            kept.append(slot)
            continue
        gone.append(slot)
        if slot.at < start:
            kept += shortened(slot, start - slot.at, key, frame)
        if slot.end > end:
            kept += rests(end, slot.end, key, frame, slot.ratio)
    return sorted(kept, key=lambda s: s.at), gone


def shortened(slot: Slot, length: Fraction, key, frame) -> list[Slot]:
    """A slot that ends sooner.  Where its new length is no one value, it is
    tied over as many as it takes."""
    if slot.rest:
        return rests(slot.at, slot.at + length, key, frame, slot.ratio)
    return valued_slots(slot, slot.at, length, frame)


def valued_slots(slot: Slot, at: Fraction, length: Fraction, frame, tied_on: bool = False
                 ) -> list[Slot]:
    """A slot's notes over a length from a place in the bar, tied where that
    takes several values.  `tied_on`: the last is tied to what follows."""
    ratio = slot.ratio
    if ratio:
        written = edits._as_type(length * Fraction(ratio[0], ratio[1]))
        if written is None:
            raise Refused("That would leave a piece of a tuplet too short to write.")
        values = [written]
    else:
        values = spell(length, at, frame)
    out = []
    for k, (kind, dots) in enumerate(values):
        notes = [copy.deepcopy(n) for n in slot.notes]
        last = k == len(values) - 1
        for note in notes:
            valued(note, kind, dots, ratio)
            if k:
                _continued(note)
            if not slot.rest:
                tie(note, start=None if last and not tied_on else True, stop=True if k else None)
        size = edits.TYPES[kind] * (2 - Fraction(1, 2 ** dots)) * (
            Fraction(ratio[1], ratio[0]) if ratio else 1)
        out.append(Slot(at, size, notes, list(slot.graces) if not k else []))
        at += size
    return out


def _continued(note: ET.Element) -> None:
    """A note that only goes on from the one before it has no attack of its
    own, and nothing that belongs to one."""
    edits._drop(note, "lyric", "accidental")
    for notations in note.findall("notations"):
        for child in list(notations):
            if child.tag in ("articulations", "technical", "fermata", "arpeggiate", "slur", "tied",
                             "dynamics"):
                notations.remove(child)
    edits._tidy(note)


def tie(note: ET.Element, start: bool | None, stop: bool | None) -> None:
    """Write (True) or take off (False) a note's ties; None leaves them."""
    for which, want in (("stop", stop), ("start", start)):
        if want is None:
            continue
        for node in [t for t in note.findall("tie") if t.get("type") == which]:
            note.remove(node)
        for notations in note.findall("notations"):
            for node in [t for t in notations.findall("tied") if t.get("type") == which]:
                notations.remove(node)
        if want:
            node = ET.Element("tie", {"type": which})
            at = next((k for k, c in enumerate(note) if c.tag == "tie"), None)
            if at is None or which == "start":
                edits._place(note, node)
            else:
                note.insert(at, node)
            notations = edits._notations(note)
            notations.insert(0 if which == "stop" else len(notations.findall("tied")),
                             ET.Element("tied", {"type": which}))
        edits._tidy(note)


def fills(slots: list[Slot], length: Fraction) -> bool:
    return sum((s.length for s in slots), ZERO) >= length


def emptied(bar: Bar, key: tuple[str, int], frame: "edits.Frame") -> None:
    """Where a voice holds nothing but rests, one rest for the whole bar; or
    nothing at all, beside a voice that fills the bar."""
    slots = bar.voices.get(key)
    if slots is None or any(not s.rest for s in slots) or any(s.graces for s in slots) or any(
            n.find("notations") is not None for s in slots for n in s.notes):
        return
    if any(k != key and k[1] == key[1] and fills(v, bar.length) for k, v in bar.voices.items()):
        del bar.voices[key]
    else:
        bar.voices[key] = [whole_rest(key, bar.length, frame)]


def accidentals(measure: ET.Element, frame: "edits.Frame") -> None:
    """Print an accidental on every note of a bar that needs one to be read
    as what it is.  One that is there already stays, needed or not."""
    held: dict[tuple, int] = {}
    for staff in range(1, frame.staves + 1):
        held.clear()
        bar = read(measure, frame)
        timed = sorted(((s.at, k) for k, slots in bar.voices.items() if k[1] == staff
                        for s in slots), key=lambda x: x[0])
        keyed = edits._key_alters(frame.keys.get(staff, 0))
        done: set[int] = set()
        for at, key in timed:
            for slot in bar.voices[key]:
                if slot.at != at or id(slot) in done:
                    continue
                done.add(id(slot))
                for note in [*slot.graces, *slot.notes]:
                    pitch = note.find("pitch")
                    if pitch is None:
                        continue
                    step, octave = pitch.findtext("step"), pitch.findtext("octave")
                    now = edits._int(pitch.findtext("alter"), 0) or 0
                    if note.find("accidental") is None and now in edits.ACCIDENTALS and \
                            now != held.get((step, octave), keyed.get(step, 0)) and not any(
                                t.get("type") == "stop" for t in note.findall("tie")):
                        edits._place(note, ET.Element("accidental")).text = edits.ACCIDENTALS[now]
                    if note.find("accidental") is not None:
                        held[(step, octave)] = now
