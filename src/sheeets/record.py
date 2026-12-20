"""A take played on a keyboard, written into the music as one edit.

The app hears the keys, puts them on a grid and decides which voice each
note is in (`app/src/lib/take.ts`); what comes here is the result, with
exact times: every note's onset and length in quarter notes from where the
take begins, its voice (`layer`) and its pitches, and the stretches that are
to be written as triplets.  This writes it: over every voice named, from the
place it begins for `length` quarters, rests where nothing was played, note
values that show the beats (`streams.spell`), ties over barlines, bars added
at the end of the piece where the take goes on past it.

One operation, so one step to undo, and it runs on the device as on the
server (standard library only, `tools/desk_check.py`).

Where the app was unsure how to write a bar (two grids nearly as good, a
note between two places), the op carries it (`unsure`): the bar is marked
(`UNSURE`, taken off by `edits.finish`) and the version gets a doubt with
the other way as its offer (`unsure_doubts`).  The house rule: doubts, not
silent edits.
"""

from __future__ import annotations

import json
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, streams
from .edits import Done, Refused
from .passages import MOST_BARS, _fraction, lay, mend_ties, voice_key, _pitched, _bars
from .streams import ZERO, Slot

# On a bar a take was unsure about: what it was unsure of, as JSON.  Never in
# a file written out (`edits.finish`).
UNSURE = edits.UNSURE
KIND = "recorded"
TRIPLET = (3, 2)
MOST_NOTES = 20000


def _number(value, what: str) -> Fraction:
    try:
        return _fraction(value, what)
    except Refused:
        raise
    except (TypeError, ValueError, ZeroDivisionError):
        raise Refused(f"A take's {what} is no number.") from None


def _pitches(raw) -> list[tuple[str, int, int | None, str]]:
    if not isinstance(raw, list) or not raw:
        raise Refused("A note of a take has no pitch.")
    out = []
    for one in raw:
        if not isinstance(one, list) or len(one) < 2:
            raise Refused("A note of a take has no pitch.")
        step, octave = one[0], one[1]
        alter = one[2] if len(one) > 2 else None
        head = (one[3] if len(one) > 3 else None) or "normal"
        if step not in edits.STEPS or not isinstance(octave, int) or isinstance(octave, bool):
            raise Refused("A pitch is a letter from A to G and an octave.")
        if alter is not None and alter not in edits.ACCIDENTALS:
            raise Refused("There is no such accidental.")
        if head not in edits.HEADS:
            raise Refused("There is no such notehead.")
        out.append((step, octave, alter, head))
    return out


def _notes(op: dict, span: Fraction) -> dict[int, list[tuple[Fraction, Fraction, list]]]:
    """The take's notes by voice, in order, none longer than the time to the next."""
    raw = op.get("notes")
    if not isinstance(raw, list) or len(raw) > MOST_NOTES:
        raise Refused("A take is a list of notes.")
    by: dict[int, list[tuple[Fraction, Fraction, list]]] = {}
    for one in raw:
        if not isinstance(one, list) or len(one) != 4:
            raise Refused("A note of a take is its onset, length, voice and pitches.")
        at, length, layer = _number(one[0], "onset"), _number(one[1], "length"), one[2]
        if not isinstance(layer, int) or isinstance(layer, bool) or not 1 <= layer <= 4:
            raise Refused("A staff has from one to four voices.")
        if at < 0 or length <= 0 or at >= span:
            raise Refused("A note of the take is outside it.")
        by.setdefault(layer, []).append((at, min(length, span - at), _pitches(one[3])))
    for layer, notes in by.items():
        notes.sort(key=lambda n: n[0])
        kept = []
        for k, (at, length, pitches) in enumerate(notes):
            if kept and kept[-1][0] == at:
                raise Refused("Two notes of one voice begin together: they are one chord.")
            after = notes[k + 1][0] if k + 1 < len(notes) else span
            kept.append((at, min(length, after - at), pitches))
        by[layer] = kept
    return by


