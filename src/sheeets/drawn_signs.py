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

from . import drawn, drawn_bars, drawn_lines, frame, rhythm, ruled, staff_text, vector, witness

KIND = frame.KIND
ARTICULATED = "articulation written as the original draws it"
TIED = "ties written as the original draws them"
GRACED = "grace notes written as the original draws them"
ROLLED = "rolled chords written as the original draws them"
DASHED = "how long a change of tempo lasts written as the original draws it"
UNREPEATED = "a repeat the original does not draw taken out"
MOVED = "words put in the bar the original draws them over"
PEDALLED = "pedal lines written as the original draws them"

SMALL = drawn_bars.SMALL
# How much of what the detector calls a sign must lie on a character with its
# name before that sort of sign is taken out on the drawing's word.
CONFIRMED = 0.8
# A sign stands this near the middle of its note's head, in staff spaces, and
# this much nearer than to any other's.
OVER, CLEARLY = 0.8, 0.4
# What the detector's articulations are in MusicXML.
# A tie's two ends are as far from their heads as each other, to this, in
# staff spaces; and one to nothing (let it ring) is no longer than this.
EVEN, RING = 1.1, 6.0
# A pedal bracket's level line is this long at least and stands this far under
# the staff's bottom line at most, in staff spaces (the owner's second part:
# the shortest 3.9, the lowest 4.1 under).
PEDAL_LONG, PEDAL_BELOW = 1.0, 7.0
# and one carried over a line end reaches this near the line's end.
RUN = 10.0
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
    return (bar.measure.get("number") if bar.measure is not None else None)         or str(bar.index + 1)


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


# ---------------------------------------------------------------- articulation

def _signs_at(bar: Bar, names: Mapping[ruled.Key, str],
              offsets: Mapping[ruled.Key, Sequence[float]]
              ) -> tuple[list[tuple[str, Column, float]], set[str]]:
    """(tag, column, height) of each articulation a bar draws, and the tags of
    those that could be over either of two columns."""
    space, out, unsure = bar.line.space, [], set()
    for g in bar.bar.glyphs:
        tag = names.get(g.key)
        if tag is None:
            continue
        box = drawn._box_of(g, offsets[g.key])
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        near = sorted(bar.columns, key=lambda c: abs(c.x - x))
        if not near or abs(near[0].x - x) > OVER * space:
            # a dot right of a head is the note's, or a rest's: no articulation
            if tag != "staccato":
                unsure.add(tag)
            continue
        heads = [g2.y for g2 in near[0].glyphs]
        if min(heads) - 0.6 * space < y < max(heads) + 0.6 * space:
            if tag != "staccato":
                unsure.add(tag)
            continue
        if len(near) > 1 and abs(near[1].x - x) - abs(near[0].x - x) < CLEARLY * space:
            unsure.add(tag)
            continue
        out.append((tag, near[0], y))
    return out, unsure


def _voice(column: Column, y: float) -> list[ET.Element]:
    """The notes a sign at height `y` belongs to: of two voices, the upper
    one's over the heads and the lower one's under them."""
    over = y < min(g.y for g in column.glyphs)
    return (max if over else min)(column.voices, key=lambda notes: max(
        rhythm._height(n) or 0 for n in notes))


def _unnamed(bar: Bar, column: Column, classes: Mapping[ruled.Key, str],
             fonts: set[str]) -> bool:
    """Whether a character with no name stands over or under a column."""
    return any(g.key not in classes and g.font in fonts
               and abs((g.x + g.right) / 2 - column.x) <= 1.2 * bar.line.space
               for g in bar.bar.glyphs)


def articulations(part: ET.Element, rows: Sequence[Sequence[Bar]],
                  layers: Mapping[int, vector.Layer], seen: Mapping[int, Sequence],
                  classes: Mapping[ruled.Key, str],
                  offsets: Mapping[ruled.Key, Sequence[float]]) -> list[dict]:
    """Every accent, strong accent, dot and line on the note it is drawn at."""
    names = {key: ARTICULATIONS[name] for key, name in classes.items()
             if name in ARTICULATIONS and key in offsets}
    fonts = {key[0] for key in names} | {key[0] for key, name in classes.items()
                                         if name.startswith("note")}
    sure = {tag for cls, tag in ARTICULATIONS.items()
            if _lying(layers, seen, {k for k, t in names.items() if t == tag}, cls)}
    said: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for bar in row:
            if bar.measure is None or not any(column.voices for column in bar.columns):
                continue
            signs, unsure = _signs_at(bar, names, offsets)
            want: dict[int, set[str]] = defaultdict(set)      # id(first note) -> tags
            alone = [s for s in signs if not s[1].voices]     # over a head with no note
            for tag, column, y in signs:
                if column.voices:
                    want[id(_voice(column, y)[0])].add(tag)
            for at, column in enumerate(bar.columns):
                for notes in column.voices:
                    held = {child.tag: (note, child) for note in notes
                            for child in note.findall("notations/articulations/*")}
                    for tag in sorted(want[id(notes[0])] - set(held)):
                        mine = _notations(notes[0])
                        box = mine.find("articulations")
                        if box is None:
                            box = ET.SubElement(mine, "articulations")
                        ET.SubElement(box, tag)
                        said[bar.page]["written"].append(
                            f"{_SAID[tag]} on note {at + 1} of bar {_name(bar)}")
                    for tag in sorted(set(held) & sure - want[id(notes[0])] - unsure):
                        if _unnamed(bar, column, classes, fonts):
                            continue
                        note, child = held[tag]
                        note.find("notations/articulations").remove(child)
                        _tidy(note, "articulations")
                        lost = any(t == tag for t, _c, _y in alone)
                        said[bar.page]["taken out"].append(
                            f"{_SAID[tag]} on note {at + 1} of bar {_name(bar)}"
                            + (" (it is drawn at a head the reading has no note for)" if lost else ""))
    return [_fields(page, part, ARTICULATED,
                    "accents and dots set to the notes the original draws them at: "
                    + "; ".join(f"{what}: {', '.join(held)}" for what, held in sorted(
                        found.items(), reverse=True))) for page, found in sorted(said.items())]


