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

from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import notes as notes_mod
from . import score_xml, stems, witness
from .frame import _ACCIDENTALS
from .one_line import _place, _spell
from .same_clef import _to, middle

LEAST = 7           # steps between the height given and the head's: a misjudged height is 1 or 2 off
FAR, ON = 13, 10    # a note is another staff's at this many steps from its own and this near the other
OFF, UNSURE = 0.7, 0.78     # in such a system, a height this far from the box and no surer is the box's


def _is_note(token: dict) -> bool:
    return str(witness._value(token, "cls") or "").startswith("note_")


def may_be(reading: dict) -> bool:
    """Whether a page has systems of several staves and a note given a height
    far off its staff: what every other page is passed over by."""
    staves, systems = reading.get("staves") or 0, reading.get("systems") or 0
    return bool(systems and staves > systems and not staves % systems) and any(
        isinstance(t, dict) and _is_note(t) and abs(witness._value(t, "pos") or 0) >= FAR
        for t in (reading.get("tokens") or {}).values())


def measured(reading: dict) -> dict:
    """`reading` (tokens with boxes) with each such note's `pos` set to its
    place on the staff it stands on, and the note among that staff's tokens;
    `was` keeps what the engine gave: (rows further down the system its own
    staff is, the height).  The same reading where there is none."""
    from .recognize.engines import opens_line
    from .rest_counts import lines_of

    if not may_be(reading):
        return reading
    staves = reading["staves"]
    size = staves // reading["systems"]
    tokens = reading["tokens"]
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
                bar[k] = (key, {**token, "sign": _sign_of(token["box"], lines[row][1], signs)})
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
        by_bar: dict[tuple[str, int], list[tuple[int, dict]]] = {}
        for (row, index), tokens in sorted(bars.items()):
            by_bar.setdefault((here[row][0].get("id", ""), index), []).extend((row, t) for t in tokens)
        done: dict[str, list[int]] = {}
        left: dict[str, list[int]] = {}
        count: dict[str, int] = {}
        for (name, index), tokens in sorted(by_bar.items(), key=lambda one: one[0][1]):
            moved = [(row - token["was"][0], row, token) for row, token in tokens
                     if isinstance(token.get("was"), tuple)]
            if not moved:
                continue
            part = next(p for p in parts if p.get("id", "") == name)
            measure = part.findall("measure")[index]

            def clef_of(number: int) -> str | None:
                return (held.get((name, number)) or {}).get(index)

            pairs = _pairs(measure, moved, here, clef_of)
            for note, number, by, sign in pairs or ():
                _to(note, by, False)
                if sign:
                    rhythm._set(note, "accidental", _ACCIDENTALS[sign][1], _BEFORE)
                if len(here) > 1:
                    score_xml.put_staff(note, number)
            laid = _laid_out(measure, tokens, here, clef_of, _length(part, index),
                             rhythm._divisions(part, index))
            if pairs is None and not laid:
                left.setdefault(name, []).append(index)
                continue
            _sounds(measure, _fifths(part, index))
            count[name] = count.get(name, 0) + len(moved)
            done.setdefault(name, []).append(index)
        for name, at in done.items():
            doubts.append(_said(tree, span, name, at, count[name]))
        doubts += [_said(tree, span, name, [index], None) for name, at in left.items() for index in at]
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


def _length(part: ET.Element, index: int) -> Fraction | None:
    """A bar's length in quarters, by the time in force."""
    found = None
    for measure in part.findall("measure")[:index + 1]:
        for time in measure.findall("attributes/time"):
            try:
                found = Fraction(int(time.findtext("beats") or ""), int(time.findtext("beat-type") or "")) * 4
            except (ValueError, ZeroDivisionError):
                found = None
    return found


