"""Notes the first engine measured from the staff beside the one they stand on.

On a part of two staves whose beams go from one staff to the other, the engine
boxes each head where it is and writes it on the staff it stands on, but gives
its height counted from the staff the beam began on: a chord in the bass staff
came back at 17 and 21 steps under the treble staff's middle line, and its
writer put those heights under the bass clef, three octaves too low.  On the
pages of one ninety-page book of mallet parts that print such beams (2027-01-01)
that was every note of the lower staff, 168 on three pages; on 445 other pieces
none.

Other heads of the same chords it left on the upper staff, 14 to 24 steps under it.

The height is taken from the head's own box and the lines of the staff it stands
on, only where the one given is a whole staff off (`LEAST`) or the head stands
on another staff of its system (`FAR`, `ON`).  The readings are mended as they
are loaded (`measured`), the file once (`as_printed`), before anything is held
against it.

Pure functions over a reading with boxes and a tree.
"""

from __future__ import annotations

from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import notes as notes_mod
from . import score_xml, witness
from .frame import _ACCIDENTALS
from .same_clef import _place, _to, middle

LEAST = 7           # steps between the height given and the head's: a misjudged height is 1 or 2 off
FAR, ON = 13, 10    # a note is another staff's at this many steps from its own and this near the other
OFF, UNSURE = 0.7, 0.78     # in such a system, a height this far from the box and no surer is the box's


def _is_note(token: dict) -> bool:
    return str(witness._value(token, "cls") or "").startswith("note_")