# ---------------------------------------------------------------- ties

def _line_at(rows: Sequence[Sequence[Bar]], page: int, y: float) -> int | None:
    found = [k for k, row in enumerate(rows) if row and row[0].page == page]
    if not found:
        return None
    best = min(found, key=lambda k: abs(rows[k][0].line.y - y))
    line = rows[best][0].line
    return best if abs(line.y - y) <= 9 * line.space else None


def _head(column: Column, y: float, line: ruled.Line) -> int | None:
    """The place of the head of a column a curve's end at height `y` is at."""
    best = min(column.glyphs, key=lambda g: abs(g.y - y))
    return round((line.y - best.y) / (line.space / 2)) \
        if abs(best.y - y) <= 1.6 * line.space else None


def _beside(column: Column, place: int | None) -> float:
    """The middle of the head at a place of the staff."""
    if place is None:
        return column.x
    at = min(range(len(column.places)), key=lambda k: abs(column.places[k] - place))
    return (column.glyphs[at].x + column.glyphs[at].right) / 2


def _note_at(column: Column, place: int) -> ET.Element | None:
    """The file's note at a place of a column."""
    if not column.notes:
        return None
    shift = min(rhythm._height(n) for n in column.notes) - round(min(column.places))
    return next((n for n in column.notes if rhythm._height(n) == place + shift), None)


def _joins(rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer]
           ) -> tuple[list[tuple[Bar, Column, Bar, Column, int]], list[list], int,
                      list[tuple[Bar, Column, int]]]:
    """(bar, column, next bar, next column, place) of each tie drawn: a curve
    from one head to the next head of the same line, of full size, at the
    same place of the staff, with both ends by it.  One broken over a line end
    is two curves, the second from before the first head of the next line.
    Also the curves that are no tie, as (row, curve), how many were drawn, and
    the heads a short one leaves for nothing: let it ring."""
    flat = [[(bar, column) for bar in row for column in bar.columns if not column.small]
            for row in rows]
    out, other, ring = [], [], []
    opened: dict[int, list[tuple[Bar, Column, int]]] = defaultdict(list)
    closing: dict[int, list[tuple[Bar, Column, int]]] = defaultdict(list)
    drawn_count = 0
    for page, layer in layers.items():
        for curve in layer.curves:
            at = _line_at(rows, page, (curve.y0 + curve.y1) / 2)
            if at is None or not flat[at]:
                continue
            drawn_count += 1
            line, heads = rows[at][0].line, flat[at]
            space = line.space
            level = abs(curve.y0 - curve.y1) <= 0.6 * space
            before = [k for k, (_b, c) in enumerate(heads) if c.x <= curve.x0 + 0.4 * space]
            after = [k for k, (_b, c) in enumerate(heads) if _furthest(c) >= curve.x1 - 0.4 * space]
            a = before[-1] if before and curve.x0 - heads[before[-1]][1].x <= 2 * space else None
            b = after[0] if after and heads[after[0]][1].x - curve.x1 <= 2 * space else None
            pa = _head(heads[a][1], curve.y0, line) if a is not None else None
            pb = _head(heads[b][1], curve.y1, line) if b is not None else None
            # A tie is as far from the one head as from the other; a slur from a
            # grace note whose head has no name starts short of the note before.
            # Of two notes a step apart one head stands beside the stem: its tie
            # begins at that head and ends where the next two heads begin.
            even = a is not None and b is not None and not heads[b][1].led and any(
                abs((curve.x0 - x0) - (x1 - curve.x1)) <= EVEN * space
                for x0 in (heads[a][1].x, _beside(heads[a][1], pa))
                for x1 in (heads[b][1].x, _beside(heads[b][1], pb)))
            if level and even and b == a + 1 and pa is not None and pa == pb:
                out.append((*heads[a], *heads[b], pa))
            elif level and a == len(heads) - 1 and b is None and pa is not None \
                    and curve.x1 >= line.x1 - 4 * space:
                opened[at].append((*heads[a], pa))
            elif level and b == 0 and a is None and pb is not None:
                closing[at].append((*heads[b], pb))
            elif level and a is not None and b is None                     and (pa := _outside(heads[a][1], curve, line)) is not None                     and curve.x0 - _beside(heads[a][1], pa) <= 1.8 * space                     and 1.5 * space <= curve.x1 - curve.x0 <= RING * space                     and not any(c.small and curve.x0 - space <= c.x <= curve.x1 + 2 * space
                                for bar in rows[at] for c in bar.columns):
                ring.append((*heads[a], pa))
            else:
                other.append((at, curve))
    for at, found in opened.items():
        follows = closing.get(at + 1, []) if at + 1 < len(rows) and _follows(
            rows[at], rows[at + 1]) else []
        for bar, column, place in found:
            for bar2, column2, place2 in follows:
                if place2 == place:
                    out.append((bar, column, bar2, column2, place))
    return out, other, drawn_count, ring


def _outside(column: Column, curve: vector.Curve, line: ruled.Line) -> int | None:
    """The place of the highest head under a curve bent up, or the lowest over
    one bent down; an accent may stand between them."""
    up = curve.y < (curve.y0 + curve.y1) / 2
    head = (min if up else max)(column.glyphs, key=lambda g: g.y)
    away = head.y - curve.y0 if up else curve.y0 - head.y
    return round((line.y - head.y) / (line.space / 2)) if 0 <= away <= 3.5 * line.space else None


def _furthest(column: Column) -> float:
    return max((g.x + g.right) / 2 for g in column.glyphs)


def _tie(note: ET.Element, kind: str) -> bool:
    """Mark a note tied (`kind` start or stop); whether it was not."""
    if any(t.get("type") == kind for t in note.findall("notations/tied")):
        return False
    if not any(t.get("type") == kind for t in note.findall("tie")):
        tie = ET.Element("tie", {"type": kind})
        at = max(k for k, c in enumerate(note) if c.tag in (
            "grace", "cue", "chord", "pitch", "unpitched", "duration")
            or c.tag == "tie" and kind == "start") + 1
        note.insert(at, tie)
    tied = ET.Element("tied", {"type": kind})
    notations = _notations(note)
    notations.insert(sum(1 for t in notations if t.tag == "tied" and kind == "start"), tied)
    return True


