"""The small signs of a drawn page, each on the note it is drawn at.

Accents and dots, ties, the slash and the value of a grace note, a rolled
chord's arrow, the dashed line after "rall.", and the words over a bar the
first engine's box had ending elsewhere.  Every one is in the PDF's own
drawing to a hair (`vector`), and an engine that read the page as a picture
loses or misplaces a few of each.

Two things have to be known before any of them is believed:

*   **Which note a head drawn is.**  `ruled` has the bars of the page, proved
    by the bar numbers it prints, and `drawn_bars.place` says which of the
    file's each is.  In a bar the heads drawn, in columns from left to right,
    are the file's notes where there are as many, each small where the note
    is a grace note and each as far above the next as the notes are
    (`match`).  Where the file lacks a note the rest are still known if they
    can stand under only one head each.  A bar that fails is left alone.
*   **What a character is.**  No font is looked up: an accent is the
    character the detector's accents stand on (`vector.glyph_classes`), and a
    flag is the flag that other notes of that value have.

Then what the page draws is written, each page's changes one resolved doubt
per sort of sign that names them.  A sign the page does not draw is taken out
only where every character near that note is one that has a name.  On one
part of one staff; a scan has no drawing and is not touched.

Pure functions over a tree, the pages' readings (with boxes) and the layers.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn, drawn_bars, frame, rhythm, ruled, staff_text, vector, witness

KIND = frame.KIND
MOVED = "words put in the bar the page draws them over"

SMALL = drawn_bars.SMALL
# How much of what the detector calls a sign must lie on a character with its
# name before that sort of sign is taken out on the drawing's word.
CONFIRMED = 0.8
# A sign stands this near the middle of its note's head, in staff spaces, and
# this much nearer than to any other's.
OVER, CLEARLY = 0.8, 0.4
# What the detector's articulations are in MusicXML.
ARTICULATIONS = {"artic_acc": "accent", "artic_marc": "strong-accent",
                 "artic_stacc": "staccato", "artic_ten": "tenuto"}
_SAID = {"accent": "accent", "strong-accent": "strong accent", "staccato": "staccato",
         "tenuto": "tenuto"}


# ---------------------------------------------------------------- which note is which

@dataclass
class Column:
    """Heads drawn one over the other, and the file's notes they are: one
    list for each voice that has any, none where that is not known."""

    x: float                               # the middle of its heads
    places: list[float]                    # steps above the middle line
    small: bool
    glyphs: list[vector.Glyph]
    voices: list[list[ET.Element]] = field(default_factory=list)
    led: bool = False                      # by a grace note whose small head has no name

    @property
    def notes(self) -> list[ET.Element]:
        return [note for voice in self.voices for note in voice]


@dataclass
class Bar:
    """A printed bar with its measure in the file, if that is known."""

    line: ruled.Line
    bar: ruled.Bar
    page: int
    index: int | None
    measure: ET.Element | None
    columns: list[Column] = field(default_factory=list)
    tokens: list[dict] = field(default_factory=list)
    rests: list[float] = field(default_factory=list)   # where each rest but a bar's is drawn

    @property
    def known(self) -> bool:
        """Whether every head drawn has its note."""
        return bool(self.columns) and all(column.voices for column in self.columns)


def columns(bar: ruled.Bar, line: ruled.Line, classes: Mapping[ruled.Key, str]) -> list[Column]:
    """The heads a bar draws, gathered into columns, left to right."""
    space = line.space
    heads = [g for g in bar.glyphs if classes.get(g.key, "").startswith("note")]
    usual = max((g.size for b in line.bars for g in b.glyphs
                 if classes.get(g.key, "").startswith("note")), default=0.0)
    out: list[Column] = []
    for g in sorted(heads, key=lambda g: (g.x + g.right) / 2):
        x, small = (g.x + g.right) / 2, g.size < SMALL * usual
        place = (line.y - g.y) / (space / 2)
        last = out[-1] if out else None
        # two notes a step apart stand side by side on one stem
        beside = last is not None and any(abs(abs(place - p) - 1) < 0.3 for p in last.places)
        if last is not None and last.small == small and \
                x - last.x <= (1.25 if beside and not small else 0.5) * space:
            last.places.append(place)
            last.glyphs.append(g)
            continue
        out.append(Column(x, [place], small, [g]))
    return out


def moments(measure: ET.Element) -> list[tuple[int, bool, list[list[ET.Element]]]]:
    """(when, grace, the notes of each voice) of each moment of a measure that
    has notes, in the order they are printed: a grace note before the note it
    leads to.  Time that holds nothing (`<forward>`) in the first voice is a
    moment with no voices: it is where a head is drawn that no reading holds
    (`drawn_bars`)."""
    held: dict[tuple, dict[str, list[ET.Element]]] = {}
    at, graces, voice = 0, Counter(), 0
    key: tuple | None = None
    for child in measure:
        if child.tag == "backup":
            at, voice = at - drawn._ticks(child), voice + 1
        elif child.tag == "forward":
            if not voice:
                held.setdefault((at, 1, 0), {})
            at += drawn._ticks(child)
        elif child.tag == "note":
            rest, grace = child.find("rest") is not None, child.find("grace") is not None
            name = (child.findtext("voice") or str(voice)).strip()
            if child.find("chord") is None:
                key = (at, 0, graces[at, name]) if grace else (at, 1, 0)
                if grace:
                    graces[at, name] += 1
                else:
                    at += drawn._ticks(child)
            if not rest and key is not None and child.get("print-object") != "no":
                held.setdefault(key, {}).setdefault(name, []).append(child)
    return [(when, not big, list(held[when, big, k].values())) for when, big, k in sorted(held)]


def _heights(voices: Sequence[Sequence[ET.Element]]) -> list[int] | None:
    found = [rhythm._height(note) for notes in voices for note in notes]
    return None if None in found else sorted(set(found))


def _alike(column: Column, moment: tuple, shift: int) -> bool:
    heights = _heights(moment[2])
    places = sorted({round(p) for p in column.places})
    return column.small == moment[1] and heights is not None and len(places) == len(heights) \
        and all(h - p == shift for h, p in zip(heights, places))


def _same(drawn_columns: Sequence[Column], found: Sequence[tuple], shift: int) -> bool:
    """Whether as many moments as columns are the same notes: each small where
    its column is and with a head of it (or a gap), and two thirds of all heads
    drawn read.  (A drum kit's chords often lack one of their heads in the file.)"""
    read = heads = 0
    for column, moment in zip(drawn_columns, found):
        if not moment[2] and not column.small:
            continue
        places, heights = {round(p) + shift for p in column.places}, _heights(moment[2])
        if column.small != moment[1] or heights is None or not places & set(heights):
            return False
        read += len(places & set(heights))
        heads += max(len(places), len(heights))
    return 0 < 2 * heads <= 3 * read


def _shift(column: Column, moment: tuple) -> int | None:
    heights = _heights(moment[2])
    return heights[0] - round(min(column.places)) if heights else None


def match(drawn_columns: Sequence[Column], found: Sequence[tuple],
          shifts: Sequence[int] = ()) -> int | None:
    """Give each column the file's notes it is, in place; the shift between
    the file's steps and the page's if every column has its notes, else None.

    Where the page draws more columns than the file has moments (`shifts`:
    what the line's other bars have), a moment is given its column if it can
    stand under no other, with the ones round it in their order."""
    led: set[int] = set()
    gaps = sum(1 for moment in found if not moment[2])
    if gaps and len(found) != len(drawn_columns):
        found = [moment for moment in found if moment[2]]
    if not any(column.small for column in drawn_columns) and len(found) > len(drawn_columns):
        # A small head seen too seldom to have a name: the other notes are known all the same.
        led = {k for k, (_at, grace, _notes) in enumerate(found[:-1]) if grace}
        led = {id(found[k + 1]) for k in led if not found[k + 1][1]}
        found = [moment for moment in found if not moment[1]]
    if not found or len(found) > len(drawn_columns):
        return None
    if len(found) == len(drawn_columns):
        counted = Counter(_shift(c, m) for c, m in zip(drawn_columns, found) if m[2]) or {None: 1}
        shift = max(counted, key=counted.get)
        if shift is None or not _same(drawn_columns, found, shift):
            return None
        for column, moment in zip(drawn_columns, found):
            column.voices, column.led = [list(voice) for voice in moment[2]], id(moment) in led
        return shift
    ways = [way for shift in shifts for way in [_places(drawn_columns, found, shift)] if way]
    if len(ways) != 1:
        return None
    for moment, at in zip(found, ways[0]):
        if at is not None:
            drawn_columns[at].voices = [list(voice) for voice in moment[2]]
            drawn_columns[at].led = id(moment) in led
    return None


def _places(drawn_columns: Sequence[Column], found: Sequence[tuple], shift: int
            ) -> list[int | None] | None:
    """The column of each moment, None for one that could have two; None if
    they cannot all be given one."""
    first, at = [], 0
    for moment in found:                               # as far left as it can stand
        while at < len(drawn_columns) and not _alike(drawn_columns[at], moment, shift):
            at += 1
        if at == len(drawn_columns):
            return None
        first.append(at)
        at += 1
    last, at = [], len(drawn_columns) - 1
    for moment in reversed(found):                     # and as far right
        while not _alike(drawn_columns[at], moment, shift):
            at -= 1
        last.append(at)
        at -= 1
    return [a if a == b else None for a, b in zip(first, reversed(last))]


def bars_of(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
            lines: Sequence[ruled.Line], classes: Mapping[ruled.Key, str]) -> list[list[Bar]]:
    """The bars of each proved line of a piece with their measures and heads,
    in reading order."""
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    out: list[list[Bar]] = []
    for line, placed in drawn_bars.place(tree, spans, readings, lines, classes):
        if placed is None:
            continue
        numbers, at = [], line.first
        for one in placed:
            numbers.append(at)
            at += one.bar.count
        # The second half of a bar cut in two stands behind the first; a bar
        # put in has nothing read in it, and stands where its number says if
        # the line's other bars do.
        found = [None if one.index is None else one.index + one.cut for one in placed]
        bases = {number - index for number, index in zip(numbers, found) if index is not None}
        if len(bases) == 1:
            base = bases.pop()
            found = [number - base for number in numbers]
        row = []
        for one, index in zip(placed, found):
            measure = measures[index] if index is not None and 0 <= index < len(measures) else None
            row.append(Bar(line, one.bar, line.page, index, measure,
                           columns(one.bar, line, classes), one.tokens,
                           [(g.x + g.right) / 2 for g in one.bar.glyphs
                            if classes.get(g.key, "").startswith("rest")
                            and not classes[g.key].startswith("rest_whole")]))
        full = Counter()
        for bar in row:
            if bar.measure is not None and bar.columns:
                shift = match(bar.columns, moments(bar.measure))
                full[shift] += shift is not None
        for bar in row:
            if bar.measure is not None and bar.columns and not bar.known:
                match(bar.columns, moments(bar.measure), [s for s, n in full.items() if n])
        out.append(row)
    return out


# ---------------------------------------------------------------- helpers

def _notations(note: ET.Element) -> ET.Element:
    found = note.find("notations")
    if found is None:
        found = ET.Element("notations")
        note.insert(sum(1 for child in note if child.tag in drawn._BEFORE_NOTATIONS), found)
    return found


def _tidy(note: ET.Element, *inside: str) -> None:
    """Take out notations that hold nothing any more."""
    notations = note.find("notations")
    if notations is None:
        return
    for tag in inside:
        for held in notations.findall(tag):
            if not len(held):
                notations.remove(held)
    if not len(notations):
        note.remove(notations)


def _follows(row: Sequence[Bar], after: Sequence[Bar]) -> bool:
    last, first = row[-1], after[0]
    return last.index is not None and first.index is not None \
        and first.index == last.index + (last.bar.count or 1)


def _name(bar: Bar) -> str:
    return bar.measure.get("number") or str(bar.index + 1)


def _fields(page: int, part: ET.Element, resolved: str, detail: str,
            suggestions: Sequence[str] = ()) -> dict:
    return {"kind": KIND, "page": page, "part": part.get("id"), "measure": None,
            "resolved": resolved, "detail": detail, "suggestions": list(suggestions)}


def _lying(drawn_pages: Mapping[int, vector.Layer], seen: Mapping[int, Sequence],
           keys: set[ruled.Key], name: str) -> bool:
    """Whether the detector's boxes of a class lie on the characters that have
    its name."""
    boxes = lying = 0
    for page, layer in drawn_pages.items():
        mine = [g for g in layer.glyphs if g.key in keys]
        for cls, box in seen.get(page) or ():
            if cls != name:
                continue
            boxes += 1
            slack = 0.1 * (box[3] - box[1]) + 2
            lying += any(box[0] - slack <= g.x <= box[2] + slack
                         and box[1] - slack <= g.y <= box[3] + slack for g in mine)
    return boxes > 0 and lying >= CONFIRMED * boxes


# ---------------------------------------------------------------- the words

def _letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def _direction_of(bar: ET.Element, item: Mapping) -> ET.Element | None:
    """The `<direction>` of a bar that is a text of the sidecar's list."""
    want = _letters(str(item.get("text", "")))
    for node in bar.findall("direction"):
        if node.find("direction-type/rehearsal") is not None:
            said = node.findtext("direction-type/rehearsal") or ""
        elif (node.get("id") or "").startswith(staff_text.ID):
            said = "".join((w.text or "") for w in node.iter()
                           if w.tag in ("words", "per-minute"))
        else:
            continue
        if want and _letters(said) == want:
            return node
    return None


def _height(item: Mapping) -> float:
    return item["box"][3] - item["box"][1]


def words_in_their_bars(part: ET.Element, rows: Sequence[Sequence[Bar]],
                        items: Sequence[dict]) -> list[dict]:
    """Move a text that was given the bar before the one it is printed at.

    `staff_text.bar_at` has the rule and was given the first engine's boxes
    for bars, which end some way off the barline; here it has the barlines
    drawn.  Only to the next bar of the line, and not a metronome mark or
    what is set flush with one: those have a rule of their own there."""
    said: dict[int, list[str]] = defaultdict(list)
    measures = part.findall("measure")
    for item in items:
        if not item.get("written") or item.get("kind") == "rehearsal" \
                or not isinstance(item.get("measure"), int):
            continue
        was = item["measure"]
        row = next((r for r in rows if r[0].page == item["page"]
                    and any(bar.index == was for bar in r)), None)
        beside = [other for other in items if other["page"] == item["page"]
                  and "=" in other["text"] and abs(other["box"][0] - item["box"][0])
                  < 0.3 * _height(item)]
        if row is None or beside:
            continue
        line = row[0].line
        at = next(k for k, bar in enumerate(row) if bar.index == was)
        # (a double barline is the bar's that it opens)
        boxes = [staff_text.Bar((before.bar.x1 if before else bar.bar.x0, line.top, bar.bar.x1,
                                 line.bottom), 0, bar.index, bar.tokens)
                 for before, bar in zip([None, *row], row)]
        found = staff_text.bar_at(staff_text.Printed(item["text"], tuple(item["box"]),
                                                     _height(item)),
                                  (line.top, line.bottom), boxes)
        if found is None or at + 1 == len(row) or found is not boxes[at + 1] \
                or row[at + 1].measure is None:
            continue
        node, target = _direction_of(measures[was], item), row[at + 1].measure
        if node is None:
            continue
        # among the bar's other words by how near the staff each stands
        above = item["placement"] == "above"
        further = [_direction_of(target, other) for other in items
                   if other["page"] == item["page"] and other.get("measure") == row[at + 1].index
                   and other["placement"] == item["placement"]
                   and (other["box"][3] < item["box"][3] if above
                        else other["box"][1] > item["box"][1])]
        places = [k for k, child in enumerate(target)
                  if any(child is other for other in further if other is not None)]
        first = next((k for k, child in enumerate(target)
                      if child.tag in ("note", "forward", "backup")), len(target))
        measures[was].remove(node)
        target.insert(min([*places, first]), node)
        item["measure"] = row[at + 1].index
        said[item["page"]].append(f"“{item['text']}” from bar "
                                  f"{measures[was].get('number')} to {target.get('number')}")
    if said:
        staff_text.renumber(ET.ElementTree(part))
    return [_fields(page, part, MOVED, "words that start at a barline put in the bar it opens: "
                    + "; ".join(found)) for page, found in sorted(said.items())]


# ---------------------------------------------------------------- the whole of it

def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               layers: Mapping[int, vector.Layer], seen: Mapping[int, Sequence],
               items: Sequence[dict] = ()) -> list[dict]:
    """Write the signs the pages draw into `tree`, in place; the fields of the
    doubts that say so.  `items` are the sidecar's `staff_text` ones, each with
    the bar it was written in, and follow a text that is moved."""
    parts = tree.getroot().findall("part")
    if len(parts) != 1 or len(witness._staves(tree)) != 1 or not layers:
        return []
    part = parts[0]
    lines = ruled.lines_of(layers, seen, [span.page for span in spans])
    classes = ruled.classes_of(layers, seen)
    offsets = {key: box for key, (_name, box) in vector.glyph_classes(layers, seen).items()}
    rows = bars_of(tree, spans, readings, lines, classes)
    return [*words_in_their_bars(part, rows, items)]