def _tuplets(op: dict, span: Fraction) -> list[tuple[Fraction, Fraction]]:
    out = []
    for one in op.get("tuplets") or []:
        if not isinstance(one, list) or len(one) != 2:
            raise Refused("A triplet of a take is where it begins and how long it is.")
        at, length = _number(one[0], "triplet"), _number(one[1], "triplet")
        if at < 0 or length <= 0 or at + length > span or edits._as_type(length / 2) is None:
            raise Refused("A triplet of the take does not fit it.")
        out.append((at, at + length))
    out.sort()
    if any(a[1] > b[0] for a, b in zip(out, out[1:])):
        raise Refused("Two triplets of the take lie over each other.")
    return out


def _regions(tree, part: ET.Element, first: int, start: Fraction, span: Fraction
             ) -> list[tuple[int, Fraction, Fraction, Fraction]]:
    """The bars the take lies in: (measure, place in it, offset into the take,
    how long), adding bars at the end of the piece where it runs past it."""
    out, done, measure, at = [], ZERO, first, start
    frames = edits.frames(part)
    while done < span:
        measures = part.findall("measure")
        if measure >= len(measures):
            if len(measures) >= MOST_BARS * 5:
                raise Refused("That is more bars than a piece can hold.")
            edits._op_insert_bar(tree, {"measure": len(measures) - 1, "where": "after"})
            measures, frames = part.findall("measure"), edits.frames(part)
        length = streams.read(measures[measure], frames[measure]).length
        if at >= length:
            if at > length or done:
                raise Refused("There is no such place in the bar.")
            measure, at = measure + 1, ZERO
            continue
        size = min(length - at, span - done)
        out.append((measure, at, done, size))
        done += size
        measure, at = measure + 1, ZERO
    return out


def _made(key, frame, staff: int, pitches: list, ratio) -> list[ET.Element]:
    """The notes of a chord, written as rests to be given their value."""
    out = []
    for k, (step, octave, alter, head) in enumerate(pitches):
        note = streams.blank(key, frame)
        note.insert(0, ET.Element("rest"))
        streams.valued(note, "quarter", 0, ratio)
        _pitched(note, octave * 7 + edits.STEPS.index(step), frame, staff, alter)
        if k:
            edits._place(note, ET.Element("chord"))
        if head != "normal":
            edits._place(note, ET.Element("notehead")).text = head
        out.append(note)
    if len({edits._spelled(n) for n in out}) < len(out):
        raise Refused("A chord of the take has one note twice.")
    return out


def _voice(notes, span: Fraction, cuts: list[Fraction], triplets) -> list[tuple]:
    """A voice as pieces between the cuts (barlines, the ends of triplets):
    (begin, end, pitches or None for rest, first piece of its note, last)."""
    pieces, edge = [], ZERO
    for at, length, pitches in [*notes, (span, ZERO, None)]:
        if at > edge:
            pieces.append((edge, at, None))
        if pitches is not None:
            pieces.append((at, at + length, pitches))
        edge = max(edge, at + length)
    out = []
    for begin, end, pitches in pieces:
        inner = [c for c in cuts if begin < c < end]
        points = [begin, *inner, end]
        for k in range(len(points) - 1):
            out.append((points[k], points[k + 1], pitches, k == 0, k == len(points) - 2))
    return out


