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
    # The lines were told by the percussion clef each prints (`clefs`), which
    # is proof enough without a count of heads; `head` is then the staff space
    # the clefs give.
    clefs: bool = False

    @property
    def one_line_page(self) -> bool:
        if self.clefs:
            return self.staves == 0 and bool(self.lines)
        return (self.staves == 0 and bool(self.lines) and self.head is not None
                and sum(line.heads for line in self.lines) >= HEADS_A_LINE * len(self.lines))


# A one-line page's lines carry at least this many heads each on average.  The
# engraved one-line pages carry 16 to 31; the lone lines of real piano systems
# the comb could not read (below) 0 to 6 between them.
HEADS_A_LINE = 8


def _long_lines(ink: np.ndarray, widest: bool = False) -> list[SingleLine]:
    """Every long thin horizontal thing, its fragments put back together.
    `widest`: the slope is the widest fragment's, not the median of them all
    (a short tilted fragment beside a staff line -- the end of a hairpin --
    otherwise tilts the whole line: 23 px over a system on the owner's part)."""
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
        slope = (max(group, key=lambda c: c.width).b if widest
                 else float(np.median([c.b for c in group])))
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
    printed = _lines_with_a_clef(ink, pale_ink(page)) if not staves else []
    if head is None:
        return _by_their_clefs(found, printed, middle)
    heavy = line_candidates(ink, min_width_frac=0.04, max_thickness=12.0, run_frac=0.03)
    for line in alone:
        if _partnered(heavy, line, head):
            continue
        y = line.y_at(middle)
        nearest = min((abs(other.y_at(middle) - y) for other in wide if other is not line),
                      default=float("inf"))
        if nearest >= 3 * head and line.crossings:
            found.lines.append(line)
    return _by_their_clefs(found, printed, middle)


def _by_their_clefs(found: Found, printed: list, middle: float) -> Found:
    """The lines a clef stands on, where any does, with those of a page
    already known by its heads that have none."""
    if not printed:
        return found
    space = printed[0].space
    left, right = (float(np.median([getattr(p, end) for p in printed])) for end in ("x0", "x1"))

    def as_long(line) -> bool:      # as the page's other staves, where there are some to go by
        return len(printed) > 1 and abs(line.x0 - left) <= space and abs(line.x1 - right) <= space

    others = [line for line in found.lines if found.one_line_page
              and (line.heads >= 4 or as_long(line))
              and all(abs(line.y_at(middle) - p.y_at(middle)) > 2 * space for p in printed)]
    return Found(sorted([*printed, *others], key=lambda line: line.y_at(middle)), 0, space, True)


# ---------------------------------------------------------------------------
# A stretch of one line on a page that also has five-line staves.
#
# A real part changes between the two, between systems and inside one: the
# middle line of the staff runs on alone and the other four stop (NOTES.md,
# "One-line staves on a real part").  So what is looked for here is not a
# page and not a line but a *stretch* of a line: where a staff-wide thin line
# has no thin line a space or two above or below it.

@dataclass
class Stretch:
    a: float          # y = a + b * x, the line it is a stretch of
    b: float
    x0: int
    x1: int
    thickness: float
    space: float      # the page's staff space: its five-line staves give it
    whole: bool = False      # the line is alone from end to end
    crossings: int = 0
    ticks: int = 0           # barlines of a one-line staff across it (`strokes_across`)
    clef: bool = False       # a percussion clef's two bars at its left end
    aligned: bool = False    # it begins and ends where the page's staves do

    def y_at(self, x: float) -> float:
        return self.a + self.b * x


# A stretch is at least this many spaces long; shorter and it is a gap in a
# faint staff.  The shortest on the owner's part, one bar: 17.
STRETCH_SPACES = 6.0
# A line alone from end to end carries at least this many marks across it
# (barlines, heads, rests) to be a staff and not a rule or a bracket.
WHOLE_CROSSINGS = 3


def _thin_rows(ink: np.ndarray, space: float) -> np.ndarray:
    """The ink that is thin and runs level: staff lines, not beams or heads."""
    from scipy import ndimage

    from .projection import horizontal_runs

    thick = ndimage.binary_opening(
        ink, structure=np.ones((max(3, int(round(0.45 * space))), 1), dtype=bool))
    return horizontal_runs(ink & ~thick, max(8, int(1.5 * space)))


