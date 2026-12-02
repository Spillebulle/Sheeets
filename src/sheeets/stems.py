"""The notes of a drawn page at the values its drawing gives them.

`drawn_bars` takes a note's value from the first engine's word for its head.
A drawn page says more than that: every stem is an upright line, every beam a
shape of four corners, every flag, dot, rest and tuplet number a character at
a place.  Here they are put together, one printed bar at a time, as the
columns a player reads from left to right (`Column`), and the bar is believed
only where those columns fill the metre drawn exactly and in one way
(`bar_of`).  Nothing that was recognised is on either side of that sum except
what each character is (`ruled.classes_of`).

- **A value** is the head's, with one halving for each beam that crosses the
  stem, or what the flags on it are worth (`Signs.flags`, learned from the
  first engine's values of the notes that carry them).

One voice: two heads or a head and a rest side by side that are not one
column are not taken apart, and the bar is left unread.

Pure functions over `vector.Layer` and `ruled.Line`; knows nothing of the file.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable, Mapping, Sequence

from . import ruled, vector

SMALL = 0.85                # of the size of the bar's other heads: a grace note's
VALUES = ("long", "breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th", "128th",
          "256th")
LENGTH = {name: Fraction(16) / 2 ** k for k, name in enumerate(VALUES)}
NORMAL = {3: 2, 5: 4, 6: 4, 7: 4, 9: 8, 10: 8, 11: 8, 12: 8}


@dataclass
class Column:
    """Heads on one stem (or at one place), or a rest.  `places` are the
    heads' heights in steps over the middle line, lowest first, as `heads`."""

    x: float
    value: str
    heads: list[vector.Glyph] = field(default_factory=list)
    places: list[int] = field(default_factory=list)
    rest: vector.Glyph | None = None
    dots: int = 0
    grace: bool = False
    stem: vector.Stroke | None = None
    slabs: list[vector.Beam] = field(default_factory=list)      # the beams on its stem
    group: int | None = None               # which tuplet of the bar
    ratio: Fraction = Fraction(1)          # what a tuplet or a tremolo makes of its length
    tremolo: tuple[str, int] | None = None     # ("start" or "stop", strokes)
    joined: list[str] = field(default_factory=list)     # each beam, outermost first

    @property
    def beams(self) -> int:
        return len(self.slabs)

    @property
    def length(self) -> Fraction:
        if self.grace:
            return Fraction(0)
        return LENGTH[self.value] * (2 - Fraction(1, 2 ** self.dots)) * self.ratio


@dataclass
class Bar:
    columns: list[Column]
    groups: list = field(default_factory=list)


def near(g: vector.Glyph) -> float:
    return (g.x + g.right) / 2


# ------------------------------------------------------------------- the signs

def _stems(layer: vector.Layer, line: ruled.Line) -> list[vector.Stroke]:
    """The uprights round a staff that are not its barlines."""
    space = line.space
    ends = [x for pair in ruled.barlines(layer, line) for x in pair]
    return [s for s in ruled._upright(layer)
            if s.y1 - s.y0 >= 1.2 * space and s.y0 <= line.bottom + 9 * space
            and s.y1 >= line.top - 9 * space and s.width <= 0.35 * space
            and not any(abs(s.x0 - x) <= 0.05 * space
                        and abs(s.y0 - line.top) < 0.2 * space
                        and abs(s.y1 - line.bottom) < 0.2 * space for x in ends)]


def _stem_of(head: vector.Glyph, stems: Sequence[vector.Stroke], space: float
             ) -> vector.Stroke | None:
    """The stem a head hangs on: an upright that goes up from its right edge
    or down from its left one; failing that (a head on the other side of its
    chord's stem) any at an edge of it.  Heads can touch, and then one's left
    edge is the other's right."""
    found = []
    for s in stems:
        left, right = abs(s.x0 - head.x), abs(s.x0 - head.right)
        if min(left, right) > 0.5 * space \
                or not s.y0 - 0.6 * space <= head.y <= s.y1 + 0.6 * space:
            continue
        up, down = head.y - s.y0 > 1.2 * space, s.y1 - head.y > 1.2 * space
        ordinary = up and right <= 0.5 * space or down and left <= 0.5 * space
        found.append((not ordinary, min(left, right), s))
    return min(found, key=lambda one: one[:2])[2] if found else None