def _op_record(tree, op) -> Done:
    """Write a take played on a keyboard over the music at a place."""
    part = edits._part(tree, op.get("part"))
    first = op.get("measure")
    edits._measure(part, first)
    frame = edits.frames(part)[first]
    staff = op.get("staff") or 1
    if not isinstance(staff, int) or not 1 <= staff <= frame.staves:
        raise Refused("The part has no such staff.")
    start, span = _fraction(op.get("onset", 0)), _number(op.get("length"), "length")
    if span <= 0 or span > MOST_BARS * 16:
        raise Refused("A take is from a quarter's sixty-fourth to a few thousand bars long.")
    by = _notes(op, span)
    layers = sorted({*by, *(op.get("layers") or [1])})
    if any(not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= 4 for k in layers):
        raise Refused("A staff has from one to four voices.")
    triplets = _tuplets(op, span)
    regions = _regions(tree, part, first, start, span)
    cuts = sorted({*(r[2] for r in regions[1:]), *(t for pair in triplets for t in pair)})
    keys = {layer: voice_key(part, staff, layer) for layer in layers}
    put_all, written, ties = [], 0, []
    for layer in layers:
        key = keys[layer]
        pieces = _voice(by.get(layer, []), span, cuts, triplets)
        written += len(by.get(layer, []))
        for measure, at, offset, size in regions:
            frame = edits.frames(part)[measure]
            slots: list[Slot] = []
            for begin, end, pitches, opens, closes in pieces:
                if begin < offset or end > offset + size:
                    continue
                inside = next((t for t in triplets if t[0] <= begin and end <= t[1]), None)
                ratio = TRIPLET if inside else None
                here = at + begin - offset
                if pitches is None:
                    slots += streams.rests(here, here + end - begin, key, frame, ratio)
                    continue
                if ratio and edits._as_type((end - begin) * Fraction(3, 2)) is None:
                    raise Refused("A note of the take cannot be written in its triplet.")
                notes = _made(key, frame, staff, pitches, ratio)
                made = streams.valued_slots(Slot(here, end - begin, notes), here, end - begin, frame,
                                            tied_on=not closes)
                if not opens:
                    for note in made[0].notes:
                        streams._continued(note)
                        streams.tie(note, start=None, stop=True)
                # (laying one bar mends the ties of the bars beside it, which
                # are not laid yet: they are put back once all are)
                ties += [(note, n < len(made) - 1 or not closes, n > 0 or not opens)
                         for n, one in enumerate(made) for note in one.notes]
                slots += made
            for begin, end in triplets:
                inside = [s for s in slots if begin <= s.at - at + offset and s.end - at + offset <= end]
                if inside:
                    edits._notations(inside[0].notes[0]).append(ET.Element("tuplet", {"type": "start", "number": "1"}))
                    edits._notations(inside[-1].notes[0]).append(ET.Element("tuplet", {"type": "stop", "number": "1"}))
            for slot in slots:
                slot.at -= at
            put_all += lay(tree, part, measure, at, key, slots, size, None)
    for note, start, stop in ties:
        streams.tie(note, start=True if start else None, stop=True if stop else None)
    measures = part.findall("measure")
    last = regions[-1][0]
    mend_ties(part, max(0, first - 1), min(len(measures) - 1, last + 1))
    for entry in op.get("unsure") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("bar"), int) \
                or not 0 <= entry["bar"] < len(regions) or not isinstance(entry.get("other"), dict):
            raise Refused("What the take was unsure of names no bar of it.")
        measure = measures[regions[entry["bar"]][0]]
        held = json.loads(measure.get(UNSURE) or "[]")
        held.append({"staff": staff, "why": str(entry.get("why") or ""), "said": str(entry.get("said") or ""),
                     "other": entry["other"]})
        measure.set(UNSURE, json.dumps(held))
    key = keys[layers[0]]
    put_all.sort()
    said = f"a take of {written} note{'s' if written != 1 else ''} recorded in {_bars(measures, first, last)}"
    from .passages import _selected
    return Done(said, [(part.get("id"), m) for m in sorted({r[0] for r in regions})],
                _selected(part, put_all, key)[:1])


def unsure_doubts(tree: ET.ElementTree) -> list[dict]:
    """The doubts a tree's takes leave: one for each bar a take was unsure
    how to write, with the other way as what it offers."""
    out = []
    for part in tree.getroot().findall("part"):
        for index, measure in enumerate(part.findall("measure")):
            for entry in json.loads(measure.get(UNSURE) or "[]"):
                number = measure.get("number") or str(index + 1)
                out.append({
                    "kind": KIND, "from": "edit", "page": None, "part": part.get("id"),
                    "staff": entry.get("staff"), "measure": index, "number": number,
                    "suggestions": [entry.get("said") or "the other way"], "resolved": "",
                    "detail": f"a take recorded in bar {number}: {entry.get('why') or 'it could be written two ways'}",
                    "offer": entry.get("other")})
    return out


def take_other(tree: ET.ElementTree, doubt: dict) -> str:
    """Write a take's bar the other way, as its doubt offers."""
    other = doubt.get("offer")
    if not isinstance(other, dict):
        raise Refused("This doubt offers nothing that can be taken.")
    op = {**{k: v for k, v in other.items() if k not in ("unsure", "op")}, "op": "record",
          "part": doubt.get("part"), "measure": doubt.get("measure")}
    done = _op_record(tree, op)
    return f"bar {doubt.get('number')} written the other way ({doubt.get('suggestions', [''])[0]}); {done.said}"


edits._APPLY["record"] = _op_record
