"""Dynamics (p, mf, sfz) on the note or rest the page prints them at.

The first engine reads a dynamic well and places it by a fixed rule: before
the first note whose middle stands right of a point half a staff space right
of the dynamic's middle, and after every note where there is none.  A program
that lines a dynamic up by its left edge prints a wide one (`mp`, `mf`) with
its middle a whole space right of the note it belongs to, so it was written
at the next note; under the last note of a bar it was written after it, and
drawn at the head of the next bar.

Here a dynamic stands at the note or rest it is printed at (`nearest`), by how
the page itself lines its dynamics up (`alignment`: one program draws every
dynamic the same way, so the rule is read off all of them).  That needs only
boxes, so it is the same on a scan and on a drawn page.

**A drawn page** (`vector`) also says *which* dynamics there are.  Its
letters are characters of a music font; which font and which characters is
learned from the detector's boxes (`letters`), as `vector.glyph_classes`
does, and no table is kept.  Then a dynamic the page draws and the file lacks
is put in, one the file has and the page does not draw (the P of a word, a
`mp` in the middle of a sentence) is taken out, and one read as another is
set right.

**A scan** has the detector's boxes alone, which is where the file's dynamics
came from: there a dynamic is only moved, never put in, renamed or taken out.

Every change is a resolved `written-as-printed` doubt, one per page, that
names each dynamic with the bar and place it had.  Pure functions over a
tree, the pages' readings and their layers.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn as drawn_mod
from . import places, vector, witness

KIND = "written-as-printed"
DRAWN = "dynamics written as the page draws them"
PLACED = "dynamics put on the note each is printed at"

# The dynamics MusicXML has an element for.
NAMES = frozenset(
    "p pp ppp pppp ppppp pppppp f ff fff ffff fffff ffffff mp mf sf sfp sfpp fp rf rfz sfz sffz "
    "fz n pf sfzp".split())
# Letters of one dynamic touch: the widest gap between two was 0.00 of the
# font's height in a drawn part, and the least between two dynamics 0.09.
TOUCH = 0.05
# A word of a sentence stands no further than this from a dynamic, in font heights.
BESIDE = 1.0
# How much of what the detector calls a dynamic the drawing must agree with.
CONFIRMED = 0.8
FEWEST = 3
# A dynamic's anchor stands this near its note, in staff spaces; a move from
# one note to another wants the new one this much nearer.
REACH, NEARER = 1.5, 0.5
# Dynamics needed before the page's own way of lining them up is believed.
ENOUGH = 8


@dataclass(frozen=True)
class Word:
    """One dynamic on a page: its name and its ink (or its pen) left to right."""

    name: str
    x0: float
    x1: float
    y: float

    @property
    def middle(self) -> float:
        return (self.x0 + self.x1) / 2


# ---------------------------------------------------------------- what a drawn page has

def _inside(glyph: vector.Glyph, box: Sequence[float]) -> bool:
    return box[0] - 3 <= glyph.x <= box[2] and box[1] - 3 <= glyph.y <= box[3] + 3


def _dynamic(name: str) -> str | None:
    """The dynamic a detector class is, or None."""
    sort, _, rest = name.partition("_")
    return rest if sort == "dynam" and rest in NAMES else None


def letters(drawn: Mapping[int, vector.Layer],
            seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]
            ) -> dict[tuple[str, int], str]:
    """Character -> the letter of a dynamic it draws (or the whole dynamic,
    where a font has one character for it).

    A box the detector named `mf` that holds two characters of one font says
    that the first is an m and the second an f.  A character is believed when
    four in five of its votes agree and half of all its places on the pages
    were boxed as dynamics: the P of a page's ordinary text gets votes too
    ("Percussion" was read as a `p`), and stands in a hundred other places.
    A font at least three boxes agree on is a font of dynamics.  Where its
    characters are the letters themselves, its other letters of dynamics are
    believed as well: the one `sfz` of a piece has an s nothing else has.
    """
    votes: dict[tuple[str, int], Counter] = defaultdict(Counter)
    boxed: Counter = Counter()
    for page, layer in drawn.items():
        for cls, box in seen.get(page) or ():
            name = _dynamic(cls)
            if name is None:
                continue
            held = sorted((g for g in layer.glyphs if _inside(g, box)), key=lambda g: g.x)
            for font in {g.font for g in held}:
                mine = [g for g in held if g.font == font]
                if len(mine) == 1:
                    votes[mine[0].key][name] += 1
                elif len(mine) == len(name):
                    for glyph, letter in zip(mine, name):
                        votes[glyph.key][letter] += 1
                boxed.update(g.key for g in mine)
    everywhere = Counter(g.key for layer in drawn.values() for g in layer.glyphs)
    out, agreed = {}, Counter()
    for key, counted in votes.items():
        name, n = counted.most_common(1)[0]
        if n >= CONFIRMED * sum(counted.values()) and 2 * boxed[key] >= everywhere[key]:
            out[key] = name
            agreed[key[0]] += n
    out = {key: name for key, name in out.items() if agreed[key[0]] >= FEWEST}
    fonts = {font for font, _code in out}
    for font in fonts:
        named = [(code, name) for (f, code), name in out.items() if f == font]
        if all(chr(code) == name for code, name in named):
            for letter in "pmfszrn":
                out.setdefault((font, ord(letter)), letter)
    return out


def _split(run: Sequence[tuple[str, vector.Glyph]]) -> list[Sequence] | None:
    """A run of touching letters as dynamics: all of it, or the fewest pieces
    that are each one ("ppsfz" is a pp and a sfz); None where it is neither."""
    if "".join(text for text, _g in run) in NAMES:
        return [run]
    best = None
    for at in range(1, len(run)):
        if "".join(text for text, _g in run[:at]) in NAMES:
            rest = _split(run[at:])
            if rest is not None and (best is None or len(rest) + 1 < len(best)):
                best = [run[:at], *rest]
    return best


def drawn_words(layer: vector.Layer, named: Mapping[tuple[str, int], str]
                ) -> tuple[list[Word], list[Word]]:
    """(the dynamics a page draws, the ones that are a word of a sentence).

    A dynamic is a run of touching characters that `named` makes the name of
    one, with no other character touching it.  With words on both sides of it
    on its own line it is part of what they say ("of no more than mp, not
    with the tuba"), and not an instruction at that place."""
    found = sorted((g for g in layer.glyphs if g.key in named), key=lambda g: (g.y, g.x))
    rows: list[list[vector.Glyph]] = []
    for glyph in found:
        if rows and abs(rows[-1][0].y - glyph.y) <= 0.1 * glyph.size:
            rows[-1].append(glyph)
        else:
            rows.append([glyph])
    words, said = [], []
    for row in rows:
        runs: list[list[vector.Glyph]] = []
        for glyph in sorted(row, key=lambda g: g.x):
            if runs and glyph.x - runs[-1][-1].right <= TOUCH * glyph.size:
                runs[-1].append(glyph)
            else:
                runs.append([glyph])
        for run in runs:
            parts = _split([(named[g.key], g) for g in run])
            if parts is None:
                continue
            size, first, last = run[0].size, run[0], run[-1]
            near = [g for g in layer.glyphs if g.key not in named
                    and abs(g.y - first.y) <= 0.25 * size]
            left = any(-TOUCH * size <= first.x - g.right <= BESIDE * size for g in near)
            right = any(-TOUCH * size <= g.x - last.right <= BESIDE * size for g in near)
            for part in parts:
                word = Word("".join(text for text, _g in part), part[0][1].x,
                            part[-1][1].right, first.y)
                (said if left and right else words).append(word)
    return words, said


def _over(word: Word, box: Sequence[float]) -> bool:
    shared = min(word.x1, box[2]) - max(word.x0, box[0])
    return shared >= 0.4 * min(word.x1 - word.x0, box[2] - box[0]) \
        and box[1] - 3 <= word.y <= box[3] + 3


# ---------------------------------------------------------------- where each one stands

def _columns(bar: places.Bar) -> list[tuple[float, float]]:
    """(left edge, middle) of each note column and rest of a bar, as
    `drawn._signs` makes them."""
    lefts = sorted((t["box"] for t in bar.tokens if "box" in t
                    and str(witness._value(t, "cls") or "").startswith(("note_", "rest_"))
                    and witness._real(t) >= witness.REAL
                    and witness._value(t, "grace") in (None, "none")), key=lambda box: box[0])
    return [(min((b[0] for b in lefts if abs((b[0] + b[2]) / 2 - middle) < 1), default=middle),
             middle) for middle in drawn_mod._signs(bar)]


def alignment(found: Sequence[tuple[Word, places.Bar]]) -> tuple[str, float]:
    """How a piece lines its dynamics up: ("left" or "middle", how far right
    of the note's the dynamic's is, in staff spaces).

    Every dynamic is measured to the nearest note both ways, and the way and
    distance most of them share is the piece's: the notes nearest by chance
    are spread out, the notes meant are not.  Too few of them (`ENOUGH`), and
    it is the middles, level."""
    if len(found) < ENOUGH:
        return "middle", 0.0
    best = ("middle", 0.0)
    least = None
    for which in ("middle", "left"):
        apart = []
        for word, bar in found:
            columns = _columns(bar)
            if columns:
                apart.append([((word.middle - middle) if which == "middle" else (word.x0 - left))
                              / bar.space for left, middle in columns])
        for step in range(-12, 13):
            shift = step / 10
            cost = sum(min([1.0, *(abs(a - shift) for a in each)]) for each in apart)
            # a shift has to earn its place over none
            cost += 0.02 * len(apart) * abs(shift if which == "middle" else shift + 0.5)
            if least is None or cost < least - 1e-9:
                best, least = (which, shift), cost
    return best


def nearest(word: Word, bar: places.Bar, way: tuple[str, float]
            ) -> tuple[int, float, list[float]] | None:
    """(which column of the bar the dynamic is printed at, how far from it in
    staff spaces (right is positive), that distance for every column)."""
    which, shift = way
    apart = [((word.middle - middle) if which == "middle" else (word.x0 - left)) / bar.space
             - shift for left, middle in _columns(bar)]
    if not apart:
        return None
    at = min(range(len(apart)), key=lambda k: abs(apart[k]))
    return at, apart[at], apart


def _onsets(measure: ET.Element, number: int) -> tuple[dict[int, ET.Element], list[int]]:
    """(start in ticks -> the first note or rest of a staff that starts there,
    the starts of its first voice)."""
    out: dict[int, ET.Element] = {}
    first: list[int] = []
    at, voice = 0, 0
    for child in measure:
        if child.tag == "backup":
            at, voice = max(at - drawn_mod._ticks(child), 0), voice + 1
        elif child.tag == "forward":
            at += drawn_mod._ticks(child)
        elif child.tag == "note" and child.find("grace") is None \
                and child.find("chord") is None:
            if (child.findtext("staff") or "1").strip() == str(number):
                out.setdefault(at, child)
                if not voice:
                    first.append(at)
            at += drawn_mod._ticks(child)
    return out, first


def starts(measure: ET.Element, number: int, bar: places.Bar) -> list[int | None]:
    """When each column of the bar starts, in ticks; None for one that cannot
    be told.

    A column with a head the reader paired with the file's note
    (`noteheads.pair`) starts when the note does; the rests between two such
    columns are paired in order where the file has as many starts there.
    Where no head is paired, the columns are the bar's starts in order, or its
    first voice's, where they are as many (as `drawn.slot` pairs them).  Failing
    all of that, the first column is still the bar's first note."""
    from . import noteheads

    columns = _columns(bar)
    every, first = _onsets(measure, number)
    ordered = sorted(every)
    if not columns or not ordered:
        return [None] * len(columns)
    unknown = [ordered[0]] + [None] * (len(columns) - 1)
    paired = noteheads.pair(bar.tokens, noteheads._staff_notes(measure, number, 1))
    if not paired:
        return next((list(found) for found in (ordered, sorted(set(first)))
                     if len(found) == len(columns)), unknown)
    out: list[int | None] = [None] * len(columns)
    for token, (onset, _note) in paired:
        middle = (token["box"][0] + token["box"][2]) / 2
        at = min(range(len(columns)), key=lambda k: abs(columns[k][1] - middle))
        if out[at] is None or onset < out[at]:
            out[at] = int(onset)
    known = [start for start in out if start is not None]
    if known != sorted(set(known)):
        return unknown
    at = 0
    while at < len(out):
        if out[at] is not None:
            at += 1
            continue
        end = at
        while end < len(out) and out[end] is None:
            end += 1
        low = out[at - 1] if at else -1
        between = [s for s in ordered if s > low and (end == len(out) or s < out[end])]
        if len(between) == end - at:
            out[at:end] = between
        at = end
    return out


# ---------------------------------------------------------------- the file's own

@dataclass
class Held:
    """One dynamic of the file: a `<direction>` that holds it alone."""

    index: int
    direction: ET.Element
    mark: ET.Element
    staff: int
    start: int | None      # the start of the note or rest it stands at; None: the bar's end

    @property
    def name(self) -> str:
        return self.mark.tag


def _stands_at(measure: ET.Element, direction: ET.Element, staff: int) -> int | None:
    at, after = 0, False
    for child in measure:
        if child is direction:
            after = True
        elif child.tag in ("backup", "forward"):
            if after:
                return None
            at += drawn_mod._ticks(child) * (1 if child.tag == "forward" else -1)
        elif child.tag == "note" and child.find("grace") is None and child.find("chord") is None:
            if after and (child.findtext("staff") or "1").strip() == str(staff):
                return at
            at += drawn_mod._ticks(child)
    return None


def held(part: ET.Element, span) -> list[Held]:
    """The dynamics of one page of a part, in the file's order."""
    out = []
    for index, measure in enumerate(drawn_mod._page_measures(part, span), span.first_measure):
        for direction in measure.findall("direction"):
            marks = [mark for group in direction.iter("dynamics") for mark in group]
            if len(marks) != 1 or not drawn_mod._only(direction, "dynamics") \
                    or direction.find("offset") is not None:
                continue
            text = (direction.findtext("staff") or "1").strip()
            staff = int(text) if text.isdigit() else 1
            out.append(Held(index, direction, marks[0], staff,
                            _stands_at(measure, direction, staff)))
    return out


def _starts_hairpin(node: ET.Element) -> bool:
    return any(w.get("type") in ("crescendo", "diminuendo") for w in node.iter("wedge"))


def _put(measure: ET.Element, note: ET.Element, direction: ET.Element) -> None:
    """Insert `direction` at a note: before its grace notes, and before a
    hairpin that starts there, which leaves the dynamic; after one that stops
    there, which leads to it."""
    at = next(k for k, child in enumerate(measure) if child is note)
    while at and (measure[at - 1].tag == "note" and measure[at - 1].find("grace") is not None
                  or measure[at - 1].tag == "direction" and _starts_hairpin(measure[at - 1])):
        at -= 1
    measure.insert(at, direction)


def _move(measure: ET.Element, direction: ET.Element, note: ET.Element) -> None:
    """Move a dynamic to a note.  A hairpin that stopped before it still does:
    the first engine writes the signs of a bar left to right, so a stop the
    dynamic would now jump over is printed left of it and goes with it
    (unless its hairpin starts in between too)."""
    children = list(measure)
    to = next(k for k, child in enumerate(children) if child is note)
    was = next(k for k, child in enumerate(children) if child is direction)
    between = [c for c in children[to:was] if c.tag == "direction"]
    measure.remove(direction)
    if not any(_starts_hairpin(c) for c in between):
        for stop in between:
            if drawn_mod._only(stop, "wedge"):
                measure.remove(stop)
                _put(measure, note, stop)
    _put(measure, note, direction)


def _new(name: str, above: bool, staff: int | None) -> ET.Element:
    direction = ET.Element("direction", {"placement": "above" if above else "below"})
    ET.SubElement(ET.SubElement(ET.SubElement(direction, "direction-type"), "dynamics"), name)
    if staff:
        ET.SubElement(direction, "staff").text = str(staff)
    return direction


def _where(start: int | None, every: Mapping[int, ET.Element]) -> str:
    return "after the last note" if start is None else \
        f"note or rest {sorted(every).index(start) + 1}"


# ---------------------------------------------------------------- all of it

def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               drawn: Mapping[int, vector.Layer],
               seen: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[dict]:
    """Every dynamic on its note, as the module says.  Changes `tree` (only
    `<direction>`s that hold one dynamic and nothing else); returns the
    fields of one resolved doubt per page changed, and of an open one for the
    dynamics a page draws where the file has no known bar for them.

    `seen` is each page's detections as (class, box).  The drawing is
    believed about which dynamics there are only where at least three of the
    detector's, and four in five of them that lie on any character of a
    dynamic, are the dynamic the drawing has there; and only in a file of one
    staff, where a dynamic cannot be another staff's.
    """
    staves = witness._staves(tree)
    if not staves:
        return []
    named = letters(drawn, seen) if drawn else {}
    words: dict[int, list[Word]] = {}
    unread: dict[int, list[Word]] = {}     # seen on a letter of the font and not made out
    boxes = lying = 0
    for page, layer in drawn.items():
        if not named:
            break
        words[page], _said = drawn_words(layer, named)
        of_font = [g for g in layer.glyphs if g.key in named]
        for cls, box in seen.get(page) or ():
            name = _dynamic(cls)
            if name is None or not any(_inside(g, box) for g in of_font):
                continue
            boxes += 1
            on = [word for word in [*words[page], *_said] if _over(word, box)]
            lying += any(word.name == name for word in on)
            if not on:
                unread.setdefault(page, []).append(Word(name, box[0], box[2],
                                                        (box[1] + box[3]) / 2))
    trusted = len(staves) == 1 and lying >= FEWEST and lying >= CONFIRMED * boxes
    if not trusted:
        words = {}
    by_page = {span.page: places.on_page(tree, span, readings.get(span.page)) for span in spans}
    for span in spans:
        if span.page not in words:
            words[span.page] = _boxes(by_page[span.page])

    def bar_of(page: int, word: Word) -> places.Bar | None:
        row = places.line_at(by_page[page], word.y)
        return places.bar_at(row, word.middle) if row else None

    standing = {span.page: [(word, bar_of(span.page, word)) for word in words[span.page]]
                for span in spans}
    ways = {}      # a drawn page's pens and a scan's boxes are not measured alike
    for sort in (True, False):
        ways[sort] = alignment([(word, bar) for span in spans
                                if (trusted and span.page in drawn) is sort
                                for word, bar in standing[span.page] if bar is not None])
    out: list[dict] = []
    for span in spans:
        certain = trusted and span.page in drawn
        out += _page(staves, span, standing[span.page], ways[certain], certain,
                     unread.get(span.page, []), by_page[span.page])
    return out


def _boxes(bars: Sequence[places.Bar]) -> list[Word]:
    """The dynamics the first engine's reading kept, by their boxes."""
    out = []
    for bar in bars:
        for token in bar.tokens:
            name = _dynamic(str(witness._value(token, "cls") or ""))
            if name and "box" in token and witness._real(token) >= witness.REAL:
                box = token["box"]
                out.append(Word(name, box[0], box[2], (box[1] + box[3]) / 2))
    return out


def _page(staves, span, standing, way, certain: bool, unread: Sequence[Word],
          bars: Sequence[places.Bar]) -> list[dict]:
    moved, fresh, renamed, taken, lost = [], [], [], [], []
    for part in {id(p): p for p, _n in staves}.values():
        measures = part.findall("measure")
        several = sum(1 for p, _n in staves if p is part) > 1
        file = held(part, span)
        here = [(word, bar) for word, bar in standing
                if bar is not None and staves[bar.row][0] is part]
        # Which dynamic of the file each printed one is: same bar, same name,
        # in order; then, on a drawn page, the same bar whatever the name.
        paired: list[tuple[Word, places.Bar, Held | None]] = []
        left = list(file)
        for index in sorted({bar.index for _word, bar in here}):
            row = sorted(((w, b) for w, b in here if b.index == index), key=lambda p: p[0].x0)
            mine = [h for h in left if h.index == index]
            over = []
            for word, bar in row:
                match = next((h for h in mine if h.name == word.name), None)
                if match is not None:
                    mine.remove(match)
                    left = [h for h in left if h is not match]
                    paired.append((word, bar, match))
                else:
                    over.append((word, bar))
            for word, bar in over:
                # one for one and no other way round: it was read as another
                match = mine[0] if certain and len(mine) == len(over) == 1 else None
                if match is not None:
                    left = [h for h in left if h is not match]
                if match is not None or certain:
                    paired.append((word, bar, match))
        targets: Counter = Counter()
        wanted = []
        for word, bar, match in paired:
            same = match is None or match.staff == staves[bar.row][1]
            begins = starts(measures[bar.index], staves[bar.row][1], bar) if same else []
            near = nearest(word, bar, way) if same else None
            start = begins[near[0]] if near is not None and abs(near[1]) <= REACH else None
            wanted.append((word, bar, match, begins, start, near))
            if start is not None:
                targets[(bar.index, start)] += 1
        for word, bar, match, begins, start, near in wanted:
            measure, number = measures[bar.index], measures[bar.index].get("number")
            every = _onsets(measure, staves[bar.row][1])[0]
            if match is not None:
                if match.name != word.name:
                    renamed.append(f"{word.name} in bar {number} (was {match.name})")
                    match.mark.tag = word.name
                if start is None or targets[(bar.index, start)] > 1 or start == match.start:
                    continue
                if match.start is not None:
                    later = sorted(s for s in every if s > start)
                    at = begins.index(match.start) if match.start in begins else \
                        near[0] + 1 if later[:1] == [match.start] else len(begins)
                    if at >= len(begins) or abs(near[2][at]) - abs(near[1]) < NEARER:
                        continue           # not clearly nearer, or which column it has is unknown
                _move(measure, match.direction, every[start])
                moved.append(f"{word.name} in bar {number} to {_where(start, every)} "
                             f"(was {_where(match.start, every)})")
                continue
            direction = _new(word.name, word.y < bar.top, None)
            if start is not None:
                _put(measure, every[start], direction)
            else:
                drawn_mod._put(measure, drawn_mod.slot(
                    measure, staves[bar.row][1], bar, word.middle, 0.5 * bar.space), direction)
            fresh.append(f"{word.name} in bar {number}"
                         + (f" at {_where(start, every)}" if start is not None else ""))
        if not certain or several:
            continue
        # What is left of the file's is not drawn in any bar known -- unless
        # it is one of the drawn that stand over no known bar.
        loose = [word for word, bar in standing if bar is None]
        known = {bar.index for bar in bars}
        for other in left:
            match = next((w for w in [*loose, *unread] if w.name == other.name), None)
            if match is not None:
                loose = [w for w in loose if w is not match]
                unread = [w for w in unread if w is not match]
            elif other.index in known or not loose:
                measures[other.index].remove(other.direction)
                taken.append(f"{other.name} in bar {measures[other.index].get('number')}")
        lost = [word.name for word in loose]
    out = []
    if moved or fresh or renamed or taken:
        said = [f"{len(found)} {what}: {', '.join(found)}" for found, what in (
            (moved, "moved"), (fresh, "put in"), (renamed, "read as another and set right"),
            (taken, "taken out, which the page does not draw there")) if found]
        out.append({"kind": KIND, "page": span.page, "resolved": DRAWN if certain else PLACED,
                    "suggestions": [],
                    "detail": f"the page {'draws' if certain else 'prints'} {len(standing)} "
                              "dynamic(s), and each is written at the note or rest it stands "
                              f"at; {'; '.join(said)}"})
    if lost:
        out.append({"kind": KIND, "page": span.page, "resolved": "",
                    "detail": f"dynamic(s) {', '.join(lost)} are drawn on this page over a place "
                              "the file has no known bar for (a bar may be missing there); not "
                              "written",
                    "suggestions": [f"write in the dynamic(s) {', '.join(lost)}"]})
    return out