def _untie(note: ET.Element, kind: str) -> None:
    for tie in note.findall("tie"):
        if tie.get("type") == kind:
            note.remove(tie)
    notations = note.find("notations")
    if notations is not None:
        for tied in notations.findall("tied"):
            if tied.get("type") == kind:
                notations.remove(tied)
        _tidy(note)


def _pitch(note: ET.Element) -> tuple:
    return (rhythm._height(note), (note.findtext("pitch/alter") or "0").strip())


def _parted(bar: Bar, first: ET.Element, bar2: Bar, second: ET.Element) -> bool:
    """Whether their voice rests between two notes: a bow over a rest is a slur."""
    voice = first.findtext("voice")
    notes = bar.measure.findall("note") + (bar2.measure.findall("note") if bar2 is not bar else [])
    between = notes[next(k for k, n in enumerate(notes) if n is first) + 1:
                    next(k for k, n in enumerate(notes) if n is second)]
    return any(n.find("rest") is not None and n.findtext("voice") == voice for n in between)


def _unslur(first: ET.Element, second: ET.Element) -> bool:
    """Take out the slur from the one note to the other, if the file has one."""
    ends = {s.get("number", "1"): s for s in second.findall("notations/slur")
            if s.get("type") == "stop"}
    for slur in first.findall("notations/slur"):
        if slur.get("type") == "start" and slur.get("number", "1") in ends:
            first.find("notations").remove(slur)
            second.find("notations").remove(ends[slur.get("number", "1")])
            return True
    return False


def ties(part: ET.Element, rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer],
         seen: Mapping[int, Sequence]) -> list[dict]:
    """Every tie drawn is in the file; one the file has between two heads next
    to each other that no curve joins is taken out, where four in five of the
    detector's curves lie on drawn ones."""
    joined, _other, _count, ring = _joins(rows, layers)
    said: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    held: set[tuple[int, int]] = set()
    for bar, column, bar2, column2, place in joined:
        first, second = _note_at(column, place), _note_at(column2, place)
        if first is None or second is None:
            continue
        held.add((id(first), id(second)))
        if _pitch(first) != _pitch(second) or _parted(bar, first, bar2, second):
            continue
        changed = _tie(first, "start")
        changed = _tie(second, "stop") or changed
        if _bows(column, column2, bar, bar2, layers) == 1:     # the engine's name for this bow
            changed = _unslur(first, second) or changed
        if changed:
            said[bar.page]["written"].append(f"bar {_name(bar)} to {_name(bar2)}"
                                             if bar is not bar2 else f"in bar {_name(bar)}")
    for bar, column, place in ring:
        note = _note_at(column, place)
        if note is None or any(t.get("type") in ("start", "let-ring")
                               for t in note.findall("notations/tied")):
            continue
        _notations(note).insert(0, ET.Element("tied", {"type": "let-ring"}))
        said[bar.page]["written to nothing (let it ring)"].append(f"bar {_name(bar)}")
    boxes = lying = 0
    for page, layer in layers.items():
        for cls, box in seen.get(page) or ():
            if cls != "curve":
                continue
            boxes += 1
            lying += any(min(box[2], c.x1) - max(box[0], c.x0) >= 0.5 * min(
                box[2] - box[0], c.x1 - c.x0) and box[1] - 8 <= c.y <= box[3] + 8
                for c in layer.curves)
    if boxes and lying >= CONFIRMED * boxes:
        for row, after in zip(rows, [*rows[1:], []]):
            flat = [(bar, c) for bar in row for c in bar.columns if not c.small]
            if after and _follows(row, after):
                flat += [(bar, c) for bar in after for c in bar.columns if not c.small][:1]
            for (bar, column), (bar2, column2) in zip(flat, flat[1:]):
                for note in column.notes:
                    other = next((n for n in column2.notes if _pitch(n)[0] == _pitch(note)[0]),
                                 None)
                    if other is None or (id(note), id(other)) in held or not any(
                            t.get("type") == "start" for t in note.findall("notations/tied")) \
                            or not any(t.get("type") == "stop"
                                       for t in other.findall("notations/tied")) \
                            or _bows(column, column2, bar, bar2, layers):
                        continue
                    _untie(note, "start")
                    _untie(other, "stop")
                    said[bar.page]["taken out"].append(
                        f"bar {_name(bar)} to {_name(bar2)}" if bar is not bar2
                        else f"in bar {_name(bar)}")
    return [_fields(page, part, TIED, "ties set to the curves the original draws: " + "; ".join(
        f"{what}: {', '.join(found)}" for what, found in sorted(sorts.items(), reverse=True)))
        for page, sorts in sorted(said.items())]


def _bows(column: Column, column2: Column, bar: Bar, bar2: Bar,
          layers: Mapping[int, vector.Layer]) -> int:
    """How many curves of any sort are drawn between two heads, or, where a
    line ends between them, after the one or before the other (the more)."""
    def count(page, line, left, right):
        return sum(abs(c.y - line.y) <= 9 * line.space and min(c.x1, right) > max(c.x0, left)
                   for c in layers[page].curves)
    if bar.line is bar2.line:
        return count(bar.page, bar.line, column.x, column2.x)
    return max(count(bar.page, bar.line, column.x, bar.line.x1 + bar.line.space),
               count(bar2.page, bar2.line, bar2.line.x0, column2.x))


# ---------------------------------------------------------------- pedal lines

@dataclass(frozen=True)
class Bracket:
    """A level line under a staff with an upright tick at one end or both:
    `start` and `stop` say which ends have one; an end without one runs over
    the end of its line (`run_in`, `run_on`) or is not known."""

    row: int
    x0: float
    x1: float
    y: float
    start: bool
    stop: bool
    run_in: bool
    run_on: bool