def measured(reading: dict) -> dict:
    """`reading` (tokens with boxes) with each such note's `pos` set to its
    place on the staff it stands on, and the note among that staff's tokens;
    `was` keeps what the engine gave: (rows further down the system its own
    staff is, the height).  The same reading where there is none."""
    from .recognize.engines import opens_line
    from .rest_counts import lines_of

    staves, systems = reading.get("staves") or 0, reading.get("systems") or 0
    if not systems or staves <= systems or staves % systems:
        return reading
    size = staves // systems
    tokens = reading.get("tokens") or {}
    if not any(isinstance(t, dict) and _is_note(t) and "box" in t
               and abs(witness._value(t, "pos") or 0) >= LEAST for t in tokens.values()):
        return reading
    lines = lines_of(reading)
    bars: list[list[list[tuple[str, dict]]]] = []       # row -> bar -> its tokens, the bar's own first
    before: list[tuple[str, dict]] = []
    for key, token in tokens.items():
        if isinstance(token, dict) and witness._value(token, "cls") == "measure":
            if opens_line(token) or not bars:
                bars.append([])
            bars[-1].append([(key, token)])
        elif bars:
            bars[-1][-1].append((key, token))
        else:
            before.append((key, token))
    if len(lines) != staves or len(bars) != staves:
        return reading
    signs = [t for t in tokens.values() if isinstance(t, dict) and "box" in t
             and witness._value(t, "cls") in _ACCIDENTALS and witness._real(t) >= 0.5]
    changed: set[int] = set()       # the systems with such notes
    for row in range(staves):
        for at, bar in enumerate(bars[row]):
            for item in list(bar):
                key, token = item
                if not isinstance(token, dict) or not _is_note(token) or "box" not in token \
                        or "was" in token:
                    continue
                given = witness._value(token, "pos") or 0
                heights = [_height(token["box"], line) for line in lines]
                own = min(range(staves), key=lambda k: abs(heights[k]))
                if own == row:
                    if abs(given - heights[row]) < LEAST:
                        continue
                elif own // size != row // size or abs(heights[row]) < FAR or abs(heights[own]) > ON \
                        or len(bars[own]) != len(bars[row]):
                    continue
                changed.add(row // size)
                bar.remove(item)
                sign = _sign_of(token["box"], lines[own][1], signs)
                bars[own][at].append((key, {**token, "was": (own - row, given), "sign": sign,
                                            "pos": {**token["pos"], "v": round(heights[own])}}))
    if not changed:
        return reading
    for row in range(staves):       # and of their neighbours, those it was unsure of by a step or two
        for bar in bars[row] if row // size in changed else ():
            for k, (key, token) in enumerate(bar):
                if not isinstance(token, dict) or not _is_note(token) or "box" not in token or "was" in token:
                    continue
                given, here = witness._value(token, "pos") or 0, _height(token["box"], lines[row])
                if abs(given - here) >= OFF and (token["pos"].get("p") or 1.0) < UNSURE \
                        and round(here) != given:
                    bar[k] = (key, {**token, "was": (0, given), "sign": _sign_of(token["box"], lines[row][1], signs),
                                    "pos": {**token["pos"], "v": round(here)}})
    return {**reading, "tokens": dict([*before, *(item for row in bars for bar in row for item in bar)])}


def _sign_of(head: Sequence[float], space: float, signs: Sequence[dict]) -> str | None:
    """The accidental printed before a head, level with it.  A flat's box
    reaches up its stem: its bowl is what is level."""
    middle_of = (head[1] + head[3]) / 2
    best = None
    for token in signs:
        x1, y1, x2, y2 = token["box"]
        name = witness._value(token, "cls")
        level = y2 - 0.55 * space if "lat" in name else (y1 + y2) / 2
        away = head[0] - x2
        if -0.2 * space <= away <= 3 * space and abs(level - middle_of) <= 0.45 * space \
                and (best is None or away < best[0]):
            best = (away, name)
    return best[1] if best else None


def _height(box: Sequence[float], line: Sequence[float]) -> float:
    """Lines and spaces over a staff's middle line."""
    top, space = line[0], line[1]
    return (top + 2 * space - (box[1] + box[3]) / 2) / (space / 2)


_SHARPS = "FCGDAEB"


def _of_key(step: str, fifths: int) -> int:
    if fifths >= 0:
        return 1 if step in _SHARPS[:fifths] else 0
    return -1 if step in _SHARPS[::-1][:-fifths] else 0


_SIGNS = {text: alter for alter, text in _ACCIDENTALS.values()} | {"sharp-sharp": 2}


_BEFORE = ("dot", "type", "voice", "duration", "tie", "chord", "pitch")       # an accidental comes after these


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]
               ) -> list[dict]:
    """Move the notes of `tree` written from such a height to where their heads
    stand, in place: each keeps its time, value and printed accidental, and one
    with none sounds as the key and the accidentals before it in its bar have
    it.  Returns the doubts, one a page: resolved, and an open one for the bars
    whose notes could not be told apart."""
    staves = witness._staves(tree)
    held = {(staff.part, staff.number): {bar.source: bar.clef for bar in staff.bars}
            for staff in notes_mod.staves(tree)}
    parts = tree.getroot().findall("part")
    from . import rhythm

    doubts = []
    for span in spans:
        reading = readings.get(span.page)
        if not reading or not any(isinstance(t, dict) and "was" in t
                                  for t in (reading.get("tokens") or {}).values()):
            continue
        here = witness.staves_on(staves, span)
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(here), printed, here) or {}
        moved: dict[tuple[str, int], list[tuple[int, int, dict]]] = {}
        for (row, index), tokens in bars.items():
            for token in tokens:
                if isinstance(token.get("was"), tuple):
                    moved.setdefault((here[row][0].get("id", ""), index), []).append(
                        (row - token["was"][0], row, token))
        done: dict[str, list[int]] = {}
        left: dict[str, list[int]] = {}
        count: dict[str, int] = {}
        for (name, index), tokens in sorted(moved.items(), key=lambda one: one[0][1]):
            part = next(p for p in parts if p.get("id", "") == name)
            pairs = _pairs(part.findall("measure")[index], tokens, here,
                           lambda number: (held.get((name, number)) or {}).get(index))
            if pairs is None:
                left.setdefault(name, []).append(index)
                continue
            for note, number, by, sign in pairs:
                _to(note, by, False)
                if sign:
                    rhythm._set(note, "accidental", _ACCIDENTALS[sign][1], _BEFORE)
                if len(here) > 1:
                    score_xml.put_staff(note, number)
            _sounds(part.findall("measure")[index], _fifths(part, index))
            count[name] = count.get(name, 0) + len(pairs)
            done.setdefault(name, []).append(index)
        for name, at in done.items():
            doubts.append(_said(tree, span, name, at, count[name]))
        for name, at in left.items():
            doubts.append(_said(tree, span, name, at, None))
    return doubts


