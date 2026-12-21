"""The signs of a piece as edits: everything printed that is not a note, its
length or a word beside the staff.

Dynamics, hairpins, octave lines, pedal, slurs, glissandi, articulations,
ornaments and playing signs, sticking and fingering, lyrics, chord symbols,
grace notes, barlines, repeats and endings, segno and coda and the words that
send a player there, multi-bar rests and a pickup bar.

Registered in `edits` like `passages`.  `of_bar` says what a bar has of them,
as a screen needs it; `kept_rests` keeps a multi-bar rest true when bars go in
or out of it.
"""

from __future__ import annotations

import re
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, passages, streams, texts
from .edits import Done, Refused
from .streams import ZERO

DYNAMICS = ("pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff", "fp", "sf", "sfp", "sfz", "sffz",
            "fz", "rf", "rfz", "pf", "n")

# Where a mark that stands on one note is written: {its name: its group}.
MARKS = {
    **{name: "articulations" for name in (
        "accent", "strong-accent", "staccato", "tenuto", "detached-legato", "staccatissimo", "spiccato",
        "stress", "unstress", "breath-mark", "caesura", "scoop", "plop", "doit", "falloff")},
    **{name: "ornaments" for name in (
        "trill-mark", "turn", "inverted-turn", "mordent", "inverted-mordent", "schleifer", "shake")},
    **{name: "technical" for name in (
        "up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato", "harmonic", "thumb-position",
        "double-tongue", "triple-tongue", "open", "half-muted")},
    "arpeggiate": "", "let-ring": ""}
_SAID = {"strong-accent": "marcato", "detached-legato": "portato", "trill-mark": "trill", "breath-mark": "breath",
         "let-ring": "laissez vibrer"}
# Of these a note has one: a new one takes the place of the old.
_ONE_OF = ({"staccato", "staccatissimo", "tenuto", "detached-legato", "spiccato"}, {"accent", "strong-accent"},
           {"trill-mark", "turn", "inverted-turn", "mordent", "inverted-mordent", "shake"},
           {"open-string", "stopped", "open", "half-muted"}, {"up-bow", "down-bow"})
_NOTATIONS = ("tied", "slur", "tuplet", "glissando", "slide", "ornaments", "technical", "articulations", "dynamics",
              "fermata", "arpeggiate", "non-arpeggiate", "accidental-mark", "other-notation")


def _notated(note: ET.Element, tag: str) -> ET.Element:
    """A child of a note's notations, made where there is none."""
    notations = edits._notations(note)
    found = notations.find(tag)
    if found is None:
        found = ET.Element(tag)
        _add_notation(notations, found)
    return found


def _add_notation(notations: ET.Element, node: ET.Element) -> None:
    rank = _NOTATIONS.index(node.tag) if node.tag in _NOTATIONS else len(_NOTATIONS)
    at = sum(1 for c in notations if (_NOTATIONS.index(c.tag) if c.tag in _NOTATIONS else 99) <= rank)
    notations.insert(at, node)


def _heads(notes: list[ET.Element], picked: list[int]) -> list[int]:
    return sorted({edits._group(notes, i)[0] for i in picked})


def marks_of(notes: list[ET.Element]) -> list[str]:
    """The marks a chord carries, whichever of its notes they are written on."""
    out = []
    for note in notes:
        there = set()
        for notations in note.findall("notations"):
            for node in notations:
                there.add(("", "let-ring" if node.tag == "tied" and node.get("type") == "let-ring" else node.tag))
                there.update((node.tag, inner.tag) for inner in node)
        if there:
            out += [name for name, group in MARKS.items() if name not in out
                    and ("" if name in ("arpeggiate", "let-ring") else group, name) in there]
    return out


def _take_mark(notes: list[ET.Element], name: str) -> None:
    for note in notes:
        for notations in note.findall("notations"):
            if name == "let-ring":
                for node in notations.findall("tied[@type='let-ring']"):
                    notations.remove(node)
            elif not MARKS[name]:
                for node in notations.findall(name):
                    notations.remove(node)
            for group in notations.findall(MARKS[name]) if MARKS[name] else ():
                for node in group.findall(name):
                    group.remove(node)
                if not len(group):
                    notations.remove(group)
        edits._tidy(note)


