"""The old signs for a rest of a few bars, counted by what they are.

A rest of two to about eight bars is, in much hand-copied and older engraved
music, not a thick line but the rests themselves side by side: a block as tall
as two spaces is four bars, one that fills a single space two, and a whole
rest hanging from its line one.  Seven is drawn 4 + 2 + 1, five 4 + 1.  So
the signs say how many bars on their own, whatever is made of the number
beside them: a second witness on the same page for the reading that is
otherwise the weakest there is (`rest_counts.count_over`).

Pure over a grey page and where a staff's bar stands on it.  Figures:
`NOTES.md`, "Rests written with the old signs".
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

INK = 160
FULL = 0.85             # of a space's height inked, a block fills it
MOST = 12               # bars; longer is never written so
WIDE = (0.18, 1.05)     # a block's width, in spaces: a hand's whole rest is wider
WHOLE = (0.6, 2.0)      # a whole rest's
DIRT = 0.25             # of the white between two lines: less ink than this is a worn line or a speck
EDGE = 1.2              # spaces from a bar's ends, a line as tall as the staff is a barline
APART = 5.0             # white between two signs of one rest, in spaces, at most


def _runs(mask: np.ndarray, join: int = 0) -> list[tuple[int, int]]:
    at = np.nonzero(mask)[0]
    out: list[list[int]] = []
    for x in at:
        if out and x - out[-1][1] <= join + 1:
            out[-1][1] = int(x)
        else:
            out.append([int(x), int(x)])
    return [(a, b) for a, b in out]


#: What the engine may call the ink beside a rest that the count looks past.
#: Nothing else: on two hands' parts a block or the whole rest after it had
#: been boxed as another sign, and 7 was counted 6 and 3.
BESIDE = ("clef_", "meterSig", "accid_")


def is_barline(box: Sequence[float], top: float, space: float) -> bool:
    """Whether a box the engine calls a barline is as tall as the staff: the
    block for four bars, two spaces tall, was called one on two hands' parts
    of three, and the bar cut in two at it."""
    return box[1] <= top + 0.45 * space and box[3] >= top + 3.55 * space


def count(gray: np.ndarray, left: float, right: float, top: float, space: float,
          known: Sequence[Sequence[float]] = (), least: int = 2) -> tuple[int, tuple] | None:
    """(bars, box) of the rest drawn with the old signs between `left` and
    `right` on the staff whose top line is at `top`; None where there is no
    block, or anything else stands on the staff with them.  `known`: boxes of
    what is there and is no rest (a clef, a signature); not what the engine
    calls a barline and is no taller than two spaces, a block of four.
    `least=1` takes one whole rest alone as well."""
    a, b = int(max(left, 0)), int(min(right, gray.shape[1]))
    if b - a < 1.5 * space:
        return None

    def rows(p: float, q: float) -> np.ndarray:
        y0, y1 = int(round(top + p * space)), int(round(top + q * space))
        return gray[max(0, y0):max(0, y1), a:b] < INK

    # between the lines, clear of them: a hand's line is a sixth of a space thick
    outer, upper, lower, last = (rows(k + 0.2, k + 0.8) for k in range(4))
    if min(part.shape[0] for part in (outer, upper, lower, last)) < 3:
        return None
    free = np.ones(b - a, dtype=bool)
    for box in known:
        free[max(0, int(box[0] - 0.3 * space) - a):max(0, int(box[2] + 0.3 * space) - a + 1)] = False
    some = [part.mean(axis=0) > DIRT for part in (outer, upper, lower, last)]
    for x0, x1 in _runs(np.logical_and.reduce(some), 1):    # the line a system opens with
        if x1 < EDGE * space or x0 > b - a - EDGE * space:
            free[max(0, x0 - 2):x1 + 3] = False
    some = [part & free for part in some]
    if (some[0] | some[3]).sum() > 0.15 * space:
        return None                         # a note's stem, a number, a word
    # down to the next line: a whole rest drawn thick hangs clear of it
    fills = (upper.mean(axis=0) >= FULL) & (rows(1.7, 1.95).mean(axis=0) >= FULL)
    both = fills & (lower.mean(axis=0) >= FULL) & free
    one = fills & ~some[2] & free
    hangs = (rows(1.15, 1.35).mean(axis=0) >= FULL) & ~some[2] & free
    signs: list[tuple[int, int, int]] = []
    taken = np.zeros(b - a, dtype=bool)
    for bars, mask, wide in ((4, both, WIDE), (2, one, WIDE), (1, hangs, WHOLE)):
        for x0, x1 in _runs(mask & ~taken, 1):
            if wide[0] * space <= x1 - x0 + 1 <= wide[1] * space:
                signs.append((x0, x1, bars))
                taken[max(0, x0 - int(0.35 * space)):x1 + int(0.35 * space) + 1] = True
    signs.sort()
    if not any(bars >= least for *_x, bars in signs):
        return None
    if ((some[1] | some[2]) & ~taken).sum() > 0.2 * space:
        return None                         # and something that is none of them
    if any(q[0] - p[1] > APART * space for p, q in zip(signs, signs[1:])):
        return None
    # largest first, as they are always written: 4 4 2 1
    order = [bars for *_x, bars in signs]
    total = sum(order)
    if order != sorted(order, reverse=True) or order.count(2) > 1 or order.count(1) > 1 or total > MOST:
        return None
    return total, (a + signs[0][0], top + space, a + signs[-1][1], top + 3 * space)
