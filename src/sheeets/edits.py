"""A person's edits to a reading, applied to the file.

`decisions.py` is one choice a doubt offers; this is the rest of what a person
can do to a bar once they have looked at it beside the scan: change, add and
remove notes and rests, their lengths, heads, ties, tuplets, rolls and
fermatas, put a bar in, take one out, state a time signature, clef or key at a
bar, and write, change, move and take out the words beside the staff and the
rehearsal marks (`texts`).

The rules it keeps:

*   **Nothing here runs unless a person asked for it.**  An edit is a list of
    operations (plain dicts, `OPS` names them) replayed in order over the
    version being edited; the same list is the undo history in the editor and
    the record kept with the new version (`record`).
*   **A bar that no longer adds up is allowed and said, never repaired.**
    `bar_state` measures every bar against the time signature in force; an
    edit that leaves one short or long is flagged in what comes back and the
    file is left exactly as the person made it.
*   **What follows from the edit and is not music is done, and said**: the
    divisions restated so a new length is a whole number (exact, as
    `recognize.movements._rescale` is), the beams of a voice whose rhythm
    changed drawn again by the beat, bar numbers after a bar put in or taken
    out moved by one, a whole-bar rest's written length following a new time
    signature.  None of those changes which notes are played.
*   An operation that cannot be done raises `Refused` with a sentence to
    show, and the tree is to be thrown away: operations are applied to a copy.

Pure functions over trees, like `decisions` and `reconcile`; the server
decides when to call.  A note is named by (part id, index of its `<measure>`,
index among that measure's `<note>` elements) in the file as it stands when
the operation runs.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import front_matter, instruments, many_bars, page_spans, papers, staff_text, texts


class Refused(Exception):
    """The edit cannot be applied; the message is a sentence to show."""


STEPS = "CDEFGAB"
# Written note values, in quarter notes.
TYPES = {"breve": Fraction(8), "whole": Fraction(4), "half": Fraction(2), "quarter": Fraction(1),
         "eighth": Fraction(1, 2), "16th": Fraction(1, 4), "32nd": Fraction(1, 8),
         "64th": Fraction(1, 16)}
_FLAGS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4}
# The notehead shapes MusicXML names that the editor offers.
HEADS = ("normal", "x", "circle-x", "cross", "triangle", "inverted triangle", "diamond",
         "slash", "square", "circled", "none")
ACCIDENTALS = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}
_NORMAL = {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 4, 9: 8}
# The order MusicXML wants a note's children in; a file out of order is one
# some programs refuse to open.
_ORDER = ("grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie",
          "instrument", "footnote", "level", "voice", "type", "dot", "accidental",
          "time-modification", "stem", "notehead", "notehead-text", "staff", "beam",
          "notations", "lyric", "play", "listen")
# Marks kept on the tree while a list of edits is replayed, taken off before
# the file is written: where each bar was in the version edited, and which
# bars an edit touched.
WAS, EDITED = "sheeets-was", "sheeets-edited"
# A bar a take played on a keyboard was unsure how to write (`record.py`).
UNSURE = "sheeets-unsure"
# On the whole file: an edit went into one printed part of several, so its
# bars and the others' have moved apart (`origins`).
APART = "sheeets-apart"
# What `EDITED` says of a bar that may be wider or narrower than it was, and
# the edits that leave every bar as wide as it is.
WIDER = "wider"
_AS_WIDE = {"pitch", "move", "head", "tie", "tremolo", "fermata", "text", "front", "mark", "sticking",
            "dynamic", "line", "slur", "trill-line", "chord-symbol", "jump", "sign", "bracket"}
BAR_OPS = {"insert-bar", "delete-bar", "duplicate-bar"}


# ------------------------------------------------------------------ helpers


def _int(text, default=None):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


def _parts(tree: ET.ElementTree) -> list[ET.Element]:
    return tree.getroot().findall("part")


def _part(tree: ET.ElementTree, part_id) -> ET.Element:
    found = next((p for p in _parts(tree) if p.get("id") == part_id), None)
    if found is None:
        raise Refused("The reading has no such part.")
    return found


def _measure(part: ET.Element, index) -> ET.Element:
    measures = part.findall("measure")
    if not isinstance(index, int) or not 0 <= index < len(measures):
        raise Refused("The reading has no such bar.")
    return measures[index]


def _place(note: ET.Element, child: ET.Element) -> ET.Element:
    """Put `child` into a note where MusicXML's order wants it."""
    rank = _ORDER.index(child.tag) if child.tag in _ORDER else len(_ORDER)
    at = 0
    for k, have in enumerate(note):
        if (_ORDER.index(have.tag) if have.tag in _ORDER else len(_ORDER)) <= rank:
            at = k + 1
    note.insert(at, child)
    return child


def _set(note: ET.Element, tag: str, text: str | None = None) -> ET.Element:
    node = note.find(tag)
    if node is None:
        node = _place(note, ET.Element(tag))
    if text is not None:
        node.text = text
    return node


def _drop(note: ET.Element, *tags: str) -> None:
    for tag in tags:
        for child in note.findall(tag):
            note.remove(child)


def _is_rest(note: ET.Element) -> bool:
    return note.find("rest") is not None


def _is_chord(note: ET.Element) -> bool:
    return note.find("chord") is not None


def _is_grace(note: ET.Element) -> bool:
    return note.find("grace") is not None


def _whole_bar(note: ET.Element) -> bool:
    rest = note.find("rest")
    return rest is not None and (rest.get("measure") == "yes" or note.find("type") is None)


def _voice(note: ET.Element) -> tuple[str, int]:
    return (note.findtext("voice") or "1").strip(), _int(note.findtext("staff"), 1) or 1


def _group(notes: list[ET.Element], index: int) -> list[int]:
    """The indices of the chord a note belongs to, its first note first."""
    first = index
    while first > 0 and _is_chord(notes[first]):
        first -= 1
    last = first
    while last + 1 < len(notes) and _is_chord(notes[last + 1]):
        last += 1
    return list(range(first, last + 1))


def _spelled(note: ET.Element) -> str:
    """A note's pitch as printed ("C#4", "x:G5", "rest"), as `notes._pitch` spells it."""
    if _is_rest(note):
        return "rest"
    pitch = note.find("pitch")
    if pitch is not None:
        alter = _int(pitch.findtext("alter"), 0) or 0
        sign = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}.get(alter, str(alter))
        return f"{pitch.findtext('step') or '?'}{sign}{pitch.findtext('octave') or '?'}"
    un = note.find("unpitched")
    if un is not None:
        return f"x:{un.findtext('display-step') or '?'}{un.findtext('display-octave') or '?'}"
    return "?"


def _position(note: ET.Element) -> int | None:
    """Where a note sits, as steps above C0; None for a rest."""
    for tag, step, octave in (("pitch", "step", "octave"),
                              ("unpitched", "display-step", "display-octave")):
        node = note.find(tag)
        if node is not None:
            name, height = (node.findtext(step) or "").strip(), _int(node.findtext(octave))
            if name in STEPS and height is not None:
                return height * 7 + STEPS.index(name)
    return None


def _set_position(note: ET.Element, position: int, keep_alter: bool = False) -> None:
    step, octave = STEPS[position % 7], str(position // 7)
    pitch = note.find("pitch")
    if pitch is not None:
        _child(pitch, "step", ("step", "alter", "octave")).text = step
        _child(pitch, "octave", ("step", "alter", "octave")).text = octave
        if not keep_alter:
            for node in pitch.findall("alter"):
                pitch.remove(node)
            _drop(note, "accidental")
        return
    un = note.find("unpitched")
    if un is not None:
        _child(un, "display-step", ("display-step", "display-octave")).text = step
        _child(un, "display-octave", ("display-step", "display-octave")).text = octave


def _child(parent: ET.Element, tag: str, order: tuple[str, ...]) -> ET.Element:
    node = parent.find(tag)
    if node is None:
        node = ET.Element(tag)
        at = sum(1 for have in parent if have.tag in order and order.index(have.tag) < order.index(tag))
        parent.insert(at, node)
    return node


def top_line(clef: tuple[str, int, int] | None) -> int:
    """The staff position (steps above C0) of a five-line staff's top line
    under a clef (sign, line, octave change).  A percussion clef is read as
    a treble clef, which is how its notes' display positions are written."""
    sign, line, shift = clef or ("G", 2, 0)
    on_line = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7 + 0}.get(sign)
    if on_line is None:
        on_line, line, shift = 4 * 7 + 4, 2, 0
    return on_line + 2 * (5 - (line or 2)) + 7 * (shift or 0)


def _key_alters(fifths: int) -> dict[str, int]:
    sharps, flats = "FCGDAEB", "BEADGCF"
    out = {step: 0 for step in STEPS}
    for step in sharps[:max(0, fifths)]:
        out[step] = 1
    for step in flats[:max(0, -fifths)]:
        out[step] = -1
    return out


# ------------------------------------------------- what is in force at a bar


@dataclass
class Frame:
    """What a bar is read under, at its end: a statement inside the bar counts
    for the bar, which is right for one at its head and near enough for the
    rare one in its middle."""
    divisions: int = 1
    time: tuple[int, int] | None = None
    keys: dict[int, int] = field(default_factory=dict)
    clefs: dict[int, tuple[str, int, int]] = field(default_factory=dict)
    staves: int = 1
    lines: dict[int, int] = field(default_factory=dict)

    @property
    def expected(self) -> Fraction | None:
        return Fraction(self.time[0] * 4, self.time[1]) if self.time else None


def frames(part: ET.Element) -> list[Frame]:
    # A bar that states nothing shares the frame of the bar before: nothing
    # changes a frame once it is made, and a press on the 1,313-bar stress
    # part counts the frames nine times (4.7 ms each in Pyodide, 2.4 sharing,
    # 2026-12-11).  So only the bars that state something are gone through
    # here (2026-12-22).
    out: list[Frame] = []
    measures = part.findall("measure")
    says = [(k, measure.findall("attributes")) for k, measure in enumerate(measures)
            if measure.find("attributes") is not None]
    now = Frame()
    for _k, stated in says:
        for attributes in stated:
            for node in attributes.iter("staves"):
                now.staves = max(now.staves, _int(node.text, 1) or 1)
    if measures and (not says or says[0][0]):
        says.insert(0, (0, []))
    for at, (k, stated) in enumerate(says):
        now = Frame(now.divisions, now.time, dict(now.keys), dict(now.clefs), now.staves,
                    dict(now.lines))
        for attributes in stated:
            value = _int(attributes.findtext("divisions"))
            if value and value > 0:
                now.divisions = value
            time = attributes.find("time")
            if time is not None:
                beats, kind = _int(time.findtext("beats")), _int(time.findtext("beat-type"))
                now.time = (beats, kind) if beats and kind else None
            for key in attributes.findall("key"):
                which = _int(key.get("number"))
                for staff in ([which] if which else range(1, now.staves + 1)):
                    now.keys[staff] = _int(key.findtext("fifths"), 0) or 0
            for clef in attributes.findall("clef"):
                now.clefs[_int(clef.get("number"), 1) or 1] = (
                    (clef.findtext("sign") or "G").strip(), _int(clef.findtext("line"), 2) or 2,
                    _int(clef.findtext("clef-octave-change"), 0) or 0)
            for details in attributes.findall("staff-details"):
                count = _int(details.findtext("staff-lines"))
                if count:
                    now.lines[_int(details.get("number"), 1) or 1] = count
        out += [now] * ((says[at + 1][0] if at + 1 < len(says) else len(measures)) - k)
    return out


def _quarters(note: ET.Element) -> Fraction | None:
    """A note's length as its type, dots and tuplet spell it; None with no type."""
    kind = (note.findtext("type") or "").strip()
    if kind not in TYPES:
        return None
    length = TYPES[kind]
    dots = len(note.findall("dot"))
    length = length * (2 - Fraction(1, 2 ** dots))
    mod = note.find("time-modification")
    if mod is not None:
        actual, normal = _int(mod.findtext("actual-notes")), _int(mod.findtext("normal-notes"))
        if actual and normal:
            length = length * normal / actual
    return length


def _as_type(length: Fraction) -> tuple[str, int] | None:
    """The type and dots that write a length; None where none does."""
    for kind, value in TYPES.items():
        for dots in (0, 1, 2):
            if value * (2 - Fraction(1, 2 ** dots)) == length:
                return kind, dots
    return None


def _rescale(part: ET.Element, factor: int) -> None:
    for tag in ("duration", "offset", "divisions"):
        for node in part.iter(tag):
            value = _int(node.text)
            if value is not None:
                node.text = str(value * factor)