def brackets(rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer],
             classes: Mapping[ruled.Key, str]) -> list[Bracket]:
    """Every pedal bracket drawn under a line of `rows`, left to right, line by
    line: a solid level line at least `PEDAL_LONG` spaces long, from one to
    `PEDAL_BELOW` spaces under the staff, with a tick at an end going up from
    it.  A tuplet's bracket under the staff is drawn the same way: one with a
    digit or a tuplet's sign at its height over its middle third and no more
    heads under it than twice that number, or that faces another across a
    gap where its tick is missing, is not a pedal's.  (2026-12-08, the owner's
    second part: 41 such lines on nine pages, 37 of them pedal brackets and
    the other 4 the halves of two 5s' brackets.)"""
    found: list[Bracket] = []
    for at, row in enumerate(rows):
        if not row or row[0].page not in layers:
            continue
        layer, line = layers[row[0].page], row[0].line
        space = line.space
        below = [r[0].line.top for r in rows[at + 1:] if r and r[0].page == row[0].page]
        floor = min([line.bottom + PEDAL_BELOW * space, *below])
        ticks = [s for s in layer.strokes if abs(s.x1 - s.x0) <= 0.1 * space
                 and 0.3 * space <= abs(s.y1 - s.y0) <= 1.5 * space]
        digits = [g for g in layer.glyphs if g.text.isdigit()
                  or classes.get(g.key, "").startswith("tuplet")]
        mine = []
        for s in layer.strokes:
            if s.dashed or abs(s.y1 - s.y0) > 0.1 * space or s.x1 - s.x0 < PEDAL_LONG * space \
                    or not line.bottom + space <= s.y0 <= floor:
                continue
            ends, tops = [], []
            for x in (s.x0, s.x1):
                up = down = False
                for t in ticks:
                    if abs(t.x0 - x) > 0.15 * space:
                        continue
                    top, bottom = min(t.y0, t.y1), max(t.y0, t.y1)
                    if abs(bottom - s.y0) <= 0.15 * space:
                        up = True
                        tops.append(top)
                    down |= abs(top - s.y0) <= 0.15 * space
                ends.append((up, down))
            (start, left_down), (stop, right_down) = ends
            # Closed over its ticks it is a box (engraved pieces: the outline
            # round a multi-bar rest's thick line, 36 bars of 9 pieces).
            if any(o is not s and abs(o.y0 - o.y1) <= 0.1 * space
                   and any(abs(o.y0 - top) <= 0.15 * space for top in tops)
                   and min(o.x1, s.x1) - max(o.x0, s.x0) >= 0.5 * (s.x1 - s.x0)
                   for o in layer.strokes):
                continue
            # A tuplet's number stands over the middle of its bracket, and the
            # bracket spans its group: no more heads than twice the number.  A
            # triplet's 3 under a beam can stand on a pedal line, near its end
            # (the owner's first part, bar 422) or in its middle (the second
            # part, the same bar: fourteen heads under the line).
            third = (s.x1 - s.x0) / 3
            under = sum(1 for bar in row for c in bar.columns
                        if s.x0 - 0.5 * space <= c.x <= s.x1 + 0.5 * space)
            if left_down or right_down or not (start or stop) or any(
                    s.x0 + third - space <= (g.x + g.right) / 2 <= s.x1 - third + space
                    and abs(g.y - s.y0) <= 2 * space
                    and under <= 2 * (int(g.text) if g.text.isdigit() else 9) for g in digits):
                continue
            # Carried over a line end, a line starts after the clef and key and
            # stops before a warning time signature: before the line's first
            # head and after its last, a few spaces from its ends.
            heads = [c.x for bar in row for c in bar.columns]
            mine.append(Bracket(at, s.x0, s.x1, s.y0, start, stop,
                                not start and s.x0 <= line.x0 + RUN * space
                                and all(s.x0 < x for x in heads),
                                not stop and s.x1 >= line.x1 - RUN * space
                                and all(s.x1 > x for x in heads)))
        # the two halves of a tuplet's bracket face each other across its number
        facing = {id(a) for a in mine for b in mine if a is not b and a.start and not a.stop
                  and b.stop and not b.start and 0 < b.x0 - a.x1 <= 4 * space
                  and abs(a.y - b.y) <= 0.3 * space}
        facing |= {id(b) for a in mine for b in mine if id(a) in facing and a is not b
                   and b.stop and not b.start and 0 < b.x0 - a.x1 <= 4 * space}
        found += sorted((b for b in mine if id(b) not in facing), key=lambda b: b.x0)
    return found


def _bar_under(row: Sequence[Bar], x: float) -> Bar | None:
    return next((bar for bar in row if bar.bar.x0 <= x < bar.bar.x1), None)


def _pedal(kind: str) -> ET.Element:
    node = ET.Element("direction", {"placement": "below"})
    ET.SubElement(ET.SubElement(node, "direction-type"), "pedal",
                  {"type": kind, "line": "yes", "sign": "no"})
    return node


def _timeline(bar: Bar) -> list[tuple[float, ET.Element]]:
    """(x, the file's element) of each head drawn that has its note and of
    each rest drawn, where the file's rests are as many and in that order."""
    out = [(column.x, column.voices[0][0]) for column in bar.columns if column.voices]
    rests = [n for n in bar.measure.findall("note") if n.find("rest") is not None
             and n.find("chord") is None and n.get("print-object") != "no"
             and n.find("rest").get("measure") != "yes"]
    if len(rests) == len(bar.rests):
        out += list(zip(bar.rests, rests))
    return sorted(out, key=lambda pair: pair[0])


