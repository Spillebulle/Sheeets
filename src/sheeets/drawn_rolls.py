"""Rolls, as a drawn page draws them.

`strokes.py` reads a roll off the picture along a note's stem.  A whole note
has no stem, so a roll on one was never written, and the z across a stem (a
buzz roll) came out as two strokes: it has two level bars.  A page exported
from a notation program holds every stroke as a thing with a place
(`vector`), and there it is both witness and answer key.

What is a stroke is told by what it does, not by a font's code:

- **filled bars** (`vector.Slab`): as wide as a head, a third to half a
  staff space thick, centred on a stem or over a head with none.  LilyPond
  draws them.  A beam or a piece of one ends at a stem; a stroke stands
  across it;
- **a character drawn in stacks**: the same character two to five times at
  one place, two thirds of a space apart, whose ink, drawn again large, is
  as many slanted bars (`slanted`).  Sibelius has one.  A character that is
  a stroke in its stacks is one where it stands alone;
- **a character that is the whole roll** (`_whole`): two to four slanted bars
  in one, across a stem wherever it stands.  Counted note by note from the
  picture, one such sign of two strokes was two on five notes of a part and
  one on two (2027-01-01); the same character is the same roll;
- **a z across a stem** (`buzz`): a bar, a slant from right to left, a bar.
  Written as MusicXML's `<tremolo type="unmeasured">0</tremolo>`.

The note is the one whose head the first engine boxed at the foot of the
stem, or under or over the strokes where there is no stem, paired with the
file's note as `noteheads` pairs them.  Anything short of that is an open
`roll-not-written` doubt.

Two notes with bars between them (`between`) are one sign for both: each is
drawn with the length of the pair.  It is written only where the arithmetic
says the same: the bar is too long by exactly one of them.

Pure functions over a tree, the pages' readings, their layers and a function
that draws a piece of a page large (`vector.closer`).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import places, rhythm, vector, witness

KIND = "written-as-printed"
ROLLS_DRAWN = "rolls written as the original draws them"
PAIR_DRAWN = "a tremolo between two notes written as the original draws it"
NOT_WRITTEN = rhythm.ROLL_UNPLACED
BUZZ = 0                       # `Sign.strokes` of a z across the stem
MOST = 5                       # strokes in one stack
# Of a character's stacks (or its places on a stem), how many must look like it.
ALIKE = 0.8
SEEN = 12                      # places a character is looked at, at most


@dataclass(frozen=True)
class Sign:
    """The strokes of one roll: their middle, their top and bottom, how many
    (`BUZZ` for a z) and the stem they cross (x, top, bottom), None for a
    roll that stands on no stem."""

    x: float
    top: float
    bottom: float
    strokes: int
    stem: tuple[float, float, float] | None = None


# ---------------------------------------------------------------- what is drawn

def stems(layer: vector.Layer, space: float) -> list[tuple[float, float, float]]:
    """(x, top, bottom) of each thin upright line at least a space and a half tall."""
    found = [(s.x0, min(s.y0, s.y1), max(s.y0, s.y1)) for s in layer.strokes
             if abs(s.x1 - s.x0) < 0.1 * space and s.width < 0.35 * space]
    found += [((b.x0 + b.x1) / 2, b.y0, b.y1) for b in layer.boxes
              if b.filled and b.x1 - b.x0 < 0.35 * space]
    return [stem for stem in found if stem[2] - stem[1] >= 1.5 * space]


def _crossed(x: float, y: float, uprights: Sequence[tuple[float, float, float]],
             space: float) -> tuple[float, float, float] | None:
    """The stem that passes through a place, a quarter of a space either way."""
    near = [s for s in uprights if abs(s[0] - x) <= 0.25 * space
            and s[1] - 0.6 * space <= y <= s[2] + 0.6 * space]
    return min(near, key=lambda s: abs(s[0] - x)) if near else None


def _stacks(marks: Sequence[tuple[float, float]], space: float, least: float, most: float
            ) -> list[list[tuple[float, float]]]:
    """Places (x, y) grouped into columns: one x, each `least` to `most`
    spaces under the one before."""
    out: list[list[tuple[float, float]]] = []
    for x, y in sorted(marks, key=lambda mark: mark[1]):
        for stack in out:
            if abs(stack[-1][0] - x) <= 0.15 * space \
                    and least * space <= y - stack[-1][1] <= most * space:
                stack.append((x, y))
                break
        else:
            out.append([(x, y)])
    return out


def slanted(grey: np.ndarray, space: float) -> int:
    """How many bars, one over another, rising to the right or level, a
    picture of one stack shows; `space` in the picture's pixels.  Each
    column is moved by the slant, and a bar is a run of rows dark in four
    columns of five; a stem and the white between bars are dark in few."""
    ink = grey < 128
    rows, columns = ink.shape
    if rows < 3 or columns < 5:
        return 0
    xs = np.arange(columns) - columns // 2
    best = 0
    for slope in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        pad = int(np.ceil(slope * columns))
        held = np.zeros((rows + 2 * pad, columns), dtype=bool)
        for c, shift in enumerate(np.round(slope * xs).astype(int)):
            held[pad + shift:pad + shift + rows, c] = ink[:, c]
        dark = held.mean(axis=1) >= 0.8
        count, at = 0, 0
        while at < len(dark):
            if not dark[at]:
                at += 1
                continue
            end = at
            while end < len(dark) and dark[end]:
                end += 1
            count += 0.2 * space <= end - at <= 0.75 * space
            at = end
        best = max(best, count)
    return best


def buzz(grey: np.ndarray, stem: float, space: float) -> bool:
    """Whether the picture shows a z across a stem at column `stem`: two
    level bars a third to one and a half spaces apart, each on both sides of
    the stem, and between them ink that goes from the right of the stem at
    the top to the left of it at the bottom."""
    ink = grey < 128
    rows, columns = ink.shape
    ink = ink & ~(ink.mean(axis=1) > 0.95)[:, None]         # staff lines looked through
    half, gap = int(round(0.6 * space)), max(1, int(round(0.12 * space)))
    at = int(round(stem))
    if at - half < 0 or at + half >= columns:
        return False
    left, right = ink[:, at - half:at - gap], ink[:, at + gap + 1:at + half + 1]
    level = (left.mean(axis=1) > 0.55) & (right.mean(axis=1) > 0.55)
    bars, row = [], 0
    while row < rows:
        if not level[row]:
            row += 1
            continue
        end = row
        while end < rows and level[end]:
            end += 1
        if end - row >= 0.08 * space:
            bars.append((row, end))
        row = end
    for (_a, top), (bottom, _b) in zip(bars, bars[1:]):
        if not 0.3 * space <= bottom - top <= 1.5 * space:
            continue
        third = (bottom - top) // 3
        if third < 1:
            continue
        high = right[top:top + third].mean() - left[top:top + third].mean()
        low = left[bottom - third:bottom].mean() - right[bottom - third:bottom].mean()
        if high > 0.1 and low > 0.1:
            return True
    return False


def _whole(glyph: vector.Glyph, layer: vector.Layer, page: int, stem: float, space: float,
           look: Callable) -> int:
    """How many slanted bars this character shows across its stem: the fewer
    of its two sides, for the note's head stands on one of them, and the beams
    left out; 0 where the stem is not in its middle."""
    if abs((glyph.x + glyph.right) / 2 - stem) > 0.3 * space:
        return 0
    top = glyph.y - 2.6 * space
    beams = [b for b in layer.slabs if b.x0 - 0.2 * space <= stem <= b.x1 + 0.2 * space]
    counts = []
    for x0, x1 in ((glyph.x + 0.05 * space, stem - 0.1 * space), (stem + 0.1 * space, glyph.right - 0.05 * space)):
        if x1 - x0 < 0.25 * space:
            return 0
        grey = look(page, x0, top, x1, top + 3.8 * space)
        zoom = grey.shape[0] / (3.8 * space)
        for b in beams:
            half = b.thick / 2 + abs(b.right - b.left) / 2 + 0.05 * space
            a, z = (max(0, int((y - top) * zoom)) for y in (b.y - half, b.y + half))
            grey[a:z] = 255
        counts.append(slanted(grey, zoom * space))
    return min(counts)


def _characters(drawn: Mapping[int, vector.Layer], spaces: Mapping[int, float], look: Callable
                ) -> tuple[set, dict[tuple[str, int], list[tuple[int, float, float, float]]],
                           list[tuple[int, int, float, float, float]]]:
    """(the characters that are a roll's stroke; for each character that
    is a z: its (page, x of the stem, top, bottom) wherever it stands; and
    (strokes, page, x of the stem, top, bottom) of each character that is a
    whole roll)."""
    columns: dict[tuple, list[bool]] = defaultdict(list)
    on_stems: dict[tuple, list] = defaultdict(list)
    for page, layer in drawn.items():
        space = spaces.get(page)
        if not space:
            continue
        uprights = stems(layer, space)
        by_key: dict[tuple, list[vector.Glyph]] = defaultdict(list)
        for glyph in layer.glyphs:
            by_key[glyph.key].append(glyph)
        for key, glyphs in by_key.items():
            width = float(np.median([g.right - g.x for g in glyphs]))
            if not 0.8 * space <= width <= 2.4 * space:
                continue
            for stack in _stacks([(g.x, g.y) for g in glyphs], space, 0.5, 0.92):
                if not 2 <= len(stack) <= MOST:
                    continue
                x = stack[0][0] + width / 2
                grey = look(page, x - 0.45 * space, stack[0][1] - 1.3 * space,
                            x + 0.45 * space, stack[-1][1] + 0.6 * space)
                zoom = grey.shape[1] / (0.9 * space)
                columns[key].append(slanted(grey, zoom * space) == len(stack))
            for glyph in glyphs:
                found = [s for s in uprights
                         if glyph.x + 0.2 * space <= s[0] <= glyph.x + 1.2 * space
                         and s[1] - 0.5 * space <= glyph.y <= s[2] + 2 * space]
                if found:
                    on_stems[key].append((page, found[0][0], glyph))
    strokes = {key for key, seen in columns.items() if sum(seen) >= ALIKE * len(seen)}
    everywhere = Counter(g.key for layer in drawn.values() for g in layer.glyphs)
    zs: dict[tuple, list] = {}
    whole: list[tuple[int, int, float, float, float]] = []
    for key, where in on_stems.items():
        if key in strokes or len(where) < ALIKE * everywhere[key]:
            continue
        found = []
        for tried, (page, stem, glyph) in enumerate(where, 1):
            space = spaces[page]
            grey = look(page, stem - 1.5 * space, glyph.y - 2 * space,
                        stem + 1.5 * space, glyph.y + 1.2 * space)
            zoom = grey.shape[1] / (3 * space)
            if buzz(grey, 1.5 * space * zoom, zoom * space):
                found.append((page, stem, glyph.y - 1.5 * space, glyph.y + 0.5 * space))
            if tried == 4 and not found:
                break
        if len(found) >= ALIKE * len(where):
            zs[key] = found
            continue
        said = Counter(_whole(glyph, drawn[page], page, stem, spaces[page], look) for page, stem, glyph in where[:SEEN])
        most, times = said.most_common(1)[0]
        if 2 <= most <= 4 and len(where) >= 2 and times >= ALIKE * sum(said.values()):
            whole += [(most, page, stem, glyph.y - spaces[page], glyph.y) for page, stem, glyph in where]
    return strokes, zs, whole


def signs(drawn: Mapping[int, vector.Layer], spaces: Mapping[int, float], look: Callable
          ) -> dict[int, list[Sign]]:
    """The rolls each page draws.  `spaces` is a staff space of each page in
    the layer's pixels."""
    strokes, zs, whole = _characters(drawn, spaces, look)
    out: dict[int, list[Sign]] = {}
    for page, layer in drawn.items():
        space = spaces.get(page)
        if not space:
            continue
        uprights = stems(layer, space)
        marks = [(b.x, b.y, "bar") for b in layer.slabs
                 if 0.75 * space <= b.x1 - b.x0 <= 1.7 * space
                 and 0.2 * space <= b.thick <= 0.6 * space
                 and abs(b.right - b.left) <= 0.7 * (b.x1 - b.x0)]
        marks += [((g.x + g.right) / 2, g.y - 0.4 * space, g.key) for g in layer.glyphs
                  if g.key in strokes]
        found = []
        for how in {kind for _x, _y, kind in marks}:
            for stack in _stacks([(x, y) for x, y, kind in marks if kind == how],
                                 space, 0.4, 1.2):
                x = sum(mark[0] for mark in stack) / len(stack)
                stem = _crossed(x, (stack[0][1] + stack[-1][1]) / 2, uprights, space)
                if len(stack) <= MOST:
                    found.append(Sign(x, stack[0][1], stack[-1][1], len(stack), stem))
        for where in zs.values():
            for at, x, top, bottom in where:
                if at == page:
                    found.append(Sign(x, top, bottom, BUZZ,
                                      _crossed(x, (top + bottom) / 2, uprights, space)))
        found += [Sign(x, top, bottom, many, _crossed(x, (top + bottom) / 2, uprights, space))
                  for many, at, x, top, bottom in whole if at == page]
        if found:
            out[page] = sorted(found, key=lambda s: (s.top, s.x))
    return out