def _op_mark(tree, op) -> Done:
    """A sign on notes (`MARKS`), written or with `on` false taken off."""
    part, index, measure, notes, picked = edits._targets(tree, op)
    name, on = op.get("mark"), bool(op.get("on", True))
    if name not in MARKS:
        raise Refused("There is no such sign.")
    said = _SAID.get(name, name.replace("-", " "))
    heads = _heads(notes, picked)
    done = 0
    for k in heads:
        group = [notes[i] for i in edits._group(notes, k)]
        if edits._is_rest(group[0]) and name not in ("breath-mark", "caesura"):
            continue
        _take_mark(group, name)
        if on:
            for others in _ONE_OF:
                for other in others - {name} if name in others else ():
                    _take_mark(group, other)
            if name == "let-ring":
                _add_notation(edits._notations(group[0]), ET.Element("tied", {"type": "let-ring"}))
            elif name == "arpeggiate":
                for note in group:
                    _add_notation(edits._notations(note), ET.Element("arpeggiate"))
            else:
                ET.SubElement(_notated(group[0], MARKS[name]), name)
        done += 1
    if not done:
        raise Refused("A rest takes no such sign.")
    return Done(f"{said} {'written on' if on else 'taken off'} {edits._count(done, 'note')} in "
                f"{edits._bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_sticking(tree, op) -> Done:
    """A letter or number at a note: R and L, a finger.  Empty takes it away."""
    part, index, measure, notes, picked = edits._targets(tree, op)
    text = " ".join(str(op.get("text") or "").split())
    if len(text) > 12:
        raise Refused("That is too long to stand at one note.")
    for k in _heads(notes, picked):
        for i in edits._group(notes, k):
            for notations in notes[i].findall("notations"):
                for group in notations.findall("technical"):
                    for node in group.findall("fingering"):
                        group.remove(node)
                    if not len(group):
                        notations.remove(group)
            edits._tidy(notes[i])
        if text and not edits._is_rest(notes[k]):
            ET.SubElement(_notated(notes[k], "technical"), "fingering",
                          {"placement": op.get("placement", "above")}).text = text
    return Done(f"“{text}” written at notes in {edits._bar_name(measure, index)}" if text else
                f"sticking taken out of {edits._bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_lyric(tree, op) -> Done:
    """The syllable sung at a note.  A hyphen at its end ties it to the next."""
    part, index, measure, notes, picked = edits._targets(tree, {**op, "notes": [op.get("note")]})
    verse = op.get("verse") or 1
    if not isinstance(verse, int) or not 1 <= verse <= 9:
        raise Refused("A piece has from one to nine verses.")
    text = " ".join(str(op.get("text") or "").split())
    if len(text) > 80:
        raise Refused("That is too long for one note.")
    note = notes[edits._group(notes, picked[0])[0]]
    if edits._is_rest(note) and text:
        raise Refused("Nothing is sung on a rest.")
    for old in [x for x in note.findall("lyric") if (x.get("number") or "1") == str(verse)]:
        note.remove(old)
    if text:
        before = _sung_before(part, index, note, verse)
        joined = before is not None and before.findtext("syllabic") in ("begin", "middle")
        goes_on = text.endswith("-") and len(text) > 1
        node = edits._place(note, ET.Element("lyric", {"number": str(verse)}))
        ET.SubElement(node, "syllabic").text = ("middle" if goes_on else "end") if joined else (
            "begin" if goes_on else "single")
        ET.SubElement(node, "text").text = text.rstrip("-") if goes_on else text
    return Done(f"“{text}” written under a note in {edits._bar_name(measure, index)}" if text else
                f"a syllable taken out of {edits._bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, picked[0])])


def _sung_before(part, index: int, note: ET.Element, verse: int) -> ET.Element | None:
    voice, held = edits._voice(note), None
    for measure in part.findall("measure")[max(0, index - 8):index + 1]:
        for other in measure.findall("note"):
            if other is note:
                return held
            if edits._voice(other) == voice and not edits._is_rest(other):
                found = next((x for x in other.findall("lyric") if (x.get("number") or "1") == str(verse)), None)
                held = found if found is not None else held
    return held


# ------------------------------------------------------------- signs at a place


def _place_of(tree, op, name: str = "note") -> tuple:
    """The part, bar, staff and time of the note an operation names; without
    one, the head of the bar."""
    part = edits._part(tree, op.get("part"))
    index = op.get("measure" if name == "note" else "to_measure", op.get("measure"))
    measure = edits._measure(part, index)
    which = op.get(name)
    frame = edits.frames(part)[index]
    if which is None:
        staff = op.get("staff") or 1
        if not isinstance(staff, int) or not 1 <= staff <= frame.staves:
            raise Refused("The part has no such staff.")
        at = passages._fraction(op.get("onset") or 0)
        return part, index, measure, staff, at, at
    notes = measure.findall("note")
    if not isinstance(which, int) or not 0 <= which < len(notes):
        raise Refused("The bar has no such note.")
    note = notes[which]
    bar = streams.read(measure, frame)
    for slot in bar.voices[edits._voice(note)]:
        if any(n is note for n in [*slot.notes, *slot.graces]):
            return part, index, measure, edits._voice(note)[1], slot.at, slot.end
    raise Refused("The bar has no such note.")


def _direction(placement: str, *inner: ET.Element) -> ET.Element:
    out = ET.Element("direction", {"placement": placement})
    for node in inner:
        ET.SubElement(out, "direction-type").append(node)
    return out


def _hang(part, index: int, at: Fraction, staff: int, element: ET.Element) -> None:
    many = edits.frames(part)[index].staves > 1
    passages.hang(part, index, at, staff, passages.staffed(element, staff if many else None))


def _side(op, usual: str) -> str:
    side = op.get("placement") or usual
    if side not in ("above", "below"):
        raise Refused("A sign stands above the staff or below it.")
    return side


def _op_dynamic(tree, op) -> Done:
    """A dynamic at a note, in the place of one that is there; with no
    `value` that one is taken out."""
    part, index, measure, staff, at, _ = _place_of(tree, op)
    value = op.get("value")
    if value is not None and value not in DYNAMICS:
        raise Refused("There is no such dynamic.")
    frame = edits.frames(part)[index]
    bar = streams.read(measure, frame)
    old = [e for t, e in passages._signs(bar, staff, at, at + Fraction(1, 1000)) if t == at
           and e.find("direction-type/dynamics") is not None]
    side = _side(op, old[0].get("placement", "below") if old else "below")
    for element in old:
        for kind in element.findall("direction-type"):
            if kind.find("dynamics") is not None:
                element.remove(kind)
        if element.find("direction-type") is None:
            measure.remove(element)
    name = edits._bar_name(measure, index)
    if value is None:
        if not old:
            raise Refused("There is no dynamic there.")
        return Done(f"a dynamic taken out of {name}", [(part.get("id"), index)], _again(part, index, op))
    dynamics = ET.Element("dynamics")
    ET.SubElement(dynamics, value)
    _hang(part, index, at, staff, _direction(side, dynamics))
    return Done(f"{value} written in {name}", [(part.get("id"), index)], _again(part, index, op))


def _again(part, index: int, op) -> list[tuple[str, int, int]]:
    which = op.get("note")
    return [(part.get("id"), index, which)] if isinstance(which, int) else []


_LINES = {
    "crescendo": ("wedge", {"type": "crescendo"}, "below", "a crescendo"),
    "diminuendo": ("wedge", {"type": "diminuendo"}, "below", "a diminuendo"),
    "8va": ("octave-shift", {"type": "down", "size": "8"}, "above", "an octave line"),
    "8vb": ("octave-shift", {"type": "up", "size": "8"}, "below", "an octave line"),
    "15ma": ("octave-shift", {"type": "down", "size": "15"}, "above", "a two-octave line"),
    "15mb": ("octave-shift", {"type": "up", "size": "15"}, "below", "a two-octave line"),
    "pedal": ("pedal", {"type": "start", "line": "yes"}, "below", "a pedal line"),
}
_OCTAVES = {"8": 1, "15": 2, "22": 3}


def _between(tree, op):
    """Two places a line runs between, in order."""
    part, first, measure, staff, start, _ = _place_of(tree, op)
    if "to_note" in op or "to_measure" in op:
        _, last, _, _, other, end = _place_of(tree, op, "to_note")
    else:
        last, other, end = first, start, _place_of(tree, op)[5]
    if (last, other) < (first, start):
        first, start, last = last, other, first
        end = _place_of(tree, op)[5]
    return part, first, start, last, end, staff


def _op_line(tree, op) -> Done:
    """A line beside the staff from one note to the end of another: a hairpin,
    an octave line, pedal."""
    kind = op.get("kind")
    if kind not in _LINES:
        raise Refused("There is no such line.")
    tag, attrs, side, said = _LINES[kind]
    part, first, start, last, end, staff = _between(tree, op)
    if (last, end) <= (first, start):
        raise Refused("A line needs somewhere to go: select the notes it is for.")
    # One of its kind that begins there is replaced by it.
    for found in [s for s in of_bar(part, first) if s["kind"] in _LINES and _LINES[s["kind"]][0] == tag
                  and s["staff"] == staff and s["at"] == str(start)]:
        _remove_sign(tree, part, first, found["i"])
    used = {n for _k, _t, e in passages._timed(part, max(0, first - 8), last + 8)
            for t, n, _b, _node in passages._spans(e) if t == tag}
    number = next(str(n) for n in range(1, 40) if str(n) not in used)
    side = _side(op, side)
    stop = {"type": "stop", "number": number}
    if tag == "octave-shift":
        stop["size"] = attrs["size"]
    if tag == "pedal":
        stop["line"] = "yes"
    _hang(part, first, start, staff, _direction(side, ET.Element(tag, {**attrs, "number": number})))
    _hang(part, last, end, staff, _direction(side, ET.Element(tag, stop)))
    if tag == "octave-shift":               # the notes stay on the lines they stand on
        _sound(part, first, start, last, end, staff, _OCTAVES[attrs["size"]] * (1 if attrs["type"] == "down" else -1))
    measures = part.findall("measure")
    return Done(f"{said} written in {passages._bars(measures, first, last)}",
                [(part.get("id"), k) for k in range(first, last + 1)], _again(part, op["measure"], op))


def _sound(part, first: int, start: Fraction, last: int, end: Fraction, staff: int, octaves: int) -> None:
    for k in range(first, last + 1):
        measure = part.findall("measure")[k]
        bar = streams.read(measure, edits.frames(part)[k])
        for key, slots in bar.voices.items():
            for slot in slots if key[1] == staff else ():
                if (k, slot.at) < (first, start) or (k, slot.at) >= (last, end):
                    continue
                for note in [*slot.graces, *slot.notes]:
                    octave = note.find("pitch/octave")
                    if octave is not None:
                        octave.text = str((edits._int(octave.text, 4) or 0) + octaves)


def _op_slur(tree, op) -> Done:
    """A slur, a glissando or a slide from one note to another; with `on`
    false the ones that begin or end at the note are taken out."""
    kind = op.get("kind", "slur")
    if kind not in ("slur", "glissando", "slide"):
        raise Refused("There is no such line.")
    part, index, measure, notes, picked = edits._targets(tree, {**op, "notes": [op.get("note")]})
    name = edits._bar_name(measure, index)
    head = notes[edits._group(notes, picked[0])[0]]
    if not op.get("on", True):
        group = [notes[i] for i in edits._group(notes, picked[0])]
        found = [(e, n, t, m, b) for e in group for t, m, b, n in passages._spans(e) if t == kind]
        if not found:
            raise Refused(f"No {kind} begins or ends at this note.")
        for element, node, tag, number, begins in found:
            passages._without(element, node)
            ghost = ET.Element("note")
            ET.SubElement(ET.SubElement(ghost, "notations"), tag,
                          {"type": "start" if begins else "stop", "number": number})
            _other_end(part, ghost, index, head)
        return Done(f"a {kind} taken out of {name}", [(part.get("id"), index)], [(part.get("id"), index, picked[0])])
    if "to_note" in op:
        _, last, _, far, there = edits._targets(
            tree, {"part": op.get("part"), "measure": op.get("to_measure", index), "notes": [op["to_note"]]})
        other = far[edits._group(far, there[0])[0]]
    else:
        follows = edits._next_event(part, index, head)
        if not follows:
            raise Refused(f"A {kind} needs a note to go to.")
        other = follows[0]
        last = index if other in notes else index + 1
        far = part.findall("measure")[last].findall("note")
    if (last, far.index(other)) < (index, notes.index(head)):
        head, other, index, last = other, head, last, index
    if head is other or edits._is_rest(head) or edits._is_rest(other):
        raise Refused(f"A {kind} goes from one note to another.")
    used = {n for _k, _t, e in passages._timed(part, max(0, index - 8), last + 8)
            for t, n, _b, _node in passages._spans(e) if t == kind}
    number = next(str(n) for n in range(1, 60) if str(n) not in used)
    for note, which in ((head, "start"), (other, "stop")):
        node = ET.Element(kind, {"type": which, "number": number})
        if kind != "slur":
            node.set("line-type", "wavy" if kind == "glissando" else "solid")
        _add_notation(edits._notations(note), node)
    return Done(f"a {kind} written from {name}", [(part.get("id"), k) for k in range(index, last + 1)],
                [(part.get("id"), op["measure"], picked[0])])


def _other_end(part, ghost: ET.Element, index: int, note: ET.Element) -> None:
    """Take out the other end of what `ghost` says began or ended at a note."""
    tag, number, begins, _ = next(passages._spans(ghost))
    timed = passages._timed(part, max(0, index - 60), index + 60)
    at = next((k for k, (_i, _t, e) in enumerate(timed) if e is note), 0)
    for _k, _t, element in timed[at + 1:] if begins else reversed(timed[:at]):
        for t, m, b, node in list(passages._spans(element)):
            if (t, m) == (tag, number):
                if b != begins:
                    passages._without(element, node)
                return


def _op_trill_line(tree, op) -> Done:
    """The wavy line after a trill, to another note; its sign where there is none."""
    part, first, start, last, _end, staff = _between(tree, op)
    _, index, measure, _, _, _ = _place_of(tree, op)
    notes = measure.findall("note")
    head = notes[edits._group(notes, op["note"])[0]]
    far = part.findall("measure")[op.get("to_measure", index)].findall("note")
    other = far[edits._group(far, op.get("to_note", op["note"]))[0]]
    if edits._is_rest(head) or edits._is_rest(other):
        raise Refused("A trill is on a note.")
    if (op.get("to_measure", index), far.index(other)) < (index, notes.index(head)):
        head, other = other, head
    ornaments = _notated(head, "ornaments")
    for node in ornaments.findall("wavy-line"):
        ornaments.remove(node)
    if ornaments.find("trill-mark") is None:
        ET.SubElement(ornaments, "trill-mark")
    ET.SubElement(ornaments, "wavy-line", {"type": "start", "number": "1"})
    ET.SubElement(_notated(other, "ornaments"), "wavy-line", {"type": "stop", "number": "1"})
    return Done(f"a trill written in {passages._bars(part.findall('measure'), first, last)}",
                [(part.get("id"), k) for k in range(first, last + 1)], _again(part, index, op))


# ------------------------------------------------------------------ grace notes


def _op_grace(tree, op) -> Done:
    """A grace note before a note, after those it has."""
    part, index, measure, notes, picked = edits._targets(tree, {**op, "notes": [op.get("note")]})
    head = notes[edits._group(notes, picked[0])[0]]
    kind, step, octave = op.get("type", "eighth"), op.get("step"), op.get("octave")
    if kind not in edits.TYPES or step not in edits.STEPS or not isinstance(octave, int):
        raise Refused("A grace note is a value, a letter from A to G and an octave.")
    if edits._is_rest(head) and not op.get("anyway", True):
        raise Refused("A grace note comes before a note.")
    frame = edits.frames(part)[index]
    key = edits._voice(head)
    fresh = ET.Element("note")
    ET.SubElement(fresh, "grace", {"slash": "yes"} if op.get("slash", True) else {})
    ET.SubElement(fresh, "rest")
    ET.SubElement(fresh, "voice").text = key[0]
    ET.SubElement(fresh, "type").text = kind
    if frame.staves > 1:
        edits._place(fresh, ET.Element("staff")).text = str(key[1])
    passages._pitched(fresh, octave * 7 + edits.STEPS.index(step) + 7 * edits.raised(part, index).get(id(head), 0),
                      frame, key[1], op.get("alter"))
    measure.insert(list(measure).index(head), fresh)
    beam_graces(measure)
    streams.accidentals(measure, edits.frames(part)[index])
    return Done(f"a grace note written in {edits._bar_name(measure, index)}", [(part.get("id"), index)],
                [(part.get("id"), index, measure.findall("note").index(fresh))])


def beam_graces(measure: ET.Element) -> None:
    """Grace notes that follow one another share their beams; several have no
    stroke through them."""
    run: list[ET.Element] = []
    for child in [*measure.findall("note"), None]:
        if child is not None and edits._is_grace(child):
            if not edits._is_chord(child):
                run.append(child)
            continue
        for k, note in enumerate(run):
            edits._drop(note, "beam")
            if len(run) < 2:
                continue
            note.find("grace").attrib.pop("slash", None)
            for level in range(1, min(edits._FLAGS.get((n.findtext("type") or "").strip(), 0) for n in run) + 1):
                beam = edits._place(note, ET.Element("beam", {"number": str(level)}))
                beam.text = "begin" if not k else "end" if k == len(run) - 1 else "continue"
        run = []


# ----------------------------------------------------------------- chord symbols

_KINDS = {
    "": "major", "maj": "major", "M": "major", "m": "minor", "min": "minor", "-": "minor", "+": "augmented",
    "aug": "augmented", "dim": "diminished", "o": "diminished", "°": "diminished", "7": "dominant",
    "maj7": "major-seventh", "M7": "major-seventh", "Δ": "major-seventh", "m7": "minor-seventh",
    "min7": "minor-seventh", "-7": "minor-seventh", "dim7": "diminished-seventh", "o7": "diminished-seventh",
    "°7": "diminished-seventh", "m7b5": "half-diminished", "ø": "half-diminished",
    "mMaj7": "major-minor", "6": "major-sixth", "m6": "minor-sixth", "9": "dominant-ninth",
    "maj9": "major-ninth", "m9": "minor-ninth", "11": "dominant-11th", "13": "dominant-13th",
    "sus4": "suspended-fourth", "sus": "suspended-fourth", "sus2": "suspended-second", "5": "power"}
_CHORD = re.compile(r"^([A-Ga-g])([#b♯♭]?)([^/]*)(?:/([A-Ga-g])([#b♯♭]?))?$")
_ALTER = {"#": "1", "♯": "1", "b": "-1", "♭": "-1"}


def chord_symbol(text: str) -> ET.Element:
    """A chord as it is typed ("F#m7", "Bb/D") as MusicXML."""
    if text.upper().replace(" ", "") in ("N.C.", "NC"):
        out = ET.Element("harmony")
        ET.SubElement(ET.SubElement(out, "root"), "root-step", {"text": ""}).text = "C"
        ET.SubElement(out, "kind", {"text": "N.C."}).text = "none"
        return out
    found = _CHORD.match(text.replace(" ", ""))
    if found is None:
        raise Refused("A chord is a letter and what kind it is, such as C, F#m7 or Bb/D.")
    step, sign, kind, bass, bass_sign = found.groups()
    out = ET.Element("harmony")
    root = ET.SubElement(out, "root")
    ET.SubElement(root, "root-step").text = step.upper()
    if sign:
        ET.SubElement(root, "root-alter").text = _ALTER[sign]
    ET.SubElement(out, "kind", {"text": kind}).text = _KINDS.get(kind, "other")
    if bass:
        under = ET.SubElement(out, "bass")
        ET.SubElement(under, "bass-step").text = bass.upper()
        if bass_sign:
            ET.SubElement(under, "bass-alter").text = _ALTER[bass_sign]
    return out


def chord_text(harmony: ET.Element) -> str:
    def name(node, step, alter) -> str:
        return (harmony.findtext(f"{node}/{step}") or "").strip() + {
            "1": "#", "-1": "b"}.get((harmony.findtext(f"{node}/{alter}") or "").strip(), "")
    kind = harmony.find("kind")
    said = kind.get("text") if kind is not None else ""
    if said is None:
        said = next((k for k, v in _KINDS.items() if v == (kind.text or "").strip()), "")
    if said == "N.C.":
        return said
    bass = name("bass", "bass-step", "bass-alter")
    return name("root", "root-step", "root-alter") + said + (f"/{bass}" if bass else "")


def _op_chord_symbol(tree, op) -> Done:
    part, index, measure, staff, at, _ = _place_of(tree, op)
    text = " ".join(str(op.get("text") or "").split())
    fresh = chord_symbol(text) if text else None
    bar = streams.read(measure, edits.frames(part)[index])
    old = [e for t, e in passages._signs(bar, staff, at, at + Fraction(1, 1000)) if e.tag == "harmony" and t == at]
    for element in old:
        measure.remove(element)
    name = edits._bar_name(measure, index)
    if fresh is None:
        if not old:
            raise Refused("There is no chord symbol there.")
        return Done(f"a chord symbol taken out of {name}", [(part.get("id"), index)], _again(part, index, op))
    _hang(part, index, at, staff, fresh)
    return Done(f"the chord {text} written in {name}", [(part.get("id"), index)], _again(part, index, op))


# ------------------------------------------------- barlines and the way through

_BARLINES = {"normal": None, "double": "light-light", "final": "light-heavy", "dashed": "dashed",
             "dotted": "dotted", "hidden": "none", "heavy": "heavy", "tick": "tick", "short": "short"}


def _barline(measure: ET.Element, side: str, make: bool = True) -> ET.Element | None:
    found = next((b for b in measure.findall("barline") if b.get("location", "right") == side), None)
    if found is None and make:
        found = ET.Element("barline", {"location": side})
        at = len(measure) if side == "right" else sum(1 for c in measure if c.tag == "print")
        measure.insert(at, found)
    return found


_IN_BARLINE = ("bar-style", "footnote", "level", "wavy-line", "segno", "coda", "fermata", "ending", "repeat")


def _into(barline: ET.Element, node: ET.Element) -> None:
    at = sum(1 for c in barline if c.tag in _IN_BARLINE and _IN_BARLINE.index(c.tag) < _IN_BARLINE.index(node.tag))
    barline.insert(at, node)


def _styled(barline: ET.Element, style: str | None) -> None:
    for node in barline.findall("bar-style"):
        barline.remove(node)
    if style:
        node = ET.Element("bar-style")
        node.text = style
        _into(barline, node)


def _drop_bare(measure: ET.Element) -> None:
    for barline in measure.findall("barline"):
        if not len(barline):
            measure.remove(barline)


def _op_barline(tree, op) -> Done:
    """The line at the end of a bar, and whether a repeat begins or ends there."""
    parts = edits._even(tree, op.get("measure"))
    index, kind = op["measure"], op.get("kind")
    name = edits._bar_name(parts[0].findall("measure")[index], index)
    times = op.get("times") or 2
    if not isinstance(times, int) or not 2 <= times <= 99:
        raise Refused("A repeat is played from 2 to 99 times.")
    for part in parts:
        measure = part.findall("measure")[index]
        if kind in _BARLINES:
            line = _barline(measure, "right")
            for node in line.findall("repeat"):
                line.remove(node)
            _styled(line, _BARLINES[kind])
        elif kind in ("repeat-start", "repeat-end"):
            side = "left" if kind == "repeat-start" else "right"
            line = _barline(measure, side)
            on = op.get("on", True)
            for node in line.findall("repeat"):
                line.remove(node)
            _styled(line, ("heavy-light" if side == "left" else "light-heavy") if on else None)
            if on:
                node = ET.Element("repeat", {"direction": "forward" if side == "left" else "backward"})
                if side == "right" and times != 2:
                    node.set("times", str(times))
                _into(line, node)
        else:
            raise Refused("There is no such barline.")
        _drop_bare(measure)
    said = {"repeat-start": "a repeat begins at", "repeat-end": "a repeat ends at"}.get(kind)
    if said and not op.get("on", True):
        said = "a repeat sign taken out of"
    return Done(f"{said} {name}" if said else f"a {kind} barline after {name}",
                [(p.get("id"), index) for p in parts], [])


def _op_ending(tree, op) -> Done:
    """A bracket over bars played the first or second time; with no `number`
    the one over the bar is taken out."""
    parts = edits._even(tree, op.get("measure"))
    first, last = op["measure"], op.get("to_measure", op["measure"])
    edits._even(tree, last)
    first, last = sorted((first, last))
    number = ",".join(re.findall(r"\d+", str(op.get("number") or "")))
    for part in parts:
        measures = part.findall("measure")
        span = range(first, last + 1)
        for a, b in endings(part):
            if a <= last and first <= b:
                span = range(min(a, span.start), max(b + 1, span.stop))
        if not number and span == range(first, last + 1) and not any(
                m.find("barline/ending") is not None for m in measures[first:last + 1]):
            raise Refused("There is no bracket over that bar.")
        for k in span:
            for line in measures[k].findall("barline"):
                for node in line.findall("ending"):
                    line.remove(node)
            _drop_bare(measures[k])
        if number:
            _into(_barline(measures[first], "left"), ET.Element("ending", {"number": number, "type": "start"}))
            _into(_barline(measures[last], "right"),
                  ET.Element("ending", {"number": number, "type": "discontinue" if op.get("open") else "stop"}))
    measures = parts[0].findall("measure")
    said = passages._bars(measures, first, last)
    return Done(f"ending {number.replace(',', ', ')} over {said}" if number else f"a bracket taken off {said}",
                [(p.get("id"), k) for p in parts for k in range(first, last + 1)], [])


def endings(part: ET.Element) -> list[tuple[int, int]]:
    """The brackets over bars as (first, last)."""
    out, begun = [], None
    for k, measure in enumerate(part.findall("measure")):
        kinds = [e.get("type") for side in ("left", "right") for b in measure.findall("barline")
                 if b.get("location", "right") == side for e in b.findall("ending")]
        if "start" in kinds:
            begun = k
        if begun is not None and ("stop" in kinds or "discontinue" in kinds):
            out.append((begun, k))
            begun = None
    return out


_JUMPS = {
    "segno": ("", {"segno": "segno"}), "coda": ("", {"coda": "coda"}),
    "to-coda": ("To Coda", {"tocoda": "coda"}), "fine": ("Fine", {"fine": "yes"}),
    "dc": ("D.C.", {"dacapo": "yes"}), "dc-fine": ("D.C. al Fine", {"dacapo": "yes"}),
    "dc-coda": ("D.C. al Coda", {"dacapo": "yes"}), "ds": ("D.S.", {"dalsegno": "segno"}),
    "ds-fine": ("D.S. al Fine", {"dalsegno": "segno"}), "ds-coda": ("D.S. al Coda", {"dalsegno": "segno"})}


def _op_jump(tree, op) -> Done:
    """Segno, coda, Fine, D.C. and D.S.: signs at the head of a bar, words at
    its end.  They are written in the first part: one line of them is enough."""
    part = edits._parts(tree)[0]
    index, kind = op.get("measure"), op.get("kind")
    measure = edits._measure(part, index)
    if kind not in _JUMPS:
        raise Refused("There is no such sign.")
    words, sound = _JUMPS[kind]
    if words:
        node = ET.Element("words", {"font-weight": "bold", "font-style": "normal", "justify": "right"})
        node.text = words
    else:
        node = ET.Element(kind)
    made = _direction("above", node)
    ET.SubElement(made, "sound", sound)
    at = ZERO
    if words:
        bar = streams.read(measure, edits.frames(part)[index])
        # over the last thing played: past the barline it reads as the next bar's
        first = next(iter(sorted(bar.voices.items(), key=lambda kv: (kv[0][1], streams._rank(kv[0][0])))), None)
        at = max((s.at for s in first[1]), default=ZERO) if first else ZERO
    _hang(part, index, at, 1, made)
    return Done(f"{words or kind} written at {edits._bar_name(measure, index)}", [(part.get("id"), index)], [])


# ------------------------------------------------------------- bars as a whole


def _silent(measure: ET.Element) -> bool:
    notes = measure.findall("note")
    return all(n.find("rest") is not None for n in notes)


def _stated_rest(measure: ET.Element) -> int | None:
    """How many bars the multi-bar rest that begins at a bar is."""
    out = None
    for attributes in measure.findall("attributes"):
        for style in attributes.findall("measure-style"):
            for node in style.findall("multiple-rest"):
                count = edits._int(node.text)
                if count and count > 1:
                    out = count
    return out


def rests_joined(part: ET.Element) -> list[tuple[int, int]]:
    """The multi-bar rests of a part as (first bar, how many)."""
    made = [(k, _stated_rest(measure)) for k, measure in enumerate(part.findall("measure"))
            if measure.find("attributes") is not None]
    return [(k, count) for k, count in made if count]


def _join(part: ET.Element, index: int, count: int) -> None:
    """Say that the bars from one on are a rest of so many bars; 1: that they
    are not."""
    measures = part.findall("measure")
    for attributes in measures[index].findall("attributes"):
        for style in attributes.findall("measure-style"):
            if style.find("multiple-rest") is not None:
                attributes.remove(style)
        if not len(attributes):
            measures[index].remove(attributes)
    for measure in measures[index:index + max(count, 1)]:
        for note in measure.findall("note"):
            note.attrib.pop("print-object", None)
    if count > 1:
        attributes = edits._attributes(measures[index])
        ET.SubElement(ET.SubElement(attributes, "measure-style"), "multiple-rest").text = str(count)
        edits._sort_attributes(attributes)


# Where a printed part begins a rest of many bars again, though every bar is
# empty (owner, 2026-12-11: "a 30 bar part of a piece gets turned into a
# single 30 bar multi-bar rest, even though it's filled with double lines, even
# time signature changes").  Lines and pages are not among them: a rest that
# crosses one is laid out on one line (`breaks.off_rests`).
_DIVIDING = {"light-light", "light-heavy", "heavy-light", "heavy-heavy", "heavy"}
_REST_ENDS_AT = {"rehearsal", "segno", "coda", "words", "metronome"}
_JUMP_AFTER = ("fine", "dacapo", "dalsegno", "tocoda")


def _stated_after_notes(measure: ET.Element) -> bool:
    """A change of time, key or clef written after the bar's notes: it is for
    the bar after (a clef at the end of a line)."""
    children = list(measure)
    last_note = max((i for i, c in enumerate(children) if c.tag == "note"), default=-1)
    changes = [i for i, c in enumerate(children)
               if c.tag == "attributes" and any(c.find(t) is not None for t in ("time", "key", "clef"))]
    return bool(changes) and last_note >= 0 and min(changes) > last_note


def rest_breaks(part: ET.Element, start: int, last: int) -> set[int]:
    """The bars from `start + 1` to `last` at which a rest of many bars begins
    again: a change of time, key or clef; after a double, final or heavy
    barline, a repeat or the end of an ending; at a repeat or an ending begun;
    at a rehearsal mark, segno, coda, tempo or words; after Fine, D.C., D.S.
    or To Coda."""
    measures, shapes = part.findall("measure"), edits.frames(part)
    frame = lambda k: (shapes[k].time, shapes[k].keys, shapes[k].clefs)
    out: set[int] = set()
    for k in range(start + 1, last + 1):
        if frame(k - 1) != frame(k):
            out.add(k + 1 if _stated_after_notes(measures[k]) else k)
        if k - 2 >= start and frame(k - 2) != frame(k - 1) and _stated_after_notes(measures[k - 1]):
            out.add(k)
        for line in measures[k - 1].findall("barline"):
            if line.get("location", "right") == "right" and (
                    (line.findtext("bar-style") or "").strip() in _DIVIDING or line.find("repeat") is not None
                    or any(e.get("type") in ("stop", "discontinue") for e in line.findall("ending"))):
                out.add(k)
        for line in measures[k].findall("barline"):
            if line.get("location") == "left" and (
                    line.find("repeat") is not None or line.find("ending") is not None
                    or (line.findtext("bar-style") or "").strip() in _DIVIDING):
                out.add(k)
        for direction in measures[k].findall("direction"):
            sound = direction.find("sound")
            if sound is not None and any(sound.get(a) for a in _JUMP_AFTER):
                continue
            said = {c.tag for kind in direction.findall("direction-type") for c in kind}
            if said & _REST_ENDS_AT or (sound is not None and sound.get("tempo")):
                out.add(k)
        for direction in measures[k - 1].findall("direction"):
            sound = direction.find("sound")
            if sound is not None and any(sound.get(a) for a in _JUMP_AFTER):
                out.add(k)
    return {k for k in out if start < k <= last}


def snapshot_rests(tree: ET.ElementTree) -> list[tuple[ET.Element, list[ET.Element]]]:
    out = []
    for part in edits._parts(tree):
        measures = part.findall("measure")
        out += [(part, measures[k:k + count]) for k, count in rests_joined(part)]
    return out


def kept_rests(before: list[tuple[ET.Element, list[ET.Element]]]) -> None:
    """Every multi-bar rest of a file before an edit, made to say what is so
    after it: a bar of it that is gone is not counted, one put in among them
    is, and it ends before a bar that now has music."""
    places: dict[int, tuple[list, dict]] = {}
    for part, bars in before:
        if id(part) not in places:
            found = part.findall("measure")
            places[id(part)] = found, {id(m): k for k, m in enumerate(found)}
        measures, where = places[id(part)]
        left = [where[id(m)] for m in bars if id(m) in where]
        if not left:
            continue
        span = range(left[0], left[-1] + 1)
        if len(span) == len(bars) and _stated_rest(measures[span.start]) == len(span) and \
                all(_silent(measures[k]) for k in span):
            continue
        stated = {k for k, _ in rests_joined(part)}
        for k in span:
            if k in stated:
                _join(part, k, 1)
        cuts = rest_breaks(part, span.start, span.stop - 1)
        run: list[int] = []
        for k in [*span, None]:
            if k is None or not _silent(measures[k]) or k in cuts:
                if len(run) > 1:
                    _join(part, run[0], len(run))
                run = []
            if k is not None and _silent(measures[k]):
                run.append(k)


def _op_multi_rest(tree, op) -> Done:
    """Bars of rest written as one sign.

    With `count`, the rest at a bar is made that many bars long: bars are put
    in after it or taken out of it.  With `to_measure`, bars that are there
    and empty are joined.  With `on` false a rest is its bars again.  With
    `open`, some bars of it are, to write in: a rest before them and a rest
    after them stay."""
    index = op.get("measure")
    parts = edits._even(tree, index)
    lead = parts[0]
    had = next(((k, n) for k, n in rests_joined(lead) if k <= index < k + n), (index, 1))
    name = edits._bar_name(lead.findall("measure")[had[0]], had[0])
    first = lead.get("id")
    if not op.get("on", True):
        if had[1] < 2:
            raise Refused("There is no multi-bar rest there.")
        for part in parts:
            _join(part, had[0], 1)
        return Done(f"the rest of {had[1]} bars at {name} written as single bars", [(p.get("id"), had[0]) for p in parts],
                    [(first, had[0], 0)])
    if "open" in op:
        many, (start, count) = op["open"], had
        if count < 2:
            raise Refused("There is no multi-bar rest there.")
        if not isinstance(many, int) or not 1 <= many <= start + count - index:
            raise Refused("The rest has not that many bars from there.")
        for part in parts:
            _join(part, start, 1)
            if index - start > 1:
                _join(part, start, index - start)
            after = index + many
            if start + count - after > 1:
                _join(part, after, start + count - after)
        bars = edits._bar_name(lead.findall("measure")[index], index)
        return Done(f"the rest of {count} bars opened at {bars}", [(p.get("id"), start) for p in parts], [(first, index, 0)])
    if "to_measure" in op:
        edits._even(tree, op["to_measure"])
        start, last = sorted((index, op["to_measure"]))
        for k, n in rests_joined(lead):
            if k <= last and start < k + n:
                start, last = min(start, k), max(last, k + n - 1)
        count = last - start + 1
        if count < 2:
            raise Refused("Select the bars that are to be one rest.")
        for part in parts:
            if not all(_silent(m) for m in part.findall("measure")[start:last + 1]):
                raise Refused("Only bars in which nothing is played can be one rest.")
        # Split as a printed part is, at what any of the parts shows.
        cuts = sorted({start, last + 1, *(k for part in parts for k in rest_breaks(part, start, last))})
        spans = [(a, b - a) for a, b in zip(cuts, cuts[1:])]
        for part in parts:
            for k in range(start, last + 1):
                _join(part, k, 1)
            for at, many in spans:
                _join(part, at, many)
        if len(spans) > 1:
            many = [str(n) for _, n in spans]
            return Done(f"rests of {', '.join(many[:-1])} and {many[-1]} bars from {name}",
                        [(p.get("id"), start) for p in parts], [(first, start, 0)])
    else:
        count, start = op.get("count"), had[0]
        if not isinstance(count, int) or not 1 <= count <= 999:
            raise Refused("A rest is from 1 to 999 bars long.")
        for part in parts:
            if not all(_silent(m) for m in part.findall("measure")[start:start + max(had[1], 1)]):
                raise Refused("Something is played in that bar. Empty it first.")
            _join(part, start, 1)
        for _ in range(had[1], count):
            edits._op_insert_bar(tree, {"measure": start + had[1] - 1, "where": "after"})
        for _ in range(count, had[1]):
            edits._op_delete_bar(tree, {"measure": start + count})
        for part in parts:
            _join(part, start, count)
    return Done(f"a rest of {edits._count(count, 'bar')} at {name}", [(p.get("id"), start) for p in parts],
                [(first, start, 0)])


def _op_pickup(tree, op) -> Done:
    """Make the first bar of the piece (or of a movement) a pickup of a given
    length, or a whole bar again.  What is taken off has to be rest."""
    index = op.get("measure", 0)
    parts = edits._even(tree, index)
    lead = parts[0]
    length = op.get("length")
    whole = edits.frames(lead)[index].expected
    if whole is None:
        raise Refused("The bar has no time signature, so nothing is shorter than it.")
    wanted = passages._fraction(length, "length") if length else whole
    if not 0 < wanted <= whole:
        raise Refused("A pickup is shorter than a bar.")
    measure = lead.findall("measure")[index]
    was = measure.get("implicit") == "yes"
    name = edits._bar_name(measure, index)
    for part in parts:
        frame = edits.frames(part)[index]
        into = part.findall("measure")[index]
        bar = streams.read(into, frame)
        for key, slots in list(bar.voices.items()):
            end = max((s.end for s in slots), default=ZERO)
            silent = all(s.rest for s in slots)
            if silent:
                slots = streams.rests(ZERO, wanted, key, frame) if wanted < whole else [
                    streams.whole_rest(key, whole, frame)]
            elif wanted < end:
                # what a pickup loses is at its beginning: the music is before the barline
                kept, gone = streams.take(slots, ZERO, end - wanted, key, frame)
                if any(not s.rest for s in gone):
                    raise Refused("There is more music in the bar than that. Take it out first.")
                slots = [s for s in kept if s.length]
                for slot in slots:
                    slot.at -= end - wanted
            elif wanted > end:
                for slot in slots:
                    slot.at += wanted - end
                slots = [*streams.rests(ZERO, wanted - end, key, frame), *slots]
            bar.voices[key] = slots
        if wanted < whole:
            into.set("implicit", "yes")
        else:
            into.attrib.pop("implicit", None)
        streams.write(part, bar)
        passages._finish(part, index)
        if was != (wanted < whole):
            # A pickup is not counted: the bar after it is bar 1.
            by = -1 if wanted < whole else 1
            last = None
            for node in part.findall("measure")[index:]:
                value = edits._number(node)
                if value is None or (last is not None and value != last + 1):
                    break
                last = value
                node.set("number", str(value + by))
    return Done(f"{name} made a pickup of {wanted} quarters" if wanted < whole else f"{name} made a whole bar",
                [(p.get("id"), index) for p in parts], [])


# ------------------------------------------------------------- what a bar has


def _listed(part: ET.Element, index: int, frame: "edits.Frame | None" = None
            ) -> list[tuple[ET.Element, Fraction]]:
    """The signs beside the staff of a bar that begin in it, in file order:
    their places in this list are how an edit names them."""
    measure = part.findall("measure")[index]
    if measure.find("direction") is None and measure.find("harmony") is None:
        return []
    bar = streams.read(measure, frame or edits.frames(part)[index])
    times = {id(h.element): h.at for h in bar.hung}
    return [(e, times.get(id(e), ZERO)) for e in measure if e.tag in ("direction", "harmony")
            and (e.tag == "harmony" or (texts.kind_of(e) is None and not edits._movement_mark(e)
                                        and not passages._ends(e) and e.find("direction-type/dashes") is None))]


def kind_of(element: ET.Element) -> tuple[str, str]:
    """What a sign is, and what it says."""
    if element.tag == "harmony":
        return "chord", chord_text(element)
    dynamics = element.find("direction-type/dynamics")
    if dynamics is not None:
        said = "".join((d.text or "") if d.tag == "other-dynamics" else d.tag for d in dynamics)
        words = " ".join((w.text or "").strip() for w in element.iter("words"))
        return "dynamic", f"{said} {words}".strip()
    for tag in ("wedge", "octave-shift", "pedal"):
        node = element.find(f"direction-type/{tag}")
        if node is None:
            continue
        for name, (kind, attrs, _, _) in _LINES.items():
            if kind == tag and attrs["type"] == node.get("type") and attrs.get("size") == (
                    node.get("size", "8") if tag == "octave-shift" else None):
                return name, name
        return tag, tag
    for tag in ("segno", "coda"):
        if element.find(f"direction-type/{tag}") is not None:
            return tag, tag
    words = " ".join((w.text or "").strip() for w in element.iter("words"))
    return ("words", words) if words else ("other", "sign")


def of_bar(part: ET.Element, index: int, frame: "edits.Frame | None" = None) -> list[dict]:
    """A bar's signs for a screen.  `frame` is what the bar is read under,
    where the caller has it: a whole page of bars asks once, not once each."""
    out = []
    for i, (element, at) in enumerate(_listed(part, index, frame)):
        kind, text = kind_of(element)
        out.append({"i": i, "kind": kind, "text": text, "at": str(at),
                    "placement": element.get("placement", "above" if kind == "chord" else "below"),
                    "staff": edits._int(element.findtext("staff"), 1) or 1})
    return out


def _remove_sign(tree, part: ET.Element, index: int, which: int) -> str:
    listed = _listed(part, index)
    if not isinstance(which, int) or not 0 <= which < len(listed):
        raise Refused("The bar has no such sign.")
    element, at = listed[which]
    kind, text = kind_of(element)
    measure = part.findall("measure")[index]
    if kind in _LINES and _LINES[kind][0] == "octave-shift":
        staff = edits._int(element.findtext("staff"), 1) or 1
        end = _end_of(part, index, element)
        if end is not None:
            size = _OCTAVES.get(_LINES[kind][1]["size"], 1) * (-1 if _LINES[kind][1]["type"] == "down" else 1)
            _sound(part, index, at, *end, staff, size)
    measure.remove(element)
    passages.unhook(part, [element], index)
    return text


def _end_of(part, index: int, element: ET.Element) -> tuple[int, Fraction] | None:
    tag, number, _, _ = next(passages._spans(element))
    seen = False
    for k, at, other in passages._timed(part, index, index + 200):
        if other is element:
            seen = True
            continue
        if seen and any((t, m, b) == (tag, number, False) for t, m, b, _ in passages._spans(other)):
            return k, at
    return None


def _op_sign(tree, op) -> Done:
    """A sign that is there, named by its place among the bar's (`of_bar`):
    taken out (`remove`) or put on the other side of the staff (`placement`)."""
    part = edits._part(tree, op.get("part"))
    index = op.get("measure")
    measure = edits._measure(part, index)
    name = edits._bar_name(measure, index)
    if op.get("remove"):
        text = _remove_sign(tree, part, index, op.get("index"))
        return Done(f"{text} taken out of {name}", [(part.get("id"), index)], [])
    listed = _listed(part, index)
    which = op.get("index")
    if not isinstance(which, int) or not 0 <= which < len(listed):
        raise Refused("The bar has no such sign.")
    listed[which][0].set("placement", _side(op, "below"))
    return Done(f"{kind_of(listed[which][0])[1]} put {op.get('placement')} the staff in {name}",
                [(part.get("id"), index)], [])


def barlines_of(measure: ET.Element) -> dict:
    out = {"right": "normal", "repeat_start": False, "repeat_end": 0, "ending": ""}
    for line in measure.findall("barline"):
        side, repeat, style = line.get("location", "right"), line.find("repeat"), (line.findtext("bar-style") or "").strip()
        if side == "right":
            if repeat is not None:
                out["repeat_end"] = edits._int(repeat.get("times"), 2) or 2
            else:
                out["right"] = next((k for k, v in _BARLINES.items() if v == style and v), "normal")
        elif side == "left" and repeat is not None:
            out["repeat_start"] = True
        for ending in line.findall("ending"):
            out["ending"] = ending.get("number", "")
    return out


def on_note(group: list[ET.Element]) -> dict:
    """What a chord carries besides its notes, for the screen."""
    if all(n.find("notations") is None and n.find("lyric") is None for n in group):
        return {"marks": [], "slur_start": False, "slur_stop": False, "gliss": False, "sticking": "", "lyrics": {}}
    spans = [(t, b) for n in group for t, _, b, _ in passages._spans(n)]
    finger = next((f.text for n in group for f in n.findall("notations/technical/fingering")), None)
    return {"marks": marks_of(group), "slur_start": ("slur", True) in spans, "slur_stop": ("slur", False) in spans,
            "gliss": ("glissando", True) in spans or ("slide", True) in spans,
            "sticking": (finger or "").strip(),
            "lyrics": {x.get("number") or "1": (x.findtext("text") or "") + (
                "-" if x.findtext("syllabic") in ("begin", "middle") else "")
                for n in group for x in n.findall("lyric")}}


def _signed(measures: list[ET.Element]) -> tuple[set[int], list[tuple[int, int, int]]]:
    """The bars under a sign that repeats the one bar before, and each sign
    that repeats more bars than one: (first bar, the bar after its last, how
    many bars it repeats)."""
    under, longer, many, since = set(), [], 0, 0
    for k, measure in enumerate(measures + [None]):
        signs = [] if measure is None else list(measure.iterfind("attributes/measure-style/measure-repeat"))
        if (measure is None or signs) and many > 1:
            longer.append((since, k, many))
        for sign in signs:
            if sign.get("type") == "start":
                many = edits._int((sign.text or "").strip(), 0) or edits._int(sign.get("slashes"), 1) or 1
                since = k
            else:
                many = 0
        if many == 1 and measure is not None:
            under.add(k)
    return under, longer


def _sign_bars(measures: list[ET.Element], under: set[int], longer: list[tuple[int, int, int]] = ()) -> None:
    """Write the signs again: one-bar signs for exactly the bars `under`, and
    each sign of `longer` (first bar, the bar after its last, bars it
    repeats).  A run is opened on its first bar and closed on the bar after
    its last, as a reader of MusicXML wants (`repeat_signs.mark`: a start with
    no stop drew the sign to the end of the piece); a stop goes before a start
    in the same bar."""
    for measure in measures:
        for attributes in measure.findall("attributes"):
            for style in attributes.findall("measure-style"):
                for sign in style.findall("measure-repeat"):
                    style.remove(sign)
                if not len(style):
                    attributes.remove(style)
            if not len(attributes):
                measure.remove(attributes)
    runs = list(longer)
    for k in sorted(under):
        if k - 1 not in under:
            after = k + 1
            while after in under:
                after += 1
            runs.append((k, after, 1))
    starts = {first: many for first, _, many in runs}
    stops = {after for _, after, _ in runs if after < len(measures)}
    for k, measure in enumerate(measures):
        if k in stops:
            ET.SubElement(ET.SubElement(_attributes(measure), "measure-style"), "measure-repeat", type="stop")
        if k in starts:
            sign = ET.SubElement(ET.SubElement(_attributes(measure), "measure-style"), "measure-repeat",
                                 type="start")
            sign.text = str(starts[k])


def _attributes(measure: ET.Element) -> ET.Element:
    found = measure.find("attributes")
    if found is None:
        found = ET.Element("attributes")
        measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, found)
    return found


def _op_simile(tree, op) -> Done:
    """A sign that says "play the bar before again", on the bars from
    `measure` to `to_measure` (`on`), or taken off them; with `many` (two or
    more), one sign over those bars that says "play the `many` bars before
    again", the bars being a whole number of times `many`.  The bars are
    written out as the bars they repeat as well, the way the reading writes
    one (`repeat_signs._copy_bar`), so a program that does not know the sign
    still plays it; playback takes the bars before either way.  A part of one
    staff only, as the reading marks them: the sign is the whole measure's.
    A sign is not put over bars another sign already stands over."""
    from . import repeat_signs, sounding

    part = edits._part(tree, op.get("part"))
    index = op.get("measure")
    measures = part.findall("measure")
    edits._measure(part, index)
    last = op.get("to_measure", index)
    edits._measure(part, last)
    first, last = sorted((index, last))
    many = op.get("many", 1)
    if not isinstance(many, int) or many < 1:
        raise Refused("A sign repeats one bar or more.")
    if any(edits.frames(part)[k].staves != 1 for k in range(first, last + 1)):
        raise Refused("A bar is repeated with a sign only in a part of one staff.")
    under, longer = _signed(measures)
    # The bar each bar under a sign plays: such a bar is often held empty (the
    # reading writes one so), so a copy is made from the bar it plays.
    played = sounding.copied(measures)
    wanted = set(range(first, last + 1))
    touching = [run for run in longer if wanted & set(range(run[0], run[1]))]
    covered = under | {k for a, b, _ in longer for k in range(a, b)}
    if many == 1:
        on = op.get("on", not all(k in under for k in wanted))
    else:
        on = op.get("on", not any(run[:2] == (first, last + 1) and run[2] == many for run in touching))
    name, where = part.get("id"), edits._bar_name(measures[first], first) + (
        f" to {edits._bar_name(measures[last], last)}" if last > first else "")
    if on:
        if first < many:
            raise Refused("The first bar has no bar before it to repeat." if many == 1 else
                          f"There are not {many} bars before these to repeat.")
        if many > 1 and (last + 1 - first) % many:
            raise Refused(f"A sign that repeats {many} bars stands over {many} bars, or {2 * many}, ...")
        if wanted & covered:
            raise Refused("Another repeat sign already stands over these bars; take it off first.")
        if any(k <= at < k + n for k, n in rests_joined(part) if n > 1 for at in range(first - many, last + 1)):
            raise Refused("A multi-bar rest is not repeated with a sign.")
        for k in range(first, last + 1):
            source = first - many + (k - first) % many
            repeat_signs._copy_bar(measures[k], measures[played.get(source, source)])
        if many == 1:
            under |= wanted
        else:
            longer.append((first, last + 1, many))
    else:
        if not (under & wanted) and not touching:
            raise Refused("There is no repeat sign there.")
        for k in sorted((under & wanted) | {k for a, b, _ in touching for k in range(a, b)}):
            if k in played:
                repeat_signs._copy_bar(measures[k], measures[played[k]])
        under -= wanted
        longer = [run for run in longer if run not in touching]
    _sign_bars(measures, under, longer)
    ends = [run[1] for run in touching] + [last + 2]
    changed = [(name, k) for k in range(min([first] + [run[0] for run in touching]),
                                         min(max(ends), len(measures)))]
    if not on:
        said = "written out, the sign taken off"
    elif many == 1:
        said = "played as the bar before, with the sign"
    else:
        said = f"played as the {many} bars before, with the sign"
    return Done(f"{where} {said}", changed, [])


edits._APPLY.update({
    "simile": _op_simile,
    "mark": _op_mark, "sticking": _op_sticking, "lyric": _op_lyric, "dynamic": _op_dynamic, "line": _op_line,
    "slur": _op_slur, "trill-line": _op_trill_line, "grace": _op_grace, "chord-symbol": _op_chord_symbol,
    "barline": _op_barline, "ending": _op_ending, "jump": _op_jump, "multi-rest": _op_multi_rest,
    "pickup": _op_pickup, "sign": _op_sign})