def _pedal_at(bar: Bar, x: float, kind: str) -> ET.Element | None:
    """Put a pedal's start or stop in a bar before the first head or rest
    drawn from `x` on; a stop after the bar's last note where nothing is
    drawn after it and it is in the bar's second half or after a head.
    The direction put in, or None where it could not be: not where a head or
    a rest drawn from `x` on is not known as the file's."""
    space = bar.line.space
    timeline = _timeline(bar)
    after = [pair for pair in timeline if pair[0] >= x - space]
    drawn_after = [c.x for c in bar.columns if c.x >= x - space] +         [r for r in bar.rests if r >= x - space]
    measure = bar.measure
    if after:
        if min(drawn_after) < after[0][0]:      # something drawn first is not known
            return None
        place = next((k for k, child in enumerate(measure) if child is after[0][1]), None)
        if place is None:       # a note of another bar (an engraved kit: a bar given twice)
            return None
    elif drawn_after:
        return None
    elif kind == "stop" and (x >= (bar.bar.x0 + bar.bar.x1) / 2
                             or any(c.x < x for c in bar.columns)):
        place = max((k + 1 for k, child in enumerate(measure) if child.tag == "note"), default=0)
    else:
        return None
    node = _pedal(kind)
    measure.insert(place, node)
    return node


def pedals(part: ET.Element, rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer],
           classes: Mapping[ruled.Key, str]) -> list[dict]:
    """A pedal line where the page draws one as a bracket under the staff
    (`brackets`), from the note over its first tick to the note over its last,
    carried over a line end; every one that cannot be written is an open
    doubt, so a page's pedal brackets are never passed over in silence.  Not
    where the file already has a pedal in those bars (the first engine reads
    a line that starts with a "Ped." sign itself)."""
    found = brackets(rows, layers, classes)
    measures = part.findall("measure")
    had = {k for k, m in enumerate(measures) if m.find("direction/direction-type/pedal") is not None}
    spans: list[list[Bracket]] = []
    loose: list[Bracket] = []
    waiting: Bracket | None = None
    for one in found:
        if waiting is not None and one.row == waiting.row + 1 and one.run_in \
                and _follows(rows[waiting.row], rows[one.row]):
            spans[-1].append(one)
        elif one.run_in or not one.start:
            loose.append(one)
            waiting = None
            continue
        else:
            spans.append([one])
        waiting = one if one.run_on else None
        if not one.run_on and not one.stop:
            loose.extend(spans.pop())
    written: dict[int, list[str]] = defaultdict(list)
    out: list[dict] = []
    for span in spans:
        first, last = span[0], span[-1]
        if not last.stop:
            loose.extend(span)
            continue
        begin = _bar_under(rows[first.row], first.x0)
        end = _bar_under(rows[last.row], last.x1 - 0.01)
        if begin is None or end is None or begin.measure is None or end.measure is None \
                or end.index < begin.index:
            loose.extend(span)
            continue
        if had & set(range(begin.index, end.index + 1)):
            continue
        # both ends or neither
        opened = _pedal_at(begin, first.x0, "start")
        if opened is None or _pedal_at(end, last.x1, "stop") is None:
            if opened is not None:
                begin.measure.remove(opened)
            loose.extend(span)
            continue
        said = (f"bar {_name(begin)}" if begin is end else f"bars {_name(begin)} to {_name(end)}")
        written[rows[first.row][0].page].append(said)
    for page, said in sorted(written.items()):
        out.append(_fields(page, part, PEDALLED, "pedal lines written as the original draws "
                           "them, a bracket under the staff: " + ", ".join(said)))
    lines: dict[int, list[Bracket]] = defaultdict(list)
    for one in loose:
        lines[one.row].append(one)
    for at, pieces in sorted(lines.items()):
        row = rows[at]
        bars = [b for one in pieces for b in (_bar_under(row, one.x0), _bar_under(row, one.x1 - 0.01))
                if b is not None and b.index is not None]
        if bars and had & set(range(min(b.index for b in bars), max(b.index for b in bars) + 1)):
            continue        # the file has a pedal there (one that starts with a "Ped." sign)
        where = (f"bars {_name(min(bars, key=lambda b: b.index))} to "
                 f"{_name(max(bars, key=lambda b: b.index))}" if bars else "this line")
        out.append({"kind": KIND, "page": row[0].page, "part": part.get("id"), "resolved": "",
                    "measure": min(b.index for b in bars) if bars else None,
                    "detail": f"the original draws {len(pieces)} pedal line(s) under {where} "
                              "that are not written: where it starts or stops could not be told",
                    "suggestions": [f"a pedal line under {where}"]})
    return out


# ---------------------------------------------------------------- repeats

def repeats(part: ET.Element, rows: Sequence[Sequence[Bar]],
            layers: Mapping[int, vector.Layer]) -> list[dict]:
    """Take out a repeat the file closes where the page draws a double, a
    final or a plain barline with no dots before it.  The first engine read
    one at the end of a piece, and the whole of it was played twice."""
    measures = part.findall("measure")
    ends = {page: drawn_lines.endings(layer) for page, layer in layers.items()}
    out = []
    for row in rows:
        for bar in row:
            if bar.measure is None:         # none of the file's, or past its last
                continue
            measure = measures[drawn._last_of_rest(measures, bar.index)]
            barline = drawn._right_barline(measure)
            repeat = barline.find("repeat") if barline is not None else None
            if repeat is None or repeat.get("direction") != "backward":
                continue
            line, x = bar.line, bar.bar.x1
            style = next((style for at, top, bottom, style in ends.get(bar.page, ())
                          if abs(at - x) <= 1.5 * line.space and top <= line.y <= bottom), None)
            if drawn_lines._repeat_dots(layers[bar.page], x, line.top, line.bottom) or (
                    style is None and not drawn_lines.plain_at(
                        layers[bar.page], x, line.top, line.bottom, line.space)):
                continue
            barline.remove(repeat)
            node = barline.find("bar-style")
            if node is None:
                node = ET.Element("bar-style")
                barline.insert(0, node)
            node.text = style or drawn.PLAIN
            out.append({**_fields(bar.page, part, UNREPEATED,
                                  "the reading closed a repeat at the end of this bar and the original draws a "
                                  "barline with no dots there: the repeat is taken out"),
                        "measure": measures.index(measure), "number": measure.get("number")})
    return out