# ---------------------------------------------------------------- the note it is on

def _heads(bars: Sequence[places.Bar]) -> list[tuple[places.Bar, dict]]:
    return [(bar, token) for bar in bars for token in bar.tokens if "box" in token
            and str(witness._value(token, "cls") or "").startswith("note_")
            and witness._real(token) >= witness.REAL
            and witness._value(token, "grace") in (None, "none")]


def head_of(sign: Sign, heads: Sequence[tuple[places.Bar, dict]], space: float
            ) -> tuple[places.Bar, dict] | None:
    """The head a roll is on.  With a stem: the head at the stem's side,
    between its ends; of a chord's, the one nearest the strokes.  Without:
    a whole note's head under or over the strokes, no further than three
    spaces, its middle within a space of theirs; None where one over them
    and one under are as near."""
    best = []
    for bar, token in heads:
        x1, y1, x2, y2 = token["box"]
        middle = (y1 + y2) / 2
        away = max(y1 - sign.bottom, sign.top - y2, 0.0)
        if sign.stem is not None:
            x, top, bottom = sign.stem
            if min(abs(x - x1), abs(x - x2)) <= 0.35 * space \
                    and top - 0.7 * space <= middle <= bottom + 0.7 * space:
                best.append((away, middle, bar, token))
        elif str(witness._value(token, "cls")) in ("note_whole", "note_doubleWhole") \
                and abs((x1 + x2) / 2 - sign.x) <= 0.9 * space and away <= 3 * space:
            best.append((away, middle, bar, token))
    if not best:
        return None
    best.sort(key=lambda item: item[0])
    if sign.stem is None and len(best) > 1 and best[1][0] - best[0][0] < 0.4 * space \
            and (best[1][1] < sign.top) != (best[0][1] < sign.top):
        return None
    return best[0][2], best[0][3]