def beams(layer: vector.Layer, line: ruled.Line, stems: Sequence[vector.Stroke]
          ) -> tuple[list[vector.Beam], list[vector.Beam]]:
    """(the beams round a staff, the other solid shapes of their thickness):
    a beam has an end on a stem or runs on over rests either side of one, the
    stroke of a roll stands short across one and those of a tremolo between
    two."""
    space = line.space
    slabs = [b for b in layer.beams if 0.25 * space <= b.thick <= 0.75 * space
             and line.top - 9 * space <= min(b.y0, b.y1)
             and max(b.y0, b.y1) <= line.bottom + 9 * space]
    own, other = [], []
    for b in slabs:
        on = [any(abs(s.x0 - x) <= 0.2 * space and s.y0 - 0.6 * space <= y <= s.y1 + 0.6 * space
                  for s in stems) for x, y in ((b.x0, b.y0), (b.x1, b.y1))]
        long = b.x1 - b.x0 > 2.2 * space and any(_crosses(b, s, space) for s in stems)
        (own if any(on) or long else other).append(b)
    return own, other


def _crosses(b: vector.Beam, stem: vector.Stroke, space: float) -> bool:
    return b.x0 - 0.2 * space <= stem.x0 <= b.x1 + 0.2 * space \
        and stem.y0 - 0.6 * space <= b.at(stem.x0) <= stem.y1 + 0.6 * space


# ------------------------------------------------------------------ the lines

@dataclass
class Staff:
    """What is drawn round one line, gathered once."""

    layer: vector.Layer
    line: ruled.Line
    stems: list[vector.Stroke]
    beams: list[vector.Beam]
    strokes: list[vector.Beam]             # of rolls and tremolos


def staff(layer: vector.Layer, line: ruled.Line) -> Staff:
    stems = _stems(layer, line)
    own, other = beams(layer, line, stems)
    return Staff(layer, line, stems, own, other)


@dataclass
class Signs:
    """What the characters of a piece are.  `numbers` are those a tuplet's
    number is drawn in, `flags` what a stem with these flags is worth, `open`
    the value of each head character with neither beam nor flag."""

    classes: Mapping[ruled.Key, str]
    numbers: Mapping[ruled.Key, int] = field(default_factory=dict)
    size: float = 0.0
    flags: dict[tuple, str] = field(default_factory=dict)
    open: dict[ruled.Key, str] = field(default_factory=dict)

    def of(self, g: vector.Glyph) -> str:
        return self.classes.get(g.key, "")


def tuplet_numbers(layers: Mapping[int, vector.Layer], classes: Mapping[ruled.Key, str]
                   ) -> tuple[dict[ruled.Key, int], float]:
    """(character -> digit, size) of the numbers tuplets carry.  The detector
    boxes a figure's number and not which it is, and sees hardly any but 3s
    often enough to name.  A font whose boxed ones are all plain digits has
    not been renumbered, and its other digits of that size are theirs."""
    boxed = [key for key, name in classes.items() if name.startswith("tuplet")]
    digits = [key for key in boxed if chr(key[1]).isascii() and chr(key[1]).isdigit()]
    fonts = {font for font, _code in digits} - {font for font, code in boxed
                                                if (font, code) not in digits}
    sizes = Counter(round(g.size, 1) for layer in layers.values() for g in layer.glyphs
                    if g.key in digits and g.font in fonts)
    if not sizes:
        return {}, 0.0
    return {(font, ord("0") + d): d for font in fonts for d in range(10)}, \
        sizes.most_common(1)[0][0]


def _flags(st: Staff, stem: vector.Stroke | None, glyphs: Sequence[vector.Glyph], signs: Signs
           ) -> tuple:
    if stem is None:
        return ()
    space = st.line.space
    return tuple(sorted(g.key for g in glyphs if signs.of(g).startswith("flag")
                        and abs(g.x - stem.x0) <= 0.35 * space
                        and stem.y0 - 4 * space <= g.y <= stem.y1 + 4 * space))


