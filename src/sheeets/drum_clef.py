"""A percussion clef printed at the end of a bar, found by its shape.

The clef is two thick upright bars as tall as the two middle spaces, close
together; where the clef changes inside a line most are smaller, 1.6 spaces
(0.85 to 0.89 of 1.7 spaces is ink, and 0.9 was asked for: 13 of 47 found).
Measured over the middle 1.4 spaces it finds 45 of 47 in the owner's parts,
drawn and scanned, and nothing else on 302 pages.  The detector was sure of
none of the 18 that are drawn, and boxed 11 of them as a barline.
At a line's head the first engine reads it; printed small before a
barline, where a player goes from the glockenspiel back to the cymbals, it
gave one of two nothing at all and the other 0.48 (2027-01-01).  With the
treble clef before it now set as printed (`frame.clefs_as_printed`), missing
the way back would make a cymbal a pitch.

`mark` says it on the barline's token ("drums"), and `frame` reads it there:
nothing is put among the reading's tokens, which other steps count.
"""

from __future__ import annotations

import numpy as np

from . import witness

INK = 160
REACH = 3.4                 # spaces left of the barline that are looked at
BESIDE = 1.3                # white between the clef and the barline, in spaces, at most
THICK = (0.18, 0.75)        # one of its bars, in spaces
BETWEEN = (0.12, 0.8)       # and the white between them


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    at = np.flatnonzero(mask)
    if not len(at):
        return []
    cut = np.flatnonzero(np.diff(at) > 1)
    return [(int(at[a]), int(at[b]) + 1) for a, b in
            zip(np.concatenate(([0], cut + 1)), np.concatenate((cut, [len(at) - 1])))]


def before(page: np.ndarray, x0: float, x1: float, top: float, space: float) -> bool:
    """Whether a percussion clef stands just left of a barline boxed from `x0`
    to `x1`, or is what was boxed as one, on the staff whose top line is at
    `top`."""
    a, b = int(max(0, x0 - REACH * space)), int(min(page.shape[1], x1 + 0.2 * space))

    def rows(p: float, q: float) -> np.ndarray:
        y0, y1 = int(round(top + p * space)), int(round(top + q * space))
        return page[max(0, y0):max(0, y1), a:b] < INK

    inside, over, under = rows(1.3, 2.7), rows(0.2, 0.8), rows(3.2, 3.8)
    if min(len(inside), len(over), len(under)) < 3:
        return False
    bars = _runs(inside.mean(axis=0) >= 0.9)
    return any(_is_clef(one, two, inside, over, under, space) and a + two[1] >= x0 - BESIDE * space
               for one, two in zip(bars, bars[1:]))


def _is_clef(one: tuple[int, int], two: tuple[int, int], inside: np.ndarray, over: np.ndarray,
             under: np.ndarray, space: float) -> bool:
    (l0, l1), (r0, r1) = one, two
    if not all(THICK[0] * space <= q - p <= THICK[1] * space for p, q in (one, two)) \
            or not BETWEEN[0] * space <= r0 - l1 <= BETWEEN[1] * space \
            or abs((l1 - l0) - (r1 - r0)) > 0.25 * space:
        return False
    # nothing of it goes on over or under the two spaces, and nothing touches it
    for p, q in (one, two):
        if max(over[:, p:q].mean(), under[:, p:q].mean()) > 0.3:
            return False
    white = [inside[:, max(0, l0 - int(0.3 * space)):max(0, l0 - 1)], inside[:, l1 + 1:r0 - 1]]
    lines = 0.35                    # the staff lines themselves
    return all(not w.size or w.mean() <= lines for w in white)


def mark(reading: dict, page: np.ndarray) -> int:
    """Say on each barline's token where a percussion clef stands before it;
    how many were found."""
    barlines = [t for t in (reading.get("tokens") or {}).values()
                if isinstance(t, dict) and "box" in t
                and str(witness._value(t, "cls") or "").startswith("barLine")]
    if not barlines:
        return 0
    tall = float(np.median([t["box"][3] - t["box"][1] for t in barlines]))
    space, found = tall / 4, 0
    if not 8 <= space <= 60:
        return 0
    for token in barlines:
        x0, y0, x1, y1 = token["box"]
        middle = (y0 + y1) / 2
        # the staff by the barlines beside it: one box may be cut, or be the clef
        tops = sorted(t["box"][1] for t in barlines if abs(t["box"][3] - t["box"][1] - tall) <= 0.1 * tall
                      and t["box"][1] - 0.2 * tall <= middle <= t["box"][3] + 0.2 * tall)
        if tops and before(page, x0, x1, tops[len(tops) // 2], space):
            token["drums"] = True
            found += 1
    return found
