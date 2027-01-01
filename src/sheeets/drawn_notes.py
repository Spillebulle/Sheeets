"""The file's clefs, note values, tuplets and beams set to what a drawn page draws.

After `drawn_bars` the file holds the bars the page draws.  Here each bar is
held against what `stems` reads off the drawing for it:

- **The clef in force** (`clefs`).  The first engine writes the clef at the
  head of a line and leaves out most that stand in the middle of one, so every
  bar from there to the line's end was under the wrong clef.
- **The notes' values, the rests and the tuplets** (`values`), where the
  columns drawn fill the metre drawn in exactly one way and the file's notes
  are those columns' heads one for one.  A head drawn that the file has no note
  for is written too, and only then: its place on the staff is measured, its
  value is its stem's and its beams', and the bar adds up with it.
- **Fermatas** over a column, known now which that is.
- **Beams** (`beams`), as they are drawn, across a barline too.

Each is a resolved doubt.  One part of one staff, one voice in the bar: where
a bar is not read whole it is left as it was.  A scan has no drawing and is
not touched.  Pure functions over a tree, readings and layers.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn, drawn_bars, frame, one_line, rhythm, ruled, stems, tuplet_brackets, vector, witness

KIND = frame.KIND
CLEF = "clef written as the original draws it"
VALUED = drawn_bars.VALUED
NOTE_PUT_IN = "a note written in as the original draws it"
BEAMED = "beams written as the original draws them"
PERCUSSION = ("percussion", 2, 0)
_CLEF = re.compile(r"clef_([GFC])(\d)(?:_(8|15)([ab]))?$")
_STEPS = "CDEFGAB"
_TIME = (*rhythm._BEFORE_TIME,)
_STEM = (*_TIME, "time-modification", "stem", "notehead", "notehead-text", "staff")


@dataclass
class Here:
    """One printed bar and the file's bar it is."""

    st: stems.Staff
    placed: drawn_bars.Placed
    index: int
    metre: tuple[int, int] | None
    read: stems.Bar | None = None
    file: list[ET.Element | None] = field(default_factory=list)  # each column's (first) note


# ------------------------------------------------------------- what is where

def _indices(placed: Sequence[drawn_bars.Placed], measures: Sequence[ET.Element]
             ) -> list[int] | None:
    """The file's bar each printed bar of a line is.  A bar put in and the
    second half of one cut have no token of the reading on them; they stand
    where the count from their neighbours puts them, and every bar that is
    given has to agree with that count (a bar put in may be given too:
    `drawn_bars._put_in_since`)."""
    starts, at = [], 0
    for p in placed:
        starts.append(at)
        at += p.bar.count or 1
    first = {p.index + p.cut - start for p, start in zip(placed, starts) if p.index is not None}
    if len(first) != 1:
        return None
    base = first.pop()
    out = [base + start for start in starts]
    if base < 0 or base + at > len(measures):
        return None
    for p, index in zip(placed, out):
        fresh = (measures[index].get("id") or "").startswith(witness.PUT_IN)
        if (p.index is None or p.cut > 0) and not fresh:
            return None
    return out


def _clef_seen(name: str) -> frame.Clef | None:
    if name.startswith("clef_perc"):
        return PERCUSSION
    match = _CLEF.match(name)
    if not match:
        return None
    octaves = {"8": 1, "15": 2}.get(match[3], 0) * (1 if match[4] == "a" else -1)
    return match[1], int(match[2]), octaves


def _middle(clef: frame.Clef) -> int | None:
    return 34 if clef[0] == "percussion" else frame._middle(clef)


def _clef_written(node: ET.Element) -> frame.Clef | None:
    if (node.findtext("sign") or "").strip() == "percussion":
        return PERCUSSION
    return frame._clef_written(node)


# ------------------------------------------------------------------- the clefs

def _wanted(lines: Sequence[Sequence[Here]], classes: Mapping[ruled.Key, str]
            ) -> dict[int, tuple[frame.Clef, bool]]:
    """Measure index -> (the clef the page has in force there, whether it was
    changed to in the middle of the line).  A clef before a bar's first note
    or rest is that bar's, one after its last the next bar's; from one that
    stands between them to the line's end nothing is known."""
    out: dict[int, tuple[frame.Clef, bool]] = {}
    for line in lines:
        held, middle = None, False
        for k, here in enumerate(line):
            bar = here.placed.bar
            sounds = [stems.near(g) for g in bar.glyphs
                      if classes.get(g.key, "").startswith(("note", "rest", "mRest"))
                      and abs(g.y - here.st.line.y) <= 8 * here.st.line.space]
            if not sounds:                 # a multi-bar rest's line, or a sign with no name
                sounds = [(bar.x0 + bar.x1) / 2]
            after = None
            for g in sorted(bar.glyphs, key=lambda g: g.x):
                clef = _clef_seen(classes.get(g.key, ""))
                if clef is None or abs(g.y - here.st.line.y) > 2.5 * here.st.line.space:
                    continue
                if g.x < min(sounds):
                    held, middle = clef, k > 0
                elif g.x > max(sounds):
                    after = clef
                else:
                    held = after = None
                    break
            if held is not None:
                for index in range(here.index, here.index + (bar.count or 1)):
                    out[index] = (held, middle)
            if after is not None:
                held, middle = after, True
    return out