# ---------------------------------------------------------------- grace notes

@dataclass
class _Stem:
    x: float
    top: float
    bottom: float
    flags: tuple                           # the characters of its flags
    beams: int


def _stem(bar: Bar, column: Column, uprights: Sequence[vector.Stroke],
          beams: Sequence[vector.Box], classes: Mapping[ruled.Key, str]) -> _Stem | None:
    """The stem of a column with what hangs on it, None where there is not
    exactly one.  A stem with a flag is in no beam, though the beam of the
    notes round a grace note runs close over it."""
    space = bar.line.space
    left = min(g.x for g in column.glyphs)
    right = max(g.right for g in column.glyphs)
    ys = [g.y for g in column.glyphs]
    found = [s for s in uprights if left - 0.2 * space <= s.x0 <= right + 0.2 * space
             and s.y0 - 0.5 * space <= min(ys) and max(ys) <= s.y1 + 0.5 * space
             and 1.2 * space <= s.y1 - s.y0 <= 12 * space]
    if len({round(s.x0) for s in found}) != 1:
        return None
    stem = found[0]
    flags = sorted(g.key for g in bar.bar.glyphs if classes.get(g.key, "").startswith("flag")
                   and abs(g.x - stem.x0) <= 0.3 * space
                   and stem.y0 - space <= g.y <= stem.y1 + space)
    on = 0 if flags else sum(
        1 for b in beams if b.x0 - 0.2 * space <= stem.x0 <= b.x1 + 0.2 * space
        and b.y0 <= stem.y1 + 0.2 * space and stem.y0 - 0.2 * space <= b.y1)
    return _Stem(stem.x0, stem.y0, stem.y1, tuple(flags), on)


def graces(part: ET.Element, rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer],
           classes: Mapping[ruled.Key, str]) -> list[dict]:
    """A grace note's slash and value as drawn.  The value of a flag is what
    the piece's other notes with that flag have; a slash is taken out where
    its stem carries flags of that sort or a beam and nothing else crosses
    it: no slanted line, and no character that has no name."""
    uprights = {page: ruled._upright(layer) for page, layer in layers.items()}
    beams = {page: [b for b in [*layer.boxes, *layer.shapes] if b.filled and b.x1 - b.x0
                    >= 1.5 * (b.y1 - b.y0)] for page, layer in layers.items()}
    slanted = {page: [s for s in layer.strokes
                      if abs(s.x1 - s.x0) > 0.4 * layer.scale and abs(s.y1 - s.y0)
                      > 0.4 * layer.scale] for page, layer in layers.items()}
    votes: dict[tuple, Counter] = defaultdict(Counter)
    found: list[tuple[Bar, int, Column, _Stem]] = []
    for row in rows:
        for bar in row:
            for at, column in enumerate(bar.columns):
                if len(column.voices) != 1:
                    continue
                page = bar.page
                stem = _stem(bar, column, uprights[page], beams[page], classes)
                if stem is None:
                    continue
                if column.small:
                    found.append((bar, at, column, stem))
                elif stem.flags and not stem.beams:
                    votes[stem.flags][(column.notes[0].findtext("type") or "").strip()] += 1
    value = {flags: counted.most_common(1)[0][0] for flags, counted in votes.items()
             if sum(counted.values()) >= 3
             and counted.most_common(1)[0][1] >= 0.9 * sum(counted.values())}
    said: dict[int, list[str]] = defaultdict(list)
    for bar, at, column, stem in found:
        space, notes, words = bar.line.space, column.notes, []
        plain = stem.flags in value or stem.beams and not stem.flags
        if plain and any(n.find("grace").get("slash") == "yes" for n in notes):
            def by(x0, y0, x1, y1):
                return x0 <= stem.x + 1.2 * space and x1 >= stem.x - 1.2 * space \
                    and y0 <= stem.bottom + 0.3 * space and y1 >= stem.top - 0.3 * space
            crossed = any(by(s.x0, min(s.y0, s.y1), s.x1, max(s.y0, s.y1))
                          and s.length <= 4 * space for s in slanted[bar.page]) \
                or any(g.key not in classes and by(g.x, g.y, g.right, g.y)
                       for g in bar.bar.glyphs)
            if not crossed:
                for note in notes:
                    note.find("grace").attrib.pop("slash", None)
                words.append("no slash")
        want = value.get(stem.flags) if not stem.beams else None
        have = (notes[0].findtext("type") or "").strip()
        if want and want != have and have:
            for note in notes:
                note.find("type").text = want
                for beam in note.findall("beam"):
                    note.remove(beam)
            words.append(f"{want}, not {have}")
        if words:
            said[bar.page].append(f"note {at + 1} of bar {_name(bar)} ({', '.join(words)})")
    return [_fields(page, part, GRACED, "grace notes set to the stem and flag the original draws: "
                    + "; ".join(held)) for page, held in sorted(said.items())]


# ---------------------------------------------------------------- rolled chords