def heads_of(st: Staff, bar: ruled.Bar, signs: Signs) -> list[vector.Glyph]:
    """The heads of a bar; one hung on a stem of another line's is not its."""
    return [g for g in bar.glyphs if signs.of(g).startswith("note")]


def learn(signs: Signs, seen: Sequence[tuple[Staff, ruled.Bar, vector.Glyph, str]]) -> None:
    """Learn what a flag is worth and what a head with nothing on its stem is,
    from the first engine's value of each head it read (`seen`)."""
    flags: dict[tuple, Counter] = defaultdict(Counter)
    plain: dict[ruled.Key, Counter] = defaultdict(Counter)
    for st, bar, head, value in seen:
        stem = _stem_of(head, st.stems, st.line.space)
        if stem is not None and any(_crosses(b, stem, st.line.space) for b in st.beams):
            continue
        worn = _flags(st, stem, bar.glyphs, signs)
        (flags[worn] if worn else plain[head.key])[value] += 1
    for table, votes in ((signs.flags, flags), (signs.open, plain)):
        for key, counted in votes.items():
            value, n = counted.most_common(1)[0]
            if n >= 3 and n >= 0.8 * sum(counted.values()):
                table[key] = value


# --------------------------------------------------------------------- a bar

def _dots(st: Staff, glyphs: Sequence[vector.Glyph], right: float, y: float, signs: Signs,
          stop: float) -> int:
    """The dots right of a head or rest, on its height or half a space off it."""
    space = st.line.space
    out = 0
    for g in sorted(glyphs, key=lambda g: g.x):
        if signs.of(g).startswith(("dots", "artic_stacc")) and g.x < stop \
                and right - 0.1 * space <= near(g) <= right + (1.3 + 0.8 * out) * space \
                and abs(g.y - y) <= 0.75 * space:
            out += 1
    return out


def _unnamed(st: Staff, bar: ruled.Bar, signs: Signs, stems: Sequence[vector.Stroke]) -> bool:
    """Whether a sign nobody has named stands on the staff or against a stem:
    a rest, a dot or a flag seen too seldom to have a name is drawn in the
    characters the others are, and a bar without it can still fill its metre.
    The two numbers of a time signature that was read stand one over the other
    and are no such sign."""
    space = st.line.space
    music = {font for (font, _code), name in signs.classes.items()
             if name.startswith(("note", "rest", "flag"))}
    first = min((g.x for g in bar.glyphs if signs.of(g).startswith(("note", "rest"))),
                default=bar.x1)

    def metre(g: vector.Glyph) -> bool:
        return bar.metre is not None and g.x < first and any(
            o.font == g.font and abs(abs(o.y - g.y) - 2 * space) <= 0.3 * space
            and abs(near(o) - near(g)) <= space for o in bar.glyphs)

    return any(abs(g.y - st.line.y) <= 2.6 * space
               or any(abs(g.x - s.x0) <= 0.35 * space
                      and s.y0 - 4 * space <= g.y <= s.y1 + 4 * space for s in stems)
               for g in bar.glyphs
               if g.font in music and not signs.of(g) and g.key not in signs.numbers and not metre(g))


