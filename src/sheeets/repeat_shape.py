"""The bar-repeat sign known by its own shape: a stroke with a dot either side.

`repeat_ink` finds a sign by comparing it with one the detector was sure of
on the same page.  On real scans that fails two ways: the page has no sure
sign at all, or the page is crooked or unevenly printed and its own signs
differ from each other (0.55-0.69 against its 0.7).  Both kinds are perfectly
clear to the eye (`NOTES.md`, "Repeat signs known by their shape").

What the sign is, in every print seen: one thick stroke rising from left to
right across the middle of the staff, about two spaces high; a dot in the
space over the middle line to its left and one in the space under it to its
right; nothing else on the staff in that bar.  On a worn print the dots run
into the stroke or into the staff lines, so the ink is not taken apart into
pieces: the stroke is looked for as a straight band dark from end to end, and
what is left of the ink has to lie where the dots are and nowhere else.

Everything is measured in staff spaces on a grey picture.  Staff lines are
looked through by thickness, column by column, so a line that is bent or
tilted is looked through too.  Pure functions over an array.
"""

from __future__ import annotations

import numpy as np

# Ink is darker than this (as `repeat_ink`).
DARK = 160
# A vertical run of ink at least this many spaces long, and this many times
# the thickness of the staff lines here, is more than a staff line: lines are
# 0.08-0.35 of a space thick on the scans, a dot 0.4-0.6, the stroke 0.6-1.2.
THICK = 0.30
OVER_LINE = 1.3
# A run this long is a barline's, not a stroke's.
BARLINE = 3.4
# Pieces of ink smaller than this (in square spaces), or flat and no higher than
# this, are the scan's dirt and what is left of a thick staff line; by the outer
# lines (this far from the middle), where no part of the sign is, small is more.
SPECK = 0.06
FLAT = 0.45
OUTER = 1.3
OUTER_SPECK = 0.35
# The whole sign, dots and all: how high, how wide, and how far its middle
# may stand from the staff's.
HIGH = (1.4, 3.2)
WIDE = (1.4, 4.0)
MIDDLE = 0.6
# How far off the bar's sides (0.2 of a space inside its barlines) it stands.
EDGE = 0.1
# The stroke: how far it goes to the right for each space up, over what
# height it has to be dark, how much of it, and how wide the band looked at.
SLOPES = np.arange(0.35, 1.75, 0.1)
REACH = 0.7
FULL = 0.93
# A speck of dirt: at most this much ink (in square spaces), this far from the rest.
DIRT, DIRT_OFF = 0.12, 1.2
# A stroke that leans: its head this far right of its foot, in spaces.
LEANS = 0.3
BAND = 0.12
# Ink this much further from the band's middle, across, than the stroke's own
# side is not the stroke's; and the most that side is taken to be off.
BESIDE = 0.12
STROKE = 0.62
# The least and the most ink of a dot off the stroke (square spaces: a second
# stroke, as in the sign over two or four bars, is more), and the most of the
# ink off the stroke that may lie anywhere else than where the dots are.
DOT = (0.05, 1.0)
ELSEWHERE = 0.3