def arpeggios(part: ET.Element, rows: Sequence[Sequence[Bar]],
              layers: Mapping[int, vector.Layer], classes: Mapping[ruled.Key, str]) -> list[dict]:
    """A chord with a wavy line before it is rolled, and an arrowhead on an
    end of that line says which way: the line is one character over and over
    (`arpeg` to the detector), the arrowhead a filled shape."""
    said: dict[int, list[str]] = defaultdict(list)
    for row in rows:
        for bar in row:
            waves: dict[int, list[vector.Glyph]] = defaultdict(list)
            for g in bar.bar.glyphs:
                if classes.get(g.key) == "arpeg":
                    waves[round(g.x)].append(g)
            space = bar.line.space
            for x, run in waves.items():
                top, bottom = min(g.y for g in run), max(g.y for g in run)
                right = [c for c in bar.columns if -0.5 * space <= min(
                    g.x for g in c.glyphs) - x <= 4 * space]
                column = min(right, key=lambda c: c.x) if right else None
                if column is None or len(column.notes) < 2 or not all(
                        top - 2 * space <= g.y <= bottom + 2 * space for g in column.glyphs):
                    continue
                way = None
                for shape in layers[bar.page].shapes:
                    middle = ((shape.x0 + shape.x1) / 2, (shape.y0 + shape.y1) / 2)
                    if abs(middle[0] - x) > 0.8 * space or shape.x1 - shape.x0 > 2 * space \
                            or shape.y1 - shape.y0 > 2 * space:
                        continue
                    if -2.5 * space <= middle[1] - top <= 0.3 * space:
                        way = "up"
                    elif -0.3 * space <= middle[1] - bottom <= 2.5 * space:
                        way = "down"
                changed = False
                for note in column.notes:
                    notations = _notations(note)
                    mark = notations.find("arpeggiate")
                    if mark is None:
                        mark = ET.SubElement(notations, "arpeggiate")
                        changed = True
                    if way and mark.get("direction") != way:
                        mark.set("direction", way)
                        changed = True
                if changed:
                    said[bar.page].append(f"bar {_name(bar)}" + (f" ({way}wards)" if way else ""))
    return [_fields(page, part, ROLLED, "chords the original draws a wavy line before, written "
                    "rolled: " + ", ".join(held)) for page, held in sorted(said.items())]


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


def _said_by_another(measure: ET.Element, node: ET.Element) -> bool:
    """The bar has these very words already."""
    def text(of: ET.Element) -> str:
        return " ".join(" ".join(w.text or "" for w in of.iter("words")).split()).lower()

    return bool(text(node)) and any(text(other) == text(node) for other in measure.findall("direction"))


def words_in_their_bars(part: ET.Element, rows: Sequence[Sequence[Bar]],
                        items: Sequence[dict]) -> list[dict]:
    """Move a text that was given the bar before the one it is printed at, or,
    at the end of a line whose bars were put right, the one after.

    `staff_text.bar_at` has the rule and was given the first engine's boxes
    for bars, which end some way off the barline; here it has the barlines
    drawn.  Only to the next bar of the line, and not a metronome mark or
    what is set flush with one: those have a rule of their own there."""
    said: dict[int, list[str]] = defaultdict(list)
    measures = part.findall("measure")
    # A bar written out of another's rests took its words along, and the words
    # are still listed where they were: look one bar either side.
    for item in items:
        at = item.get("measure")
        if item.get("written") and isinstance(at, int) and not (
                0 <= at < len(measures) and _direction_of(measures[at], item) is not None):
            near = [k for k in (at + 1, at - 1) if 0 <= k < len(measures)
                    and _direction_of(measures[k], item) is not None]
            if len(near) == 1:
                item["measure"] = near[0]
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
        # The words stand at the staff they are nearest; where that is the
        # next line's and its first bar is the next bar, they are its
        # (2026-12-08: "Splash" over the first bar of a page's last line was
        # in the last bar of the line before).
        mine = [r for r in rows if r and r[0].page == item["page"]]
        near, _over, gap = staff_text.staff_near(staff_text.Printed(
            item["text"], tuple(item["box"]), _height(item)),
            [(r[0].line.top, r[0].line.bottom) for r in mine])
        if near is not None and mine[near] is not row and abs(gap) <= staff_text.REACH                 and any(bar.index in (was - 1, was + 1) for bar in mine[near]):
            row = mine[near]
        line = row[0].line
        at = next((k for k, bar in enumerate(row) if bar.index == was), None)
        # (a double barline is the bar's that it opens)
        boxes = [staff_text.Bar((before.bar.x1 if before else bar.bar.x0, line.top, bar.bar.x1,
                                 line.bottom), 0, bar.index, bar.tokens)
                 for before, bar in zip([None, *row], row)]
        found = staff_text.bar_at(staff_text.Printed(item["text"], tuple(item["box"]),
                                                     _height(item)),
                                  (line.top, line.bottom), boxes)
        if at is None:      # on the line the words stand at, the bar either side of theirs
            to = next((k for k, bar in enumerate(row) if found is boxes[k]
                       and bar.index in (was - 1, was + 1)), None)
        else:
            to = next((k for k in (at + 1, at - 1) if 0 <= k < len(row) and found is boxes[k]),
                      None)
        if found is None or to is None or row[to].measure is None:
            continue
        node, target = _direction_of(measures[was], item), row[to].measure
        if node is None:
            continue
        # among the bar's other words by how near the staff each stands
        above = item["placement"] == "above"
        further = [_direction_of(target, other) for other in items
                   if other["page"] == item["page"] and other.get("measure") == row[to].index
                   and other["placement"] == item["placement"]
                   and (other["box"][3] < item["box"][3] if above
                        else other["box"][1] > item["box"][1])]
        places = [k for k, child in enumerate(target)
                  if any(child is other for other in further if other is not None)]
        first = next((k for k, child in enumerate(target)
                      if child.tag in ("note", "forward", "backup")), len(target))
        measures[was].remove(node)
        item["measure"] = row[to].index
        if _said_by_another(target, node):
            continue                       # a tempo the head of the original gave the bar
        # Under the note the words start at, as they would have been written
        # (2027-01-01: two instruments of one bar both stood at its first beat,
        # for notes at the second and the fourth).
        timed = staff_text._timed(target, 1, staff_text._divisions(part, row[to].index))
        under = None if item.get("kind") == "tempo" else staff_text.onset_under(
            staff_text.Printed(item["text"], tuple(item["box"]), _height(item)), found, timed)
        if under is not None and timed and under is not timed[0][1]:
            target.insert(list(target).index(under), node)
        else:
            target.insert(min([*places, first]), node)
        said[item["page"]].append(f"“{item['text']}” from bar "
                                  f"{measures[was].get('number')} to {target.get('number')}")
    if said:
        staff_text.renumber(ET.ElementTree(part))
    return [_fields(page, part, MOVED, "words that start at a barline put in the bar it opens: "
                    + "; ".join(found)) for page, found in sorted(said.items())]


# ---------------------------------------------------------------- how long a change lasts