def _beside(thin: np.ndarray, line: SingleLine, space: float, along: float = 0.0) -> np.ndarray:
    """For each column of `line`, how many of the four places a staff's other
    lines would be (one and two spaces above and below) hold ink in `thin`.
    With `along`, a place counts where ink is in six columns of ten over that
    many pixels: a staff line cut to pieces by heads and slanted beams is
    still mostly ink along its row, and a beam over a one-line staff covers
    one place, not two."""
    from scipy import ndimage

    height = thin.shape[0]
    xs = np.arange(line.x0, line.x1 + 1)
    centre = line.y_at(xs)
    reach = max(1, int(round(0.2 * space)))
    count = np.zeros(xs.size, dtype=int)
    for step in (-2, -1, 1, 2):
        seen = np.zeros(xs.size, dtype=bool)
        rows = np.round(centre + step * space).astype(int)
        for dy in range(-reach, reach + 1):
            y = rows + dy
            ok = (y >= 0) & (y < height)
            seen[ok] |= thin[y[ok], xs[ok]]
        if along:
            seen = ndimage.uniform_filter1d(seen.astype(float), size=max(3, int(along)),
                                            mode="nearest") > 0.6
        count += seen
    return count


def _five_lines(thin: np.ndarray, line: SingleLine, lo: int, hi: int, space: float) -> bool:
    """Whether the page has a staff of five lines along columns lo..hi of
    `line`, wherever its lines stand: in half the windows or more, four rows or
    more a space apart.  `_beside` looks where the other lines would be from a
    straight `line`, and a scan's staff is a little bent: half a space off at
    its end, a bar of a plain five-line staff was read as one line and all its
    notes put elsewhere, settled and said by nothing (2027-01-01)."""
    step = max(8, int(4 * space))
    found = []
    for x0 in range(line.x0 + lo, line.x0 + hi + 2 - step, step):
        middle = int(round(line.y_at(x0 + step / 2)))
        first = max(middle - int(4.5 * space), 0)
        rows = thin[first:middle + int(4.5 * space) + 1, x0:x0 + step].mean(axis=1) > 0.6
        centres = [(a + b) / 2 for a, b in _intervals(rows) if b - a + 1 <= 0.45 * space]
        longest = here = min(len(centres), 1)
        for a, b in zip(centres, centres[1:]):
            here = here + 1 if 0.8 * space <= b - a <= 1.2 * space else 1
            longest = max(longest, here)
        found.append(longest >= 4)
    return bool(found) and 2 * sum(found) >= len(found)


def strokes_across(ink: np.ndarray, line, apart: float) -> list[list[tuple[int, int, int]]]:
    """The upright strokes through `line` that end a space above it and a
    space below, both ways alike: each a run of columns (x, top, bottom).

    That is how a barline is printed on one line (the owner's part: a space
    each way), and the two bars of a percussion clef, which are three times
    as thick.  A stem runs one way from its head and is not one."""
    height = ink.shape[0]
    out: list[list[tuple[int, int, int]]] = []
    for x in range(int(line.x0), int(line.x1) + 1):
        y = int(round(line.y_at(x)))
        if not (0 <= y < height) or not ink[y, x]:
            continue
        top = y
        while top > 0 and ink[top - 1, x]:
            top -= 1
        bottom = y
        while bottom < height - 1 and ink[bottom + 1, x]:
            bottom += 1
        up, down = (y - top) / apart, (bottom - y) / apart
        if not (0.7 <= up <= 1.4 and 0.7 <= down <= 1.4 and abs(up - down) <= 0.35):
            continue
        if out and out[-1][-1][0] == x - 1:
            out[-1].append((x, top, bottom))
        else:
            out.append([(x, top, bottom)])
    return out


# CLEF.  A lone line is a staff only where a percussion clef stands on it, at
# the stretch or before it on the line.  Without that rule 310 lone lines on
# 1,032 cached pages of pitched and engraved music passed every other test
# here (pedal and octave lines, a first-ending bracket, a system's edge at the
# top of a cropped image, a hairpin's end): with it, none, and all thirteen
# stretches of the owner's part (NOTES.md, "One-line staves on a real part").