def _pairs(measure: ET.Element, tokens: Sequence[tuple[int, int, dict]],
           here: Sequence[tuple[ET.Element, int]], clef_of):
    """(the note of each token, the staff it stands on, the steps it moves, the
    accidental printed before it):
    found on the staff the engine wrote it on by the height it was given, those
    of one height from left to right; None where there are more of one than of
    the other, or a clef is not known."""
    out = []
    for row, was in sorted({(row, token["was"][1]) for row, _own, token in tokens}):
        mine = sorted(((own, token) for at, own, token in tokens if (at, token["was"][1]) == (row, was)),
                      key=lambda one: one[1]["box"][0])
        number, clef = here[row][1], clef_of(here[row][1])
        if clef in (None, "percussion") or any(here[own][0] is not here[row][0] for own, _t in mine):
            return None
        theirs = [note for note in measure.findall("note") if note.find("pitch") is not None
                  and int(note.findtext("staff") or 1) == number
                  and _place(note.findtext("pitch/step") or "", note.findtext("pitch/octave") or "")
                  == middle(clef) + was]
        if len(mine) != len(theirs):
            return None
        for (own, token), note in zip(mine, theirs):
            under = clef_of(here[own][1])
            if under in (None, "percussion"):
                return None
            out.append((note, here[own][1],
                        middle(under) + (witness._value(token, "pos") or 0) - middle(clef) - was,
                        token.get("sign")))
    return out


def _fifths(part: ET.Element, index: int) -> int:
    found = 0
    for measure in part.findall("measure")[:index + 1]:
        for key in measure.findall("attributes/key/fifths"):
            try:
                found = int((key.text or "0").strip())
            except ValueError:
                pass
    return found


def _sounds(measure: ET.Element, fifths: int) -> None:
    """Each note of a bar some were moved in that prints no accidental sounds as
    the key or the one before it in the bar at its place has it, whichever
    voice that is in; a tied-in one is left.  The others too: a natural the
    engine had on a head a step off was still in force for the next of them."""
    placed, at, last = [], 0, 0
    for child in measure:
        length = score_xml._count(child.findtext("duration"))
        if child.tag == "backup":
            at -= length
        elif child.tag == "forward":
            at += length
        elif child.tag == "note":
            onset = last if child.find("chord") is not None else at
            if child.find("pitch") is not None:
                placed.append((onset, len(placed), child))
            if child.find("chord") is None:
                last, at = at, at + length
    force: dict[tuple[str, str, str], int] = {}
    for _onset, _order, note in sorted(placed, key=lambda one: one[:2]):
        pitch = note.find("pitch")
        spot = (note.findtext("staff") or "1", pitch.findtext("step") or "", pitch.findtext("octave") or "")
        sign = _SIGNS.get((note.findtext("accidental") or "").strip())
        if sign is not None:
            force[spot] = sign
        elif any(tie.get("type") == "stop" for tie in note.findall("tie")):
            continue
        want = force.get(spot, _of_key(spot[1], fifths))
        alter = pitch.find("alter")
        if want == 0:
            if alter is not None:
                pitch.remove(alter)
        else:
            if alter is None:
                alter = ET.Element("alter")
                pitch.insert(1, alter)
            alter.text = str(want)


def _said(tree, span, part: str, at: list[int], count: int | None) -> dict:
    measures = next(p for p in tree.getroot().findall("part") if p.get("id", "") == part).findall("measure")
    names = ", ".join(str(measures[k].get("number")) for k in at)
    base = {"page": span.page, "part": part, "staff": None, "measure": at[0],
            "number": measures[at[0]].get("number"), "bars": at}
    if count is not None:
        return {**base, "kind": "written-as-printed", "resolved": "written where the heads stand",
                "detail": f"{count} note(s) on this page under beams that go from one staff to the "
                          "other were read at their height over the other staff, octaves off; they "
                          f"are written where their heads stand (bars {names})"}
    return {**base, "kind": "detections-differ", "resolved": "",
            "detail": "notes under beams that go from one staff to the other were read at their "
                      f"height over the other staff, and are octaves off in the reading (bars {names})"}