def _dashes(kind: str) -> ET.Element:
    group = ET.Element("direction-type")
    ET.SubElement(group, "dashes", {"type": kind, "number": "1"})
    return group


def _end_of(rows: Sequence[Sequence[Bar]], measures: Sequence[ET.Element], at: int, x: float
            ) -> tuple[ET.Element, int, Bar] | None:
    """(measure, where in it a line that ends at `x` stops, the last bar it is
    over): before the first note drawn right of it, else at the end of its
    bar.  A line over a multi-bar rest stops where the next bar starts:
    nothing can stand inside one and leave it whole.  A line that reaches into
    a bar and not to its first note ends with the bar before: some run on to
    the words of the next tempo, which stand past the barline."""
    row = rows[at]
    space = row[0].line.space
    bar = next((b for b in row if x < b.bar.x1 - 0.5 * space), row[-1])
    k = next(k for k, b in enumerate(row) if b is bar)
    sounds = [*(c.x for c in bar.columns), *bar.rests] or [bar.bar.x0 + 3 * space]
    if k and x - 0.5 * space <= min(sounds):   # nothing of this bar is under it
        bar = row[k - 1]
    if bar.measure is None:
        return None
    if bar.bar.count != 1:
        if not bar.bar.count or bar.index + bar.bar.count >= len(measures):
            return None
        after = measures[bar.index + bar.bar.count]
        return after, next((k for k, c in enumerate(after) if c.tag not in (
            "print", "attributes", "barline")), len(after)), bar
    children = list(bar.measure)
    for column in bar.columns:
        if column.x >= x - 0.5 * space and column.voices and not column.small:
            k = children.index(column.notes[0])
            while k and (children[k - 1].tag == "direction"
                         or children[k - 1].find("grace") is not None):
                k -= 1
            return bar.measure, k, bar
    return bar.measure, next((k for k, c in enumerate(children) if c.tag == "backup"
                              or c.tag == "barline" and c.get("location", "right") == "right"),
                             len(children)), bar


def lasting(part: ET.Element, rows: Sequence[Sequence[Bar]], layers: Mapping[int, vector.Layer],
            items: Sequence[dict]) -> list[dict]:
    """The dashed line after "rit." as `<dashes>` from the text's direction to
    where it ends.  A level line drawn with gaps that starts just right of a
    text written from this page, level with it, is that text's; one that
    starts the next line of music, with no text before it, carries on the one
    that ran to the end of the line before."""
    measures = part.findall("measure")
    said: dict[int, list[str]] = defaultdict(list)
    lost: Counter = Counter()
    found: list[dict] = []
    for page, layer in layers.items():
        for stroke in sorted((s for s in layer.strokes if s.dashed
                              and abs(s.y1 - s.y0) < 0.2 * layer.scale),
                             key=lambda s: (s.y0, s.x0)):
            near = [i for i in items if i["page"] == page and i.get("written")
                    and i["box"][1] - 0.2 * _height(i) <= stroke.y0 <= i["box"][3] + 0.2 * _height(i)
                    and -0.5 * _height(i) <= stroke.x0 - i["box"][2] <= 2.5 * _height(i)]
            if near:
                item = max(near, key=lambda i: i["box"][2])
                at = next((k for k, row in enumerate(rows) if row[0].page == page
                           and any(bar.index == item["measure"] for bar in row)), None)
                node = _direction_of(measures[item["measure"]], item)
                if at is not None and node is not None:
                    found.append({"page": page, "node": node, "item": item, "row": at,
                                  "right": stroke.x1})
                    continue
            else:
                under = [k for k, row in enumerate(rows) if row[0].page == page
                         and row[0].line.y > stroke.y0]
                at = min(under, key=lambda k: rows[k][0].line.y) if under else None
                if at:
                    line = rows[at][0].line
                    before = next((f for f in found if f["row"] == at - 1 and f["right"]
                                   >= rows[at - 1][0].line.x1 - 4 * line.space), None)
                    first = min([c.x for c in rows[at][0].columns], default=line.x0)
                    if before is not None and _follows(rows[at - 1], rows[at]) \
                            and stroke.x0 <= max(first, line.x0 + 8 * line.space):
                        before.update(row=at, right=stroke.x1)
                        continue
            lost[page] += 1
    for one in found:
        node, item = one["node"], one["item"]
        if node.find("direction-type/dashes") is not None:
            continue
        end = _end_of(rows, measures, one["row"], one["right"])
        if end is None:
            lost[one["page"]] += 1
            continue
        measure, k, bar = end
        opens = measures[item["measure"]]
        last = [n for n, child in enumerate(node) if child.tag == "direction-type"][-1]
        node.insert(last + 1, _dashes("start"))
        stop = ET.Element("direction", {"placement": item["placement"],
                                        "id": f"{staff_text.ID}{item['kind']}-0"})
        stop.append(_dashes("stop"))
        if measure is opens:
            k = max(k, list(opens).index(node) + 1)
        measure.insert(k, stop)
        first, to = opens.get("number"), _name(bar)
        if to.isdigit():
            to = str(int(to) + bar.bar.count - 1)
        said[one["page"]].append(f"“{item['text']}” bar {first}" + (f" to {to}" if to != first else ""))
    if said:
        staff_text.renumber(ET.ElementTree(part))
    out = [_fields(page, part, DASHED, "the original draws a dashed line after these words, and it is "
                   "written from each to where it ends: " + "; ".join(held))
           for page, held in sorted(said.items())]
    return out + [_fields(page, part, "", f"{n} dashed line(s) drawn on this page, not written: the "
                          "words they follow or the bar they end in are not known",
                          ["write the dashed line(s) in from the original"])
                  for page, n in sorted(lost.items())]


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
    return [*words_in_their_bars(part, rows, items),
            *lasting(part, rows, layers, items),
            *articulations(part, rows, layers, seen, classes, offsets),
            *ties(part, rows, layers, seen),
            *pedals(part, rows, layers, classes),
            *repeats(part, rows, layers),
            *graces(part, rows, layers, classes),
            *arpeggios(part, rows, layers, classes)]
