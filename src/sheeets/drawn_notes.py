"""The file's clefs, note values, tuplets and beams set to what a drawn page draws.

After `drawn_bars` the file holds the bars the page draws.  Here each bar is
held against what `stems` reads off the drawing for it:

- **The clef in force** (`clefs`).  The first engine writes the clef at the
  head of a line and leaves out most that stand in the middle of one, so every
  bar from there to the line's end was under the wrong clef.

Each is a resolved doubt.  One part of one staff, one voice in the bar: where
a bar is not read whole it is left as it was.  A scan has no drawing and is
not touched.  Pure functions over a tree, readings and layers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn_bars, frame, one_line, rhythm, ruled, stems, vector, witness

KIND = frame.KIND
CLEF = "clef written as the page draws it"
PERCUSSION = ("percussion", 2, 0)
_CLEF = re.compile(r"clef_([GFC])(\d)(?:_(8|15)([ab]))?$")
_STEPS = "CDEFGAB"
_TIME = (*rhythm._BEFORE_TIME,)


@dataclass
class Here:
    """One printed bar and the file's bar it is."""

    st: stems.Staff
    placed: drawn_bars.Placed
    index: int
    metre: tuple[int, int] | None


# ------------------------------------------------------------- what is where

def _indices(placed: Sequence[drawn_bars.Placed], measures: Sequence[ET.Element]
             ) -> list[int] | None:
    """The file's bar each printed bar of a line is.  A bar put in and the
    second half of one cut have no token of the reading on them; they stand
    where the count from their neighbours puts them, and every bar that is
    given has to agree with that count."""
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
        if (p.index is None or p.cut > 0) != fresh:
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
        1 for e in note if e.tag in ("grace", "chord"))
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
                        "detail": f"the page draws a {name} clef in the middle of the line, for "
                                  f"{bars}, and the file has them under the {was} clef; the notes "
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
                    "detail": f"the page draws a {name} clef in the middle of the line, for "
                              f"{bars}, and the file had them under the {was} clef: the clef is "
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




# ------------------------------------------------------------- the whole of it

def as_drawn(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
             layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Write what the pages draw of clefs into `tree`, in place; returns the fields of each doubt."""
    parts = tree.getroot().findall("part")
    if len(parts) != 1 or len(witness._staves(tree)) != 1 or not layers:
        return []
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
    cols: dict[int, list[stems.Column]] = {}
    for row in rows:
        for here in row:
            bar = here.placed.bar
            if bar.count != 1 or not stems.heads_of(here.st, bar, signs):
                continue
            found = stems.columns(here.st, bar, signs, lambda g: value.get(id(g)))
            if found:
                cols[here.index] = found
    doubts = clefs(part, rows, cols, classes)
    moved = {d["measure"] for d in doubts if d["resolved"] == CLEF}
    if moved:
        doubts += _keys(tree, measures, moved, {here.index: here.placed.page
                                                for row in rows for here in row})
    return doubts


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