# A barline's stroke is no wider than this many spaces; a clef's bar is wider.
TICK = 0.3


def _clef_before(strokes, x1: int, apart: float) -> bool:
    """A percussion clef on the line at or before `x1`: two thick strokes
    side by side, each a space above and below the line."""
    thick = [s for s in strokes if TICK * apart < len(s) <= apart and s[0][0] <= x1]
    return any(0 < b[0][0] - a[-1][0] <= apart for a, b in zip(thick, thick[1:]))


# A clef's bars are two spaces tall: between these many pixels at 300 dpi (a
# space of 11 to 34; print is 15 to 26).
CLEF_TALL = (22, 68)
# A one-line staff runs on from its clef over this much of the page's width.
CLEF_RUN = 0.25


def clefs(ink: np.ndarray) -> list[tuple[int, int, float, float]]:
    """The percussion clefs of a page: (left, right, middle, space).

    Two upright bars alike, side by side, two spaces tall in every music font
    seen.  Nothing else has to be known about the page: where a line is mostly
    rests its heads are too few to measure a space by (`HEADS_A_LINE`), and
    the thick bars of the rests cut the line itself into pieces too short to be
    taken for one, and those are the pages a percussionist gets most of."""
    from scipy import ndimage

    least, most = CLEF_TALL
    upright = ndimage.binary_opening(ink, structure=np.ones((least, 1), dtype=bool))
    labels, _ = ndimage.label(upright)
    bars = []
    for where in ndimage.find_objects(labels):
        rows, columns = where
        tall, wide = rows.stop - rows.start, columns.stop - columns.start
        if least <= tall <= most and 0.08 * tall <= wide <= 0.45 * tall:
            bars.append((columns.start, columns.stop - 1, rows.start, rows.stop - 1))
    bars.sort()
    out = []
    for k, a in enumerate(bars):
        for b in bars[k + 1:]:
            tall = max(a[3] - a[2], b[3] - b[2]) + 1
            if b[0] - a[1] - 1 > 0.5 * tall:
                break
            wide = (a[1] - a[0] + 1, b[1] - b[0] + 1)
            if abs(a[2] - b[2]) <= 0.12 * tall and abs(a[3] - b[3]) <= 0.12 * tall \
                    and min(wide) >= 0.6 * max(wide) and b[0] - a[1] - 1 >= 0.04 * tall:
                out.append((a[0], b[1], (a[2] + a[3] + b[2] + b[3]) / 4,
                            (a[3] - a[2] + b[3] - b[2] + 2) / 4))
                break
    return out


# The part of the page's width beside a clef that has a level line in it: 0.92
# on two parts' 28 staves of one and two lines, 0.00 to 0.38 at the five false
# clefs of a cover and a list of players.
RULED = 0.6


def ruled_beside(ink: np.ndarray, clef) -> bool:
    """Whether a staff line, or two, runs across the page from this clef."""
    from scipy import ndimage

    _x0, x1, y, space = clef
    band = ink[int(max(0, y - 2.5 * space)):int(y + 2.5 * space), int(x1):]
    level = ndimage.binary_opening(band, structure=np.ones((1, int(4 * space)), dtype=bool))
    return bool(band.size) and float(level.any(axis=0).mean()) >= RULED


# How far from the paper's grey to the ink's a line begins, for one followed
# from its clef.
PALE = 0.3


def pale_ink(page: np.ndarray) -> np.ndarray:
    """The ink of a grey page with its palest lines.

    The cut everything else here is found at is 160; the staff lines of one
    print lie at 155 to 165, so that two of its five lines broke into pieces a
    few pixels long and one into halves (2027-01-01: that line got no staff,
    the page counted four lines for five, and a rest came back as 79 bars)."""
    some = page[::3, ::3]
    inked = some[some < 160]        # a page with one line on it is darker by its grain than by its ink
    if not inked.size:
        return page < 160
    paper = float(np.median(some))
    return page < max(160.0, paper - PALE * (paper - float(np.median(inked))))