def _write_length(part: ET.Element, measure_index: int, note: ET.Element) -> None:
    """Set `<duration>` to what the note's type, dots and tuplet spell,
    restating the part in finer divisions first where that is not whole."""
    if _is_grace(note):
        _drop(note, "duration")
        return
    length = _quarters(note)
    if length is None:
        return
    divisions = frames(part)[measure_index].divisions
    need = (length * divisions).denominator
    if need != 1:
        _rescale(part, need)
        divisions *= need
        if part.find(".//divisions") is None:
            first = part.find("measure")
            attributes = ET.Element("attributes")
            ET.SubElement(attributes, "divisions").text = str(divisions)
            first.insert(0, attributes)
    _set(note, "duration", str(int(length * divisions)))


# ----------------------------------------------------------- does a bar add up


def bar_state(measure: ET.Element, frame: Frame) -> dict:
    """How long a bar's music is against its time signature, voice by voice.

    `adds_up` is false where the bar's music stops short of the time signature
    or any voice runs past it.  A bar holding only whole-bar rests adds up,
    and so does one with no time signature in force: there is nothing to hold
    it against.  A voice that stops short beside one that fills the bar is how
    engines write a second voice and is not flagged, only reported.
    """
    expected = frame.expected
    cursor = Fraction(0)
    reach = Fraction(0)
    ends: dict[str, Fraction] = {}
    only_bar_rests = True
    any_note = False
    for element in measure:
        if element.tag == "note":
            any_note = True
            if _is_grace(element) or _is_chord(element):
                only_bar_rests = False
                continue
            length = Fraction(_int(element.findtext("duration"), 0) or 0, frame.divisions)
            if _whole_bar(element):
                length = expected if expected is not None else length
            else:
                only_bar_rests = False
            cursor += length
            voice = (element.findtext("voice") or "1").strip()
            ends[voice] = max(ends.get(voice, Fraction(0)), cursor)
            reach = max(reach, cursor)
        elif element.tag == "backup":
            cursor = max(Fraction(0), cursor - Fraction(_int(element.findtext("duration"), 0) or 0,
                                                        frame.divisions))
        elif element.tag == "forward":
            cursor += Fraction(_int(element.findtext("duration"), 0) or 0, frame.divisions)
            reach = max(reach, cursor)
    if expected is None or (any_note and only_bar_rests):
        fine = True
    elif measure.get("implicit") == "yes":          # a pickup is as long as it is
        fine = reach <= expected
    else:
        fine = reach == expected and all(end <= expected for end in ends.values())
    return {"expected": expected, "length": reach, "adds_up": fine,
            "voices": [{"voice": v, "length": str(end)} for v, end in sorted(ends.items())]}


def flags(tree: ET.ElementTree, only_edited: bool = False) -> list[dict]:
    """Every bar that does not add up: part, measure index, printed number,
    the quarters it should hold and the quarters it does."""
    out = []
    for part in _parts(tree):
        for index, (measure, frame) in enumerate(zip(part.findall("measure"), frames(part))):
            if only_edited and measure.get(EDITED) is None:
                continue
            state = bar_state(measure, frame)
            if not state["adds_up"]:
                out.append({"part": part.get("id"), "measure": index,
                            "number": measure.get("number"),
                            "expected": str(state["expected"]), "length": str(state["length"]),
                            "edited": measure.get(EDITED) is not None})
    return out


# ------------------------------------------------------------------- beams


#
# Verovio (6.4.1) beams a MusicXML file only where `<beam>` says so: a bar
# with none is drawn with a flag on every note.  And it draws a tuplet's
# bracket, where `<tuplet>` has no `bracket`, unless the tuplet's notes are
# one beam of their own: three triplets inside a beam of six get a bracket
# each (the owner's bar 551, 2026-12-11).  So what the editor writes says
# both, and what was read keeps what it was read with.


@dataclass
class _Ev:
    """One thing a voice plays, as the beams see it: a note (the head of its
    chord) or a rest."""
    note: ET.Element
    at: Fraction
    end: Fraction
    flags: int                  # the beams a note of its value takes; 0 for a rest
    rest: bool
    tuplet: int | None          # which tuplet of the bar it is in


def _beat(frame: Frame) -> Fraction:
    if not frame.time:
        return Fraction(1)
    beats, kind = frame.time
    return Fraction(3, 2) if kind == 8 and beats % 3 == 0 and beats > 3 else Fraction(4, kind)