def _runs(ink: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(column, first row, row after the last) of every vertical run of ink."""
    padded = np.vstack([np.zeros((1, ink.shape[1]), bool), ink,
                        np.zeros((1, ink.shape[1]), bool)]).astype(np.int8)
    step = np.diff(padded, axis=0).T
    cols, starts = np.nonzero(step == 1)
    _cols, ends = np.nonzero(step == -1)
    return cols, starts, ends


def _off_the_lines(ink: np.ndarray, middle: float, space: float) -> np.ndarray:
    """`ink` without staff lines, barlines, dirt."""
    from scipy import ndimage

    cols, starts, ends = _runs(ink)
    long = ends - starts
    lines = long[long <= 0.6 * space]
    least = max(THICK * space, OVER_LINE * float(np.median(lines)) if len(lines) else 0.0)
    out = np.zeros_like(ink)
    for col, a, b in zip(cols, starts, ends):
        if least <= b - a < BARLINE * space:
            out[a:b, col] = True
    named, count = ndimage.label(out, structure=np.ones((3, 3)))
    for n, where in enumerate(ndimage.find_objects(named), 1):
        piece = named[where] == n
        away = abs((where[0].start + where[0].stop) / 2 - middle) > OUTER * space
        if piece.sum() < (OUTER_SPECK if away else SPECK) * space * space \
                or (piece.shape[0] <= FLAT * space and piece.shape[1] > 1.4 * piece.shape[0]):
            out[where][piece] = False
    return out


def _without_dirt(ink: np.ndarray, space: float) -> np.ndarray:
    """`ink` without a speck that stands well apart from all the rest of it.

    One of 20 pixels, seven spaces from the barline, made a sign over two bars
    no sign (2027-01-02)."""
    columns = np.nonzero(ink.any(axis=0))[0]
    if len(columns) < 2:
        return ink
    cuts = np.nonzero(np.diff(columns) > DIRT_OFF * space)[0]
    groups = np.split(columns, cuts + 1)
    sums = [int(ink[:, g[0]:g[-1] + 1].sum()) for g in groups]
    if len(groups) < 2 or max(sums) < space * space:
        return ink
    clean = ink.copy()
    for group, area in zip(groups, sums):
        if area <= DIRT * space * space:
            clean[:, group[0]:group[-1] + 1] = False
    return clean


def _stroke(ink: np.ndarray, middle: float, space: float) -> list[tuple[float, float]]:
    """(where the stroke crosses the staff's middle, its slope) of the
    straight band rising to the right that is dark over the middle of the
    staff, the darkest one; empty where none is.

    A stroke thicker than the band is as dark at several slopes: the middle
    one of them is its own, and the first is given after it, for a pen's
    stroke.  The first alone was taken until 2027-01-01, and of two signs side
    by side, alike to the pixel, the second came out at half its slope, with
    its own ends left over as ink that is no dot.  On 12,315 bars of 288 real
    pages the two together find 33 signs more, all printed, and lose none."""
    rows = np.arange(int(round(middle - REACH * space)), int(round(middle + REACH * space)) + 1)
    rows = rows[(rows >= 0) & (rows < ink.shape[0])]
    across = np.arange(-int(round(BAND * space)), int(round(BAND * space)) + 1)
    columns = np.nonzero(ink.any(axis=0))[0]
    if len(rows) < space or not len(columns):
        return []
    found: list[tuple[float, float, float]] = []
    for slope in SLOPES:
        lean = np.round((middle - rows) * slope).astype(int)
        for x in range(columns.min(), columns.max() + 1):
            at = x + lean[:, None] + across[None, :]
            if at.min() < 0 or at.max() >= ink.shape[1]:
                continue
            dark = float(ink[rows[:, None], at].mean())
            if dark >= FULL:
                found.append((dark, float(x), float(slope)))
    if not found:
        return []
    darkest = max(dark for dark, _x, _slope in found)
    same = [(x, slope) for dark, x, slope in found if dark >= darkest - 1e-9]
    slopes = sorted({slope for _x, slope in same})
    own = slopes[(len(slopes) - 1) // 2]
    at = sorted(x for x, slope in same if slope == own)
    return [(at[(len(at) - 1) // 2], own), same[0]]


def _side(ink: np.ndarray, middle: float, x: float, slope: float, space: float) -> float:
    """How far the stroke's own ink goes to either side of its middle, across
    it, in spaces: over the rows near the staff's middle, between the dots."""
    halves = []
    for row in range(int(middle - 0.3 * space), int(middle + 0.3 * space) + 1):
        at = int(round(x + (middle - row) * slope))
        if not (0 <= row < ink.shape[0] and 0 <= at < ink.shape[1] and ink[row, at]):
            continue
        white = np.nonzero(~ink[row])[0]
        left, right = white[white < at], white[white > at]
        halves.append(((right.min() if len(right) else ink.shape[1])
                       - (left.max() if len(left) else -1) - 1) / 2)
    return float(np.median(halves)) / space / float(np.hypot(1.0, slope)) if halves else STROKE


def find(gray: np.ndarray, left: float, right: float, top: float, bottom: float,
         one_dot: bool = False) -> tuple[float, float] | None:
    """The one-bar repeat sign standing alone on the staff between `left` and
    `right` (the barlines' inner sides), whose lines run from `top` to
    `bottom`: its left and right side on the picture; None where the ink
    there is anything else.  With `one_dot` one of its dots may be missing:
    printed on a staff line it goes with the line.  That is for a page whose
    other signs are sure, since a slash with a dot is then the same sign."""
    space = (bottom - top) / 4
    if space < 4 or right - left < 1.8 * space:
        return None
    y0 = max(int(round(top - 0.1 * space)), 0)
    x0 = max(int(round(left + 0.2 * space)), 0)
    ink = gray[y0:int(round(bottom + 0.1 * space)) + 1,
               x0:int(round(right - 0.2 * space))] < DARK
    if not ink.size:
        return None
    middle = (top + bottom) / 2 - y0
    ink = _without_dirt(_off_the_lines(ink, middle, space), space)
    ys, xs = np.nonzero(ink)
    if not len(ys):
        return None
    if not (HIGH[0] * space <= np.ptp(ys) + 1 <= HIGH[1] * space
            and WIDE[0] * space <= np.ptp(xs) + 1 <= WIDE[1] * space):
        return None
    # A sign over two or more bars stands on the barline between them.
    if min(xs.min(), ink.shape[1] - 1 - xs.max()) < EDGE * space:
        return None
    middle_of = (ys.min() + ys.max()) / 2
    if abs(middle_of - middle) > MIDDLE * space:
        return None
    if not any(_dotted(ink, middle_of, x, slope, space, one_dot)
               for x, slope in _stroke(ink, middle_of, space)):
        return None
    return x0 + float(xs.min()), x0 + float(xs.max())


def _dotted(ink: np.ndarray, middle_of: float, x: float, slope: float, space: float,
            one_dot: bool = False) -> bool:
    """Is the ink beside that stroke one dot before it, over the middle, and
    one after it, under the middle, and next to nothing else?"""
    ys, xs = np.nonzero(ink)
    # From the stroke's middle line, across, and up from the sign's middle.
    up = (middle_of - ys) / space
    off = ((xs - x) / space - up * slope) / np.hypot(1.0, slope)
    beside = np.abs(off) > min(STROKE, _side(ink, middle_of, x, slope, space) + BESIDE)
    before = beside & (off < 0) & (up > -0.3)
    after = beside & (off > 0) & (up < 0.3)
    area = space * space
    whole = [DOT[0] * area <= side.sum() <= DOT[1] * area for side in (before, after)]
    if not all(whole) and not (one_dot and any(whole) and min(before.sum(), after.sum()) < DOT[0] * area):
        return False
    return bool((beside & ~before & ~after).sum() <= ELSEWHERE * (before.sum() + after.sum()))


def slashed(gray: np.ndarray, box: Sequence[float], top: float, bottom: float) -> bool:
    """Is the ink in `box`, on the staff from `top` to `bottom`, of a repeat
    sign's size with a slanting stroke through its middle?

    For a box the detector called a rest of several bars: a rest's thick line
    lies level and its old signs stand upright, and neither has such a
    stroke.  The dots are not asked for: in a pen's bold sign they run into
    the stroke."""
    space = (bottom - top) / 4
    if space < 4:
        return False
    y0, x0 = max(int(round(top - 0.1 * space)), 0), max(int(round(box[0] - 0.4 * space)), 0)
    ink = gray[y0:int(round(bottom + 0.1 * space)) + 1, x0:int(round(box[2] + 0.4 * space))] < DARK
    if min(ink.shape, default=0) < space:
        return False
    ink = _off_the_lines(ink, (top + bottom) / 2 - y0, space)
    ys, xs = np.nonzero(ink)
    if not len(ys) or not (HIGH[0] * space <= np.ptp(ys) + 1 <= HIGH[1] * space
                           and WIDE[0] * space <= np.ptp(xs) + 1 <= WIDE[1] * space):
        return False
    middle = (ys.min() + ys.max()) / 2
    if abs(middle + y0 - (top + bottom) / 2) > MIDDLE * space:
        return False
    # The block of an old rest for six bars is wide enough for a slant as
    # well, but it stands as far right at its foot as at its head.
    for x, slope in _stroke(ink, middle, space):
        ends = []
        for up in (REACH, -REACH):
            row, at = int(round(middle - up * space)), int(round(x + up * space * slope))
            if not (0 <= row < ink.shape[0] and 0 <= at < ink.shape[1]):
                break
            white = np.nonzero(~ink[row])[0]
            left, right = white[white < at], white[white > at]
            ends.append(((left.max() if len(left) else -1) + (right.min() if len(right) else ink.shape[1])) / 2)
        if len(ends) == 2 and ends[0] - ends[1] >= LEANS * space:
            return True
    return False


# The sign over two or more bars, across the barline between them.  Rows this
# far either side of the staff's middle are added up along the strokes' slope;
# a stroke is then at least this dark (the barline takes a slice out of it),
# the gap between two at most this, and they stand this far apart.
ROWS = 0.55
STROKE_DARK = 0.55
GAP_DARK = 0.45
APART = (0.4, 1.4)
# The barline is dark over this much of the staff's height.
THROUGH = 0.8
# The sign's middle is this near its barline, and no more than so many strokes.
OFF_BARLINE = 0.9
MOST = 8
# A sign the detector called one, whose strokes have run together (a pen's, a
# photocopy's), is the sign over two bars where it is no wider than this: a
# sign over four is 4.4 and more.  Two strokes seen apart are two bars' at any
# width, whatever a pen made of the dots.
TWO_WIDE = 3.6


def _strokes(ink: np.ndarray, middle: float, space: float) -> tuple[list[tuple[int, int]], float]:
    """((first, last column of each stroke where it crosses the staff's
    middle), their slope), for the slope along which the ink is most sharply
    dark and white."""
    rows = np.arange(int(round(middle - ROWS * space)), int(round(middle + ROWS * space)) + 1)
    rows = rows[(rows >= 0) & (rows < ink.shape[0])]
    pad = int(2 * space)
    wide = np.pad(ink, ((0, 0), (pad, pad)))
    best = None
    for slope in SLOPES:
        lean = np.round((middle - rows) * slope).astype(int)
        columns = np.arange(pad, pad + ink.shape[1])
        dark = wide[rows[:, None], columns[None, :] + lean[:, None]].mean(axis=0)
        sharp = float((dark * dark).sum())
        if best is None or sharp > best[0]:
            best = (sharp, dark, slope)
    _sharp, dark, slope = best
    out, since, low = [], None, True
    for x, d in enumerate([*dark, 0.0]):
        if d >= STROKE_DARK and low:
            since, low = x, False
        if not low and d < STROKE_DARK and (x + 1 >= len(dark) or d <= GAP_DARK):
            out.append((since, x - 1))
            low = True
    return [(a, b) for a, b in out if b - a + 1 >= 0.12 * space], float(slope)


def _crossed(ink: np.ndarray) -> float:
    """How much of the staff's height an upright line, not quite upright on a
    crooked page, covers in `ink`: the rows with ink within three columns of
    the darkest."""
    x = int(ink.sum(axis=0).argmax())
    return float(ink[:, max(x - 2, 0):x + 3].any(axis=1).mean())


def across(gray: np.ndarray, barline: tuple[float, float], left: float, right: float,
           top: float, bottom: float, boxed: bool = False) -> int | None:
    """How many bars the repeat sign standing across `barline` (its left and
    right side) repeats, one for each of its strokes, where that sign is all
    there is on the staff between the barlines before and after it (`left`,
    `right`); None where there is no such sign.  `boxed`: the detector called
    it one, so strokes that have run together are still two bars' sign."""
    space = (bottom - top) / 4
    if space < 4:
        return None
    y0 = max(int(round(top - 0.1 * space)), 0)
    x0 = max(int(round(left + 0.2 * space)), 0)
    ink = gray[y0:int(round(bottom + 0.1 * space)) + 1,
               x0:int(round(right - 0.2 * space))] < DARK
    if not ink.size:
        return None
    middle = (top + bottom) / 2 - y0
    # The barline itself is there: a thick stroke has been taken for one.
    through = ink[:, max(int(barline[0] - x0) - 2, 0):int(barline[1] - x0) + 3]
    if not through.size or _crossed(through) < THROUGH:
        return None
    # A barline broken by the print is not one long run: what of it is above
    # and below the sign is taken out here.
    a, b = max(int(barline[0] - x0 - 0.2 * space), 0), int(barline[1] - x0 + 0.2 * space) + 1
    ink[:max(int(middle - OUTER * space), 0), a:b] = False
    ink[int(middle + OUTER * space) + 1:, a:b] = False
    ink = _without_dirt(_off_the_lines(ink, middle, space), space)
    ys, xs = np.nonzero(ink)
    if not len(ys) or not HIGH[0] * space <= np.ptp(ys) + 1 <= HIGH[1] * space:
        return None
    middle_of = (ys.min() + ys.max()) / 2
    at = (barline[0] + barline[1]) / 2 - x0
    if abs(middle_of - middle) > MIDDLE * space \
            or abs((xs.min() + xs.max()) / 2 - at) > OFF_BARLINE * space:
        return None
    if boxed and WIDE[0] * space <= np.ptp(xs) + 1 <= TWO_WIDE * space:
        return 2
    strokes, slope = _strokes(ink, middle_of, space)
    if not 2 <= len(strokes) <= MOST:
        return None
    if boxed and len(strokes) == 2 and np.ptp(xs) + 1 <= WIDE[1] * 1.15 * space:
        return 2
    middles = [(a + b) / 2 for a, b in strokes]
    if not all(APART[0] * space <= b - a <= APART[1] * space for a, b in zip(middles, middles[1:])):
        return None
    up = middle_of - ys
    off = xs - up * slope
    edge = BESIDE * space * float(np.hypot(1.0, slope))
    before, after = off < strokes[0][0] - edge, off > strokes[-1][1] + edge
    area = space * space
    if not all(DOT[0] * area <= side.sum() <= DOT[1] * area for side in (before, after)):
        return None
    wrong = (before & (up < -0.3 * space)).sum() + (after & (up > 0.3 * space)).sum()
    if wrong > ELSEWHERE * (before.sum() + after.sum()):
        return None
    return len(strokes)