def _laid_out(measure: ET.Element, tokens: Sequence[tuple[int, dict]],
              here: Sequence[tuple[ET.Element, int]], clef_of, length: Fraction | None,
              divisions: int) -> bool:
    """Write a bar whose beams go between the staves as the one voice it is:
    the heads over one another are struck together, one such column after
    another, where the columns at their printed values fill the bar and nothing
    else is in it.  Half the bars of two printed pages (2027-01-01) had a chord
    of the lower staff beside the next note of the upper.  The heads' own notes
    are kept with all that hangs on them, and a head the engine boxed and did
    not write is written.  False, and nothing touched, where the bar is not so."""
    from . import rhythm

    heads, beams = [], []
    for row, token in tokens:
        name = str(witness._value(token, "cls") or "")
        if witness._real(token) < witness.REAL:
            continue
        if name.startswith(("rest_", "mRest", "multiRest", "tuplet", "mRpt", "note_")) and (
                not _is_note(token) or "box" not in token):
            return False
        if _is_note(token):
            heads.append((row, token))
        elif name == "beam" and "box" in token:
            beams.append(token["box"])
    notes = [n for n in measure.findall("note") if n.find("rest") is None]
    if not heads or length is None or len(notes) > len(heads) or any(
            n.find("grace") is not None or n.find("time-modification") is not None or n.find("pitch") is None
            for n in notes) or any(t.get("sign") is None and "sign" not in t for _r, t in heads) \
            or any(here[row][0] is not here[heads[0][0]][0] or clef_of(here[row][1]) in (None, "percussion")
                   for row, _t in heads):
        return False
    wide = sorted(t["box"][2] - t["box"][0] for _r, t in heads)[len(heads) // 2]
    columns: list[list[tuple[int, dict]]] = []
    for row, token in sorted(heads, key=lambda one: one[1]["box"][0]):
        if columns and token["box"][0] - columns[-1][0][1]["box"][0] < 0.7 * wide:
            columns[-1].append((row, token))
        else:
            columns.append([(row, token)])
    values = [{(str(witness._value(t, "cls"))[5:], int(witness._value(t, "dots") or 0)) for _r, t in column}
              for column in columns]
    if any(len(value) != 1 for value in values) or len(columns) < 2:
        return False
    values = [value.pop() for value in values]
    if any(name not in stems.LENGTH for name, _dots in values):
        return False
    lengths = [stems.LENGTH[name] * (2 - Fraction(1, 2 ** dots)) for name, dots in values]
    if sum(lengths) != length or any((each * divisions).denominator != 1 for each in lengths):
        return False

    def place(row: int, token: dict) -> int:
        return middle(clef_of(here[row][1])) + (witness._value(token, "pos") or 0)

    others = _beside(measure)
    pool = list(notes)
    made: dict[int, ET.Element] = {}
    for exact in (True, False):         # its own note first; then any left over
        for column in columns:
            for row, token in column:
                if id(token) in made:
                    continue
                own = next((n for n in pool if not exact or (
                    int(n.findtext("staff") or 1) == here[row][1]
                    and _place(n.findtext("pitch/step") or "", n.findtext("pitch/octave") or "")
                    == place(row, token))), None)
                if own is not None:
                    pool.remove(own)
                    made[id(token)] = own
    boxed = sum(1 for _r, t in heads if t["sign"])
    printed = sum(1 for _r, t in tokens if witness._value(t, "cls") in _ACCIDENTALS
                  and witness._real(t) >= witness.REAL)
    levels = [_beams(columns, k, beams, values) for k in range(len(columns))]
    fresh: list[ET.Element] = []
    starts: list[int] = []
    at = Fraction(0)
    for k, column in enumerate(columns):
        starts.append(int(at * divisions))
        for n, (row, token) in enumerate(sorted(column, key=lambda one: place(*one))):
            note = made.get(id(token))
            if note is None:
                note = ET.Element("note")
            for tag in ("chord", "rest", "pitch", "duration", "voice", "type", "dot", "stem", "staff", "beam"):
                for old in note.findall(tag):
                    note.remove(old)
            if n:
                ET.SubElement(note, "chord")
            pitch = ET.SubElement(note, "pitch")
            step, octave = _spell(place(row, token))
            ET.SubElement(pitch, "step").text, ET.SubElement(pitch, "octave").text = step, octave
            ET.SubElement(note, "duration").text = str(int(lengths[k] * divisions))
            ET.SubElement(note, "voice").text = "1"
            ET.SubElement(note, "type").text = values[k][0]
            for _ in range(values[k][1]):
                ET.SubElement(note, "dot")
            if token.get("stem"):
                ET.SubElement(note, "stem").text = token["stem"]
            if boxed >= printed or token["sign"]:       # every sign on the page is some head's here
                rhythm._set(note, "accidental", _ACCIDENTALS[token["sign"]][1] if token["sign"] else None, ())
            ET.SubElement(note, "staff").text = str(here[row][1])
            for level, text in enumerate(levels[k] if not n else (), start=1):
                beam = ET.SubElement(note, "beam", number=str(level))
                beam.text = text
            note[:] = sorted(note, key=lambda child: _ORDER.index(child.tag) if child.tag in _ORDER else len(_ORDER))
            fresh.append(note)
        at += lengths[k]
    _put(measure, fresh, starts, others)
    return True


_ORDER = ("grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument", "voice",
          "type", "dot", "accidental", "time-modification", "stem", "notehead", "notehead-text", "staff",
          "beam", "notations", "lyric", "play")


def _beams(columns, k: int, beams: Sequence[Sequence[float]], values) -> list[str]:
    """What each of a column's beams does there, from the boxes of the beams."""
    def under(j: int) -> set[int]:
        if not 0 <= j < len(columns):
            return set()
        x1, x2 = min(t["box"][0] for _r, t in columns[j]), max(t["box"][2] for _r, t in columns[j])
        return {n for n, b in enumerate(beams) if b[0] - 0.5 * (x2 - x1) <= (x1 + x2) / 2 <= b[2] + 0.5 * (x2 - x1)}

    def many(j: int) -> int:
        return max(0, stems.VALUES.index(values[j][0]) - stems.VALUES.index("quarter")) \
            if 0 <= j < len(columns) else 0

    before, after = under(k) & under(k - 1), under(k) & under(k + 1)
    out = []
    for level in range(1, many(k) + 1):
        left, right = bool(before) and many(k - 1) >= level, bool(after) and many(k + 1) >= level
        if not before and not after:
            break
        out.append("continue" if left and right else "end" if left else "begin" if right
                   else "backward hook" if before else "forward hook")
    return out


def _beside(measure: ET.Element) -> list[tuple[int, ET.Element]]:
    """What stands among a bar's music and is none of it, each at its time."""
    at, out = 0, []
    for child in measure:
        if child.tag in ("note", "backup", "forward"):
            if child.find("chord") is None:
                length = score_xml._count(child.findtext("duration"))
                at += -length if child.tag == "backup" else length
        elif child.tag not in ("print", "barline") and not (child.tag == "attributes" and not at):
            out.append((at, child))
    return sorted(out, key=lambda one: one[0])


def _put(measure: ET.Element, notes: Sequence[ET.Element], starts: Sequence[int],
         others: list[tuple[int, ET.Element]]) -> None:
    """`notes` in place of the measure's music; `others` (`_beside`) stay at
    their time, before the note struck then or after it."""
    for child in list(measure):
        if child.tag in ("note", "backup", "forward") or any(child is one for _at, one in others):
            measure.remove(child)
    where = next((k for k, child in enumerate(measure)
                  if child.tag == "barline" and child.get("location", "right") == "right"), len(measure))
    column = -1
    for note in notes:
        if note.find("chord") is None:
            column += 1
            while others and others[0][0] <= starts[column]:
                measure.insert(where, others.pop(0)[1])
                where += 1
        measure.insert(where, note)
        where += 1
    for _at, child in others:
        measure.insert(where, child)
        where += 1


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
            "number": measures[at[0]].get("number")}
    if count is not None:
        return {**base, "kind": "written-as-printed", "resolved": "written where the heads stand",
                "detail": f"{count} note(s) on this page under beams that go from one staff to the "
                          "other were read at their height over the other staff, octaves off; they "
                          f"are written where their heads stand (bars {names})"}
    return {**base, "kind": "detections-differ", "resolved": "",
            "detail": "notes under beams that go from one staff to the other were read at their "
                      f"height over the other staff, and are octaves off in the reading"}
