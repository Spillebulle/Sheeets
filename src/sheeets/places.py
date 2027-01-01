"""Where on a page each bar of the file is.

The first engine boxes every bar it reads (`measure`), and its reading says
which signs fall in which bar of its file (`witness.tokens_by_bar`).  Put
together, a place on the page -- a rehearsal box, the end of a hairpin, a
fermata -- can be given the bar of the file it stands over, without counting
barlines in the picture: a count of barlines takes the end strokes of a
multi-bar rest and a stem for barlines, which is how a part's rehearsal
letters came out one to four bars late (`NOTES.md`, "Marks from the page's
own drawing").

A bar is known only where signs the reading placed in it stand inside one
bar box; a box with no sign of a known bar in it is left out, never guessed
from its neighbours.  Pure functions.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import witness


@dataclass
class Bar:
    row: int             # staff of the system, from 0
    index: int           # measure index in the file
    x0: float
    x1: float
    top: float           # the staff's top line
    bottom: float        # and its bottom line
    tokens: list = field(default_factory=list)

    @property
    def space(self) -> float:
        return (self.bottom - self.top) / 4.0


def _centre(box: Sequence[float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def bars(reading: Mapping, by_bar: Mapping[tuple[int, int], Sequence[dict]]) -> list[Bar]:
    """Each bar box of the page with the bar of the file it is, top to
    bottom and left to right.  `reading` has boxes (`rhythm.load`), `by_bar`
    is `witness.tokens_by_bar` of it."""
    boxes = [t["box"] for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t and witness._value(t, "cls") == "measure"
             and t["box"][3] - t["box"][1] > 8 and witness._real(t) >= witness.REAL]
    votes: list[Counter] = [Counter() for _ in boxes]
    for key, tokens in by_bar.items():
        for token in tokens:
            if "box" not in token:
                continue
            x, y = _centre(token["box"])
            for at, box in enumerate(boxes):
                height = box[3] - box[1]
                if box[0] <= x <= box[2] and box[1] - height <= y <= box[3] + height:
                    votes[at][key] += 1
    taken: dict[tuple[int, int], tuple[int, int]] = {}
    for at, counted in enumerate(votes):
        if not counted:
            continue
        key, n = counted.most_common(1)[0]
        if key not in taken or taken[key][1] < n:
            taken[key] = (at, n)
    out = {key: Bar(key[0], key[1], *(float(v) for v in (boxes[at][0], boxes[at][2],
                                                           boxes[at][1], boxes[at][3])),
                    list(by_bar[key]))
           for key, (at, _n) in taken.items()}
    _between_barlines(out, by_bar)
    _before_the_next(out, by_bar)
    return sorted(out.values(),
                  key=lambda bar: (round(bar.top / max(bar.bottom - bar.top, 1.0)), bar.x0))


def _barline(tokens: Sequence[dict]) -> Sequence[float] | None:
    """The box of the barline that closes a bar: the last one among its signs."""
    found = [t["box"] for t in tokens if "box" in t
             and str(witness._value(t, "cls") or "").startswith("barLine")
             and witness._real(t) >= witness.REAL and t["box"][3] - t["box"][1] > 8]
    return max(found, key=lambda box: box[0]) if found else None


def _between_barlines(known: dict, by_bar: Mapping[tuple[int, int], Sequence[dict]]) -> None:
    """Add to `known` the bars the detector drew no box round, where the
    barlines say as much: such a bar runs from the bar before it on its line
    (or, opening a line, from its own first sign) to its own barline, on the
    staff that barline spans.  The first engine writes a bar from its
    barlines where its detector boxed none (one bar in five of a drawn part),
    and those bars are as certain as the others."""
    for key in sorted(by_bar, key=lambda k: (k[0], k[1])):
        if key in known:
            continue
        tokens = [t for t in by_bar[key] if "box" in t]
        close = _barline(tokens)
        if close is None:
            continue
        top, bottom = float(close[1]), float(close[3])
        end = (close[0] + close[2]) / 2
        before = [k for k in by_bar if k[0] == key[0] and k[1] < key[1]]
        left = None
        if before:
            last = max(before, key=lambda k: k[1])
            shut = _barline([t for t in by_bar[last] if "box" in t])
            if last in known and abs(known[last].top - top) < 0.5 * (bottom - top) \
                    and known[last].x1 < end:
                left = known[last].x1
            elif shut is not None and abs(shut[1] - top) < 0.5 * (bottom - top) \
                    and shut[0] < end:
                left = (shut[0] + shut[2]) / 2
        if left is None:   # the line's first bar: from its first sign
            inked = [t["box"][0] for t in tokens if t["box"][0] < end
                     and top - (bottom - top) <= _centre(t["box"])[1] <= bottom + (bottom - top)]
            if not inked:
                continue
            left = min(inked)
        if end - left > 4:
            known[key] = Bar(key[0], key[1], float(left), float(end), top, bottom,
                             list(by_bar[key]))


def _before_the_next(known: dict, by_bar: Mapping[tuple[int, int], Sequence[dict]]) -> None:
    """Add to `known` a bar with no box and no barline of its own (a line
    that goes from five lines to one closes its first bar with a short
    double barline the detector missed) where the bar after it in the file
    is known and all its signs stand on that line, before that bar starts
    and after the bar before it ends: it runs from there, or from its own
    first sign where it opens the line, to the start of the next."""
    for key in sorted(by_bar, key=lambda k: (k[0], -k[1])):
        after = known.get((key[0], key[1] + 1))
        if key in known or after is None:
            continue
        height = after.bottom - after.top
        boxes = [t["box"] for t in by_bar[key] if "box" in t and witness._real(t) >= witness.REAL
                 and str(witness._value(t, "cls") or "").startswith(("note_", "rest_", "clef_"))]
        if not boxes or any(_centre(box)[0] >= after.x0 or not after.top - height
                            <= _centre(box)[1] <= after.bottom + height for box in boxes):
            continue
        left = min(box[0] for box in boxes)
        line = [bar for bar in known.values() if bar.row == key[0]
                and abs(bar.top - after.top) < 0.5 * height and bar.x0 < after.x0]
        if line:
            before = max(line, key=lambda bar: bar.x1)
            if before.index >= key[1] or before.x1 > left + 0.2 * height:
                continue
            left = before.x1
        if after.x0 - left > 4:
            known[key] = Bar(key[0], key[1], float(left), after.x0, after.top, after.bottom,
                             list(by_bar[key]))


def _as_high(found: list[Bar]) -> list[Bar]:
    """Each bar boxed much lower than its line is given the height of the bar
    beside it.  Every distance on a page is measured in the space of a bar's own
    staff, and one bar of a one-line staff boxed at a third of the others' height
    made half a space 1.8: its `f` was left on the line below (2027-01-01)."""
    heights = sorted(bar.bottom - bar.top for bar in found)
    usual = heights[len(heights) // 2] if heights else 0.0
    for bar in found:
        if bar.bottom - bar.top >= 0.6 * usual:
            continue
        middle = (bar.top + bar.bottom) / 2
        beside = [b for b in found if b.bottom - b.top >= 0.6 * usual and b.row == bar.row
                  and abs((b.top + b.bottom) / 2 - middle) <= 0.25 * usual]
        if beside:
            near = min(beside, key=lambda b: max(b.x0 - bar.x1, bar.x0 - b.x1))
            bar.top, bar.bottom = near.top, near.bottom
    return found


def on_page(tree: ET.ElementTree, span, reading: Mapping | None) -> list[Bar]:
    """`bars` for one page of the file (`span` as joined), or [] where the
    page's reading is missing or cannot be lined up with the file at all."""
    staves = witness._staves(tree)
    if not staves or not reading:
        return []
    printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
    rows = witness.staves_on(staves, span)
    apart = witness.read_bars(staves[0][0], span.first_measure, span.measures)
    if len(apart) > len(printed):       # a bar of the file is several of the reading
        by_place = witness.tokens_by_place(reading, rows, apart) if len(rows) == len(staves) else None
        if by_place:
            return cut_off(staves[0][0], _as_high(_joined(bars(reading, by_place), apart)))
    by_bar = witness.tokens_by_bar(reading, len(staves), printed, rows)
    return cut_off(staves[0][0], _as_high(bars(reading, by_bar))) if by_bar else []