def _mark(note: ET.Element) -> ET.Element | None:
    return next((t for t in note.findall("notations/ornaments/tremolo")
                 if t.get("type") not in ("start", "stop")), None)


def _count(strokes: int) -> str:
    return "a z" if strokes == BUZZ else f"{strokes} stroke{'s' if strokes > 1 else ''}"


def _set(chord: Sequence[ET.Element], strokes: int) -> str | None:
    """Give a chord the roll, in place of what it had; what it had, in words
    ("none", "2 strokes"), or None where it had this already.  The mark goes
    on a chord's first note; where the file has one on every note it is put
    right on each."""
    want = ("unmeasured", "0") if strokes == BUZZ else ("single", str(min(strokes, 4)))
    marked = [mark for mark in map(_mark, chord) if mark is not None]
    if not marked:
        rhythm._tremolo(chord[0], strokes)
        marked, was = [_mark(chord[0])], "none"
    else:
        if all((mark.get("type", "single"), (mark.text or "").strip()) == want
               for mark in marked):
            return None
        held = (marked[0].text or "").strip()
        was = _count(BUZZ if marked[0].get("type") == "unmeasured"
                     else int(held) if held.isdigit() else 3)
    for mark in marked:
        mark.set("type", want[0])
        mark.text = want[1]
    return was


