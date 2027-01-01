"""The bars of each line of a drawn page, counted and measured from its drawing.

A page exported from a notation program draws its staff lines, its barlines,
the thick line of a multi-bar rest and every digit exactly (`vector`).  So the
bars of a line can be listed without recognising anything: each stretch
between two barlines is one printed bar, and a thick line under a number is
that many.

That would still be a belief about somebody's drawing.  What makes it a
witness is the number the page prints at the head of its lines: from one
number to the next there must be exactly as many bars as were counted, and
only the lines where that holds are believed (`Line.checked`).  The numbers
are plain text and the bars are lines; nothing that was recognised is on
either side of the sum.

What a character *is* is not looked up (`vector` has why).  A digit of a time
signature is learned from the first engine's own boxes: it called the stack
at this place 3/8, so the upper character is a 3 and the lower an 8, and a
character most of its sightings call one digit is that digit (`digits`).

Pure functions over `vector.Layer`s and the detector's boxes; knows nothing
of the file.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from . import vector

_TIME = re.compile(r"meterSig_(\d+)_(\d+)$")
Key = tuple[str, int]                      # a character: its font and code

#: The music fonts from before SMuFL that share one layout (`confirm._SONATA`).
OLD_FONTS = re.compile(r"(Opus|Helsinki|Inkpen2|Maestro|Jazz)(Special)?(Std|Wide)?$")
_BLACK_HEAD, _WHOLE_TIMES = 0xCF, {0x63: "meterSig_4_4", 0x43: "meterSig_2_2"}


def mac_byte(code: int) -> int | None:
    """The byte of a character in a symbol font (U+F0xx) or on a Mac."""
    if 0xF000 <= code <= 0xF0FF:
        return code & 0xFF
    try:
        return chr(code).encode("mac_roman")[0]
    except (UnicodeEncodeError, ValueError):
        return None


def _old_layout(classes: Mapping[Key, str]) -> set[str]:
    """The fonts of the old layout in this drawing: known by name, and with
    the black head where the layout has it (a font renumbered page by page
    keeps its name)."""
    return {font for (font, code), name in classes.items()
            if name.startswith("note") and mac_byte(code) == _BLACK_HEAD
            and OLD_FONTS.match(font) and "Special" not in font}


@dataclass
class Bar:
    """One printed bar.  `count` is how many bars it stands for: 1 for an
    ordinary one, more under the number over a multi-bar rest, None where
    there is such a number and it is not known."""

    x0: float
    x1: float
    count: int | None = 1
    line: bool = False                     # the thick line of a multi-bar rest
    over: list[vector.Glyph] = field(default_factory=list)     # the count's characters
    metre: tuple[int, int] | None = None   # the time signature drawn at its head
    unread: bool = False                   # one is drawn there and is not known
    glyphs: list[vector.Glyph] = field(default_factory=list)   # on and round its staff


@dataclass
class Line:
    """One staff across the page.  `y` is its middle line, `number` the bar
    number printed at its head, `first` the number its first bar has by the
    sum, and `checked` whether that sum was proved by a printed number after
    it."""

    page: int
    y: float
    space: float
    x0: float
    x1: float
    bars: list[Bar] = field(default_factory=list)
    number: int | None = None
    first: int | None = None
    checked: bool = False

    @property
    def top(self) -> float:
        return self.y - 2 * self.space

    @property
    def bottom(self) -> float:
        return self.y + 2 * self.space


# ------------------------------------------------------------------- the staff

def _level(layer: vector.Layer) -> list[vector.Stroke]:
    """Level lines a sixth of an inch long or more, drawn as lines or as thin
    filled boxes.

    A line drawn thicker than such a box may be is no staff line either: one
    program draws a multi-bar rest's bar as a stroke 2.88 pt thick whose
    middle is 0.24 pt under the staff's middle line (staff lines 0.48 pt),
    and as a row of its own it split the staff's five rows, so that each of
    the five lines was taken for a one-line staff (the owner's backup, 10
    pages of 9 pieces, 504 measures never held against the drawing)."""
    pt = layer.scale
    out = [s for s in layer.strokes if abs(s.y1 - s.y0) < 0.1 * pt and s.length >= 12 * pt
           and s.width <= 1.2 * pt]
    out += [vector.Stroke(b.x0, (b.y0 + b.y1) / 2, b.x1, (b.y0 + b.y1) / 2, b.y1 - b.y0)
            for b in layer.boxes
            if b.filled and b.x1 - b.x0 >= 12 * pt and b.y1 - b.y0 <= 1.2 * pt]
    return out


def _upright(layer: vector.Layer) -> list[vector.Stroke]:
    """Upright lines, top end first, with their thickness."""
    out = [vector.Stroke(s.x0, min(s.y0, s.y1), s.x1, max(s.y0, s.y1), s.width)
           for s in layer.strokes if abs(s.x1 - s.x0) < 0.1 * layer.scale]
    out += [vector.Stroke((b.x0 + b.x1) / 2, b.y0, (b.x0 + b.x1) / 2, b.y1, b.x1 - b.x0)
            for b in layer.boxes if b.filled and b.y1 - b.y0 > 3 * (b.x1 - b.x0)]
    return out


def staves(layer: vector.Layer, page: int = 0) -> list[Line]:
    """The staves a page draws, top to bottom: five level lines evenly spaced,
    with whatever runs on alone at the height of the middle one (a staff that
    changes to one line), or one line most of the page wide with no others
    near it."""
    rows: list[list] = []                          # [y, left, right, drawn length]
    level = _level(layer)
    least = 0.05 * max((s.length for s in level), default=0)     # a ledger line is shorter
    for s in sorted((s for s in level if s.length >= least), key=lambda s: s.y0):
        if rows and s.y0 - rows[-1][0] <= 0.15 * layer.scale:
            rows[-1][1:] = [min(rows[-1][1], s.x0), max(rows[-1][2], s.x1),
                            rows[-1][3] + s.length]
        else:
            rows.append([s.y0, s.x0, s.x1, s.length])
    if not rows:
        return []
    widest = max(length for _y, _a, _b, length in rows)
    out: list[Line] = []
    used: set[int] = set()
    for i in range(len(rows) - 4):
        if i in used:
            continue
        five = rows[i:i + 5]
        steps = [b[0] - a[0] for a, b in zip(five, five[1:])]
        space = sum(steps) / 4
        if space > 12 * layer.scale or max(steps) - min(steps) > 0.12 * space \
                or max(r[1] for r in five) >= min(r[2] for r in five):
            continue
        used.update(range(i, i + 5))
        out.append(Line(page, five[2][0], space, min(r[1] for r in five),
                        max(r[2] for r in five)))
    if out:
        usual = sorted(line.space for line in out)[len(out) // 2]
        out += [Line(page, y, usual, a, b) for i, (y, a, b, length) in enumerate(rows)
                if i not in used and length >= 0.5 * widest
                and all(abs(y - line.y) > 4 * usual for line in out)]
    else:
        out = _one_line_staves(layer, page, rows, widest)
    for line in out:                       # a short stretch of one line at either end
        for s in sorted((s for s in level if abs(s.y0 - line.y) <= 0.15 * layer.scale),
                        key=lambda s: s.x0, reverse=True):
            if line.x0 - 3 * line.space <= s.x1 and s.x0 < line.x0:
                line.x0 = s.x0
        for s in sorted((s for s in level if abs(s.y0 - line.y) <= 0.15 * layer.scale),
                        key=lambda s: s.x0):
            if s.x0 <= line.x1 + 3 * line.space and s.x1 > line.x1:
                line.x1 = s.x1
    return sorted(out, key=lambda line: line.y)


def _one_line_staves(layer: vector.Layer, page: int, rows: Sequence[Sequence[float]],
                     widest: float) -> list[Line]:
    """A page drawn on one-line staves only: the lines most of the page wide
    that a barline crosses, an upright reaching as far above the line as
    below.  With no five lines to measure, a staff space is taken as half
    the reach of the tallest such upright across each line, the middle of
    them: a barline of a one-line staff stands as tall as a five-line
    staff's (the owner's backup, Finale: 9.3 pt either side, the strokes
    ending a rest's thick line 4.5 pt, the music font 18.5 pt, so 4.6 pt a
    space).  4 pages of 3 pieces had no staff found at all, 166 measures
    never held against the drawing."""
    pt = layer.scale
    long = [(y, a, b) for y, a, b, length in rows if length >= 0.5 * widest]
    reach: dict[float, float] = {}
    for s in _upright(layer):
        for y, a, b in long:
            up, down = y - s.y0, s.y1 - y
            if a <= s.x0 <= b and up > 0.5 * pt and down > 0.5 * pt \
                    and abs(up - down) <= 0.15 * max(up, down):
                reach[y] = max(reach.get(y, 0.0), (up + down) / 2)
    if not reach:
        return []
    space = sorted(reach.values())[len(reach) // 2] / 2
    # Sibelius draws it a space either side.  The heads and rests standing on
    # the lines tell: a music font's size is four spaces (2027-01-01: two
    # pages taken at half their size, a rest's bar not seen for what it is
    # and two bars too many on every line that has one).
    whole = sum(1 for g in layer.glyphs if abs(g.size - 8 * space) <= 0.8 * space and any(
        abs(g.y - y) <= 0.3 * space for y in reach))
    half = sum(1 for g in layer.glyphs if abs(g.size - 4 * space) <= 0.8 * space and any(
        abs(g.y - y) <= 0.3 * space for y in reach))
    if whole > half:
        space *= 2
    if space > 12 * pt:
        return []
    out: list[Line] = []
    for y, a, b in long:
        if y in reach and abs(reach[y] - (1 if whole > half else 2) * space) <= 0.25 * space \
                and all(abs(y - line.y) > 4 * space for line in out):
            out.append(Line(page, y, space, a, b))
    return out


def _thick(layer: vector.Layer, line: Line) -> list[vector.Box]:
    """The solid level bars on the middle of a staff: the line of a multi-bar
    rest, or a beam that happens to lie there.  Drawn as a filled box, or as
    one line as thick as that."""
    drawn = [vector.Box(s.x0, s.y0 - s.width / 2, s.x1, s.y0 + s.width / 2, True)
             for s in layer.strokes if abs(s.y1 - s.y0) < 0.05 * line.space and not s.dashed]
    return [b for b in (*layer.boxes, *drawn) if b.filled and b.x1 - b.x0 >= 2.5 * line.space
            and 0.35 * line.space <= b.y1 - b.y0 <= 1.3 * line.space
            and abs((b.y0 + b.y1) / 2 - line.y) <= 0.3 * line.space]


def barlines(layer: vector.Layer, line: Line) -> list[tuple[float, float]]:
    """(left, right) of each barline of a staff: an upright line from its top
    line to its bottom one, or a space either side of the middle where one
    line is drawn; two or three close together are one.  A stem can stand
    exactly so high: where the page's other uprights are nearly all of one
    thickness and some of these have another thin one, the ones as thick as a
    stem are left out.

    What is counted for the stems' thickness leaves out the barlines of the
    other staves (an upright from a staff's top line to its bottom one): on
    a page of rests they were most of its uprights, the stems' thickness
    was taken to be the barlines', and every line with a multi-bar rest on
    it lost all its barlines, keeping only the strokes that end the rest's
    thick line (the owner's new part B, page 2: five lines of nine)."""
    slack = 0.12 * line.space
    here, stems = [], Counter()
    rows = sorted(s.y0 for s in _level(layer))

    def on_a_line(y: float) -> bool:
        at = bisect.bisect_left(rows, y - slack)
        return at < len(rows) and rows[at] <= y + slack

    for s in _upright(layer):
        tall = abs(s.y0 - line.top) <= slack and abs(s.y1 - line.bottom) <= slack
        short = abs(s.y0 - line.y + line.space) <= slack \
            and abs(s.y1 - line.y - line.space) <= slack
        if (tall or short) and line.x0 - line.space <= s.x0 <= line.x1 + line.space:
            here.append((s, tall))
        elif not (abs(s.y1 - s.y0 - 4 * line.space) <= 2 * slack
                  and on_a_line(s.y0) and on_a_line(s.y1)):
            stems[round(s.width / layer.scale, 2)] += 1
    # The short strokes that end a thick rest line are as high as a barline
    # of one line.  They are set aside first: thinner than the barlines
    # (0.39 pt against 0.60), they were taken for the barlines' own
    # thickness below, the real barlines were left out as stems and then the
    # strokes too, and the staff had no barline at all (the owner's backup:
    # 17 pages of 14 pieces, 883 measures never held against the drawing).
    thick = _thick(layer, line)
    here = [p for p in here if not any(
        min(abs(p[0].x0 - b.x0), abs(p[0].x0 - b.x1)) <= 0.4 * line.space for b in thick)]
    if stems:
        stem = stems.most_common(1)[0][0]
        others = [p for p in here if abs(p[0].width / layer.scale - stem) > 0.015]
        # The thick line that ends a piece says nothing of how thin the others are.
        if any(s.width / layer.scale < 2 * stem for s, _tall in others):
            here = others
    # Half as tall is a barline only where the staff is one line there.
    five = [(s.x0, s.x1) for s in _level(layer) if abs(s.y0 - line.top) <= slack]
    inside = 0.2 * line.space
    kept = [s for s, tall in here
            if tall or not any(a + inside < s.x0 < b - inside for a, b in five)]
    out: list[list[float]] = []
    for s in sorted(kept, key=lambda s: s.x0):
        if out and s.x0 - out[-1][1] <= 1.2 * line.space:
            out[-1][1] = s.x0
        else:
            out.append([s.x0, s.x0])
    return [(a, b) for a, b in out]


# ------------------------------------------------------------------ the digits

def digits(layers: Mapping[int, vector.Layer],
           boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
           least: int = 2, pure: float = 0.6) -> dict[Key, int]:
    """(font, code) -> the digit that character is, from the time signatures
    the first engine's detector boxed: the characters in the upper half of
    the box spell the upper number and those in the lower half the lower,
    where there are as many of them as it has digits.  A character is a digit
    that `pure` of its sightings, and at least `least`, call it; two
    characters of one font are never the same digit (the one seen as it more
    often is).

    A 1 is hardly ever sighted: the detector has no class for 3/16.  But the
    only lower number that ends in a 6 is 16, so a character that stands
    before a 6 under a known digit is a 1, and each place votes for it."""
    votes: dict[Key, Counter] = defaultdict(Counter)
    for page, layer in layers.items():
        for name, box in boxes.get(page) or ():
            match = _TIME.match(name)
            if not match:
                continue
            tall = box[3] - box[1]
            inside = [g for g in layer.glyphs
                      if box[0] - 0.15 * tall <= (g.x + g.right) / 2 <= box[2] + 0.15 * tall
                      and box[1] - 0.1 * tall <= g.y <= box[3] + 0.1 * tall]
            heights = sorted({round(g.y, 1) for g in inside})
            if len(heights) != 2 or heights[1] - heights[0] < 0.3 * tall:
                continue
            for y, text in zip(heights, match.groups()):
                row = sorted((g for g in inside if abs(g.y - y) < 0.2), key=lambda g: g.x)
                if len(row) == len(text):
                    for glyph, digit in zip(row, text):
                        votes[glyph.key][int(digit)] += 1
    sure = _elected(votes, least, pure)
    six = {key for key, digit in sure.items() if digit == 6}
    for layer in layers.values():
        for g in layer.glyphs:
            if g.key not in six:
                continue
            before = [o for o in layer.glyphs if o.font == g.font and o.key not in sure
                      and abs(o.y - g.y) < 0.2 and 0 < g.x - o.x and abs(g.x - o.right) < 0.1 * g.size]
            above = [o for o in layer.glyphs if o.key in sure
                     and abs(g.y - o.y - 0.5 * g.size) < 0.05 * g.size
                     and abs(g.x - (o.x + o.right) / 2) < 0.15 * g.size]
            if len(before) == 1 and len(above) == 1:
                votes[before[0].key][1] += 1
    found = _old_digits(_own_codes(_elected(votes, least, pure)), classes_of(layers, boxes))
    return _own_codes(_by_the_sum(found, layers, boxes))


#: The code of a 0 where a font's digits keep codes of their own: as text; a
#: font of the "symbol" kind, whose bytes a PDF gives from U+F000; and the
#: time signature digits of the standard music font layout (SMuFL, U+E080).
_NOUGHTS = (ord("0"), 0xF000 + ord("0"), 0xE080)


def _own_codes(found: Mapping[Key, int]) -> dict[Key, int]:
    """A font whose learned digits all have the digits' own codes has not been
    renumbered, and its other digits are theirs too (`_NOUGHTS`).  Sibelius's
    Opus font in a browser's PDF has its digits at U+F030 to U+F039, and
    Finale's Maestro at SMuFL's U+E080 to U+E089; on a page of rests no time
    signature had shown most of them (one part 13 rest counts unread of 13,
    another 9 of 9, a Finale part on one-line staves 2 of 4)."""
    found = dict(found)
    for font in {font for font, _code in found}:
        mine = [(key[1], digit) for key, digit in found.items() if key[0] == font]
        for nought in _NOUGHTS:
            if all(code == nought + digit for code, digit in mine):
                found.update({(font, nought + digit): digit for digit in range(10)})
    return found


def _old_digits(found: Mapping[Key, int], classes: Mapping[Key, str]) -> dict[Key, int]:
    """The digits of a font of the old layout, which have their own codes: all
    135 learned from time signatures in 24 of the owner's parts do
    (2027-01-01).  A part whose one change of time is boxed once learned none."""
    found = dict(found)
    for font in _old_layout(classes) - {font for font, _code in found}:
        found.update({(font, nought + digit): digit for nought in _NOUGHTS[:2] for digit in range(10)})
    return found


def _music_fonts(layers: Mapping[int, vector.Layer], classes: Mapping[Key, str]) -> set[str]:
    """The fonts some of whose characters the detector calls a note or a rest."""
    return {g.font for layer in layers.values() for g in layer.glyphs
            if classes.get(g.key, "").startswith(("note", "rest", "mRest", "multiRest"))}


def _by_the_sum(known: Mapping[Key, int], layers: Mapping[int, vector.Layer], boxes) -> dict:
    """The digits no time signature shows, a 0 and most often a 1, from the
    counts over rests that the printed bar numbers prove (`check`): in "10"
    between bar 39 and a bar 50 each character is what stands there.  Twice at
    least, never otherwise, and no digit another character already is.

    A music font none of whose digits a time signature showed is asked too
    (a page of rests in a part shows few time signatures, and its counts are
    then the only digits it draws)."""
    known = dict(known)
    classes = classes_of(layers, boxes)
    fonts = {font for font, _code in known} | _music_fonts(layers, classes)
    missing = {font: set(range(10)) - {d for (f, _c), d in known.items() if f == font}
               for font in fonts}
    if not any(missing.values()):
        return known
    lines = [line for page in sorted(layers)
             for line in read(page, layers[page], known, classes, fonts)]
    check(lines, opens=False)
    votes: dict[Key, Counter] = defaultdict(Counter)
    for line in lines:
        for bar in line.bars if line.checked else ():
            over = sorted(bar.over, key=lambda g: g.x)
            if bar.count and len(str(bar.count)) == len(over):
                for glyph, digit in zip(over, str(bar.count)):
                    if glyph.key not in known:
                        votes[glyph.key][int(digit)] += 1
    # Once is enough where the character's own code is that digit's: the
    # code is a second witness (a part whose only proved count was one 7).
    elected = _elected(votes, 2, 1.0)
    elected.update({key: digit for key, digit in _elected(votes, 1, 1.0).items()
                    if any(key[1] == nought + digit for nought in _NOUGHTS)
                    and key not in elected and digit not in
                    {d for (f, _c), d in elected.items() if f == key[0]}})
    for key, digit in elected.items():
        if digit in missing.get(key[0], ()):
            known[key] = digit
    return known


def _elected(votes: Mapping[Key, Counter], least: int, pure: float) -> dict[Key, int]:
    best: dict[tuple[str, int], tuple[int, Key]] = {}
    for key, counted in votes.items():
        digit, n = counted.most_common(1)[0]
        if n < least or n < pure * sum(counted.values()):
            continue
        if best.get((key[0], digit), (0, None))[0] < n:
            best[(key[0], digit)] = (n, key)
    return {key: digit for (_font, digit), (_n, key) in best.items()}


def classes_of(layers: Mapping[int, vector.Layer],
               boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> dict[Key, str]:
    """What the detector calls each character (`vector.glyph_classes`).  The
    sign of a whole bar's rest is one character with two names there, and
    with its votes split between them it would have neither.

    The sign of common or cut time stands once in most parts, which is too
    seldom for a vote, and every bar after it then had no metre: nothing in
    two parts of one file could be written from their drawing (2027-01-01).
    In a font of the old layout it is known by its code."""
    plain = {page: [("rest_whole" if name == "mRest_measure" else name, box)
                    for name, box in found] for page, found in boxes.items()}
    out = {key: name for key, (name, _box) in vector.glyph_classes(layers, plain).items()}
    old = _old_layout(out)
    for key in {g.key for layer in layers.values() for g in layer.glyphs if g.font in old} if old else ():
        whole = _WHOLE_TIMES.get(mac_byte(key[1]) or 0)
        if whole:
            out.setdefault(key, whole)
    return out


def _numbers(glyphs: Sequence[vector.Glyph], known: Mapping[Key, int], gap: float
             ) -> list[tuple[int, float, float, float]]:
    """(number, left, right, pen height) of each run of known digits side by
    side on one height."""
    out: list[list] = []
    for g in sorted((g for g in glyphs if g.key in known), key=lambda g: (round(g.y, 1), g.x)):
        if out and abs(out[-1][3] - g.y) < 0.2 and 0 <= g.x - out[-1][1] and \
                g.x - out[-1][2] <= gap:
            out[-1][0] = out[-1][0] * 10 + known[g.key]
            out[-1][2] = g.right
        else:
            out.append([known[g.key], g.x, g.right, g.y])
    return [tuple(run) for run in out]


# -------------------------------------------------------------------- the bars

def _head_number(layer: vector.Layer, line: Line) -> int | None:
    """The bar number at the head of a line: a word of plain digits over the
    start of the staff, nearest to it."""
    space = line.space
    words: list[list[vector.Glyph]] = []
    for g in sorted(layer.glyphs, key=lambda g: (g.font, round(g.y, 1), g.x)):
        last = words[-1][-1] if words else None
        if last is not None and last.font == g.font and abs(last.y - g.y) < 0.2 \
                and -0.2 * g.size <= g.x - last.right <= 0.2 * g.size:
            words[-1].append(g)
        else:
            words.append([g])
    found = []
    for word in words:
        text = "".join(g.text for g in word)
        if text.isascii() and text.isdigit() and len(text) <= 4 \
                and line.x0 - 8 * space <= word[0].x <= line.x0 + 3 * space \
                and line.top - 8 * space <= word[0].y <= line.top - 0.2 * space:
            found.append((word[0].y, int(text)))
    return max(found)[1] if found else None


def _on(line: Line, glyphs: Sequence[vector.Glyph]) -> list[vector.Glyph]:
    """The characters whose pen stands on the staff itself."""
    return [g for g in glyphs
            if line.top - 0.6 * line.space <= g.y <= line.bottom + 0.6 * line.space]


def _metre(bar: Bar, line: Line, known: Mapping[Key, int],
           sounds: Sequence[str], classes: Mapping[Key, str]) -> None:
    """Set the time signature drawn at the head of a bar: two numbers of known
    digits, one over the other, two spaces apart on the staff, left of any
    note or rest.  `unread` where the detector's word for a character is
    that it is (part of) a time signature and no such pair is there."""
    first = min((g.x for g in bar.glyphs if classes.get(g.key, "").startswith(tuple(sounds))),
                default=bar.x1)
    here = [g for g in _on(line, bar.glyphs) if g not in bar.over]   # nor the count
    runs = [r for r in _numbers(here, known, 0.6 * line.space) if r[1] < first]
    space = line.space
    pairs = [(a, b) for a in runs for b in runs
             if abs(b[3] - a[3] - 2 * space) <= 0.3 * space
             and abs((a[1] + a[2]) / 2 - (b[1] + b[2]) / 2) <= space]
    if len(pairs) == 1:
        upper, lower = pairs[0][0][0], pairs[0][1][0]
        if upper and lower in (1, 2, 4, 8, 16, 32):
            bar.metre = (upper, lower)
            return
    # One character for a whole signature: the C of common time.
    whole = [_TIME.match(classes.get(g.key, "")) for g in here if g.key not in known]
    whole = [found for found in whole if found]
    if not pairs and len(whole) == 1:
        bar.metre = (int(whole[0][1]), int(whole[0][2]))
        return
    bar.unread = bool(pairs) or any(
        (g.key in known or classes.get(g.key, "").startswith("meterSig"))
        and g.x < first for g in here)


def _count(bar: Bar, line: Line, layer: vector.Layer, known: Mapping[Key, int],
           classes: Mapping[Key, str], fonts: set[str] | None = None,
           rows: Sequence[Line] = ()) -> None:
    """Set how many bars a printed bar stands for, where it is a rest with a
    count over it: the thick line across the staff, or nothing on the staff
    but rests, under a number over its middle that is no text.

    Where nothing stands over the staff there, the number may be printed
    under it (some publishers do; two of the owner's scanned parts,
    2026-12-19): looked for in the whole drawing, not only in the characters
    nearest this staff by their pen, since a number between two staves has
    its pen nearer the lower one; and one clearly nearer another of the
    page's staves (`rows`) is that staff's."""
    space, middle = line.space, (bar.x0 + bar.x1) / 2
    solid = [b for b in _thick(layer, line)
             if bar.x0 - space <= b.x0 and b.x1 <= bar.x1 + space]
    notes = any(classes.get(g.key, "").startswith("note") for g in bar.glyphs)
    bar.line = bool(solid) and not notes
    if notes:
        return
    if bar.line:
        middle = (min(b.x0 for b in solid) + max(b.x1 for b in solid)) / 2
    if fonts is None:
        fonts = {key[0] for key in known}

    def counted(g: vector.Glyph) -> bool:
        return g.font in fonts and (g.key in known or classes.get(g.key, "meterSig").startswith(
            ("meterSig", "multiRest"))) and abs((g.x + g.right) / 2 - middle) <= 2 * space

    over = sorted((g for g in bar.glyphs if counted(g)
                   and line.y - 7 * space <= g.y <= line.y - 2.3 * space), key=lambda g: g.x)
    near = [r for r in _numbers(over, known, 0.6 * space)
            if abs((r[1] + r[2]) / 2 - middle) <= 1.2 * space]
    if not over:
        # Under the staff only one number of known digits counts: other
        # characters there (a fingering, a word in the music font) made four
        # bars of plain rest on the owner's parts unknown when they were let
        # say "not known" as they do over it.
        under = sorted((g for g in layer.glyphs if counted(g) and g.key in known
                        and bar.x0 <= g.x <= bar.x1
                        and line.y + 3.5 * space <= g.y <= line.y + 9 * space
                        and not _nearer_another(g, line, rows)), key=lambda g: g.x)
        below = [r for r in _numbers(under, known, 0.6 * space)
                 if abs((r[1] + r[2]) / 2 - middle) <= 1.2 * space]
        level = [g for g in layer.glyphs if abs(g.y - below[0][3]) < 0.2
                 and below[0][1] - space <= g.x <= below[0][2] + space] if len(below) == 1 else []
        # nothing else level with it: "(87-88)", the bars a rest stands for
        if len(below) == 1 and all(abs(g.y - below[0][3]) < 0.2 for g in under) \
                and all(g in under for g in level):
            over, near = under, below
    if len(near) == 1:
        bar.over = [g for g in over if abs(g.y - near[0][3]) < 0.2]
        # A character beside them that is not known may be a digit: 13 was a 3.
        bar.count = None if any(g.key not in known for g in bar.over) else near[0][0] or None
    elif bar.line or over:
        bar.count = None
        bar.over = over
    if bar.line:
        stood = _range(bar, middle, line, layer, rows)
        if stood is not None:
            # In words the file spells out, so it is what a number over the line that is
            # not known says; a known one that says otherwise is not believed, nor is it.
            bar.count = stood if bar.count in (None, stood) else None


#: "(87-88)": the first and last of the bars a rest stands for.
_RANGE = re.compile(r"^\(?(\d{1,4})[-\x96\u2013\u2014](\d{1,4})\)?$")


def _range(bar: Bar, middle: float, line: Line, layer: vector.Layer,
           rows: Sequence[Line] = ()) -> int | None:
    """How many bars the range printed under a rest names, "(87-88)" for two.

    Some publishers' parts have one under every rest of many bars.  Over the
    staff such a pair of numbers is a tempo ("70-80"), so only one under it
    counts, with its middle under the rest's and nearer no other staff."""
    space = line.space
    level = sorted((g for g in layer.glyphs if bar.x0 <= g.x <= bar.x1
                    and line.bottom + 0.3 * space <= g.y <= line.bottom + 7 * space
                    and not _nearer_another(g, line, rows)), key=lambda g: (g.font, round(g.y, 1), g.x))
    words: list[list[vector.Glyph]] = []
    for g in level:
        last = words[-1][-1] if words else None
        if last is not None and last.font == g.font and abs(last.y - g.y) < 0.2 \
                and -0.2 * g.size <= g.x - last.right <= 0.2 * g.size:
            words[-1].append(g)
        else:
            words.append([g])
    said = set()
    for word in words:
        found = _RANGE.match("".join(g.text for g in word))
        if found and int(found[2]) > int(found[1]) \
                and abs((word[0].x + word[-1].right) / 2 - middle) <= 2 * space:
            said.add(int(found[2]) - int(found[1]) + 1)
    return said.pop() if len(said) == 1 else None


def _nearer_another(g: vector.Glyph, line: Line, rows: Sequence[Line]) -> bool:
    """Whether a character under `line` stands clearly nearer the top of
    another staff below it than this one's bottom (its middle a space over
    its pen: a count's digits are two spaces tall), by `barnum.NEARER`."""
    from .barnum import NEARER

    middle = g.y - line.space
    mine = middle - line.bottom
    return any(other.top >= line.bottom and other.top - middle < mine - NEARER * line.space
               for other in rows if other is not line)


def read(page: int, layer: vector.Layer, known: Mapping[Key, int],
         classes: Mapping[Key, str], counted: set[str] | None = None) -> list[Line]:
    """The lines of a page with their bars.  `known` is `digits`, `classes`
    the detector's word for each character (`vector.glyph_classes`);
    `counted` the fonts a rest's count may be in, where not only those of
    `known`."""
    sounds = ("note", "rest", "mRest", "multiRest")
    out = []
    ends = {line.y: barlines(layer, line) for line in staves(layer, page)}
    rows = [line for line in staves(layer, page) if ends[line.y]]
    fonts = {font for font, _code in known}
    round_ = defaultdict(list)             # each character with the staff nearest it
    for g in layer.glyphs:
        if fonts and g.font not in fonts and classes.get(g.key, "").startswith("note"):
            continue                       # the note of a metronome mark
        if rows:
            nearest = min(rows, key=lambda line: abs(line.y - g.y))
            if abs(nearest.y - g.y) <= 9 * nearest.space:
                round_[id(nearest)].append(g)
    for line in rows:
        left, opening = line.x0, None
        heads = [g for g in round_[id(line)] if classes.get(g.key, "").startswith("note")
                 and min(abs(g.y - line.top), abs(g.y - line.bottom)) <= 0.7 * line.space]
        for a, b in ends[line.y]:
            # A head on the top line with its stem down to the bottom one: in a
            # font whose stems are as thick as its barlines, three bars too
            # many on a line (2027-01-01).
            if a == b and any(g.x - 0.15 * line.space <= a <= g.right + 0.15 * line.space for g in heads):
                continue
            if a - left > 2 * line.space:
                bar = Bar(left, a)
                bar.glyphs = [g for g in round_[id(line)]
                              if left - 0.3 * line.space <= g.x < a - 0.3 * line.space]
                _count(bar, line, layer, known, classes, counted, rows)
                # A line that opens with a repeat sign has an upright behind
                # its clef, and that is no bar.  A time signature printed there is
                # the next bar's (2027-01-01: a 4/4 before a repeat's start was
                # not seen, and 16 bars of it were put under the 3/4 before).
                named = [classes.get(g.key, "") for g in bar.glyphs]
                if not line.bars and not bar.line and a - left < 12 * line.space \
                        and any(name.startswith("clef") for name in named) \
                        and not any(name.startswith(sounds) for name in named):
                    left = b
                    _metre(bar, line, known, sounds, classes)
                    opening = bar
                    continue
                _metre(bar, line, known, sounds, classes)
                # A time signature alone between a double barline and the sign that
                # opens a repeat is the next bar's as well (2027-01-01: one bar
                # too many at two such places, in the drawing and the reading).
                staffed = [g for g in bar.glyphs if abs(g.y - line.y) <= 2.5 * line.space]
                if line.bars and not bar.line and bar.metre is not None and a - left < 8 * line.space \
                        and all(classes.get(g.key, "").startswith("meterSig") or g.key in known for g in staffed):
                    left, opening = b, bar
                    continue
                if opening is not None and bar.metre is None and not bar.unread:
                    bar.metre, bar.unread = opening.metre, opening.unread
                opening = None
                line.bars.append(bar)
            left = b
        line.number = _head_number(layer, line)
        if line.bars:
            out.append(line)
    return out


def check(lines: Sequence[Line], opens: bool = True) -> None:
    """Prove the lines' bars by the numbers the page prints, in place.

    `lines` are the piece's, in reading order.  From one line with a number
    to the next the counts must come to the difference; a single count that
    is not known is then what is missing, if it is spelled with as many
    characters.  The lines between are `checked` and know the number of their
    first bar.  `opens` says they start the piece.  The last stretch has no number after it: it is checked only
    where everything before it was, and its counts are all known.
    """
    at = [k for k, line in enumerate(lines) if line.number is not None]
    if opens and lines and (not at or at[0] != 0):
        lines[0].number = 1                # the first line prints none: it is bar 1
        at.insert(0, 0)
    whole = True
    for i, start in enumerate(at):
        stop = at[i + 1] if i + 1 < len(at) else len(lines)
        stretch = lines[start:stop]
        bars = [bar for line in stretch for bar in line.bars]
        unknown = [bar for bar in bars if bar.count is None]
        total = sum(bar.count for bar in bars if bar.count is not None)
        if i + 1 < len(at):
            left = lines[stop].number - lines[start].number - total
            if len(unknown) == 1 and left >= 1 and (
                    left == 1 and not unknown[0].line
                    or left > 1 and len(str(left)) == len(unknown[0].over)):
                unknown[0].count = left
            elif unknown or left:
                whole = False
                continue
        elif unknown or not whole or len(at) < 3:
            continue
        number = lines[start].number
        for line in stretch:
            line.checked, line.first = True, number
            number += sum(bar.count for bar in line.bars)


def lines_of(layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
             pages: Sequence[int] | None = None) -> list[Line]:
    """Every line of a piece's drawn pages, in order, with its bars, checked
    against the printed numbers.  `boxes` is each page's detections as
    (class, box); `pages` all the piece's pages in order, so that a page with
    no drawing between two others breaks the sum."""
    known = digits(layers, boxes)
    classes = classes_of(layers, boxes)
    out: list[Line] = []
    stretch: list[Line] = []
    opens = True
    for page in pages if pages is not None else sorted(layers):
        if page in layers:
            stretch += read(page, layers[page], known, classes)
            continue
        check(stretch, opens)
        out += stretch
        stretch, opens = [], False
    check(stretch, opens)
    return out + stretch