def _half_bar(frame: Frame) -> Fraction:
    """How far one beam may join tuplets: half a bar of four beats or more
    (two beats of 4/4), else one beat."""
    beat = _beat(frame)
    if not frame.time:
        return beat
    count = int(frame.expected / beat) if frame.expected else 1
    return beat * (count // 2) if count >= 4 and count % 2 == 0 else beat


def _rows(measure: ET.Element, frame: Frame) -> dict[tuple, list[_Ev]]:
    """Each voice of a bar in time order, its tuplets told apart by their
    `<tuplet>` start and stop (a run of time-modified notes with no marks is
    one tuplet)."""
    rows: dict[tuple, list[_Ev]] = {}
    open_: dict[tuple, int | None] = {}
    made = 0
    cursor = Fraction(0)
    head_voice = None
    for element in measure:
        if element.tag == "backup":
            cursor = max(Fraction(0), cursor - Fraction(_int(element.findtext("duration"), 0) or 0,
                                                        frame.divisions))
        elif element.tag == "forward":
            cursor += Fraction(_int(element.findtext("duration"), 0) or 0, frame.divisions)
        elif element.tag == "note" and not _is_grace(element):
            marks = [t.get("type") for t in element.iter("tuplet")]
            if _is_chord(element):
                if "stop" in marks and head_voice is not None:
                    open_[head_voice] = None
                continue
            voice = head_voice = _voice(element)
            length = Fraction(_int(element.findtext("duration"), 0) or 0, frame.divisions)
            which = None
            if element.find("time-modification") is not None:
                if open_.get(voice) is None or "start" in marks:
                    made += 1
                    open_[voice] = made
                which = open_[voice]
            else:
                open_[voice] = None
            if "stop" in marks:
                open_[voice] = None
            rest = _is_rest(element)
            rows.setdefault(voice, []).append(_Ev(
                element, cursor, cursor + length,
                0 if rest else _FLAGS.get((element.findtext("type") or "").strip(), 0), rest, which))
            cursor += length
    return rows


def _trim(run: list[_Ev]) -> list[_Ev] | None:
    """A run of a voice without the rests at its ends; None where fewer than
    two notes are left for a beam to join."""
    notes_ = [k for k, ev in enumerate(run) if not ev.rest]
    if len(notes_) < 2:
        return None
    return run[notes_[0]:notes_[-1] + 1]


def _by_beat(row: list[_Ev], frame: Frame) -> list[list[_Ev]]:
    """The beams an engraver draws: notes of an eighth or shorter that follow
    one another inside one beat, over a rest between them, and tuplets one
    after another joined by one beam within half a bar."""
    beat, half = _beat(frame), _half_bar(frame)
    runs: list[list[_Ev]] = []
    now: list[_Ev] = []

    def close():
        kept = _trim(now)
        if kept:
            runs.append(kept)
        now.clear()

    for ev in row:
        if now and (ev.at != now[-1].end or ev.at // beat != now[0].at // beat):
            close()
        if ev.rest and now and ev.note.find("type") is not None and not _whole_bar(ev.note):
            now.append(ev)                  # it may be inside a beam: kept unless last
        elif not ev.rest and ev.flags:
            now.append(ev)
        else:
            close()
    close()
    joined: list[list[_Ev]] = []
    for run in runs:
        last = joined[-1][-1] if joined else None
        if (last is not None and last.end == run[0].at and last.tuplet is not None
                and run[0].tuplet is not None and joined[-1][0].at // half == run[-1].at // half):
            joined[-1] = joined[-1] + run
        else:
            joined.append(run)
    return joined


def _tuplets_of(row: list[_Ev]) -> list[list[_Ev]]:
    found: dict[int, list[_Ev]] = {}
    for ev in row:
        if ev.tuplet is not None:
            found.setdefault(ev.tuplet, []).append(ev)
    return list(found.values())


def _astride(run: list[_Ev], members: list[_Ev]) -> list[bool] | None:
    """Which of a run's notes are in a tuplet, where the run holds part of the
    tuplet and goes on past it; None where the two nest."""
    ids = {id(ev.note) for ev in members}
    inside = [id(ev.note) in ids for ev in run]
    if all(inside) or not any(inside) or ids <= {id(ev.note) for ev in run}:
        return None
    return inside


def _nested(runs: list[list[_Ev]], row: list[_Ev]) -> list[list[_Ev]]:
    """Runs cut where they reach into a tuplet without holding it whole.

    Verovio (6.4.1) draws a beam that holds part of a tuplet and goes on past
    it as one beam over both, stems turned and the tuplet's figure moved
    (seen 2026-12-11, a note taken out of the middle of a triplet under a
    longer beam): a beam lies inside a tuplet or holds it whole."""
    pieces = [list(run) for run in runs]
    for members in _tuplets_of(row):
        cut: list[list[_Ev]] = []
        for piece in pieces:
            inside = _astride(piece, members)
            if inside is None:
                cut.append(piece)
                continue
            now: list[_Ev] = []
            for k, ev in enumerate(piece):
                if k and inside[k] != inside[k - 1]:
                    cut.append(now)
                    now = []
                now.append(ev)
            cut.append(now)
        pieces = cut
    return [kept for kept in map(_trim, pieces) if kept]


def _beamed(row: list[_Ev]) -> list[list[_Ev]]:
    """The runs a voice's `<beam number="1">` join as the file stands, with
    any rest between their notes."""
    runs: list[list[_Ev]] = []
    now: list[_Ev] = []

    def close():
        kept = _trim(now)
        if kept:
            runs.append(kept)
        now.clear()

    for ev in row:
        word = next(((b.text or "").strip() for b in ev.note.findall("beam")
                     if (b.get("number") or "1") == "1"), None)
        if ev.rest:
            if now:
                now.append(ev)
        elif word == "begin":
            close()
            now.append(ev)
        elif word == "continue" and now:
            now.append(ev)
        elif word == "end" and now:
            now.append(ev)
            close()
        else:
            close()
    close()
    return runs


def _write_beams(run: list[_Ev], frame: Frame) -> None:
    """One beam over a run: the first beam over all its notes, a further beam
    between neighbours that have it, in the same beat and tuplet and with no
    rest between them, and a hook where a note has it alone."""
    beat = _beat(frame)
    notes_ = [ev for ev in run if not ev.rest]

    def same(a: _Ev, b: _Ev, level: int) -> bool:
        first, second = (a, b) if a.at <= b.at else (b, a)
        return (b.flags >= level and first.end == second.at
                and (a.at // beat, a.tuplet) == (b.at // beat, b.tuplet))

    for k, ev in enumerate(notes_):
        before_ev = notes_[k - 1] if k else None
        after_ev = notes_[k + 1] if k + 1 < len(notes_) else None
        for level in range(1, ev.flags + 1):
            if level == 1:
                before, after = before_ev is not None, after_ev is not None
            else:
                before = before_ev is not None and same(ev, before_ev, level)
                after = after_ev is not None and same(ev, after_ev, level)
            if before or after:
                word = "continue" if before and after else "begin" if after else "end"
            else:
                # A hook points into its own beat and tuplet: forward where it
                # opens them, backward where it closes them.
                opens = before_ev is None or (before_ev.at // beat, before_ev.tuplet) != (ev.at // beat, ev.tuplet)
                follows = after_ev is not None and (after_ev.at // beat, after_ev.tuplet) == (ev.at // beat, ev.tuplet)
                word = "forward hook" if before_ev is None or (opens and follows) else "backward hook"
            beam = ET.Element("beam", {"number": str(level)})
            beam.text = word
            _place(ev.note, beam)


def _unbeam(row: list[_Ev], measure: ET.Element) -> None:
    heads = {id(ev.note) for ev in row}
    notes_ = measure.findall("note")
    for k, note in enumerate(notes_):
        if id(note) in heads:
            for i in _group(notes_, k):
                if not _is_grace(notes_[i]):
                    _drop(notes_[i], "beam")


def _tuplet_mark(measure: ET.Element, members: list[_Ev]) -> ET.Element | None:
    """The `<tuplet type="start">` of a tuplet, on its first note or chord."""
    notes_ = measure.findall("note")
    for ev in members:
        k = next((i for i, n in enumerate(notes_) if n is ev.note), None)
        for i in (_group(notes_, k) if k is not None else []):
            for mark in notes_[i].iter("tuplet"):
                if mark.get("type") == "start":
                    return mark
    return None


def _together(members: list[_Ev], runs: list[list[_Ev]]) -> bool:
    inside = {id(ev.note): r for r, run in enumerate(runs) for ev in run}
    return len({inside.get(id(ev.note)) for ev in members}) == 1 and id(members[0].note) in inside


def _brackets(measure: ET.Element, row: list[_Ev], before: list[list[_Ev]],
              after: list[list[_Ev]]) -> None:
    """A tuplet's bracket as engravers set it: none where one beam holds all
    its notes, one otherwise.  A tuplet that says already keeps what it says
    unless its beaming changed."""
    for members in _tuplets_of(row):
        mark = _tuplet_mark(measure, members)
        if mark is None:
            continue
        now = _together(members, after)
        if mark.get("bracket") is None or _together(members, before) != now:
            mark.set("bracket", "no" if now else "yes")


def rebeam(measure: ET.Element, frame: Frame) -> None:
    """Draw a bar's beams again as engravers do (`_by_beat`), and its
    tuplets' brackets with them (`_brackets`).  Presentation only: called
    on a bar a person changed, never on a reading as it was read."""
    for voice, row in _rows(measure, frame).items():
        before = _beamed(row)
        _unbeam(row, measure)
        after = _nested(_by_beat(row, frame), row)
        for run in after:
            _write_beams(run, frame)
        _brackets(measure, row, before, after)


def _looks(measure: ET.Element, frame: Frame, name: str) -> dict[int, tuple[str | None, bool | None]]:
    """By `id` of a voice's note or rest: the beam it is under ("<bar id>:<n>",
    None for none) and whether the tuplet it is in is drawn with a bracket
    (None outside a tuplet), what Verovio does where the file says nothing
    included."""
    out: dict[int, tuple[str | None, bool | None]] = {}
    made = 0
    for row in _rows(measure, frame).values():
        runs = _beamed(row)
        under = {id(ev.note): made + r for r, run in enumerate(runs) for ev in run}
        made += len(runs)
        shown: dict[int, bool | None] = {}
        for members in _tuplets_of(row):
            mark = _tuplet_mark(measure, members)
            said = mark.get("bracket") if mark is not None else None
            if mark is None:
                drawn = None
            elif said in ("yes", "no"):
                drawn = said == "yes"
            else:
                run = under.get(id(members[0].note))
                drawn = run is None or {id(ev.note) for ev in members} != {
                    id(ev.note) for ev in runs[run - (made - len(runs))]}
            for ev in members:
                shown[id(ev.note)] = drawn
        for ev in row:
            beam = under.get(id(ev.note))
            out[id(ev.note)] = (None if beam is None else f"{name}:{beam}", shown.get(id(ev.note)))
    return out


def _heads(notes: list[ET.Element], picked: list[int]) -> set[int]:
    return {id(notes[_group(notes, i)[0]]) for i in picked}


def _op_beam(tree, op) -> Done:
    """The selected notes joined by one beam (`on`), cutting them out of any
    beam they were in, or taken out of every beam (`on` false)."""
    part, index, measure, notes, picked = _targets(tree, op)
    on = bool(op.get("on", True))
    frame = frames(part)[index]
    heads = _heads(notes, picked)
    rows = {v: row for v, row in _rows(measure, frame).items()
            if any(id(ev.note) in heads for ev in row)}
    if on and len(rows) != 1:
        raise Refused("A beam joins notes of one voice. Select notes of one voice only.")
    touched = 0
    for row in rows.values():
        before = _beamed(row)
        if on:
            inside = [k for k, ev in enumerate(row) if id(ev.note) in heads]
            span = _trim(row[min(inside):max(inside) + 1])
            if span is None:
                raise Refused("A beam joins two notes or more. Select them.")
            if any(not ev.rest and not ev.flags for ev in span):
                raise Refused("Only eighth notes and shorter take a beam.")
            if any(span[k].at != span[k - 1].end for k in range(1, len(span))):
                raise Refused("A beam cannot reach over a gap in the voice.")
            if any(_astride(span, members) is not None for members in _tuplets_of(row)):
                raise Refused("A beam holds a tuplet whole or lies inside it. Select the whole tuplet.")
            first, end = span[0].at, span[-1].end
            runs = [span] + _nested([piece for run in before for piece in (
                [ev for ev in run if ev.end <= first], [ev for ev in run if ev.at >= end])], row)
            touched = sum(not ev.rest for ev in span)
        else:
            pieces: list[list[_Ev]] = []
            found = 0
            for run in before:
                piece: list[_Ev] = []
                for ev in [*run, None]:
                    if ev is None or id(ev.note) in heads:
                        pieces.append(piece)
                        piece = []
                        found += ev is not None
                    else:
                        piece.append(ev)
            if not found:
                continue
            touched += found
            runs = _nested(pieces, row)
        runs.sort(key=lambda r: r[0].at)
        _unbeam(row, measure)
        for run in runs:
            _write_beams(run, frame)
        _brackets(measure, row, before, runs)
    if not on and not touched:
        raise Refused("None of the selected notes is under a beam.")
    said = (f"{_count(touched, 'note')} joined by one beam in {_bar_name(measure, index)}" if on
            else f"{_count(touched, 'note')} in {_bar_name(measure, index)} taken out of the beam")
    return Done(said, [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_bracket(tree, op) -> Done:
    """The bracket of every tuplet a selected note is in drawn (`on`) or
    not: the number alone."""
    part, index, measure, notes, picked = _targets(tree, op)
    on = bool(op.get("on", True))
    heads = _heads(notes, picked)
    done = 0
    for row in _rows(measure, frames(part)[index]).values():
        for members in _tuplets_of(row):
            if not any(id(ev.note) in heads for ev in members):
                continue
            mark = _tuplet_mark(measure, members)
            if mark is not None:
                mark.set("bracket", "yes" if on else "no")
                done += 1
    if not done:
        raise Refused("None of the selected notes is in a tuplet.")
    said = f"{_count(done, 'tuplet')} in {_bar_name(measure, index)} " + (
        "drawn with a bracket" if on else "drawn with the number alone")
    return Done(said, [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


# --------------------------------------------------------------- operations


@dataclass
class Done:
    said: str
    # (part id, measure index) of every bar changed, as the file stands after.
    bars: list[tuple[str, int]] = field(default_factory=list)
    # (part id, measure index, note index) to select afterwards.
    select: list[tuple[str, int, int]] = field(default_factory=list)


def _targets(tree: ET.ElementTree, op: dict):
    part = _part(tree, op.get("part"))
    index = op.get("measure")
    measure = _measure(part, index)
    notes = measure.findall("note")
    picked = op.get("notes")
    if not isinstance(picked, list) or not picked or \
            any(not isinstance(i, int) or not 0 <= i < len(notes) for i in picked):
        raise Refused("The bar has no such note.")
    return part, index, measure, notes, sorted(set(picked))


def _bar_name(measure: ET.Element, index: int) -> str:
    return f"bar {measure.get('number') or index + 1}"


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def raised(part: ET.Element, index: int) -> dict[int, int]:
    """How many octaves the notes of a bar sound above where they are written,
    by `id` of the note: those under an octave line.  MusicXML has the sound."""
    if part.find(".//octave-shift") is None:
        return {}
    from . import streams
    now: dict[int, int] = {}
    measures = part.findall("measure")
    for measure in measures[:index]:
        for direction in measure.findall("direction"):
            _shift(direction, now)
    bar = streams.read(measures[index], frames(part)[index])
    changes = [(Fraction(-1) if any(c is d for c in bar.head) else Fraction(0), d) for d in bar.head
               if d.tag == "direction"] + [(h.at, h.element) for h in bar.hung if h.element.tag == "direction"]
    out: dict[int, int] = {}
    for (_voice_, staff), slots in bar.voices.items():
        for slot in slots:
            held = dict(now)
            for at, direction in sorted(changes, key=lambda c: c[0]):
                if at <= slot.at:
                    _shift(direction, held)
            if held.get(staff):
                out.update({id(n): held[staff] for n in [*slot.graces, *slot.notes]})
    return out


def _shift(direction: ET.Element, now: dict[int, int]) -> None:
    staff = _int(direction.findtext("staff"), 1) or 1
    for node in direction.findall("direction-type/octave-shift"):
        octaves = {"8": 1, "15": 2, "22": 3}.get(node.get("size", "8"), 1)
        now[staff] = {"down": octaves, "up": -octaves}.get(node.get("type"), 0)


def _op_pitch(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    frame = frames(part)[index]
    above = raised(part, index)
    moved = 0
    for i in picked:
        note = notes[i]
        if op["op"] == "move":
            where = _position(note)
            steps = op.get("steps")
            if not isinstance(steps, int) or where is None:
                continue
            target = where + steps
        else:
            step, octave = op.get("step"), op.get("octave")
            if step not in STEPS or not isinstance(octave, int):
                raise Refused("A pitch is a letter from A to G and an octave.")
            target = (octave + above.get(id(note), 0)) * 7 + STEPS.index(step)
            if _is_rest(note):
                _rest_to_note(part, index, measure, note, frame, target)
                moved += 1
                continue
        if not 0 <= target <= 9 * 7:
            raise Refused("That is off the staff by further than any music is written.")
        _set_position(note, target)
        moved += 1
    if not moved:
        raise Refused("A rest has no place on the staff to move from.")
    return Done(f"{_count(moved, 'note')} moved in {_bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _rest_to_note(part, index, measure, note, frame: Frame, position: int, alter=None) -> None:
    rest = note.find("rest")
    if _whole_bar(note):
        written = _as_type(frame.expected) if frame.expected is not None else None
        if written is None:
            raise Refused("This is a whole-bar rest in a bar whose length is no single note. "
                          "Give it a length first.")
        _set(note, "type", written[0])
        for _ in range(written[1]):
            _place(note, ET.Element("dot"))
    at = list(note).index(rest)
    note.remove(rest)
    staff = _voice(note)[1]
    if (frame.clefs.get(staff) or ("G", 2, 0))[0] == "percussion":
        head = ET.Element("unpitched")
        ET.SubElement(head, "display-step").text = STEPS[position % 7]
        ET.SubElement(head, "display-octave").text = str(position // 7)
    else:
        head = ET.Element("pitch")
        step = STEPS[position % 7]
        ET.SubElement(head, "step").text = step
        alter = alter if alter in ACCIDENTALS else _key_alters(frame.keys.get(staff, 0))[step]
        if alter:
            ET.SubElement(head, "alter").text = str(alter)
        ET.SubElement(head, "octave").text = str(position // 7)
    note.insert(at, head)
    _write_length(part, index, note)


def _op_duration(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    kind, dots = op.get("type"), op.get("dots")
    if kind is not None and kind not in TYPES:
        raise Refused("There is no such note value.")
    if dots is not None and dots not in (0, 1, 2):
        raise Refused("A note has no, one or two dots.")
    if kind is None and dots is None:
        raise Refused("Say which length.")
    seen: set[int] = set()
    for i in picked:
        for k in _group(notes, i):
            if k in seen:
                continue
            seen.add(k)
            note = notes[k]
            rest = note.find("rest")
            if kind is None and note.find("type") is None:
                raise Refused("A whole-bar rest has no dots. Give it a length first.")
            if rest is not None:
                rest.attrib.pop("measure", None)
            if kind is not None:
                _set(note, "type", kind)
            if dots is not None:
                _drop(note, "dot")
                for _ in range(dots):
                    _place(note, ET.Element("dot"))
            _write_length(part, index, note)
    rebeam(measure, frames(part)[index])
    return Done(f"{_count(len(picked), 'length')} set in {_bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def silence(note: ET.Element) -> None:
    """A note made a rest of its length."""
    head = note.find("pitch") if note.find("pitch") is not None else note.find("unpitched")
    at = list(note).index(head) if head is not None else 0
    if head is not None:
        note.remove(head)
    note.insert(at, ET.Element("rest"))
    _drop(note, "chord", "tie", "stem", "notehead", "beam", "accidental", "notations", "lyric")


def _op_rest(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    heads = sorted({_group(notes, i)[0] for i in picked})
    made = []
    for first in heads:
        group = _group(notes, first)
        note = notes[first]
        if _is_grace(note):
            raise Refused("A grace note cannot be a rest. Delete it instead.")
        for k in group[1:]:
            measure.remove(notes[k])
        if not _is_rest(note):
            silence(note)
        made.append(note)
    rebeam(measure, frames(part)[index])
    after = measure.findall("note")
    return Done(f"{_count(len(made), 'rest')} written in {_bar_name(measure, index)}",
                [(part.get("id"), index)],
                [(part.get("id"), index, after.index(n)) for n in made])


def _op_note(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    step, octave = op.get("step"), op.get("octave")
    if step not in STEPS or not isinstance(octave, int):
        raise Refused("A pitch is a letter from A to G and an octave.")
    frame = frames(part)[index]
    above = raised(part, index)
    for i in picked:
        if not _is_rest(notes[i]):
            raise Refused("This is a note already.")
        _rest_to_note(part, index, measure, notes[i], frame,
                      (octave + above.get(id(notes[i]), 0)) * 7 + STEPS.index(step))
    rebeam(measure, frames(part)[index])
    return Done(f"{_count(len(picked), 'rest')} made a note in {_bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def set_head(note: ET.Element, head: str, parentheses: bool = False) -> None:
    _drop(note, "notehead")
    if head != "normal" or parentheses:
        node = _place(note, ET.Element("notehead"))
        node.text = head
        if parentheses:
            node.set("parentheses", "yes")


def _op_head(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    head = op.get("head")
    if head not in HEADS:
        raise Refused("There is no such notehead.")
    done = 0
    for i in picked:
        note = notes[i]
        if _is_rest(note):
            continue
        set_head(note, head, bool(op.get("parentheses")))
        done += 1
    if not done:
        raise Refused("A rest has no notehead.")
    return Done(f"{_count(done, 'notehead')} in {_bar_name(measure, index)} written as {head}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def set_cue(note: ET.Element, on: bool) -> None:
    """Make a note a cue, small and not played (another player's music,
    printed to count by), or a note of the player's own again.  A cue holds
    no `<tie>` (MusicXML has none for it); a curve drawn tying it stays."""
    _drop(note, "cue")
    kind = note.find("type")
    if on:
        _place(note, ET.Element("cue"))
        _drop(note, "tie")
        if kind is not None:
            kind.set("size", "cue")
    elif kind is not None:
        kind.attrib.pop("size", None)


def _op_cue(tree, op) -> Done:
    """The selected notes as cues (`on`), or as the player's own again."""
    part, index, measure, notes, picked = _targets(tree, op)
    on = bool(op.get("on", True))
    for i in picked:
        set_cue(notes[i], on)
    return Done(f"{_count(len(picked), 'note')} in {_bar_name(measure, index)} "
                + ("made a cue, small and not played" if on else "made the player's own again"),
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _notations(note: ET.Element) -> ET.Element:
    found = note.find("notations")
    return found if found is not None else _place(note, ET.Element("notations"))


def _tidy(note: ET.Element) -> None:
    for notations in note.findall("notations"):
        for group in notations.findall("ornaments"):
            if not len(group):
                notations.remove(group)
        if not len(notations):
            note.remove(notations)


def _next_event(part: ET.Element, index: int, note: ET.Element) -> list[ET.Element]:
    """The notes of the next thing the note's voice plays, in this bar or the next."""
    measures = part.findall("measure")
    voice = _voice(note)
    notes = measures[index].findall("note")
    here = _group(notes, notes.index(note))[-1]
    rest = [n for n in notes[here + 1:] if _voice(n) == voice and not _is_grace(n)]
    if not rest and index + 1 < len(measures):
        rest = [n for n in measures[index + 1].findall("note")
                if _voice(n) == voice and not _is_grace(n)]
    if not rest:
        return []
    out = [rest[0]]
    for n in rest[1:]:
        if not _is_chord(n):
            break
        out.append(n)
    return out


def _op_tie(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    on = bool(op.get("on", True))
    bars = {index}
    for i in picked:
        note = notes[i]
        if _is_rest(note):
            raise Refused("A rest cannot be tied.")
        follows = [n for n in _next_event(part, index, note) if _spelled(n) == _spelled(note)]
        if on and not follows:
            raise Refused("A tie needs the same note straight after it in the same voice, "
                          "and there is none.")
        for tie in [t for t in note.findall("tie") if t.get("type") == "start"]:
            note.remove(tie)
        for notations in note.findall("notations"):
            for tied in [t for t in notations.findall("tied") if t.get("type") == "start"]:
                notations.remove(tied)
        for other in follows:
            for tie in [t for t in other.findall("tie") if t.get("type") == "stop"]:
                other.remove(tie)
            for notations in other.findall("notations"):
                for tied in [t for t in notations.findall("tied") if t.get("type") == "stop"]:
                    notations.remove(tied)
            _tidy(other)
        if on:
            _place(note, ET.Element("tie", {"type": "start"}))
            ET.SubElement(_notations(note), "tied", {"type": "start"})
            other = follows[0]
            # A stop comes before a start where a note is tied both ways.
            stop = ET.Element("tie", {"type": "stop"})
            at = next((k for k, c in enumerate(other) if c.tag == "tie"), None)
            if at is None:
                _place(other, stop)
            else:
                other.insert(at, stop)
            _notations(other).insert(0, ET.Element("tied", {"type": "stop"}))
            if other not in notes:
                bars.add(index + 1)
        _tidy(note)
    return Done(f"{_count(len(picked), 'tie')} {'written' if on else 'removed'} in "
                f"{_bar_name(measure, index)}",
                [(part.get("id"), b) for b in sorted(bars)],
                [(part.get("id"), index, i) for i in picked])


def _op_tuplet(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    actual = op.get("actual") or 0
    normal = op.get("normal") or _NORMAL.get(actual)
    plain = actual in (0, 1) or actual == normal
    if not plain and (not isinstance(actual, int) or not isinstance(normal, int)
                      or not 2 <= actual <= 15 or not 1 <= normal <= 15):
        raise Refused("A tuplet is a number of notes in the time of another number.")
    members = sorted({k for i in picked for k in _group(notes, i)})
    for k in members:
        note = notes[k]
        if _is_grace(note) or note.find("type") is None:
            raise Refused("A tuplet is made of notes and rests with a written length.")
        _drop(note, "time-modification")
        for notations in note.findall("notations"):
            for mark in notations.findall("tuplet"):
                notations.remove(mark)
        _tidy(note)
        if not plain:
            mod = _place(note, ET.Element("time-modification"))
            ET.SubElement(mod, "actual-notes").text = str(actual)
            ET.SubElement(mod, "normal-notes").text = str(normal)
        _write_length(part, index, note)
    if not plain:
        heads = [k for k in members if not _is_chord(notes[k])]
        _notations(notes[heads[0]]).append(
            ET.Element("tuplet", {"type": "start", "number": "1"}))     # its bracket: `rebeam`
        _notations(notes[heads[-1]]).append(ET.Element("tuplet", {"type": "stop", "number": "1"}))
    rebeam(measure, frames(part)[index])
    said = (f"{_count(len(picked), 'note')} in {_bar_name(measure, index)} written plain" if plain
            else f"{_count(len(picked), 'note')} in {_bar_name(measure, index)} written as "
                 f"{actual} in the time of {normal}")
    return Done(said, [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_tremolo(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    strokes = op.get("strokes")
    if strokes not in (0, 1, 2, 3, 4):
        raise Refused("A roll has from one to four strokes, or none.")
    for i in picked:
        note = notes[i]
        if _is_rest(note):
            raise Refused("A rest cannot be rolled.")
        for notations in note.findall("notations"):
            for group in notations.findall("ornaments"):
                for mark in group.findall("tremolo"):
                    group.remove(mark)
        if strokes:
            notations = _notations(note)
            group = notations.find("ornaments")
            if group is None:
                group = ET.SubElement(notations, "ornaments")
            ET.SubElement(group, "tremolo", {"type": "single"}).text = str(strokes)
        _tidy(note)
    what = f"given {_count(strokes, 'stroke')}" if strokes else "left without strokes"
    return Done(f"{_count(len(picked), 'note')} in {_bar_name(measure, index)} {what}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_fermata(tree, op) -> Done:
    """A fermata over notes or rests, or none.  One chord has one."""
    part, index, measure, notes, picked = _targets(tree, op)
    on = bool(op.get("on", True))
    heads = sorted({_group(notes, i)[0] for i in picked})
    for k in heads:
        for i in _group(notes, k):
            for notations in notes[i].findall("notations"):
                for mark in notations.findall("fermata"):
                    notations.remove(mark)
            _tidy(notes[i])
        if on:
            ET.SubElement(_notations(notes[k]), "fermata", {"type": "upright"})
    return Done(f"{_count(len(heads), 'fermata')} {'written' if on else 'taken out'} in "
                f"{_bar_name(measure, index)}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


_TEXT_NAMES = {"tempo": "tempo", "expression": "text", "instrument": "change of instrument",
               texts.REHEARSAL: "rehearsal mark"}


def _text_line(tree, part: ET.Element, index: int, old: ET.Element, to) -> Done:
    """The dashed line after a text ("rall. - - -"): made to end with bar `to`,
    or taken out where `to` is None.  The words stay as they are."""
    measures = part.findall("measure")
    said, name = texts.spelled(old), part.get("id")
    if texts.kind_of(old) == texts.REHEARSAL:
        raise Refused("A rehearsal mark has no line after it.")
    i = texts.of_bar(measures[index]).index(old)
    was = next((e["to"] for e in texts.line_ends(measures, index) if (e["from"], e["i"]) == (index, i)), None)
    had = any(g.find("dashes") is not None for g in old.findall("direction-type"))
    if to is not None and (isinstance(to, bool) or not isinstance(to, int) or not index <= to < len(measures)):
        raise Refused("A line ends in the bar of its text or a later one.")
    if to is None and not had:
        raise Refused("The text has no line after it.")
    if had and to == was:
        raise Refused("The line ends there already.")
    for group in old.findall("direction-type"):
        if group.find("dashes") is not None:
            old.remove(group)
    staff_text.mend_lines(tree)                 # its end goes with it
    where = _bar_name(measures[index], index)
    changed = range(index, max(index, to if to is not None else index, was if was is not None else index) + 1)
    if to is None:
        return Done(f"the line after “{said}” in {where} taken out", [(name, k) for k in changed], [])
    used = {mark.get("number", "1") for k in range(max(0, index - texts.REACH), min(len(measures), to + 1))
            for mark in measures[k].iter("dashes")}
    number = next(str(n) for n in range(1, 40) if str(n) not in used)
    last = max((k for k, child in enumerate(old) if child.tag == "direction-type"), default=-1)
    group = ET.Element("direction-type")
    ET.SubElement(group, "dashes", {"type": "start", "number": number})
    old.insert(last + 1, group)
    stop = ET.Element("direction", {"placement": old.get("placement", "above")})
    ident = old.get("id") or ""
    if ident.startswith(staff_text.ID):         # hidden with its text (`staff_text.without`)
        stop.set("id", f"{staff_text.ID}{ident[len(staff_text.ID):].split('-')[0]}-0")
    ET.SubElement(stop, "direction-type").append(ET.Element("dashes", {"type": "stop", "number": number}))
    if old.findtext("staff"):
        ET.SubElement(stop, "staff").text = old.findtext("staff")
    # At the end of the bar it lasts to: before the first backup, or the barline.
    end = measures[to]
    children = list(end)
    k = next((k for k, c in enumerate(children) if c.tag == "backup"
              or c.tag == "barline" and c.get("location", "right") == "right"), len(children))
    if to == index:
        k = max(k, children.index(old) + 1)
    end.insert(k, stop)
    staff_text.renumber(tree)
    return Done(f"the line after “{said}” in {where} {'made to end with' if had else 'written to the end of'} "
                f"{_bar_name(end, to)}", [(name, k) for k in changed], [])


def _op_text(tree, op) -> Done:
    """Words beside the staff or a rehearsal mark: write one (`text`, `kind`,
    `placement`, and `note`, the note it stands before), or name one by its
    place among the bar's texts (`index`) and say it differently, move it to
    another bar (`to`) or take it out (`remove`)."""
    part = _part(tree, op.get("part"))
    index = op.get("measure")
    measure = _measure(part, index)
    here, which = texts.of_bar(measure), op.get("index")
    old = None
    if which is not None:
        if not isinstance(which, int) or not 0 <= which < len(here):
            raise Refused("The bar has no such text.")
        old = here[which]
    name, where = part.get("id"), _bar_name(measure, index)
    if old is not None and op.get("remove"):
        measure.remove(old)
        staff_text.mend_lines(tree)
        staff_text.renumber(tree)
        return Done(f"\u201c{texts.spelled(old)}\u201d taken out of {where}", [(name, index)], [])
    if old is not None and "line" in op:
        return _text_line(tree, part, index, old, op.get("line"))
    if old is not None and "to" in op:
        to = op.get("to")
        target = _measure(part, to)
        if to == index:
            raise Refused("The text is in that bar already.")
        measure.remove(old)
        texts.put(target, old)
        staff_text.mend_lines(tree)        # moved behind the end of its dashed line
        staff_text.renumber(tree)
        return Done(f"\u201c{texts.spelled(old)}\u201d moved from {where} to {_bar_name(target, to)}",
                    [(name, index), (name, to)], [])
    text = op.get("text", texts.spelled(old) if old is not None else "")
    text = " ".join(text.split()) if isinstance(text, str) else ""
    if not text:
        raise Refused("Write something, or take the text out.")
    if len(text) > texts.LONGEST:
        raise Refused("That is too long to stand beside a staff.")
    means = op.get("instrument")           # which one the words mean; "" is as they read
    if means is not None and means != "" and (not isinstance(means, str) or means not in instruments.BY_KEY):
        raise Refused("There is no such instrument on the list.")
    kind = op.get("kind", "instrument" if means else texts.kind_of(old) if old is not None else "expression")
    placement = op.get("placement", old.get("placement", "above") if old is not None else "above")
    if kind not in texts.KINDS or placement not in texts.SIDES:
        raise Refused("A text is a tempo, how to play, a change of instrument or a rehearsal mark, "
                      "above the staff or below it.")
    if old is not None:
        before = texts.instrument_of(old)
        same = means is None or (instruments.BY_KEY[means].name if means else None) == before
        if same and (texts.spelled(old), texts.kind_of(old), old.get("placement", "above")) == (text, kind, placement):
            raise Refused("The text says that already.")
        was, fresh = texts.spelled(old), texts.rewritten(old, text, kind, placement)
        if fresh is not old:
            measure[list(measure).index(old)] = fresh
            staff_text.mend_lines(tree)    # a rehearsal mark has none
        if means is not None or texts.spelled(fresh) != was:      # other words mean what they say
            texts.mean(fresh, means or None, name)
        now = texts.spelled(fresh)
        said = (f"\u201c{now}\u201d in {where} is the {instruments.BY_KEY[means].name.lower()}" if means and now == was else
                f"\u201c{was}\u201d changed to \u201c{now}\u201d in {where}" if now != was else
                f"\u201c{was}\u201d put {placement} the staff in {where}"
                if kind == texts.kind_of(old) else
                f"\u201c{was}\u201d in {where} made a {_TEXT_NAMES[kind]}")
    else:
        note = op.get("note")
        notes = measure.findall("note")
        if note is not None and (not isinstance(note, int) or not 0 <= note < len(notes)):
            raise Refused("The bar has no such note.")
        if note is not None:
            note = _group(notes, note)[0] or None      # before the first note is the bar's head
        staves = frames(part)[index].staves
        staff = op.get("staff") or (_voice(notes[note])[1] if note is not None else 1)
        if not isinstance(staff, int) or not 1 <= staff <= staves:
            raise Refused("The part has no such staff.")
        fresh = texts.made(text, kind, placement, staff if staves > 1 else None)
        if means:
            texts.mean(fresh, means, name)
        texts.put(measure, fresh, note)
        said = f"a {_TEXT_NAMES[kind]}, \u201c{texts.spelled(fresh)}\u201d, written at {where}"
    staff_text.renumber(tree)
    return Done(said, [(name, index)], [])


def _op_accidental(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    alter = op.get("alter")
    if alter not in ACCIDENTALS:
        raise Refused("An accidental is a double flat, flat, natural, sharp or double sharp.")
    show = op.get("show", True)
    for i in picked:
        note = notes[i]
        pitch = note.find("pitch")
        if pitch is None:
            raise Refused("Only a note with a pitch takes an accidental; a percussion note "
                          "has a place on the staff and no pitch.")
        for node in pitch.findall("alter"):
            pitch.remove(node)
        if alter:
            _child(pitch, "alter", ("step", "alter", "octave")).text = str(alter)
        _drop(note, "accidental")
        if show:
            _place(note, ET.Element("accidental")).text = ACCIDENTALS[alter]
    return Done(f"{_count(len(picked), 'note')} in {_bar_name(measure, index)} made "
                f"{ACCIDENTALS[alter].replace('-', ' ')}",
                [(part.get("id"), index)], [(part.get("id"), index, i) for i in picked])


def _op_insert(tree, op) -> Done:
    part = _part(tree, op.get("part"))
    index = op.get("measure")
    measure = _measure(part, index)
    notes = measure.findall("note")
    after = op.get("after", len(notes) - 1)
    if not isinstance(after, int) or not -1 <= after < len(notes):
        raise Refused("The bar has no such place.")
    frame = frames(part)[index]
    is_rest = bool(op.get("rest"))
    step, octave = op.get("step"), op.get("octave")
    if not is_rest and (step not in STEPS or not isinstance(octave, int)):
        raise Refused("A pitch is a letter from A to G and an octave.")
    base = notes[after] if after >= 0 else (notes[0] if notes else None)
    if not is_rest and base is not None:
        octave += raised(part, index).get(id(base), 0)
    voice, staff = _voice(base) if base is not None else ("1", 1)
    if op.get("voice"):
        voice = str(op["voice"])
    fresh = ET.Element("note")
    if op.get("chord"):
        if base is None or after < 0 or _is_rest(base):
            raise Refused("A note is added to a chord only on another note.")
        if is_rest:
            raise Refused("A rest cannot sit in a chord.")
        group = _group(notes, after)
        head = notes[group[0]]
        if _whole_bar(head):
            raise Refused("A note is added to a chord only on another note.")
        ET.SubElement(fresh, "chord")
        for tag in ("duration", "voice", "type", "dot", "time-modification", "staff"):
            for child in head.findall(tag):
                _place(fresh, copy.deepcopy(child))
        if head.find("grace") is not None:
            fresh.insert(0, copy.deepcopy(head.find("grace")))
        fresh.insert(list(fresh).index(fresh.find("chord")) + 1, ET.Element("rest"))
        _rest_to_note(part, index, measure, fresh, frame, octave * 7 + STEPS.index(step), op.get("alter"))
        if any(_spelled(notes[k]) == _spelled(fresh) for k in group):
            raise Refused("The chord has that note already.")
        measure.insert(list(measure).index(notes[group[-1]]) + 1, fresh)
        said = "a note added to a chord"
    else:
        kind, dots = op.get("type", "quarter"), op.get("dots", 0)
        if kind not in TYPES or dots not in (0, 1, 2):
            raise Refused("There is no such note value.")
        ET.SubElement(fresh, "rest")
        ET.SubElement(fresh, "voice").text = voice
        ET.SubElement(fresh, "type").text = kind
        for _ in range(dots):
            _place(fresh, ET.Element("dot"))
        if frame.staves > 1 or (base is not None and base.find("staff") is not None):
            _place(fresh, ET.Element("staff")).text = str(staff)
        if not is_rest:
            _rest_to_note(part, index, measure, fresh, frame, octave * 7 + STEPS.index(step), op.get("alter"))
        else:
            _write_length(part, index, fresh)
        # A whole-bar rest is the bar being empty: the first thing written
        # into its voice takes its place.
        same = [n for n in notes if _voice(n) == (voice, staff)]
        if len(same) == 1 and _whole_bar(same[0]):
            measure.insert(list(measure).index(same[0]), fresh)
            measure.remove(same[0])
        elif after < 0:
            first = notes[0] if notes else None
            if first is None:
                measure.append(fresh)
            else:
                measure.insert(list(measure).index(first), fresh)
        else:
            measure.insert(list(measure).index(notes[_group(notes, after)[-1]]) + 1, fresh)
        said = "a rest written" if is_rest else "a note written"
        if fresh.find("duration") is None:
            _write_length(part, index, fresh)
        rebeam(measure, frames(part)[index])
    now = measure.findall("note")
    return Done(f"{said} in {_bar_name(measure, index)}", [(part.get("id"), index)],
                [(part.get("id"), index, now.index(fresh))])


def _op_delete(tree, op) -> Done:
    part, index, measure, notes, picked = _targets(tree, op)
    for i in reversed(picked):
        note = notes[i]
        group = _group(notes, i)
        if not _is_chord(note) and len(group) > 1 and group[1] not in picked:
            heir = notes[group[1]]
            heir.remove(heir.find("chord"))
            for tag in ("stem",):
                if heir.find(tag) is None and note.find(tag) is not None:
                    _place(heir, copy.deepcopy(note.find(tag)))
        elif not _is_chord(note) and len(group) > 1:
            # the next of the chord left standing becomes its first note
            left = [k for k in group[1:] if k not in picked]
            if left:
                heir = notes[left[0]]
                heir.remove(heir.find("chord"))
        measure.remove(note)
    rebeam(measure, frames(part)[index])
    now = measure.findall("note")
    keep = min(picked[0], len(now) - 1)
    return Done(f"{_count(len(picked), 'note or rest', 'notes and rests')} taken out of "
                f"{_bar_name(measure, index)}", [(part.get("id"), index)],
                [(part.get("id"), index, keep)] if keep >= 0 else [])


# --------------------------------------------------------------------- bars


def _number(node: ET.Element) -> int | None:
    return _int(node.get("number"))


def _even(tree: ET.ElementTree, index) -> list[ET.Element]:
    parts = _parts(tree)
    counts = {len(p.findall("measure")) for p in parts}
    if len(counts) != 1:
        raise Refused("The parts of this file hold different numbers of bars, so a bar cannot "
                      "be put in or taken out of all of them at one place.")
    if not isinstance(index, int) or not 0 <= index < counts.pop():
        raise Refused("The reading has no such bar.")
    return parts


def _empty_bar(frame: Frame) -> ET.Element:
    fresh = ET.Element("measure")
    length = frame.expected if frame.expected is not None else Fraction(4)
    ticks = str(int(length * frame.divisions))
    for staff in range(1, frame.staves + 1):
        if staff > 1:
            ET.SubElement(ET.SubElement(fresh, "backup"), "duration").text = ticks
        note = ET.SubElement(fresh, "note")
        ET.SubElement(note, "rest", {"measure": "yes"})
        ET.SubElement(note, "duration").text = ticks
        ET.SubElement(note, "voice").text = str(staff)
        if frame.staves > 1:
            ET.SubElement(note, "staff").text = str(staff)
    return fresh


def _movement_mark(child: ET.Element) -> bool:
    """A movement's mark or its drawn heading (`front_matter`): it belongs to
    the place, like a line break, not to the notes of the bar."""
    return (child.tag == "grouping" and child.get("member-of") == front_matter.MOVEMENT) or (
        child.tag == "direction" and (child.get("id") or "").startswith(
            (front_matter.TITLE_ID, front_matter.TEMPO_ID)))


def _uncounted(measure: ET.Element) -> bool:
    """A pickup numbered 0: taken out, the bar after it is bar 1 still."""
    return measure.get("implicit") == "yes" and _number(measure) == 0


def _put(part: ET.Element, at: int, fresh: ET.Element) -> None:
    """Put a bar in as measure `at`, numbered after the bar before it; the
    numbers after it go up by one for as long as they followed on.  Where they
    begin again (the next tune of a part, at 1) they are the page's and stay."""
    measures = part.findall("measure")
    before = measures[at - 1] if at > 0 else None
    later = measures[at:]
    if at == 0 and later:
        # The first bar says what the part is read under; that stays first.
        moved = 0
        for child in list(later[0]):
            if child.tag in ("print", "attributes") or _movement_mark(child):
                later[0].remove(child)
                fresh.insert(moved, child)
                moved += 1
            elif child.tag in ("note", "backup", "forward"):
                break
    number = _number(before) if before is not None else (_number(later[0]) if later else 1)
    if before is None:
        new = number
    else:
        new = None if number is None else number + 1
    fresh.set("number", str(new) if new is not None else f"{before.get('number', '')}a")
    last, was = new, number
    for node in later:
        value = _number(node)
        if last is None or value is None or value > last or was is not None and value < was:
            break
        node.set("number", str(last + 1))
        last, was = last + 1, value
    if before is None:
        part.insert(list(part).index(later[0]) if later else len(part), fresh)
    else:
        part.insert(list(part).index(before) + 1, fresh)


def _op_insert_bar(tree, op) -> Done:
    index = op.get("measure")
    parts = _even(tree, index)
    where = op.get("where", "after")
    if where not in ("before", "after"):
        raise Refused("A bar is put in before or after another.")
    at = index if where == "before" else index + 1
    name = None
    for part in parts:
        made = frames(part)
        frame = made[at - 1] if at > 0 else made[0]
        fresh = _empty_bar(frame)
        _put(part, at, fresh)
        name = name or fresh.get("number")
    first = parts[0].get("id")
    return Done(f"an empty bar put in as bar {name}", [(p.get("id"), at) for p in parts],
                [(first, at, 0)])


def _op_duplicate_bar(tree, op) -> Done:
    index = op.get("measure")
    parts = _even(tree, index)
    name = None
    for part in parts:
        old = part.findall("measure")[index]
        fresh = copy.deepcopy(old)
        fresh.attrib.pop(WAS, None)
        for child in list(fresh):
            if child.tag in ("print", "attributes") or _movement_mark(child) or (
                    child.tag == "direction"
                    and (child.find("direction-type/rehearsal") is not None
                         # the words over a bar (`staff_text`) are the place's
                         or (child.get("id") or "").startswith("text-"))):
                fresh.remove(child)
        for attr in ("width", "implicit"):
            fresh.attrib.pop(attr, None)
        _put(part, index + 1, fresh)
        name = name or fresh.get("number")
    return Done(f"bar {parts[0].findall('measure')[index].get('number') or index + 1} "
                f"written again as bar {name}", [(p.get("id"), index + 1) for p in parts],
                [(parts[0].get("id"), index + 1, 0)])


def _op_delete_bar(tree, op) -> Done:
    index = op.get("measure")
    parts = _even(tree, index)
    name = None
    for part in parts:
        measures = part.findall("measure")
        if len(measures) < 2:
            raise Refused("This is the only bar; a file has to keep one.")
        old, later = measures[index], measures[index + 1:]
        name = name or old.get("number") or str(index + 1)
        if later:
            heir = later[0]
            if heir.find("print") is None:
                for at, printing in enumerate(old.findall("print")):
                    heir.insert(at, printing)
            # A movement that began with the bar taken out begins with the next.
            if not front_matter.starts_movement(heir):
                at = sum(1 for c in heir if c.tag in ("print", "attributes"))
                for mark in [c for c in old if _movement_mark(c)]:
                    heir.insert(at, mark)
                    at += 1
            # What the bar stated (divisions, key, time, clef) still holds for
            # the bars after it, unless the next bar states its own.
            for attributes in old.findall("attributes"):
                mine = heir.find("attributes")
                if mine is None:
                    at = sum(1 for c in heir if c.tag == "print")
                    heir.insert(at, attributes)
                    continue
                for child in reversed(list(attributes)):
                    same = [c for c in mine.findall(child.tag)
                            if c.get("number") == child.get("number")]
                    if not same:
                        mine.insert(0, child)
                _sort_attributes(mine)
        last = None if _uncounted(old) else _number(old)
        for node in later:
            value = _number(node)
            if last is None or value is None or value != last + 1:
                break
            node.set("number", str(value - 1))
            last = value
        # A dashed line that ended in the bar ends with the bar before it.
        if index:
            for end in [d for d in old.findall("direction") if staff_text.is_end(d)]:
                before = measures[index - 1]
                before.insert(next((k for k, c in enumerate(before) if c.tag == "barline" and c.get(
                    "location", "right") == "right"), len(before)), end)
        part.remove(old)
    staff_text.mend_lines(tree)
    return Done(f"bar {name} taken out", [], [])


_ATTRIBUTES = ("footnote", "level", "divisions", "key", "time", "staves", "part-symbol",
               "instruments", "clef", "staff-details", "transpose", "directive", "measure-style")


def _sort_attributes(attributes: ET.Element) -> None:
    children = list(attributes)
    children.sort(key=lambda c: _ATTRIBUTES.index(c.tag) if c.tag in _ATTRIBUTES else 99)
    for child in list(attributes):
        attributes.remove(child)
    attributes.extend(children)


def _attributes(measure: ET.Element) -> ET.Element:
    """The bar's first `<attributes>` if it comes before the music, else a new one."""
    for child in measure:
        if child.tag == "attributes":
            return child
        if child.tag in ("note", "backup", "forward"):
            break
    fresh = ET.Element("attributes")
    measure.insert(sum(1 for c in measure if c.tag == "print"), fresh)
    return fresh


def _op_time(tree, op) -> Done:
    index = op.get("measure")
    beats, kind = op.get("beats"), op.get("beat_type")
    if not isinstance(beats, int) or not 1 <= beats <= 32 or kind not in (1, 2, 4, 8, 16, 32):
        raise Refused("A time signature is a number of beats over 1, 2, 4, 8, 16 or 32.")
    bars = []
    name = None
    for part in _parts(tree):
        measures = part.findall("measure")
        if not isinstance(index, int) or not 0 <= index < len(measures):
            raise Refused("The reading has no such bar.")
        name = measures[index].get("number") or str(index + 1)
        attributes = _attributes(measures[index])
        for old in attributes.findall("time"):
            attributes.remove(old)
        time = ET.SubElement(attributes, "time")
        ET.SubElement(time, "beats").text = str(beats)
        ET.SubElement(time, "beat-type").text = str(kind)
        _sort_attributes(attributes)
        made = frames(part)
        # A whole-bar rest is as long as its bar: its written length follows.
        for k in range(index, len(measures)):
            if k > index and any(a.find("time") is not None
                                 for a in measures[k].findall("attributes")):
                break
            for note in measures[k].findall("note"):
                if _whole_bar(note) and made[k].expected is not None:
                    _set(note, "duration", str(int(made[k].expected * made[k].divisions)))
        bars.append((part.get("id"), index))
    return Done(f"{beats}/{kind} written at bar {name}", bars, [])


def _clef_staff(clef: ET.Element) -> int:
    return _int(clef.get("number"), 1) or 1


def _clef_value(clef: ET.Element) -> tuple[str, int, int]:
    """A clef as `Frame.clefs` holds it."""
    return ((clef.findtext("sign") or "G").strip(), _int(clef.findtext("line"), 2) or 2,
            _int(clef.findtext("clef-octave-change"), 0) or 0)


_SOUNDING = ("note", "forward", "backup")


def _leading(measure: ET.Element) -> list[ET.Element]:
    """The bar's `<attributes>` before its first note."""
    out = []
    for child in measure:
        if child.tag in _SOUNDING:
            break
        if child.tag == "attributes":
            out.append(child)
    return out


def _trailing(measure: ET.Element) -> list[ET.Element]:
    """The bar's `<attributes>` after its last note: where its end is, the
    next bar begins.  None in a bar with nothing in it."""
    children = list(measure)
    last = max((k for k, c in enumerate(children) if c.tag in _SOUNDING), default=None)
    return [] if last is None else [c for c in children[last + 1:] if c.tag == "attributes"]


def _take_clefs(measure: ET.Element, staff: int, holders: list[ET.Element]) -> bool:
    """Take the staff's clefs out of these `<attributes>` of the bar, and an
    `<attributes>` left empty with them; whether there was one."""
    taken = False
    for holder in holders:
        mine = [c for c in holder.findall("clef") if _clef_staff(c) == staff]
        for clef in mine:
            holder.remove(clef)
        if mine and not len(holder):
            measure.remove(holder)
        taken = taken or bool(mine)
    return taken


def _clef_before(measures: list[ET.Element], index: int, staff: int) -> tuple[str, int, int]:
    """The staff's clef in force where bar `index` begins (treble where none is stated)."""
    for k in range(index - 1, -1, -1):
        for holder in reversed(measures[k].findall("attributes")):
            for clef in reversed(holder.findall("clef")):
                if _clef_staff(clef) == staff:
                    return _clef_value(clef)
    return ("G", 2, 0)


def _next_clef(measures: list[ET.Element], index: int, staff: int
               ) -> tuple[int, ET.Element, ET.Element] | None:
    """The staff's first clef from bar `index` on: its bar, itself and its `<attributes>`."""
    for k in range(index, len(measures)):
        for holder in measures[k].findall("attributes"):
            for clef in holder.findall("clef"):
                if _clef_staff(clef) == staff:
                    return k, clef, holder
    return None


def _op_clef(tree, op) -> Done:
    part = _part(tree, op.get("part"))
    index = op.get("measure")
    measures = part.findall("measure")
    measure = _measure(part, index)
    sign, line = op.get("sign"), op.get("line")
    staff = op.get("staff") or 1
    shift = op.get("octave_change") or 0
    usual = {"G": 2, "F": 4, "C": 3, "percussion": None}
    if sign not in usual or shift not in (-2, -1, 0, 1, 2):
        raise Refused("A clef is a treble, bass, C or percussion clef.")
    line = line if isinstance(line, int) and 1 <= line <= 5 else usual[sign]
    made = frames(part)
    old = (made[index - 1].clefs.get(staff) if index > 0 else None) or \
        made[index].clefs.get(staff) or ("G", 2, 0)
    stated = [c for a in measure.findall("attributes") for c in a.findall("clef")
              if _clef_staff(c) == staff]
    if stated:
        old = made[index].clefs.get(staff) or old
    new = (sign, line or 2, shift)
    bars = [(part.get("id"), index)]
    # A clef at the head of the bar and one after the last note of the bar
    # before stand at the same moment (a reading puts the next line's clef
    # there, where the page shows it in advance): the one written replaces
    # both, or the page draws the old one beside it (2026-12-11).
    _take_clefs(measure, staff, _leading(measure))
    if index > 0 and _take_clefs(measures[index - 1], staff, _trailing(measures[index - 1])):
        bars.append((part.get("id"), index - 1))
    # The staff's next clef, as the reading has it.
    following = _next_clef(measures, index, staff)
    # The clef already in force is not written again: a change from treble
    # to treble is no change.  The first bar always states its clef.
    before = _clef_before(measures, index, staff)
    if index == 0 or new != before:
        attributes = _attributes(measure)
        clef = ET.SubElement(attributes, "clef")
        if made[index].staves > 1:
            clef.set("number", str(staff))
        ET.SubElement(clef, "sign").text = sign
        if line:
            ET.SubElement(clef, "line").text = str(line)
        if shift:
            ET.SubElement(clef, "clef-octave-change").text = str(shift)
        _sort_attributes(attributes)
    # That next clef, where it is the one now in force and was not before
    # this edit, says nothing any more.  One the reading already
    # repeated is left: only what the edit touches is changed.
    gone, stop = None, len(measures)
    if following is not None:
        there, node, holder = following
        # The notes from there on were read under that clef: they stay as
        # they are even where it goes.
        stop = max(there, index + 1)
        was = made[there - 1].clefs.get(staff, ("G", 2, 0)) if there > index else old
        if _clef_value(node) == new and was != new:
            holder.remove(node)
            if not len(holder):
                measures[there].remove(holder)
            bars.append((part.get("id"), there))
            gone = _bar_name(measures[there], there)
    moved = 0
    if op.get("keep", "positions") == "positions":
        # The engine read where each head sits; under the clef the page prints
        # the same heads are other notes.  Up to the staff's next clef.
        delta = top_line(new) - top_line(old)
        to_unpitched, to_pitched = sign == "percussion", old[0] == "percussion"
        for k in range(index, stop):
            changed = False
            for note in measures[k].findall("note"):
                if _voice(note)[1] != staff or _is_rest(note):
                    continue
                where = _position(note)
                if where is None:
                    continue
                pitch, un = note.find("pitch"), note.find("unpitched")
                if to_unpitched and pitch is not None:
                    at = list(note).index(pitch)
                    note.remove(pitch)
                    head = ET.Element("unpitched")
                    ET.SubElement(head, "display-step").text = STEPS[where % 7]
                    ET.SubElement(head, "display-octave").text = str(where // 7)
                    note.insert(at, head)
                    _drop(note, "accidental")
                    changed = True
                elif not to_unpitched and to_pitched and un is not None:
                    at = list(note).index(un)
                    note.remove(un)
                    head = ET.Element("pitch")
                    ET.SubElement(head, "step").text = STEPS[(where + delta) % 7]
                    ET.SubElement(head, "octave").text = str((where + delta) // 7)
                    note.insert(at, head)
                    changed = True
                elif pitch is not None and delta:
                    _set_position(note, where + delta, keep_alter=True)
                    changed = True
                moved += changed
            if changed and k != index:
                bars.append((part.get("id"), k))
    name = {"G": "treble", "F": "bass", "C": "C", "percussion": "percussion"}[sign]
    said = (f"a {name} clef written at {_bar_name(measure, index)}" if index == 0 or new != before
            else f"{_bar_name(measure, index)} left under the {name} clef already in force")
    if gone:
        said += f"; the {name} clef at {gone} taken out, as it no longer changes anything"
    if moved:
        said += f"; {_count(moved, 'note')} kept on the lines they are printed on"
    return Done(said, bars, [])


def _op_key(tree, op) -> Done:
    index = op.get("measure")
    fifths = op.get("fifths")
    if not isinstance(fifths, int) or not -7 <= fifths <= 7:
        raise Refused("A key signature has from seven flats to seven sharps.")
    only = op.get("part")
    parts = [_part(tree, only)] if only else _parts(tree)
    bars, respelled, name = [], 0, None
    alters = _key_alters(fifths)
    for part in parts:
        measures = part.findall("measure")
        measure = _measure(part, index)
        name = measure.get("number") or str(index + 1)
        attributes = _attributes(measure)
        for key in attributes.findall("key"):
            attributes.remove(key)
        ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = str(fifths)
        _sort_attributes(attributes)
        bars.append((part.get("id"), index))
        if not op.get("respell", True):
            continue
        # A note with no accidental of its own is whatever the signature
        # makes it; one after an accidental on its line in the bar keeps that.
        for k in range(index, len(measures)):
            if k > index and any(a.find("key") is not None
                                 for a in measures[k].findall("attributes")):
                break
            held: dict[tuple, int] = {}
            changed = False
            for note in measures[k].findall("note"):
                pitch = note.find("pitch")
                if pitch is None:
                    continue
                step, octave = pitch.findtext("step"), pitch.findtext("octave")
                now = _int(pitch.findtext("alter"), 0) or 0
                if note.find("accidental") is not None:
                    held[(step, octave)] = now
                    continue
                want = held.get((step, octave), alters.get(step, 0))
                if want != now:
                    for node in pitch.findall("alter"):
                        pitch.remove(node)
                    if want:
                        _child(pitch, "alter", ("step", "alter", "octave")).text = str(want)
                    respelled += 1
                    changed = True
            if changed and k != index:
                bars.append((part.get("id"), k))
    what = "no sharps or flats" if not fifths else _count(abs(fifths), "sharp" if fifths > 0 else "flat")
    said = f"a key signature of {what} written at bar {name}"
    if respelled:
        said += f"; {_count(respelled, 'note')} with no accidental of their own follow it"
    return Done(said, bars, [])


_FRONT_NAMES = {"part": "part name", "rights": "copyright line"}


def _op_front(tree, op) -> Done:
    """State one of the piece's details: its title, a name, the part's name."""
    name, text = op.get("field"), op.get("text")
    if name not in front_matter.FIELDS or not isinstance(text, str):
        raise Refused("A piece has no such detail.")
    text = " ".join(text.split())
    if len(text) > 300:
        raise Refused("That is too long for a title or a name.")
    said = _FRONT_NAMES.get(name, name)
    if front_matter.fields(tree).get(name, "") == text:
        raise Refused(f"The {said} is that already.")
    front_matter.set_field(tree, name, text)
    return Done(f"the {said} set to \u201c{text}\u201d" if text else f"the {said} taken out",
                [], [])


def _op_movement(tree, op) -> Done:
    """Say that a movement starts at a bar (with `title`, `number`), move the
    start that is there to another bar (`to`), or take it away (`remove`)."""
    index = op.get("measure")
    parts = _parts(tree)
    bars = parts[0].findall("measure") if parts else []
    if not isinstance(index, int) or not 0 <= index < len(bars):
        raise Refused("The reading has no such bar.")
    first = parts[0].get("id")
    here = next((m for m in front_matter.movements(tree) if m["measure"] == index), None)
    name = _bar_name(bars[index], index)
    if op.get("remove"):
        if here is None:
            raise Refused(f"No movement starts at {name}.")
        front_matter.remove_movement(tree, index)
        return Done(f"the movement start at {name} taken away", [(first, index)], [])
    if "to" in op:
        to = op.get("to")
        if here is None:
            raise Refused(f"No movement starts at {name}.")
        if not isinstance(to, int) or not 0 <= to < len(bars) or to == index:
            raise Refused("A movement's start is moved to another bar of the reading.")
        if any(m["measure"] == to for m in front_matter.movements(tree)):
            raise Refused(f"A movement starts at {_bar_name(bars[to], to)} already.")
        front_matter.move_movement(tree, index, to)
        return Done(f"the movement start at {name} moved to {_bar_name(bars[to], to)}",
                    [(first, index), (first, to)], [])
    title = " ".join(str(op.get("title") or "").split())
    if len(title) > 200:
        raise Refused("That is too long for a movement's title.")
    number = " ".join(str(op.get("number") or "").split())
    if not number and title:
        found = front_matter.numbered(title)
        number = found[0] if found else ""
    if here is not None and (here["title"], here["number"]) == (title, number):
        raise Refused(f"A movement starts at {name} already, with that title.")
    front_matter.set_movement(tree, index, number, title)
    return Done(f"a movement starts at {name}" + (f": \u201c{title}\u201d" if title else ""),
                [(first, index)], [])


_APPLY = {"pitch": _op_pitch, "move": _op_pitch, "duration": _op_duration, "rest": _op_rest,
          "note": _op_note, "head": _op_head, "cue": _op_cue, "tie": _op_tie, "tuplet": _op_tuplet,
          "tremolo": _op_tremolo, "accidental": _op_accidental, "insert": _op_insert,
          "delete": _op_delete, "insert-bar": _op_insert_bar, "delete-bar": _op_delete_bar,
          "duplicate-bar": _op_duplicate_bar, "time": _op_time, "clef": _op_clef,
          "key": _op_key, "front": _op_front, "movement": _op_movement,
          "fermata": _op_fermata, "text": _op_text, "beam": _op_beam, "bracket": _op_bracket}


# ------------------------------------------------------------- a whole edit


def begin(tree: ET.ElementTree) -> ET.ElementTree:
    """Mark every bar with where it is in the version being edited."""
    for part in _parts(tree):
        for index, measure in enumerate(part.findall("measure")):
            measure.set(WAS, str(index))
    return tree


def apply(tree: ET.ElementTree, op: dict) -> Done:
    """Apply one operation to a tree `begin` has marked, in place.  On
    `Refused` the tree may be half changed: apply to a copy."""
    if not isinstance(op, dict) or op.get("op") not in _APPLY:
        raise Refused("There is no such edit.")
    if op.get("alone"):
        return _in_one_printed_part(tree, op)
    joined = signs.snapshot_rests(tree)
    done = _APPLY[op["op"]](tree, op)
    if op["op"] != "multi-rest":            # which is about the rest itself
        signs.kept_rests(joined)
    for part_id, index in done.bars:
        measures = _part(tree, part_id).findall("measure")
        if 0 <= index < len(measures):
            if papers.filled(measures[index]) and not _fills(measures[index]):
                measures[index].attrib.pop("id", None)  # music now, and no longer there to fill the part up
            if op["op"] not in _AS_WIDE:
                measures[index].set(EDITED, WIDER)
            elif measures[index].get(EDITED) is None:
                measures[index].set(EDITED, "1")
    return done


def _in_one_printed_part(tree: ET.ElementTree, op: dict) -> Done:
    """An edit that goes through every part of a score (a bar put in, a time
    signature, a repeat), in one printed part of a file of several: `alone`
    names the file's parts that are that one.  The others are papers of their
    own, and a bar put into all was an empty bar in the middle of their music
    (2027-01-01).  MusicXML wants every part as long: empty bars at the end
    see to that, as where the file was made (`several_parts`)."""
    named = op["alone"]
    parts = [p for p in _parts(tree) if isinstance(named, list) and p.get("id") in named]
    if not parts:
        raise Refused("The reading has no such part.")
    root = ET.Element(tree.getroot().tag, dict(tree.getroot().attrib))
    root.extend(c for c in tree.getroot() if c.tag != "part" or c in parts)
    others = [p for p in _parts(tree) if p not in parts]
    op = {k: v for k, v in op.items() if k != "alone"}
    marked = bool(papers.groups(tree))      # (it says itself which bars only fill a part up)
    if op["op"] == "insert-bar" and isinstance(op.get("measure"), int) and others:
        # After bars that only fill the part up is after its own last bar.
        bars = parts[0].findall("measure")
        last = max((k for k, bar in enumerate(bars) if not (papers.filled if marked else _fills)(bar)), default=0)
        if last < op["measure"] < len(bars):
            op = {**op, "measure": last, "where": "after"}
    done = apply(ET.ElementTree(root), op)
    if others:
        staff_text.renumber(tree)           # counted over the whole file
        _even_out(parts, others, marked)
        tree.getroot().set(APART, "1")
    return done


def _fills(bar: ET.Element) -> bool:
    """Whether a bar holds nothing but its rest, as one that only makes a
    part as long as the others: a printed part's own last bar has its barline."""
    notes = bar.findall("note")
    return bool(notes) and all(c.tag in ("attributes", "note", "backup") for c in bar) and all(
        n.find("rest") is not None and n.find("rest").get("measure") == "yes" for n in notes)


def _even_out(parts: list[ET.Element], others: list[ET.Element], marked: bool) -> None:
    """Make these parts and the others equally long again, at the end: bars
    that only fill a part up go first, then such bars are put in.  `marked`:
    the file names such bars (`papers.FILLED`)."""
    spare = papers.filled if marked else _fills

    def size(side: list[ET.Element]) -> int:
        return len(side[0].findall("measure"))
    for longer, shorter in ((parts, others), (others, parts)):
        while size(longer) > size(shorter) and all(spare(p.findall("measure")[-1]) for p in longer):
            for part in longer:
                part.remove(part.findall("measure")[-1])
        for part in shorter:
            frame, bars = frames(part)[-1], part.findall("measure")
            named = f"{papers.FILLED}{part.get('id')}-"
            free = max([len(bars), *(int(n) + 1 for bar in bars if (n := (bar.get("id") or "").removeprefix(named)).isdigit())])
            for k in range(size(longer) - len(bars)):
                last = _number(part.findall("measure")[-1])
                fresh = _empty_bar(frame)
                fresh.set("number", str(last + 1) if last is not None else "")
                if marked:
                    fresh.set("id", f"{named}{free + k}")
                part.append(fresh)


def finish(tree: ET.ElementTree) -> ET.ElementTree:
    """Take the marks off: the file as it is to be written."""
    tree.getroot().attrib.pop(APART, None)
    for measure in tree.getroot().iter("measure"):
        measure.attrib.pop(WAS, None)
        measure.attrib.pop(EDITED, None)
        measure.attrib.pop(UNSURE, None)
    return tree


def origins(tree: ET.ElementTree, part: str | None = None) -> list[int | None]:
    """For each bar now, its index in the version edited; None for a bar put in.

    Where one printed part of several had a bar put in or taken out, the bars
    of the others have not moved and one answer does not do: with no `part`
    named, a bar that is not the same one in every part counts as put in, so
    that nothing of the old file is ever taken for another bar's."""
    parts = _parts(tree)
    if not parts:
        return []
    if part is None and tree.getroot().get(APART):
        each = [origins(tree, p.get("id")) for p in parts]
        return [at[0] if len(set(at)) == 1 else None for at in zip(*each)]
    mine = parts[0] if part is None else next((p for p in parts if p.get("id") == part), parts[0])
    return [_int(m.get(WAS)) for m in mine.findall("measure")]


def stillest(tree: ET.ElementTree) -> str | None:
    """The part whose bars the edits moved least, where the parts were edited
    apart (else None).  Its `origins` are what the lines and pages of the whole
    go by: by the answer for all parts nothing behind the edit was known."""
    if not tree.getroot().get(APART):
        return None
    return max((p.get("id") for p in _parts(tree)),
               key=lambda part: sum(was == k for k, was in enumerate(origins(tree, part))), default=None)


def _told(measure: ET.Element, frame: Frame) -> list[str]:
    """A bar as a list of what is in it, one line a note, for the record."""
    out = []
    for note in measure.findall("note"):
        bits = ["+" if _is_chord(note) else "", "grace " if _is_grace(note) else "",
                _spelled(note), " ", "bar" if _whole_bar(note) else
                (note.findtext("type") or "?") + "." * len(note.findall("dot"))]
        mod = note.find("time-modification")
        if mod is not None:
            bits.append(f" {mod.findtext('actual-notes')}:{mod.findtext('normal-notes')}")
        head = (note.findtext("notehead") or "").strip()
        if head:
            bits.append(f" head={head}")
        roll = note.find("notations/ornaments/tremolo")
        if roll is not None:
            bits.append(f" roll={roll.text}")
        if note.find("notations/fermata") is not None:
            bits.append(" fermata")
        if any(t.get("type") == "start" for t in note.findall("tie")):
            bits.append(" tied")
        carries = signs.on_note([note])
        bits += [f" {m}" for m in carries["marks"]]
        bits += [" slur begins"] * carries["slur_start"] + [" slur ends"] * carries["slur_stop"]
        bits += [f" sticking={carries['sticking']}"] if carries["sticking"] else []
        bits += [f" lyric={t}" for t in carries["lyrics"].values()]
        voice, staff = _voice(note)
        if voice != "1":
            bits.append(f" v{voice}")
        if frame.staves > 1:
            bits.append(f" s{staff}")
        out.append("".join(bits))
    return out


def _stated(measure: ET.Element) -> list[str]:
    out = []
    for attributes in measure.findall("attributes"):
        for time in attributes.findall("time"):
            out.append(f"time {time.findtext('beats')}/{time.findtext('beat-type')}")
        for key in attributes.findall("key"):
            out.append(f"key {key.findtext('fifths')}")
        for clef in attributes.findall("clef"):
            out.append(f"clef {clef.findtext('sign')}{clef.findtext('line') or ''}"
                       + (f" staff {clef.get('number')}" if clef.get("number") else ""))
    for grouping in measure.findall("grouping"):
        if grouping.get("member-of") == front_matter.MOVEMENT:
            said = {f.get("type"): (f.text or "").strip() for f in grouping.findall("feature")}
            out.append(f"movement {said.get('title') or said.get('number') or ''}".strip())
    for node in texts.of_bar(measure):
        out.append(f"{texts.kind_of(node)} {node.get('placement', 'above')}: {texts.spelled(node)}")
    for node in measure.findall("direction") + measure.findall("harmony"):
        if node.tag == "harmony" or (texts.kind_of(node) is None and not _movement_mark(node)):
            kind, said = signs.kind_of(node)
            if kind != "other":
                out.append(f"{kind} {said}")
    lines = signs.barlines_of(measure)
    out += [f"barline {lines['right']}"] if lines["right"] != "normal" else []
    out += ["repeat begins"] if lines["repeat_start"] else []
    out += [f"repeat ends, {lines['repeat_end']} times"] if lines["repeat_end"] else []
    out += [f"ending {lines['ending']}"] if lines["ending"] else []
    return out


def record(parent: ET.ElementTree, tree: ET.ElementTree, ops: list[dict], said: list[str],
           parent_id: str = "") -> dict:
    """What an edit did, for a machine: the operations as they were given,
    and every bar a person touched as it was and as it is.

    `tree` still carries its marks.  A bar's `measure` is its index in the
    new version, `was` its index in the version edited (None for a bar put
    in); `removed` lists the bars taken out, by their index in the version
    edited.  `before` and `after` are the bar's notes one to a line.
    """
    before = {p.get("id"): (p.findall("measure"), frames(p)) for p in _parts(parent)}
    bars = []
    for part in _parts(tree):
        old_measures, old_frames = before.get(part.get("id"), ([], []))
        for index, (measure, frame) in enumerate(zip(part.findall("measure"), frames(part))):
            if measure.get(EDITED) is None:
                continue
            was = _int(measure.get(WAS))
            state = bar_state(measure, frame)
            entry = {"part": part.get("id"), "measure": index, "was": was,
                     "number": measure.get("number"),
                     "before": None, "after": _told(measure, frame),
                     "stated": _stated(measure),
                     "adds_up": state["adds_up"], "expected": str(state["expected"]),
                     "length": str(state["length"])}
            if was is not None and was < len(old_measures):
                entry["before"] = _told(old_measures[was], old_frames[was])
                entry["stated_before"] = _stated(old_measures[was])
            bars.append(entry)
    kept = {w for p in _parts(tree) for w in origins(tree, p.get("id")) if w is not None}
    count = len(_parts(parent)[0].findall("measure")) if _parts(parent) else 0
    return {"format": 1, "parent": parent_id,
            "ops": [{**op, "said": text} for op, text in zip(ops, said)],
            "bars": bars, "removed": [k for k in range(count) if k not in kept],
            "flags": [f for f in flags(tree, only_edited=True)]}


def follow_doubts(doubts: list[dict], parent: ET.ElementTree, tree: ET.ElementTree) -> list[dict]:
    """Every doubt at the bar it was about after bars went in or came out: a
    doubt names its bar by index, and the indices have moved.  A doubt whose
    bar was taken out names no bar any more."""
    each = {p.get("id"): {w: k for k, w in enumerate(origins(tree, p.get("id"))) if w is not None}
            for p in (_parts(tree) if tree.getroot().get(APART) else _parts(tree)[:1])}
    now = next(iter(each.values()), {})
    if not tree.getroot().get(APART) and all(k == w for w, k in now.items()) and len(now) == len(origins(tree)) and \
            len(now) == (len(_parts(parent)[0].findall("measure")) if _parts(parent) else 0):
        return [dict(d) for d in doubts]
    old = {p.get("id"): [m.get("number") for m in p.findall("measure")] for p in _parts(parent)}
    new = {p.get("id"): [m.get("number") for m in p.findall("measure")] for p in _parts(tree)}
    first = _parts(tree)[0].get("id") if _parts(tree) else None
    out = []
    for doubt in doubts:
        doubt = dict(doubt)
        index = doubt.get("measure")
        if isinstance(index, int):
            part = doubt.get("part") if doubt.get("part") in new else first
            if many_bars.moved(doubt, each.get(part, now).get):
                doubt["number"] = None if doubt["measure"] is None else new[part][doubt["measure"]]
                out.append(doubt)
                continue
            at = each.get(part, now).get(index)
            if at is None:
                doubt["measure"] = doubt["number"] = None
            else:
                was = old.get(part, [])
                if index < len(was) and doubt.get("number") == was[index]:
                    doubt["number"] = new[part][at]
                doubt["measure"] = at
        out.append(doubt)
    return out


def spans(pages: list[dict], tree: ET.ElementTree, part: str | None = None) -> list[dict]:
    """The sidecar's pages ({"page", "first_measure", "measures"}) for the
    file after an edit: a bar put in belongs to the page of the bar before it."""
    if page_spans.apart(pages):         # each printed part counts its own bars
        made = {}
        for part in {span.get("part") for span in pages}:
            mine = [k for k, span in enumerate(pages) if span.get("part") == part]
            alone = [{key: v for key, v in pages[k].items() if key != "part"} for k in mine]
            made.update(zip(mine, spans(alone, tree, part)))
        return [{**made[k], "part": span.get("part")} for k, span in enumerate(pages)]
    was = origins(tree, part)

    def page_of(index: int | None) -> int | None:
        if index is None:
            return None
        for k, span in enumerate(pages):
            if span["first_measure"] <= index < span["first_measure"] + span["measures"]:
                return k
        return None

    held: list[int | None] = []
    for w in was:
        k = page_of(w)
        held.append(k if k is not None else (held[-1] if held else None))
    if held and held[0] is None:
        first = next((k for k in held if k is not None), 0)
        held = [first if k is None else k for k in held]
    if part is not None:            # the empty bars that fill a printed part up are on no page of it
        bars = _part(tree, part).findall("measure")
        for k in range(len(bars) - 1, -1, -1):
            if page_of(was[k]) is not None or not _fills(bars[k]):
                break
            held[k] = None
    out = []
    for k, span in enumerate(pages):
        mine = [i for i, h in enumerate(held) if h == k]
        out.append({**span, "first_measure": mine[0] if mine else
                    (out[-1]["first_measure"] + out[-1]["measures"] if out else 0),
                    "measures": len(mine)})
    return out


def scan_page(pages: list[dict], tree: ET.ElementTree, measure: int,
              part: str | None = None) -> int | None:
    """The page of the scan a bar of the edited file was read from."""
    made = page_spans.of_part(spans(pages, tree), part, page_spans.ids_of(tree)) if pages else []
    for span in made:
        if span["first_measure"] <= measure < span["first_measure"] + span["measures"]:
            return span.get("page")
    return None


# ------------------------------------------------------ the file for a screen


def note_id(part: int, measure: int, note: int) -> str:
    return f"n-{part}-{measure}-{note}"


def measure_id(part: int, measure: int) -> str:
    return f"m-{part}-{measure}"


def with_ids(tree: ET.ElementTree) -> ET.ElementTree:
    """A copy to draw, every bar and note carrying an id that says where it
    is in the file; Verovio keeps them on what it draws.  Marks taken off."""
    drawn = finish(copy.deepcopy(tree))
    for p, part in enumerate(_parts(drawn)):
        for m, measure in enumerate(part.findall("measure")):
            measure.set("id", measure_id(p, m))
            for n, note in enumerate(measure.findall("note")):
                note.set("id", note_id(p, m, n))
    return drawn


def _as_is(element: ET.Element) -> str:
    """An element and everything in it written out, the same for two
    elements only where `ET.tostring` writes them the same (it is a little
    stricter: an empty text is not no text).  What `model` knows a bar it
    has gone through before by: `ET.tostring` of the bars of a page took
    11.6 ms a press in Pyodide on the stress part, this 7 (2026-12-11).  A
    string and not the tuples, which would be kept for every bar."""
    return repr(_parts_of(element))


def _parts_of(element: ET.Element) -> tuple:
    return (element.tag, tuple(element.attrib.items()), element.text, element.tail,
            tuple(map(_parts_of, element)))


def model(tree: ET.ElementTree, only: set[str] | None = None, kept: dict | None = None,
          known: dict | None = None) -> list[dict]:
    """Bars as the editor needs them: what each is read under, whether it
    adds up, and its notes in file order.  `only` keeps the bars with these
    ids (the ones on the page shown).  `kept` is for the next call: a bar that
    is, and is read, as it was then is not gone through again.  `known`, by
    part id, is what a part was counted as already: {"layers", "joined"}."""
    out = []
    wanted = None if only is None else {int(one.split("-")[1]) for one in only}
    for p, part in enumerate(_parts(tree)):
        if wanted is not None and p not in wanted:
            continue
        counted = (known or {}).get(part.get("id"))
        joined = counted["joined"] if counted else dict(signs.rests_joined(part))
        octaves = part.find(".//octave-shift") is not None
        names = counted["layers"] if counted else passages.layers(part)
        measures = part.findall("measure")
        for m, (measure, frame) in enumerate(zip(measures, frames(part))):
            if only is not None and measure_id(p, m) not in only:
                continue
            # (what stands under an octave line is told by the bars before)
            key = None if kept is None or octaves else (
                p, m, joined.get(m, 0), repr(frame), repr(names), _as_is(measure))
            if key is not None and key in kept:
                out.append(kept[key])
                _lines_of(out[-1], measures, m)
                continue
            state = bar_state(measure, frame)
            events = []
            above = raised(part, m) if octaves else {}
            every = measure.findall("note")
            looks = _looks(measure, frame, measure_id(p, m))
            cursor = Fraction(0)
            last = Fraction(0)
            index = -1
            for element in measure:
                if element.tag == "backup":
                    cursor = max(Fraction(0), cursor - Fraction(
                        _int(element.findtext("duration"), 0) or 0, frame.divisions))
                    continue
                if element.tag == "forward":
                    cursor += Fraction(_int(element.findtext("duration"), 0) or 0, frame.divisions)
                    continue
                if element.tag != "note":
                    continue
                index += 1
                note = element
                grace, chord = _is_grace(note), _is_chord(note)
                length = Fraction(_int(note.findtext("duration"), 0) or 0, frame.divisions)
                onset = last if chord else cursor
                if not chord and not grace:
                    last = cursor
                    cursor += length
                where = _position(note)
                if where is not None:       # where it stands, not what it sounds
                    where -= 7 * above.get(id(note), 0)
                pitch = note.find("pitch")
                mod = note.find("time-modification")
                roll = note.find("notations/ornaments/tremolo")
                ties = {t.get("type") for t in note.findall("tie")}
                voice, staff = _voice(note)
                events.append({
                    "id": note_id(p, m, index), "i": index, "rest": _is_rest(note),
                    "chord": chord, "grace": grace, "whole_bar": _whole_bar(note),
                    "voice": voice, "staff": staff, "position": where,
                    "layer": names.get((voice, staff), 1),
                    "spelled": _spelled(note), "unpitched": note.find("unpitched") is not None,
                    "alter": (_int(pitch.findtext("alter"), 0) or 0) if pitch is not None else None,
                    "accidental": note.findtext("accidental"),
                    "type": (note.findtext("type") or "").strip() or None,
                    "dots": len(note.findall("dot")),
                    "head": (note.findtext("notehead") or "").strip() or "normal",
                    "cue": note.find("cue") is not None,
                    "tie_start": "start" in ties, "tie_stop": "stop" in ties,
                    "tuplet": [_int(mod.findtext("actual-notes")), _int(mod.findtext("normal-notes"))]
                    if mod is not None else None,
                    "tremolo": (_int(roll.text, 3) or 3) if roll is not None else 0,
                    "fermata": note.find("notations/fermata") is not None,
                    "beam": looks.get(id(every[_group(every, index)[0]]), (None, None))[0],
                    "bracket": looks.get(id(every[_group(every, index)[0]]), (None, None))[1],
                    "onset": str(onset), "length": str(length),
                    **signs.on_note([every[k] for k in _group(every, index)])})
            out.append({
                "id": measure_id(p, m), "part": part.get("id"), "p": p, "measure": m,
                "was": _int(measure.get(WAS)), "edited": measure.get(EDITED) is not None,
                "number": measure.get("number"), "time": list(frame.time) if frame.time else None,
                "keys": {str(k): v for k, v in frame.keys.items()},
                "clefs": {str(k): list(v) for k, v in frame.clefs.items()},
                # A staff of fewer lines keeps its bottom line where it was.
                "tops": {str(s): top_line(frame.clefs.get(s)) - 2 * (5 - frame.lines.get(s, 5))
                         for s in range(1, frame.staves + 1)},
                "lines": {str(s): frame.lines.get(s, 5) for s in range(1, frame.staves + 1)},
                "staves": frame.staves, "expected": str(state["expected"]),
                "length": str(state["length"]), "adds_up": state["adds_up"],
                "voices": state["voices"], "events": events, "texts": texts.listing(measure),
                "signs": signs.of_bar(part, m, frame), "barlines": signs.barlines_of(measure),
                "multi_rest": joined.get(m, 0), "pickup": measure.get("implicit") == "yes",
                "break": breaks.chosen_at(measure)})
            _lines_of(out[-1], measures, m)
            if key is not None:
                kept[key] = out[-1]
    return out


def _lines_of(one: dict, measures: list[ET.Element], m: int) -> None:
    """The dashed lines after texts that begin or end in a bar (`texts.line_ends`),
    as `dashed`.  Said again on every call, kept bar or not: the other end
    is in another bar, which may have changed."""
    if measures[m].find("direction/direction-type/dashes") is not None:
        one["dashed"] = texts.line_ends(measures, m)
    elif "dashed" in one:
        del one["dashed"]


# The operations that keep a bar full, the ones over a whole passage and the
# signs are written with what is above, and put themselves in `_APPLY`.
from . import blank, breaks, passages, signs  # noqa: E402,F401

_APPLY["break"] = breaks._op_break      # where a line or a page begins, as a person sets it
_APPLY["relayout"] = breaks._op_relayout    # the lines laid out again; the file is not changed
OPS = tuple(_APPLY)