def _joined(found: Sequence[Bar], at: Sequence[int]) -> list[Bar]:
    """`found`, whose index is a place in `at`, as bars of the file: the
    several that are one measure made one, from the first to the last."""
    out: dict[tuple[int, int], Bar] = {}
    for bar in sorted(found, key=lambda b: b.index):
        bar.index = at[bar.index]
        held = out.setdefault((bar.row, bar.index), bar)
        if held is not bar and min(held.bottom, bar.bottom) > max(held.top, bar.top):
            held.x0, held.x1 = min(held.x0, bar.x0), max(held.x1, bar.x1)
            held.tokens = [*held.tokens, *bar.tokens]
    return sorted(out.values(),
                  key=lambda bar: (round(bar.top / max(bar.bottom - bar.top, 1.0)), bar.x0))


_SIGNS = ("mRest", "multiRest")


def cut_off(part: ET.Element, found: list[Bar]) -> list[Bar]:
    """`found` with each bar the reading holds as a rest and the next bar's
    first notes, where `reconcile` cut the file's measure in two (round s8),
    split between the rest's sign and the first note after it: the right
    part is the bar cut off.  Without it a dynamic under that bar's first
    note went onto the rest (bk-102, a `p` five bars early).  Where the
    split cannot be seen the bar is left whole."""
    from .reconcile import CUT_OFF

    measures = part.findall("measure")
    out: list[Bar] = []
    for bar in found:
        out.append(bar)
        if not 0 <= bar.index < len(measures):
            continue
        held = measures[bar.index].findtext("attributes/measure-style/multiple-rest") or ""
        at = bar.index + max(int(held) if held.strip().isdigit() else 1, 1)
        if at >= len(measures) or not (measures[at].get("id") or "").startswith(CUT_OFF):
            continue
        signs = [t["box"] for t in bar.tokens if "box" in t
                 and str(witness._value(t, "cls") or "").startswith(_SIGNS)]
        if not signs:
            continue
        end = max(box[2] for box in signs)
        later = [t["box"] for t in bar.tokens if "box" in t and t["box"][0] > end
                 and witness._real(t) >= witness.REAL
                 and str(witness._value(t, "cls") or "").startswith(("note_", "rest_"))]
        if not later:
            continue
        split = (end + min(box[0] for box in later)) / 2
        if not bar.x0 < split < bar.x1:
            continue
        right = [t for t in bar.tokens if "box" in t and _centre(t["box"])[0] > split]
        out.append(Bar(bar.row, at, split, bar.x1, bar.top, bar.bottom, right))
        bar.tokens = [t for t in bar.tokens if t not in right]
        bar.x1 = split
    return sorted(out, key=lambda bar: (round(bar.top / max(bar.bottom - bar.top, 1.0)), bar.x0))