HOLLOW = ("half", "whole", "breve", "doubleWhole")


def _note_at(measure: ET.Element, staves, divisions, bar: places.Bar, token: dict
             ) -> ET.Element | None:
    """The file's note a head of `bar` is: paired one for one
    (`noteheads.pair`), or, where they cannot all be, by the order of the
    bar's signs (`drawn._under`) if what stands there is a note of the same
    kind (whole, half or black) as the head."""
    from . import drawn, noteheads

    part, number = staves[bar.row]
    placed = noteheads._staff_notes(measure, number, divisions[id(part)][bar.index])
    for head, (_onset, note) in noteheads.pair(bar.tokens, placed) or ():
        if head is token:
            return note
    box = token["box"]
    note = drawn._under(measure, number, bar, (box[0] + box[2]) / 2)
    if note is None or note.find("rest") is not None:
        return None
    kind = str(witness._value(token, "cls"))[len("note_"):]
    value = (note.findtext("type") or "").strip()
    return note if (kind in HOLLOW) == (value in HOLLOW) \
        and (kind == "whole") == (value == "whole") else None


def page_space(bars: Sequence[places.Bar], layer: vector.Layer | None = None) -> float | None:
    """A page's staff space: the middle one of its lines' bar boxes, which
    are a little taller than the staff (14.5 where the lines are 13.9
    apart); where the layer's own long level lines are as far apart as that,
    give or take an eighth, what most of them say."""
    found = sorted(places.space(row) for row in places.lines(bars))
    if not found:
        return None
    about = found[len(found) // 2]
    if layer is not None:
        levels = sorted({round(s.y0, 1) for s in layer.strokes
                         if abs(s.y1 - s.y0) < 1 and s.x1 - s.x0 >= 5 * about})
        steps = [b - a for a, b in zip(levels, levels[1:]) if 0.87 * about < b - a < 1.13 * about]
        if len(steps) >= 4:
            return float(np.median(steps))
    return about


def _where(staves, bar: places.Bar, page: int) -> dict:
    part, number = staves[bar.row]
    several = sum(1 for p, _n in staves if p is part) > 1
    return {"page": page, "part": part.get("id"), "staff": number if several else None,
            "measure": bar.index, "number": part.findall("measure")[bar.index].get("number")}


def write(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
          drawn: Mapping[int, vector.Layer], look: Callable) -> list[dict]:
    """Write each roll the pages draw on its note: the marks the file lacks,
    and the strokes where it has another number.  Changes `tree`; one
    resolved doubt for each bar changed, an open one for a roll whose note
    could not be told.

    A mark the page does not draw is taken out, but only where the drawing
    is shown to hold this piece's rolls: at least one, and four in five of
    the file's marks on notes whose heads are known, are drawn."""
    from . import noteheads

    staves = witness._staves(tree)
    if not staves or not drawn:
        return []
    bars = {span.page: places.on_page(tree, span, readings.get(span.page))
            for span in spans if span.page in drawn}
    spaces = {page: page_space(found, drawn[page]) for page, found in bars.items()}
    found = signs(drawn, spaces, look)
    if not found:
        return []
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    measures = {id(part): part.findall("measure") for part, _n in staves}
    known = {(page, bar.row, bar.index): bar for page, here in bars.items() for bar in here}
    changed: dict[tuple, list[str]] = defaultdict(list)
    lost: dict[tuple, list[str]] = defaultdict(list)
    rolled: set[int] = set()
    for page, here in found.items():
        heads = _heads(bars.get(page) or [])
        for sign in here:
            at = head_of(sign, heads, spaces[page])
            if at is None:
                # Bars on no stem and over no head are no roll (a beam's, a
                # thick rest's).  Two or more across a stem with a head's
                # character at its end are one the reading has no head for.
                if sign.stem is not None and sign.strokes != 1 \
                        and _by_a_head(sign, drawn[page], heads, spaces[page]):
                    lost[(page, -1, -1)].append(_count(sign.strokes))
                continue
            bar, token = at
            where = (page, bar.row, bar.index)
            measure = measures[id(staves[bar.row][0])][bar.index]
            note = _note_at(measure, staves, divisions, bar, token)
            if note is None:
                lost[where].append(_count(sign.strokes))
                continue
            chord = rhythm._chord_of(measure, note)
            rolled.update(id(n) for n in chord)
            was = _set(chord, sign.strokes)
            if was is not None:
                changed[where].append(f"{_count(sign.strokes)} (the reading had {was})")
    _take_out(staves, measures, known, rolled, lost, changed)
    out = []
    for where in sorted({**changed, **lost}, key=lambda w: (w[0], w[2], w[1])):
        fields = _where(staves, known[where], where[0]) if where in known else \
            {"page": where[0], "part": None, "staff": None, "measure": None, "number": None}
        if changed.get(where):
            out.append({**fields, "kind": KIND, "resolved": ROLLS_DRAWN, "suggestions": [],
                        "detail": "the original draws the rolls of this bar, and they are written "
                                  f"as drawn: {'; '.join(changed[where])}"})
        if lost.get(where):
            out.append({**fields, "kind": NOT_WRITTEN, "resolved": "",
                        "detail": f"the original draws {len(lost[where])} roll(s) here "
                                  f"({', '.join(lost[where])}) and the note could not be told; "
                                  "not written",
                        "suggestions": ["mark the rolled notes by hand"]})
    return out


def _by_a_head(sign: Sign, layer: vector.Layer, heads, space: float) -> bool:
    """Whether the stem a sign crosses has a head's character at one end.  (A
    head is told by the characters that stand where the reading's heads are.)"""
    kinds: Counter = Counter()
    for _bar, token in heads:
        x1, y1, x2, y2 = token["box"]
        kinds.update(g.key for g in layer.glyphs if x1 - 3 <= g.x <= x2 and y1 <= g.y <= y2)
    x, top, bottom = sign.stem
    return any(kinds.get(g.key, 0) >= 2 and g.x - 0.4 * space <= x <= g.x + 1.7 * space
               and min(abs(g.y - top), abs(g.y - bottom)) <= 0.8 * space for g in layer.glyphs)


def _take_out(staves, measures, known, rolled, lost, changed) -> None:
    """Take out the marks no page draws (`write` has the rule)."""
    extra, marked = [], 0
    for where, bar in known.items():
        if where in lost:
            continue
        part, number = staves[bar.row]
        for note in measures[id(part)][bar.index].findall("note"):
            if _mark(note) is None or (note.findtext("staff") or "1").strip() != str(number):
                continue
            marked += 1
            if id(note) not in rolled:
                extra.append((where, note))
    if not marked or len(extra) > (1 - ALIKE) * marked:
        return
    for where, note in extra:
        notations = note.find("notations")
        ornaments = notations.find("ornaments")
        ornaments.remove(_mark(note))
        if not len(ornaments):
            notations.remove(ornaments)
        if not len(notations):
            note.remove(notations)
        changed[where].append("a roll the original does not draw taken out")


# ---------------------------------------------------------------- between two notes

@dataclass(frozen=True)
class Between:
    """Bars drawn between two notes, one over another."""

    x0: float
    x1: float
    top: float
    bottom: float
    strokes: int


def between(layer: vector.Layer, space: float) -> list[Between]:
    """The stacks of filled bars that could stand between two notes: one to
    five of one width, a space and a half wide at least, over one another."""
    wide = [b for b in layer.slabs if 1.5 * space <= b.x1 - b.x0 <= 20 * space
            and 0.25 * space <= b.thick <= 0.65 * space]
    out: list[list[vector.Slab]] = []
    for bar in sorted(wide, key=lambda b: b.y):
        for stack in out:
            last = stack[-1]
            if abs(last.x0 - bar.x0) <= 0.15 * space and abs(last.x1 - bar.x1) <= 0.15 * space \
                    and 0.4 * space <= bar.y - last.y <= 1.2 * space:
                stack.append(bar)
                break
        else:
            out.append([bar])
    return [Between(s[0].x0, s[0].x1, s[0].y, s[-1].y, len(s)) for s in out if len(s) <= MOST]


def _bar_ticks(part: ET.Element, index: int) -> int | None:
    """How many divisions the bar `index` should hold, by the time signature in force."""
    divisions, beats = None, None
    for measure in part.findall("measure")[:index + 1]:
        for attributes in measure.findall("attributes"):
            said = (attributes.findtext("divisions") or "").strip()
            divisions = int(said) if said.isdigit() else divisions
            time = attributes.find("time")
            if time is not None:
                top, under = time.findtext("beats") or "", time.findtext("beat-type") or ""
                beats = (int(top), int(under)) if top.isdigit() and under.isdigit() else None
    if not divisions or not beats or divisions * 4 * beats[0] % beats[1]:
        return None
    return divisions * 4 * beats[0] // beats[1]


def write_between(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                  drawn: Mapping[int, vector.Layer]) -> list[dict]:
    """A tremolo between two notes: bars drawn between two hollow notes that
    stand next to each other.  (Hollow ones only: black notes joined by bars
    are beamed.)  Each is drawn with the length of the pair, so the file,
    which has them as two plain notes, has a bar too long by one of them.
    Where it has, and the bar is one voice, they are written as MusicXML
    states the sign (half the time each, 2 in the time of 1, `<tremolo>`
    start and stop): a resolved doubt.  Otherwise an open one."""
    from . import noteheads

    staves = witness._staves(tree)
    out: list[dict] = []
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    for span in spans:
        layer = drawn.get(span.page)
        if layer is None:
            continue
        bars = places.on_page(tree, span, readings.get(span.page))
        space = page_space(bars, layer)
        if not space:
            continue
        stacks = between(layer, space)
        for bar in bars:
            heads = sorted((t for _bar, t in _heads([bar])), key=lambda t: t["box"][0])
            for a, b in zip(heads, heads[1:]):
                kind = str(witness._value(a, "cls"))
                if kind not in ("note_half", "note_whole") \
                        or str(witness._value(b, "cls")) != kind \
                        or b["box"][0] - a["box"][2] < 0.5 * space:
                    continue
                high = min(a["box"][1], b["box"][1]) - 4.5 * space
                low = max(a["box"][3], b["box"][3]) + 4.5 * space
                found = [s for s in stacks if high <= s.top and s.bottom <= low
                         and s.x0 >= a["box"][0] - 0.3 * space
                         and s.x1 <= b["box"][2] + 0.3 * space
                         and min(s.x1, b["box"][0]) - max(s.x0, a["box"][2])
                         >= 0.5 * (b["box"][0] - a["box"][2])]
                if len(found) != 1:
                    continue
                part, _number = staves[bar.row]
                measure = part.findall("measure")[bar.index]
                notes = [_note_at(measure, staves, divisions, bar, t) for t in (a, b)]
                if any(n is not None and n.find("notations/ornaments/tremolo[@type='start']")
                       is not None for n in notes):
                    continue
                said = (f"the original draws a tremolo between two {kind[len('note_'):]} notes of "
                        f"this bar ({found[0].strokes} bars between them)")
                if _join(part, measure, bar.index, notes, found[0].strokes):
                    out.append({**_where(staves, bar, span.page), "kind": KIND,
                                "resolved": PAIR_DRAWN, "suggestions": [],
                                "detail": f"{said}: each is drawn with the length of the pair, "
                                          "the reading had both at that length and the bar was too "
                                          "long by one of them; written as one tremolo"})
                else:
                    out.append({**_where(staves, bar, span.page), "kind": NOT_WRITTEN,
                                "resolved": "",
                                "detail": f"{said}; the reading's bar is not too long by one of "
                                          "them, or the notes could not be told: not written",
                                "suggestions": ["write the two notes as one tremolo"]})
    return out


# What stands before <time-modification> in a <note>, in the order MusicXML requires.
_BEFORE_MOD = {"grace", "cue", "chord", "pitch", "rest", "unpitched", "duration", "tie",
               "instrument", "footnote", "level", "voice", "type", "dot", "accidental"}


def _join(part: ET.Element, measure: ET.Element, index: int,
          notes: Sequence[ET.Element | None], strokes: int) -> bool:
    """Write the sign on two notes, where it is certain (`write_between`)."""
    from . import drawn

    a, b = notes
    if a is None or b is None or a is b or measure.find("backup") is not None \
            or measure.find("forward") is not None \
            or any(n.find("time-modification") is not None for n in notes):
        return False
    chords = [rhythm._chord_of(measure, n) for n in notes]
    firsts = [n for n in measure.findall("note")
              if n.find("grace") is None and n.find("chord") is None]
    order = [next((k for k, n in enumerate(firsts) if n is chord[0]), -1) for chord in chords]
    each, wanted = drawn._ticks(chords[0][0]), _bar_ticks(part, index)
    if order[0] < 0 or order[1] != order[0] + 1 or each != drawn._ticks(chords[1][0]) \
            or each < 2 or each % 2 or wanted is None \
            or sum(drawn._ticks(n) for n in firsts) != wanted + each:
        return False
    for chord, kind in zip(chords, ("start", "stop")):
        for note in chord:
            note.find("duration").text = str(each // 2)
            mod = ET.Element("time-modification")
            ET.SubElement(mod, "actual-notes").text = "2"
            ET.SubElement(mod, "normal-notes").text = "1"
            note.insert(sum(1 for child in note if child.tag in _BEFORE_MOD), mod)
        rhythm._tremolo(chord[0], strokes)
        mark = chord[0].findall("notations/ornaments/tremolo")[-1]
        mark.set("type", kind)
        mark.text = str(strokes)
    return True


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               drawn: Mapping[int, vector.Layer], look: Callable) -> list[dict]:
    """The rolls, then the tremolos between two notes: the fields of each doubt."""
    return [*write(tree, spans, readings, drawn, look),
            *write_between(tree, spans, readings, drawn)]


def answered(doubt, found: Sequence[Mapping]) -> bool:
    """Whether an open `roll-not-written` doubt of the picture's reader
    (about a bar, or a whole page) is answered by the drawing: rolls were
    written there and none was left over."""
    if doubt.kind != NOT_WRITTEN or doubt.resolved:
        return False
    here = [f for f in found if f["page"] == doubt.page
            and (doubt.measure is None or f["measure"] == doubt.measure)]
    return any(f["resolved"] == ROLLS_DRAWN for f in here) \
        and not any(f["kind"] == NOT_WRITTEN for f in here)