def columns(st: Staff, bar: ruled.Bar, signs: Signs, read: Callable[[vector.Glyph], str | None]
            ) -> list[Column] | None:
    """A bar's heads and rests in the order they stand, each with its printed
    value; None where one has no value, two stand side by side that are not
    one column, or something drawn on the staff is not known.  `read` is the
    first engine's value for a head, None where it has none."""
    space, glyphs = st.line.space, bar.glyphs
    heads = heads_of(st, bar, signs)
    usual = max((g.size for g in heads), default=0.0)
    found: dict[object, Column] = {}
    hung = [(g, _stem_of(g, st.stems, space)) for g in heads]
    if _unnamed(st, bar, signs, [s for _g, s in hung if s is not None]):
        return None
    # A grace note's stem can end just under the beam of the notes round it.
    short = [s.x0 for g, s in hung if s is not None and g.size < SMALL * usual]
    of_small = [b for b in st.beams if all(any(abs(x - end) <= 0.2 * space for x in short)
                                           for end in (b.x0, b.x1))]
    for g, stem in hung:
        place = round((st.line.y - g.y) / (space / 2))
        small = g.size < SMALL * usual
        key: object = (stem, small) if stem is not None else ("at", round(near(g) / space), g.key)
        mine = [] if stem is None else [
            b for b in st.beams if any(b is o for o in of_small) == small
            and _crosses(b, stem, space)]
        count = len(mine)
        worn = () if count else _flags(st, stem, glyphs, signs)
        name = signs.of(g).split("_", 1)[-1]
        hollow = name in ("half", "whole")
        if count and not hollow:
            value = VALUES[min(4 + count, len(VALUES) - 1)]
        elif worn:
            value = signs.flags.get(worn) or read(g)
        elif hollow:
            value = name
        else:
            value = signs.open.get(g.key) or read(g)
        if value not in LENGTH:
            return None
        one = found.get(key)
        if one is None:
            found[key] = Column(near(g), value, [g], [place], grace=small, stem=stem,
                                slabs=mine)
        elif one.value != value:
            return None
        else:
            one.heads.append(g)
            one.places.append(place)
    for g in glyphs:
        name = signs.of(g)
        if name.startswith(("rest", "mRest")):
            value = name.split("_", 1)[-1]
            if value not in LENGTH:
                return None
            found[id(g)] = Column(near(g), value, rest=g)
    out = sorted(found.values(), key=lambda c: c.x)
    for k, c in enumerate(out):
        order = sorted(range(len(c.heads)), key=lambda i: c.places[i])
        c.heads = [c.heads[i] for i in order]
        c.places = [c.places[i] for i in order]
        c.x = sum(near(g) for g in c.heads) / len(c.heads) if c.heads else c.x
        stop = min([near(g) for o in out[k + 1:k + 2] for g in (o.heads or [o.rest])],
                   default=bar.x1)
        marks = [_dots(st, glyphs, g.right, g.y, signs, stop) for g in (c.heads or [c.rest])]
        c.dots = max(marks)
        if c.rest is not None:
            c.dots = max(c.dots, _dots(st, glyphs, c.rest.right, st.line.y - space / 2, signs, stop))
    for a, b in zip(out, out[1:]):
        if b.x - a.x < 0.7 * space and a.grace == b.grace:
            return None                    # two voices
    return out


def _joined(a: Column, b: Column) -> int:
    """How many beams run from one column's stem to the other's."""
    return sum(1 for beam in a.slabs if any(beam is o for o in b.slabs))


def _runs(st: Staff, bar: ruled.Bar, signs: Signs) -> list[tuple[int, float, float, bool]]:
    """(number, middle, height, whether other characters of its kind stand
    against it) of each tuplet number of a bar."""
    digits = [g for g in st.layer.glyphs if g.key in signs.numbers
              and abs(g.size - signs.size) <= 0.1 * signs.size
              and bar.x0 <= near(g) <= bar.x1
              and any(g is o for o in bar.glyphs)]
    out = []
    for number, left, right, y in ruled._numbers(digits, signs.numbers, 0.3 * st.line.space):
        size = signs.size
        tight = any(g.font == font and g.key not in signs.numbers and abs(g.y - y) < 0.3 * size
                    and (0 <= left - g.right < 0.3 * size or 0 <= g.x - right < 0.3 * size)
                    for g in bar.glyphs for font in {key[0] for key in signs.numbers})
        out.append((number, (left + right) / 2, y, tight))
    return out


def bar_of(st: Staff, bar: ruled.Bar, signs: Signs, metre: tuple[int, int],
           read: Callable[[vector.Glyph], str | None]) -> Bar | None:
    """A printed bar as its columns at their played lengths; None where it is
    not read, or does not fill the metre, or does so in more ways than one."""
    cols = columns(st, bar, signs, read)
    if not cols:
        return None
    if _runs(st, bar, signs) or sum(c.length for c in cols) != Fraction(metre[0] * 4, metre[1]):
        return None                        # a tuplet's number: its notes are not told yet
    return Bar(cols)