def lines(found: Sequence[Bar]) -> list[list[Bar]]:
    """The bars as lines of one staff, top to bottom, each left to right."""
    rows: list[list[Bar]] = []
    for bar in sorted(found, key=lambda b: (b.top, b.x0)):
        for row in rows:
            if abs((row[0].top + row[0].bottom) - (bar.top + bar.bottom)) / 2 \
                    < 0.5 * max(bar.bottom - bar.top, row[0].bottom - row[0].top):
                row.append(bar)
                break
        else:
            rows.append([bar])
    return [sorted(row, key=lambda b: b.x0) for row in sorted(rows, key=lambda r: r[0].top)]


def line_at(found: Sequence[Bar], y: float, above: bool | None = None,
            reach: float = 3.0) -> list[Bar] | None:
    """The line a sign at height `y` belongs to: the nearest staff no more
    than `reach` staff heights away; `above` True for a sign that can only
    stand over its staff, False for one that can only stand under."""
    best, least = None, None
    rows = lines(found)
    heights = sorted(max(b.bottom - b.top for b in row) for row in rows)
    usual = heights[len(heights) // 2] if heights else 0.0   # a one-line staff is boxed short
    for row in rows:
        tallest = max(row, key=lambda b: b.bottom - b.top)
        top, bottom = tallest.top, tallest.bottom
        if above is True and y > bottom or above is False and y < top:
            continue
        away = 0.0 if top <= y <= bottom else min(abs(y - top), abs(y - bottom))
        if away <= reach * max(bottom - top, usual) and (least is None or away < least):
            best, least = row, away
    return best


def bar_at(row: Sequence[Bar], x: float) -> Bar | None:
    """The bar of a line that holds `x`; None in a gap between known bars."""
    for bar in row:
        if bar.x0 <= x <= bar.x1:
            return bar
    return None


def bar_starting_at(row: Sequence[Bar], x: float, reach: float) -> Bar | None:
    """The bar whose left end is nearest `x`, no further than `reach` -- for
    a sign printed over a barline, which belongs to the bar that starts there."""
    if not row:
        return None
    best = min(row, key=lambda bar: abs(bar.x0 - x))
    return best if abs(best.x0 - x) <= reach else None


def space(row: Sequence[Bar]) -> float:
    """The staff space of a line: its tallest bar's (a bar of a one-line
    staff is boxed short)."""
    return max(bar.space for bar in row)