def _followed(ink: np.ndarray, clef) -> SingleLine | None:
    """The line a clef stands on, followed along its ink both ways: through
    heads, barlines and the thick bars of rests, to where the ink stops."""
    left, right, middle, space = clef
    height, width = ink.shape
    thin: list[tuple[int, float]] = []       # where the line stands alone: (x, its middle)
    thick: list[int] = []

    def walk(xs) -> int:
        y, missed, last = middle, 0, None
        for x in xs:
            at = next((r for r in (int(round(y)) + d for d in (0, -1, 1, -2, 2))
                       if 0 <= r < height and ink[r, x]), None)
            if at is None:
                missed += 1
                if missed > 0.7 * space:
                    break
                continue
            missed, last, top, bottom = 0, x, at, at
            while top > 0 and ink[top - 1, x] and at - top < space:
                top -= 1
            while bottom < height - 1 and ink[bottom + 1, x] and bottom - at < space:
                bottom += 1
            if bottom - top + 1 <= 0.4 * space:
                y += 0.2 * ((top + bottom) / 2 - y)
                thin.append((x, (top + bottom) / 2))
                thick.append(bottom - top + 1)
        return last if last is not None else -1

    end = walk(range(right + 1, width))
    start = walk(range(left - 1, -1, -1))
    if end < 0 or len(thin) < 2 * space:
        return None
    xs, ys = np.array([t[0] for t in thin]), np.array([t[1] for t in thin])
    slope, level = np.polyfit(xs, ys, 1) if xs.max() - xs.min() > 10 * space else (0.0, float(np.median(ys)))
    return SingleLine(a=float(level), b=float(slope), x0=start if start >= 0 else left, x1=end,
                      thickness=float(np.median(thick)), width=end - (start if start >= 0 else left) + 1)


def _lines_with_a_clef(ink: np.ndarray, pale: np.ndarray, known: list[Stretch] = ()) -> list[Stretch]:
    """The one-line staves of a page by the clef each prints: the line it
    stands on runs on over a quarter of the page, and no other lines run
    beside it where a staff's would.  Not those in `known`.  `pale`: the page's
    ink with its palest lines (`pale_ink`), which a broken line is followed in."""
    width = ink.shape[1]
    found = []
    for clef in clefs(ink):
        line, further = _followed(ink, clef), _followed(pale, clef)
        # the paler cut only where the line breaks at the other: it moves a
        # line by a part of a pixel, and the page drawn round it reads otherwise
        if further is not None and (line is None or max(further.x1 - line.x1,
                                                        line.x0 - further.x0) > 2 * clef[3]):
            line = further
        if line is None or line.x1 - clef[1] < CLEF_RUN * width or clef[0] - line.x0 > 6 * clef[3]:
            continue
        space = clef[3]
        if any(abs(s.y_at(clef[0]) - clef[2]) < space and s.x0 <= clef[1] + 2 * space
               and s.x1 >= clef[0] for s in known):
            continue
        beside = _beside(_thin_rows(pale, space), line, space)
        if (beside >= 1).mean() > 0.35:
            continue
        found.append((line, space))
    if not found:
        return []
    space = float(np.median([s for _line, s in found]))
    out: list[Stretch] = []
    for line, own in found:
        if abs(own - space) > 0.25 * space:       # one publisher sets a page's clefs in one size
            continue
        _measure(ink, line)
        ticks = [s for s in strokes_across(ink, line, space) if len(s) <= TICK * space]
        out.append(Stretch(a=line.a, b=line.b, x0=line.x0, x1=line.x1, thickness=line.thickness,
                           space=space, whole=True, crossings=line.crossings, ticks=len(ticks),
                           clef=True, aligned=True))
    return sorted(out, key=lambda s: s.y_at(width / 2))


def _intervals(mask: np.ndarray) -> list[tuple[int, int]]:
    padded = np.concatenate(([False], mask, [False]))
    change = np.flatnonzero(padded[1:] != padded[:-1])
    return [(int(change[k]), int(change[k + 1]) - 1) for k in range(0, change.size, 2)]


