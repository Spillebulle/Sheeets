"""Staves printed on one line.

Snare drum, triangle and the other unpitched parts are often printed on a
single line, and neither engine reads one: Audiveris returns nothing for the
page and Copisteria sees the heads but cannot order them into bars on a staff
it does not know (NOTES.md, "Snare parts, tuplet numbers and rolls": 663 of
the 1,254 snare notes lost on the engraved sets).  This finds those lines so
that `render` can draw a staff round them.

It reuses the staff finder's own pieces (`projection`): the same long thin
runs of ink, fitted with the same straight line so a tilted page is followed,
and the same comb for five-line staves.  A line is a one-line staff when

*   it is a staff's width (a fifth of the page or more, as a staff line must
    be for the detector) and as thin as a staff line,
*   it is in no five-line staff and no other long line comes within three
    heads of it -- the lines of a five-line staff are a head apart, so a staff
    line half found by the comb is never taken for one,
*   something crosses it: a head, a barline, a rest.  A rule printed under a
    title has nothing on it,
*   it has no partner: no long thin line (up to 12 px thick, so a staff line
    too heavy for the comb still counts) runs beside it within one and a half
    heads along a quarter of its length or more.  The lines of a staff are a
    head apart; on the engraved one-line pages the nearest such ink was a
    beam, 1.8 heads off and a beam's length.

And a page is a one-line page only when the comb finds **no five-line staff
on it** and at least one of its lines carries four heads, which is what
measures the head.  Over 384 pages of the engraved sets and the fleet, every
line that stood alone on a page with five-line staves was something else --
a long beam, a staff the comb half missed, a rule (20 lines on 15 pages) --
and a page that mixes the two has not been seen, so it is not touched.  Its
lines must also carry eight heads each on average: on 11 of 200 real piano
systems (OLiMPiC, spent) the comb found no staff -- their lines scanned
6.0-6.8 px thick, past its 6 -- and a thinner line came out alone.  Seven of
those had partners 0.8-0.9 of a head away; all eleven had 0 to 6 heads on
their lone lines between them.

Knows nothing about music beyond what a staff looks like.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .projection import binarise, comb_staves, line_candidates, space_from_runs


@dataclass
class SingleLine:
    a: float          # y = a + b * x, in the page's pixels
    b: float
    x0: int
    x1: int
    thickness: float  # ink area over width, as the staff finder measures it
    width: int = 0    # how much of it is ink, its fragments added up
    head: float | None = None   # the height of the heads on it, where four were seen
    heads: int = 0
    crossings: int = 0          # marks of any kind crossing it

    def y_at(self, x: float) -> float:
        return self.a + self.b * x


@dataclass
class Found:
    lines: list[SingleLine] = field(default_factory=list)
    staves: int = 0             # five-line staves the comb found
    head: float | None = None   # the page's head height, the median of its lines'

    @property
    def one_line_page(self) -> bool:
        return (self.staves == 0 and bool(self.lines) and self.head is not None
                and sum(line.heads for line in self.lines) >= HEADS_A_LINE * len(self.lines))


# A one-line page's lines carry at least this many heads each on average.  The
# engraved one-line pages carry 16 to 31; the lone lines of real piano systems
# the comb could not read (below) 0 to 6 between them.
HEADS_A_LINE = 8


def _long_lines(ink: np.ndarray) -> list[SingleLine]:
    """Every long thin horizontal thing, its fragments put back together."""
    width = ink.shape[1]
    candidates = line_candidates(ink, min_width_frac=0.04, max_thickness=6.0, run_frac=0.03)
    middle = width / 2
    candidates.sort(key=lambda c: c.y_at(middle))
    groups: list[list] = []
    for c in candidates:
        # Fragments of one line lie within a couple of pixels of each other;
        # the lines of a staff are a head (20 px at 300 dpi) apart.
        if groups and abs(c.y_at(middle) - groups[-1][-1].y_at(middle)) < 4:
            groups[-1].append(c)
        else:
            groups.append([c])
    out = []
    for group in groups:
        widths = [c.width for c in group]
        slope = float(np.median([c.b for c in group]))
        level = float(np.average([c.y_at(middle) for c in group], weights=widths))
        line = SingleLine(a=level - slope * middle, b=slope,
                          x0=min(c.x0 for c in group), x1=max(c.x1 for c in group),
                          thickness=float(np.average([c.thickness for c in group],
                                                     weights=widths)),
                          width=sum(widths))
        out.append(line)
    return out


def _filled(ink: np.ndarray, line: SingleLine) -> np.ndarray:
    """The ink round the line with the small holes filled: a hollow head,
    the line running through its middle, measures as tall as a filled one.
    Only holes about a head's size -- a beam, its stems and the line enclose
    a much taller hole, and filling it would make a beamed group one head."""
    from scipy import ndimage

    height, width = ink.shape
    reach = 80 + int(abs(line.b) * width)
    middle = line.y_at((line.x0 + line.x1) / 2)
    top, bottom = max(0, int(middle) - reach), min(height, int(middle) + reach)
    band = ink[top:bottom]
    holes = ndimage.binary_fill_holes(band) & ~band
    labels, _ = ndimage.label(holes)
    small = np.zeros_like(band)
    t = max(1.0, line.thickness)
    for k, where in enumerate(ndimage.find_objects(labels), start=1):
        if where is not None and where[0].stop - where[0].start <= 6 * t \
                and where[1].stop - where[1].start <= 15 * t:
            small[where] |= labels[where] == k
    out = ink.copy()
    out[top:bottom] = band | small
    return out


def _runs_through(ink: np.ndarray, line: SingleLine) -> np.ndarray:
    """Down each column of the line, the length of the ink run through it."""
    height = ink.shape[0]
    xs = np.arange(line.x0, line.x1 + 1)
    out = np.zeros(xs.size, dtype=int)
    for i, x in enumerate(xs):
        column = ink[:, x]
        y = int(round(line.y_at(x)))
        for dy in (0, -1, 1, -2, 2):
            if 0 <= y + dy < height and column[y + dy]:
                y += dy
                break
        else:
            continue
        top = y
        while top > 0 and column[top - 1]:
            top -= 1
        bottom = y
        while bottom < height - 1 and column[bottom + 1]:
            bottom += 1
        out[i] = bottom - top + 1
    return out


def _measure(ink: np.ndarray, line: SingleLine) -> None:
    """What crosses the line, and how tall its heads are.  In place.

    Where the run of ink through the line is more than two and a half times
    the line's thickness something crosses it; a stretch of such columns is a
    mark, and its height is the 70th percentile of its runs (a stem beside a
    head is a few columns of thirty).  The head is the median height of the
    head-shaped marks -- about as wide as tall -- and a head is a mark between
    0.6 and 1.6 of that tall and 0.8 to 2.5 of it wide.  On the engraved
    one-line pages that gave 21-22 px on every page, clean and photocopied.
    """
    runs = _runs_through(_filled(ink, line), line)
    tall = runs > 2.5 * max(1.0, line.thickness)
    marks: list[tuple[int, float]] = []
    i = 0
    while i < runs.size:
        if not tall[i]:
            i += 1
            continue
        j = i
        while j + 1 < runs.size and tall[j + 1]:
            j += 1
        marks.append((j - i + 1, float(np.percentile(runs[i:j + 1], 70))))
        i = j + 1
    line.crossings = len(marks)
    shaped = [h for w, h in marks if 0.6 * h <= w <= 3 * h]
    if not shaped:
        return
    head = float(np.median(shaped))
    line.heads = sum(1 for w, h in marks if 0.8 * head <= w <= 2.5 * head
                     and 0.6 * head <= h <= 1.6 * head)
    if line.heads >= 4:
        line.head = head


def _partnered(candidates: list, line: SingleLine, head: float) -> bool:
    """Whether long thin ink runs beside `line`, between half a head and one
    and a half heads off it, along a quarter of its length or more."""
    beside = 0
    for c in candidates:
        lo, hi = max(c.x0, line.x0), min(c.x1, line.x1)
        if hi <= lo:
            continue
        middle = (lo + hi) / 2
        if 0.5 * head <= abs(c.y_at(middle) - line.y_at(middle)) <= 1.5 * head:
            beside += hi - lo
    return beside >= 0.25 * (line.x1 - line.x0)


def find(page: np.ndarray, threshold: int = 160) -> Found:
    """The one-line staves of a grey page (255 = paper), top to bottom."""
    ink = binarise(page, threshold)
    width = ink.shape[1]
    middle = width / 2
    wide = [line for line in _long_lines(ink) if line.width >= 0.2 * width]
    space = space_from_runs(ink)
    staves = comb_staves([line.y_at(middle) for line in wide], space) if space else []
    in_staff = {k for staff in staves for y in staff for k, line in enumerate(wide)
                if abs(line.y_at(middle) - y) < 0.4 * space}
    alone = [line for k, line in enumerate(wide) if k not in in_staff]
    for line in alone:
        _measure(ink, line)
    measured = [line.head for line in alone if line.head is not None]
    head = float(np.median(measured)) if measured else None
    found = Found(staves=len(staves), head=head)
    if head is None:
        return found
    heavy = line_candidates(ink, min_width_frac=0.04, max_thickness=12.0, run_frac=0.03)
    for line in alone:
        if _partnered(heavy, line, head):
            continue
        y = line.y_at(middle)
        nearest = min((abs(other.y_at(middle) - y) for other in wide if other is not line),
                      default=float("inf"))
        if nearest >= 3 * head and line.crossings:
            found.lines.append(line)
    return found