def _accidental(name: str) -> int | None:
    if "sharp" in name:
        return 2 if "dsharp" in name else 1
    if "flat" in name:
        return -2 if "dflat" in name else -1
    if "natural" in name:
        return 0
    match = re.match(r"keySig_\d([sf])$", name)
    return None if not match else 1 if match[1] == "s" else -1


def _accidentals(here: Here, cols: Sequence[stems.Column], classes: Mapping[ruled.Key, str]
                 ) -> dict[int, int]:
    """id(head) -> the alteration printed before it."""
    space, out = here.st.line.space, {}
    heads = [g for c in cols for g in c.heads]
    for g in here.placed.bar.glyphs:
        alter = _accidental(classes.get(g.key, ""))
        if alter is None:
            continue
        right = [h for h in heads if abs(h.y - g.y) <= 0.3 * space
                 and -0.3 * space <= h.x - g.right <= 4 * space]
        if right:
            out[id(min(right, key=lambda h: h.x))] = alter
    return out


_NAMES = {2: "double-sharp", 1: "sharp", 0: "natural", -1: "flat", -2: "flat-flat"}


def _pitch(note: ET.Element, count: int, alter: int | None, printed: bool) -> None:
    """Make a note the pitch `count` steps up, altered so; unpitched where
    `alter` is None.  An accidental is written where one is `printed`."""
    old = next((e for e in note if e.tag in ("pitch", "unpitched")), None)
    at = list(note).index(old) if old is not None else sum(
        1 for e in note if e.tag in ("grace", "cue", "chord"))
    if old is not None:
        note.remove(old)
    step, octave = _STEPS[count % 7], str(count // 7)
    if alter is None:
        node = ET.Element("unpitched")
        ET.SubElement(node, "display-step").text = step
        ET.SubElement(node, "display-octave").text = octave
    else:
        node = ET.Element("pitch")
        ET.SubElement(node, "step").text = step
        if alter:
            ET.SubElement(node, "alter").text = str(alter)
        ET.SubElement(node, "octave").text = octave
    note.insert(at, node)
    rhythm._set(note, "accidental", _NAMES.get(alter) if printed and alter is not None else None,
                tuple(tag for tag in _TIME if tag != "accidental"))


def _notes_of(measure: ET.Element) -> list[list[ET.Element]]:
    """The measure's sounding notes, each with its chord."""
    out: list[list[ET.Element]] = []
    for note in measure.findall("note"):
        if note.find("rest") is not None:
            continue
        if note.find("chord") is not None and out:
            out[-1].append(note)
        else:
            out.append([note])
    return out


def _respell(here: Here, measure: ET.Element, cols: Sequence[stems.Column] | None, steps: int,
             clef: frame.Clef, fifths: int, classes: Mapping[ruled.Key, str], apply: bool) -> bool:
    """Each note of the bar at the same place on the staff under `clef`.  To
    a percussion clef nothing has to be read; under a pitched one each note's
    accidental is the one drawn before it, or before the last one on its line
    in the bar, or the key's, so every note has to be a head drawn.  False,
    and nothing changed, where they are not."""
    groups = _notes_of(measure)
    notes = [note for group in groups for note in group]
    if any(rhythm._height(note) is None for note in notes):
        return False
    if clef[0] == "percussion":
        if apply:
            for note in notes:
                _pitch(note, rhythm._height(note) + steps, None, False)
        return True
    if not notes:
        return True
    sounding = [c for c in cols or () if c.rest is None]
    if len(sounding) != len(groups) or any(len(c.heads) != len(g)
                                           for c, g in zip(sounding, groups)):
        return False
    printed = _accidentals(here, sounding, classes)
    held: dict[int, int] = {}
    middle = _middle(clef)
    todo = []
    for c, group in zip(sounding, groups):
        for head, place, note in zip(c.heads, c.places, sorted(group, key=rhythm._height)):
            count = rhythm._height(note) + steps
            if count != middle + place:
                return False
            if id(head) in printed:
                held[count] = printed[id(head)]
            todo.append((note, count, held.get(count, frame._key_alter(_STEPS[count % 7], fifths)),
                         id(head) in printed))
    if apply:
        for one in todo:
            _pitch(*one)
    return True


def clefs(part: ET.Element, lines: Sequence[Sequence[Here]],
          cols: Mapping[int, Sequence[stems.Column]], classes: Mapping[ruled.Key, str]
          ) -> list[dict]:
    """Set the clef drawn where the file is under another, from a change in
    the middle of a line on, and each note at its place under it."""
    measures = part.findall("measure")
    wanted = _wanted(lines, classes)
    by_index = {here.index: here for line in lines for here in line}
    page_of, last = {}, None
    for index in range(len(measures)):
        last = by_index[index].placed.page if index in by_index else last
        page_of[index] = last
    written: list[frame.Clef | None] = []
    keys: list[int] = []
    single: list[bool] = []
    changes: list[bool] = []
    clef, key, one = None, 0, False
    for measure in measures:
        node, later = frame._file_clefs(measure, 1, False)
        if node is not None:
            clef = _clef_written(node)
        text = (measure.findtext("attributes/key/fifths") or "").strip()
        if text.lstrip("-").isdigit():
            key = int(text)
        text = (measure.findtext("attributes/staff-details/staff-lines") or "").strip()
        if text.isdigit():
            one = text == "1"
        written.append(clef)
        keys.append(key)
        single.append(one)
        changes.append(later is not None)
        if later is not None:
            clef = _clef_written(later)
    out: list[dict] = []
    index = 0
    while index < len(measures):
        have, (want, middle) = written[index], wanted.get(index, (None, False))
        if have is None or want is None or have == want or not middle or single[index] \
                or changes[index] or _middle(have) is None or _middle(want) is None:
            index += 1
            continue
        end = index
        while end + 1 < len(measures) and written[end + 1] == have and not changes[end + 1] \
                and not single[end + 1] and wanted.get(end + 1, (None, False))[0] == want:
            end += 1
        steps = _middle(want) - _middle(have)
        run = range(index, end + 1)

        def respell(apply: bool) -> list[int]:
            return [i for i in run if not _respell(by_index.get(i), measures[i], cols.get(i), steps,
                                                   want, keys[i], classes, apply)]

        bars = f"bar {measures[index].get('number')}" if index == end else \
            f"bars {measures[index].get('number')}-{measures[end].get('number')}"
        name = "percussion" if want == PERCUSSION else frame._clef_name(want)
        was = "percussion" if have == PERCUSSION else frame._clef_name(have)
        fields = {"page": page_of.get(index), "part": part.get("id"), "staff": None,
                  "measure": index, "number": measures[index].get("number")}
        left = respell(False)
        if left:
            out.append({**fields, "kind": witness.KIND, "resolved": "",
                        "detail": f"the original draws a {name} clef in the middle of the line, for "
                                  f"{bars}, and the reading has them under the {was} clef; the notes "
                                  f"of bar {measures[left[0]].get('number')} could not be held "
                                  "against the heads drawn, so nothing was changed",
                        "suggestions": [f"the {name} clef from here, each note at the same place "
                                        "on the staff under it"]})
            index = end + 1
            continue
        following = measures[end + 1] if end + 1 < len(measures) else None
        respell(True)
        for i in run:
            if i == index:
                frame._write_clef(measures[i], 1, False, want)
            else:
                _drop(measures[i], "clef")
        if following is not None:
            node, _later = frame._file_clefs(following, 1, False)
            if node is None:
                frame._write_clef(following, 1, False, have)
            elif _clef_written(node) == want \
                    and following.find("attributes/staff-details") is None:
                _drop(following, "clef")       # where the engine saw the clef at last
        out.append({**fields, "kind": KIND, "resolved": CLEF, "suggestions": [],
                    "detail": f"the original draws a {name} clef in the middle of the line, for "
                              f"{bars}, and the reading had them under the {was} clef: the clef is "
                              "set and each note is at the same place on the staff under it"
                              + (", with the accidentals drawn" if want != PERCUSSION else
                                 ", unpitched")})
        index = end + 1
    return out


def _drop(measure: ET.Element, tag: str) -> None:
    for attributes in measure.findall("attributes"):
        for node in attributes.findall(tag):
            attributes.remove(node)
        if not len(attributes):
            measure.remove(attributes)


# ----------------------------------------------------- the values and the rests

@dataclass
class Item:
    """A note (with its chord) or rest of the file, and what stands before it."""

    before: list[ET.Element]
    notes: list[ET.Element]
    onset: Fraction
    rest: bool = False


def _items(measure: ET.Element, divisions: int) -> tuple[list[Item], list[ET.Element]] | None:
    """(the bar's notes and rests in order, what stands after the last); None
    where it has a second voice or a change inside it.  A gap (`<forward>`)
    and a hidden rest are rests of the file's that the page has none for."""
    out: list[Item] = []
    waiting: list[ET.Element] = []
    at = Fraction(0)
    for child in measure:
        if child.tag in ("print", "barline"):
            continue
        if child.tag == "backup":
            return None
        if child.tag == "attributes":
            if out:
                return None
        elif child.tag == "forward" or child.tag == "note":
            chord = child.tag == "note" and child.find("chord") is not None
            if chord and out and not out[-1].rest:
                out[-1].notes.append(child)
                continue
            rest = child.tag == "forward" or child.find("rest") is not None
            out.append(Item(waiting, [child], at, rest))
            waiting = []
            if child.tag == "forward" or child.find("grace") is None:
                at += Fraction(frame._ticks(child), divisions)
        else:
            waiting.append(child)
    return out, waiting


def _match(here: Here, items: Sequence[Item], cols: Sequence[stems.Column]
           ) -> tuple[dict[int, int], set[int], int | None] | None:
    """(column -> the file's item it is, the columns the file has no note for,
    how many steps over the middle line's height 0 is); None unless every note
    of the file is a head drawn, in the order they stand and each as far over
    the lowest."""
    sounding = [k for k, c in enumerate(cols) if c.rest is None]
    notes = [k for k, item in enumerate(items) if not item.rest]
    missing: set[int] = set()
    if len(sounding) != len(notes):
        heads = [g for k in sounding for g in cols[k].heads]
        _pairs, loose, free = drawn_bars._pair(here.placed, heads)
        unread = {id(g) for g in free}
        missing = {k for k in sounding if all(id(g) in unread for g in cols[k].heads)}
        if loose or len(unread) != sum(len(cols[k].heads) for k in missing):
            return None
        sounding = [k for k in sounding if k not in missing]
        if len(sounding) != len(notes):
            return None
    shifts = set()
    for k, n in zip(sounding, notes):
        heights = [rhythm._height(note) for note in items[n].notes]
        if None in heights or len(heights) != len(cols[k].heads):
            return None
        shifts.update(h - p for h, p in zip(sorted(heights), cols[k].places))
    if len(shifts) > 1:
        return None
    out = dict(zip(sounding, notes))
    # The rests between the same two notes, in order, where they are one value.
    edges = [(-1, -1), *sorted(out.items()), (len(cols), len(items))]
    for (a, i), (b, j) in zip(edges, edges[1:]):
        free_items = list(range(i + 1, j))
        for k in range(a + 1, b):
            if cols[k].rest is None:
                continue
            same = [n for n in free_items if _rest_value(items[n]) == (cols[k].value, cols[k].dots)]
            if same:
                out[k] = same[0]
                free_items = [n for n in free_items if n > same[0]]
    return out, missing, shifts.pop() if shifts else None


def _rest_value(item: Item) -> tuple[str, int] | None:
    rest = item.notes[0]
    if rest.tag != "note" or rest.get("print-object") == "no" \
            or rest.find("rest").get("measure") == "yes":
        return None
    return (rest.findtext("type") or "").strip(), len(rest.findall("dot"))


def _ratio(note: ET.Element) -> Fraction:
    node = note.find("time-modification")
    if node is None:
        return Fraction(1)
    try:
        return Fraction(int(node.findtext("normal-notes")), int(node.findtext("actual-notes")))
    except (TypeError, ValueError, ZeroDivisionError):
        return Fraction(1)


def _as_drawn(items: Sequence[Item], read: stems.Bar, match: Mapping[int, int], divisions: int
              ) -> bool:
    """The file's bar already is the bar drawn."""
    if len(match) != len(read.columns) or len(items) != len(read.columns):
        return False
    at = Fraction(0)
    ends = {g.first: "start" for g in read.groups} | {g.last: "stop" for g in read.groups}
    for k, c in enumerate(read.columns):
        item = items[match[k]]
        first = item.notes[0]
        if item.onset != at or (first.find("grace") is not None) != c.grace:
            return False
        marks = [t.get("type") for t in first.findall("notations/tuplet")]
        if marks != ([ends[k]] if k in ends else []):
            return False
        if not c.grace:
            for note in item.notes:
                if (note.findtext("type") or "").strip() != c.value \
                        or len(note.findall("dot")) != c.dots or _ratio(note) != c.ratio \
                        or frame._ticks(note) != c.length * divisions:
                    return False
        at += c.length
    return True


def _notations(note: ET.Element) -> ET.Element:
    found = note.find("notations")
    if found is None:
        found = ET.Element("notations")
        note.insert(sum(1 for child in note if child.tag in drawn._BEFORE_NOTATIONS), found)
    return found


def _dress(note: ET.Element, c: stems.Column, bar: stems.Bar, k: int, divisions: int,
           first: bool) -> None:
    """Give a note or rest the time and the tuplet of its column."""
    if c.grace:
        drawn_bars._small(note, True, 0)
        return
    changed = (note.findtext("type") or "").strip() != c.value \
        or len(note.findall("dot")) != c.dots
    drawn_bars._small(note, False, int(c.length * divisions))
    if changed:
        rhythm._set(note, "type", c.value, ("grace", "chord", "pitch", "unpitched", "rest",
                                            "duration", "tie", "instrument", "voice"))
        for dot in note.findall("dot"):
            note.remove(dot)
        at = list(note).index(note.find("type")) + 1
        for _dot in range(c.dots):
            note.insert(at, ET.Element("dot"))
    for old in note.findall("time-modification"):
        note.remove(old)
    for notations in note.findall("notations"):
        for mark in notations.findall("tuplet"):
            notations.remove(mark)
        if not len(notations):
            note.remove(notations)
    group = bar.groups[c.group] if c.group is not None else None
    if group is not None:
        node = ET.Element("time-modification")
        ET.SubElement(node, "actual-notes").text = str(group.number)
        ET.SubElement(node, "normal-notes").text = str(group.normal)
        if group.unit != c.value:
            ET.SubElement(node, "normal-type").text = group.unit
        at = max([i + 1 for i, child in enumerate(note) if child.tag in _TIME] or [0])
        note.insert(at, node)
    if not first:
        return
    if group is not None and k in (group.first, group.last):
        mark = ET.Element("tuplet", {"type": "start" if k == group.first else "stop"})
        if k == group.first:
            mark.set("bracket", "yes" if group.bracket else "no")
            mark.set("placement", "above" if group.above else "below")
        _notations(note).insert(0, mark)


def _fresh(c: stems.Column, shift: int, pitched: bool, fifths: int,
           shapes: Mapping[ruled.Key, str]) -> list[ET.Element]:
    """The notes of a column no reading holds."""
    out = []
    for k, (head, place) in enumerate(zip(c.heads, c.places)):
        note = ET.Element("note")
        if c.grace:
            ET.SubElement(note, "grace")
        if k:
            ET.SubElement(note, "chord")
        count = shift + place
        _pitch(note, count, frame._key_alter(_STEPS[count % 7], fifths) if pitched else None, False)
        if not c.grace:
            ET.SubElement(note, "duration").text = "0"      # set with the bar's
        ET.SubElement(note, "voice").text = "1"
        ET.SubElement(note, "type").text = c.value
        for _dot in range(c.dots):
            ET.SubElement(note, "dot")
        if c.stem is not None:
            ET.SubElement(note, "stem").text = "up" if head.y - c.stem.y0 > c.stem.y1 - head.y \
                else "down"
        if shapes.get(head.key, "normal") != "normal":
            ET.SubElement(note, "notehead").text = shapes[head.key]
        out.append(note)
    return out


def _write(measure: ET.Element, read: stems.Bar, items: Sequence[Item],
           after: Sequence[ET.Element], match: Mapping[int, int],
           fresh: Mapping[int, list[ET.Element]], divisions: int) -> list[ET.Element]:
    """Write the bar as its columns; returns each column's first note.  What
    stood before a note or rest stands before it still, and what stood before
    one the page has not, at the place in the bar that had."""
    head = [c for c in measure if c.tag in ("print", "attributes")
            or c.tag == "barline" and c.get("location") == "left"]
    tail = [c for c in measure if c.tag == "barline" and c.get("location") != "left"]
    before: dict[int, list[ET.Element]] = {}
    column_of = {n: k for k, n in match.items()}
    at = 0
    for n, item in enumerate(items):
        at = column_of.get(n, at)
        before.setdefault(min(at, len(read.columns)), []).extend(item.before)
        at = at + 1 if n in column_of else at
    body: list[ET.Element] = []
    firsts = []
    for k, c in enumerate(read.columns):
        body.extend(before.get(k, ()))
        if k in match:
            notes = items[match[k]].notes
        elif c.rest is None:
            notes = fresh[k]
        else:
            rest = ET.Element("note")
            ET.SubElement(rest, "rest")
            ET.SubElement(rest, "duration").text = "0"
            ET.SubElement(rest, "voice").text = "1"
            ET.SubElement(rest, "type").text = c.value
            for _dot in range(c.dots):
                ET.SubElement(rest, "dot")
            notes = [rest]
        for h, note in enumerate(notes):
            _dress(note, c, read, k, divisions, h == 0)
        body.extend(notes)
        firsts.append(notes[0])
    body.extend(before.get(len(read.columns), ()))
    body.extend(after)
    for child in list(measure):
        measure.remove(child)
    measure.extend([*head, *body, *tail])
    return firsts


def _shapes(found: Sequence[tuple[Here, list[Item], Mapping[int, int]]]) -> dict[ruled.Key, str]:
    """What notehead the file has for each head character."""
    votes: dict[ruled.Key, Counter] = {}
    for here, items, match in found:
        for k, n in match.items():
            c = here.read.columns[k]
            if c.rest is None and len(c.heads) == 1:
                votes.setdefault(c.heads[0].key, Counter())[
                    (items[n].notes[0].findtext("notehead") or "normal").strip()] += 1
    out = {}
    for key, counted in votes.items():
        shape, n = counted.most_common(1)[0]
        if n >= 3 and n >= 0.9 * sum(counted.values()):
            out[key] = shape
    return out


def _told(read: stems.Bar, measure: ET.Element, missing: Sequence[int]) -> str:
    said = []
    for g in read.groups:
        said.append(f"{g.number} in the time of {g.normal}"
                    + (" in a bracket" if g.bracket else " under a beam"))
    rests = [c.value for c in read.columns if c.rest is not None]
    if rests:
        said.append(f"rest(s): {', '.join(rests)}")
    for k in missing:
        c = read.columns[k]
        said.append(("a small " if c.grace else "an eighth " if c.value == "eighth"
                     else f"a {c.value} ") + "head, number "
                    f"{1 + sum(1 for o in read.columns[:k] if o.rest is None)} from the left, "
                    "that no reading held")
    return "; ".join(said)


# ------------------------------------------------------------------- the beams

def _beams_of(note: ET.Element) -> list[str]:
    return [(b.text or "").strip() for b in
            sorted(note.findall("beam"), key=lambda b: b.get("number", "1"))]


def _set_beams(note: ET.Element, joined: Sequence[str]) -> None:
    for old in note.findall("beam"):
        note.remove(old)
    at = max([i + 1 for i, child in enumerate(note) if child.tag in _STEM] or [0])
    for level, text in enumerate(joined, 1):
        node = ET.Element("beam", {"number": str(level)})
        node.text = text
        note.insert(at, node)
        at += 1


def close_open(part: ET.Element) -> list[ET.Element]:
    """No beam left open and none ended that was never begun: each run of a
    voice's beam is closed up, one that goes on over a barline too.  Returns
    the measures changed."""
    runs: dict[tuple, list[tuple[ET.Element, ET.Element, ET.Element]]] = {}
    changed: list[ET.Element] = []

    def close(key: tuple) -> None:
        run = runs.pop(key, [])
        for k, (measure, note, beam) in enumerate(run):
            if len(run) > 1:
                text = "begin" if k == 0 else "end" if k == len(run) - 1 else "continue"
            elif key[-1] == "1" or note.find("beam[@number='1']") is None:
                text = None
            else:
                text = "forward hook" if (beam.text or "").strip() == "begin" else "backward hook"
            if text is None:
                note.remove(beam)
            elif (beam.text or "").strip() != text:
                beam.text = text
            else:
                continue
            if not any(measure is m for m in changed):
                changed.append(measure)

    for measure in part.findall("measure"):
        for note in measure.findall("note"):
            if note.find("rest") is not None or note.find("chord") is not None:
                continue
            small = note.find("grace") is not None
            voice = ((note.findtext("voice") or "1").strip(),
                     (note.findtext("staff") or "1").strip(), small)
            held = {b.get("number", "1") for b in note.findall("beam")}
            for key in [k for k in runs if k[:-1] == voice and k[-1] not in held]:
                close(key)                 # a note outside the beam ends it
            for beam in note.findall("beam"):
                key = (*voice, beam.get("number", "1"))
                text = (beam.text or "").strip()
                if text not in ("begin", "continue", "end"):
                    close(key)
                    continue
                if text == "begin":
                    close(key)
                runs.setdefault(key, []).append((measure, note, beam))
                if text == "end":
                    close(key)
    for key in list(runs):
        close(key)
    return changed


# ------------------------------------------------------------- the whole of it

def as_drawn(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
             layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Write what the pages draw of clefs, values, rests, tuplets, fermatas
    and beams into `tree`, in place; returns the fields of each doubt."""
    placed = _placed(tree, spans, readings, layers, boxes)
    if placed is None:
        return []
    part, measures, classes, signs, rows, value = placed
    cols: dict[int, list[stems.Column]] = {}
    for row in rows:
        for here in row:
            bar = here.placed.bar
            if bar.count != 1 or not stems.heads_of(here.st, bar, signs):
                continue
            found = stems.columns(here.st, bar, signs, lambda g: value.get(id(g)))
            if found:
                cols[here.index] = found
            if here.metre is not None:
                here.read = stems.bar_of(here.st, bar, signs, here.metre,
                                         lambda g: value.get(id(g)))
    doubts = clefs(part, rows, cols, classes)
    moved = {d["measure"] for d in doubts if d["resolved"] == CLEF}
    if moved:
        doubts += _keys(tree, measures, moved, {here.index: here.placed.page
                                                for row in rows for here in row})
    doubts += _values(tree, part, rows, classes)
    doubts += _fermatas(part, rows, classes)
    doubts += _beams(part, rows, layers, cols)
    return doubts


def _placed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
            layers: Mapping[int, vector.Layer],
            boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]):
    """(part, measures, classes, signs, each line's bars as `Here`, each
    head's value as the first engine read it) of a one-staff file on drawn
    pages; None where there is no such thing to hold the file against."""
    parts = tree.getroot().findall("part")
    if len(parts) != 1 or len(witness._staves(tree)) != 1 or not layers:
        return None
    part = parts[0]
    measures = part.findall("measure")
    lines = ruled.lines_of(layers, boxes, [span.page for span in spans])
    classes = ruled.classes_of(layers, boxes)
    given = drawn_bars.place(tree, spans, readings, lines, classes)
    metres = drawn_bars._metres(given)
    signs = stems.Signs(classes, *stems.tuplet_numbers(layers, classes))
    rows: list[list[Here]] = []
    seen, value = [], {}
    for line, placed in given:
        indices = _indices(placed, measures) if placed else None
        if indices is None:
            continue
        st = stems.staff(layers[line.page], line)
        rows.append([Here(st, p, index, metres.get(id(p.bar)))
                     for p, index in zip(placed, indices)])
        for here in rows[-1]:
            pairs, _loose, _free = drawn_bars._pair(here.placed,
                                                    stems.heads_of(st, here.placed.bar, signs))
            for token, head in pairs:
                word = str(witness._value(token, "cls") or "").split("_", 1)[-1]
                value[id(head)] = word
                seen.append((st, here.placed.bar, head, word))
    stems.learn(signs, seen)
    return part, measures, classes, signs, rows, value


def brackets(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
             layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]
             ) -> dict[int, list[bool | None]]:
    """measure index -> whether each tuplet number the page draws in that bar
    stands in a bracket, left to right (`tuplet_brackets.drawn`; None: not
    told).  Only bars with a number drawn."""
    placed = _placed(tree, spans, readings, layers, boxes)
    if placed is None:
        return {}
    _part, _measures, _classes, signs, rows, _value = placed
    out: dict[int, list[bool | None]] = {}
    for row in rows:
        for here in row:
            if here.placed.bar.count != 1:
                continue
            runs = sorted(stems._runs(here.st, here.placed.bar, signs), key=lambda r: r[1])
            if runs:
                out[here.index] = [tuplet_brackets.drawn(here.st.layer.strokes, middle, y,
                                                         signs.size, here.st.line.space)
                                   for _number, middle, y, _tight in runs]
    return out


def _keys(tree: ET.ElementTree, measures: Sequence[ET.Element], moved: set[int],
          page_of: Mapping[int, int]) -> list[dict]:
    """The key follows the clefs now set: none under a percussion clef, and
    no sign of the change in the middle of a line, where the page draws none."""
    out = [{"page": page_of.get(d["measure"]), "staff": None, **d}
           for d in one_line.no_key_when_unpitched(tree)]
    for index in {d["measure"] for d in out} & moved:
        for node in measures[index].findall("attributes/key"):
            if not one_line._fifths(node):
                node.set("print-object", "no")
    return out


def _fields(part: ET.Element, here: Here, detail: str, resolved: str) -> dict:
    measure = part.findall("measure")[here.index]
    return {"page": here.placed.page, "part": part.get("id"), "staff": None,
            "measure": here.index, "number": measure.get("number"), "kind": KIND,
            "detail": detail, "resolved": resolved, "suggestions": []}


def _values(tree: ET.ElementTree, part: ET.Element, rows: Sequence[Sequence[Here]],
            classes: Mapping[ruled.Key, str]) -> list[dict]:
    measures = part.findall("measure")
    divisions = frame._divisions([part])[0]
    held = []                              # (here, items, match)
    wrong = []
    keys, unpitched = _in_force(measures)
    for here in (here for row in rows for here in row if here.read is not None):
        found = _items(measures[here.index], divisions[here.index])
        if found is None or any(mark.get("type") in ("start", "stop")
                                for mark in measures[here.index].iter("tremolo")):
            continue
        items, after = found
        matched = _match(here, items, here.read.columns)
        if matched is None:
            continue
        match, missing, shift = matched
        if missing:
            printed = _accidentals(here, here.read.columns, classes)
            if shift is None:
                shift = _height_of_middle(measures, here.index)
            near = {p for k in missing for p in here.read.columns[k].places}
            if shift is None or not unpitched[here.index] and any(
                    p in near and id(g) in printed for c in here.read.columns
                    for g, p in zip(c.heads, c.places)):
                continue                   # what it sounds hangs on an accidental
        held.append((here, items, match))
        if missing or not _as_drawn(items, here.read, match, divisions[here.index]):
            wrong.append((here, items, after, match, missing, shift))
        else:
            here.file = [items[match[k]].notes[0] for k in range(len(here.read.columns))]
    if not wrong:
        return []
    shapes = _shapes(held)
    factor = math.lcm(*[(c.length * divisions[here.index]).denominator
                        for here, *_rest in wrong for c in here.read.columns])
    was = {here.index: rhythm._say(rhythm._as_written(measures[here.index], 1,
                                                      divisions[here.index]))
           for here, *_rest in wrong}
    if factor > 1:
        rhythm._restate(tree, factor)
        divisions = frame._divisions([part])[0]
    out = []
    for here, items, after, match, missing, shift in wrong:
        fresh = {k: _fresh(here.read.columns[k], shift, not unpitched[here.index],
                           keys[here.index], shapes) for k in missing}
        here.file = _write(measures[here.index], here.read, items, after, match, fresh,
                           divisions[here.index])
        metre = here.metre
        out.append(_fields(
            part, here,
            "the stems, beams, flags, rests and tuplet numbers the original draws in this bar fill "
            f"its {metre[0]}/{metre[1]} exactly in one way, and the reading had it otherwise: each "
            "note is written at the value drawn"
            + (f" ({told})" if (told := _told(here.read, measures[here.index], sorted(missing)))
               else "") + f".  The reading held {was[here.index]}",
            NOTE_PUT_IN if missing else VALUED))
    return out


def _in_force(measures: Sequence[ET.Element]) -> tuple[list[int], list[bool]]:
    """(the key, whether the clef is a percussion clef) at each bar's head."""
    keys, unpitched, key, now = [], [], 0, False
    for measure in measures:
        node, later = frame._file_clefs(measure, 1, False)
        if node is not None:
            now = _clef_written(node) == PERCUSSION
        text = (measure.findtext("attributes/key/fifths") or "").strip()
        key = int(text) if text.lstrip("-").isdigit() else key
        keys.append(key)
        unpitched.append(now)
        if later is not None:
            now = _clef_written(later) == PERCUSSION
    return keys, unpitched


def _height_of_middle(measures: Sequence[ET.Element], index: int) -> int | None:
    """The height of the middle line, for a bar with no other note to say it."""
    clef, lines = None, 5
    for measure in measures[:index + 1]:
        node, _later = frame._file_clefs(measure, 1, False)
        clef = _clef_written(node) if node is not None else clef
        text = (measure.findtext("attributes/staff-details/staff-lines") or "").strip()
        lines = int(text) if text.isdigit() else lines
    if clef is None:
        return None
    return one_line.LINE if lines == 1 else _middle(clef)


def _fermatas(part: ET.Element, rows: Sequence[Sequence[Here]], classes: Mapping[ruled.Key, str]
              ) -> list[dict]:
    """A fermata over a column of a bar whose columns are known."""
    out = []
    for here in (here for row in rows for here in row if here.file):
        space = here.st.line.space
        for g in here.placed.bar.glyphs:
            if classes.get(g.key) != "fermata":
                continue
            away, k = min((abs(stems.near(g) - c.x), k)
                          for k, c in enumerate(here.read.columns) if not c.grace)
            if away > 1.2 * space or any(drawn._has_fermata(n) for n in here.file):
                continue
            drawn._add_fermata(here.file[k])
            what = "rest" if here.read.columns[k].rest is not None else "note"
            out.append(_fields(part, here, f"the original draws a fermata over a {what} of this bar and "
                                           "the reading had none: written on it", drawn.FERMATA_DRAWN))
    return out


def _paired(part: ET.Element, here: Here, columns: Sequence[stems.Column]
            ) -> list[ET.Element | None] | None:
    """Each column's first note of the file, in a bar whose values were not
    read whole (`stems.bar_of` found no one way to fill it, or the file has
    other values) but whose every note is a head drawn, in order
    (`_match`); None for a column the file has no note for, and None
    altogether where the bar's notes and the columns do not pair."""
    measure = part.findall("measure")[here.index]
    found = _items(measure, 1)
    if found is None:
        return None
    items, _after = found
    matched = _match(here, items, columns)
    if matched is None or matched[1]:
        return None
    match = matched[0]
    # Each note at the value its stem's beams and flags give: a column whose
    # beams were not seen is worth a quarter, and its notes would lose the
    # beams the page draws (a finding piece: twelve bars of dotted eighths
    # and sixteenths written with none).
    if any((items[match[k]].notes[0].findtext("type") or "").strip() != c.value
           for k, c in enumerate(columns) if k in match and c.rest is None and not c.grace):
        return None
    return [items[match[k]].notes[0] if k in match else None for k in range(len(columns))]


def _beams(part: ET.Element, rows: Sequence[Sequence[Here]],
           layers: Mapping[int, vector.Layer], cols: Mapping[int, Sequence[stems.Column]]
           ) -> list[dict]:
    """The beams drawn, in every bar whose columns are known and pair with
    the file's notes (read whole, or every note a head drawn: `_paired`);
    then no beam of the file left open."""
    touched: dict[int, list[Here]] = {}
    for row in rows:
        known = [(here, here.read.columns, here.file) if here.file else
                 (here, cols[here.index], paired) for here in row
                 if here.file or here.index in cols
                 and (paired := _paired(part, here, cols[here.index])) is not None]
        stems.join(known[0][0].st, [columns for _here, columns, _notes in known]) if known else None
        for here, columns, firsts in known:
            differs = False
            for c, note in zip(columns, firsts):
                if note is not None and c.rest is None and _beams_of(note) != c.joined:
                    _set_beams(note, c.joined)
                    differs = True
            if differs:
                touched.setdefault(here.placed.page, []).append(here)
    measures = part.findall("measure")
    at = {id(m): k for k, m in enumerate(measures)}
    by_index = {here.index: here for row in rows for here in row}
    for measure in close_open(part):
        here = by_index.get(at[id(measure)])
        if here is not None and here not in touched.get(here.placed.page, []):
            touched.setdefault(here.placed.page, []).append(here)
    out = []
    for _page, heres in sorted(touched.items()):
        heres.sort(key=lambda here: here.index)
        numbers = ", ".join(str(measures[here.index].get("number")) for here in heres)
        out.append(_fields(part, heres[0],
                           f"the beams of {len(heres)} bar(s) of this page were not the ones it "
                           f"draws, or were left open, and are set to them: bar(s) {numbers}.  No "
                           "note's time changes", BEAMED))
    return out


def settle(doubts: Sequence, found: Sequence[Mapping]) -> None:
    """Mark the doubts this has answered, in the bars it wrote."""
    valued = {d["measure"] for d in found if d["resolved"] in (VALUED, NOTE_PUT_IN)}
    put_in = {d["measure"] for d in found if d["resolved"] == NOTE_PUT_IN}
    held = {d["measure"] for d in found if d["resolved"] == drawn.FERMATA_DRAWN}
    for doubt in doubts:
        if doubt.resolved:
            continue
        if doubt.kind == drawn_bars.HEAD_UNREAD and doubt.measure in put_in:
            doubt.resolved = "the note is written as the original draws it"
        elif doubt.kind == rhythm.KIND and doubt.measure in valued:
            doubt.resolved = "the bar is written at the values the original draws"
        elif doubt.kind == drawn.SEEN_NOT_WRITTEN and doubt.measure in held \
                and "fermata" in doubt.detail:
            doubt.resolved = "the fermata is written where the original draws it"