def stretches(page: np.ndarray, threshold: int = 160) -> list[Stretch]:
    """The stretches of one-line staff on a grey page that has five-line
    staves as well, top to bottom.  None on a page with no five-line staff
    (`find` is for that page) and none where nothing says the lone line is a
    staff: it must be the middle line of a five-line staff further along, or
    run alone from end to end with marks across it, and either way carry a
    percussion clef (`CLEF`)."""
    ink = binarise(page, threshold)
    width = ink.shape[1]
    middle = width / 2
    space = space_from_runs(ink)
    wide = [line for line in _long_lines(ink, widest=True) if line.width >= 0.2 * width]
    staves = comb_staves([line.y_at(middle) for line in wide], space) if space else []
    if not staves:
        return []
    thin = _thin_rows(ink, space)
    inside = [line for line in wide for staff in staves
              if any(abs(line.y_at(middle) - y) < 0.3 * space for y in staff)]
    left = float(np.median([line.x0 for line in inside])) if inside else 0.0
    right = float(np.median([line.x1 for line in inside])) if inside else float(width)
    out: list[Stretch] = []
    for line in wide:
        beside = _beside(thin, line, space)
        # two or more of a staff's other lines, along a space and a half at least
        staffed = np.zeros(beside.size, dtype=bool)
        for lo, hi in _intervals(beside >= 2):
            if hi - lo + 1 >= 1.5 * space:
                staffed[lo:hi + 1] = True
        if staffed.all():
            continue
        dense = _beside(ink, line, space, along=STRETCH_SPACES * space) >= 2
        # Which line of a staff is it?  The comb says, where it found the staff;
        # where it did not (five lines along a fifth of the system), all four
        # neighbours along four spaces do.  A ledger line over the staff gives
        # the second line four neighbours for the length of a ledger line.
        place = None
        for staff in staves:
            for k, y in enumerate(staff):
                if abs(line.y_at(middle) - y) < 0.3 * space:
                    place = k
        middle_of_five = place == 2 or (place is None and any(
            hi - lo + 1 >= 4 * space for lo, hi in _intervals(beside == 4)))
        if place not in (None, 2) or (staffed.sum() >= STRETCH_SPACES * space
                                      and not middle_of_five):
            continue      # another line of a staff, its neighbours hidden here and there
        # close the gaps a note leaves in a staff's lines
        gap = int(2 * space)
        lone = ~staffed
        for lo, hi in _intervals(lone):
            if hi - lo + 1 < gap and lo > 0 and hi < lone.size - 1:
                lone[lo:hi + 1] = False
        for lo, hi in _intervals(lone):
            if hi - lo + 1 < STRETCH_SPACES * space:
                continue
            # five lines for the width of a clef and then one: alone all the same
            if dense[lo:hi + 1].mean() > 0.5:
                continue      # a staff's lines, cut to pieces by heads and beams
            if _five_lines(thin, line, lo, hi, space):
                continue      # a bent staff: its lines are not where a straight one's would be
            whole = staffed.sum() < STRETCH_SPACES * space
            piece = SingleLine(a=line.a, b=line.b, x0=line.x0 + lo, x1=line.x0 + hi,
                               thickness=line.thickness)
            _measure(ink, piece)
            if whole and piece.crossings < WHOLE_CROSSINGS:
                continue
            strokes = strokes_across(ink, piece, space)
            clef = _clef_before(strokes_across(ink, line, space), piece.x1, space)
            if not clef:
                continue      # see CLEF, below
            out.append(Stretch(a=line.a, b=line.b, x0=piece.x0, x1=piece.x1,
                               thickness=line.thickness, space=space, whole=whole,
                               crossings=piece.crossings,
                               ticks=sum(1 for s in strokes if len(s) <= TICK * space),
                               clef=clef,
                               aligned=abs(line.x0 - left) <= 2 * space
                               and abs(line.x1 - right) <= 2 * space))
    # A line of rests is cut to pieces by their thick bars and is not among
    # the long lines at all; its clef finds it.  It begins where the page's
    # staves do (a pedal's line after a boxed letter, a trill's, do not), in
    # their size, and is no line found above seen again from its clef on.
    out += [line for line in _lines_with_a_clef(ink, pale_ink(page), out)
            if abs(line.x0 - left) <= space and abs(line.space - space) <= 0.25 * space
            and not any(abs(line.y_at(s.x0) - s.y_at(s.x0)) < space for s in out)]
    out.sort(key=lambda s: (s.y_at(middle), s.x0))
    return out
