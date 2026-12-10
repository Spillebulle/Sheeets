"""The digits of a number printed in a music font, told by their shape.

`tesseract` reads text; the count over a multi-bar rest is printed in the
music font's time-signature digits, and a music font's 7 is not a text 7:
its stem curves and swells, and tesseract (`--psm 7`) called it a 4 on eight
different works of the owner's backup made into pictures, where the reading
from the PDF's drawing had the 7 (`NOTES.md`, "The scan campaign, round s2").
A wrong count written in renumbers every bar after it.

So each digit-sized piece of ink is held against the ten digits of free
music and text fonts (`digit_shapes`, written by `tools/digit_shapes.py`
from Bravura, Leland, Petaluma, Gootville, Leipzig, Emmentaler and four
free text faces): scaled to a small square keeping its proportions,
softened a little, and compared by correlation.  This is a second witness
for what tesseract read, not a reader on its own: it says which digit each
piece looks most like, how much like, and by how much more than the next.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import NamedTuple

import numpy as np

SIZE = 24
SOFTEN = 1.0
# The narrowest a digit's ink is for its height in the fonts known: a 1 0.40
# (Petaluma) to 0.66, every other digit 0.66 or more.
NARROWEST = 0.3
# The widest: 0.94 (Petaluma's 2); 37 printed single digits measured 0.46-0.89.
WIDEST = 1.1


def shape_of(ink: np.ndarray) -> np.ndarray:
    """`ink` (True where dark) cut to its box and scaled to SIZE x SIZE,
    keeping its proportions and centred: a 1 stays narrow."""
    from scipy import ndimage

    ys, xs = np.nonzero(ink)
    if ys.size == 0:
        return np.zeros((SIZE, SIZE))
    a = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(float)
    h, w = a.shape
    k = SIZE / max(h, w)
    nh, nw = max(1, round(h * k)), max(1, round(w * k))
    z = np.clip(ndimage.zoom(a, (nh / h, nw / w), order=1)[:nh, :nw], 0, 1)
    out = np.zeros((SIZE, SIZE))
    y0, x0 = (SIZE - z.shape[0]) // 2, (SIZE - z.shape[1]) // 2
    out[y0:y0 + z.shape[0], x0:x0 + z.shape[1]] = z
    return out


def _vector(shape: np.ndarray) -> np.ndarray:
    from scipy import ndimage

    v = ndimage.gaussian_filter(shape.astype(float), SOFTEN)
    v = v - v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n else v


@lru_cache(maxsize=1)
def _known() -> tuple[np.ndarray, np.ndarray]:
    """(digits, vectors) of every font's digits."""
    from .digit_shapes import SHAPES

    names, vectors = [], []
    for _font, digit, packed in SHAPES:
        bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:SIZE * SIZE]
        names.append(digit)
        vectors.append(_vector(bits.reshape(SIZE, SIZE)).ravel())
    return np.array(names), np.array(vectors)


class Digit(NamedTuple):
    digit: int
    score: float        # correlation with the best font's shape of it, -1 to 1
    margin: float       # by how much it beats the best other digit
    box: tuple[int, int, int, int]      # x, y, w, h in the crop


def classify(ink: np.ndarray) -> tuple[int, float, float]:
    """(digit, score, margin) for one piece of ink."""
    names, vectors = _known()
    scores = vectors @ _vector(shape_of(ink)).ravel()
    best = {}
    for d, s in zip(names.tolist(), scores.tolist()):
        if s > best.get(d, -9.0):
            best[d] = s
    order = sorted(best, key=lambda d: -best[d])
    return order[0], best[order[0]], best[order[0]] - best[order[1]]


def pieces(gray: np.ndarray, threshold: int = 160) -> list[np.ndarray]:
    """The pieces of ink in a crop, left to right, one per digit: specks
    under a twentieth of the largest piece left out, and pieces that share
    most of their columns (a stroke a scan broke) taken as one."""
    from scipy import ndimage

    ink = gray < threshold
    labels, n = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    if not n:
        return []
    boxes = ndimage.find_objects(labels)
    sizes = ndimage.sum(ink, labels, range(1, n + 1))
    keep = sorted((boxes[i][1].start, boxes[i][1].stop, i + 1) for i in range(n)
                  if sizes[i] >= 0.05 * max(sizes))
    groups: list[list] = []
    for x0, x1, label in keep:
        if groups and min(x1, groups[-1][1]) - max(x0, groups[-1][0]) \
                >= 0.5 * min(x1 - x0, groups[-1][1] - groups[-1][0]):
            groups[-1][0] = min(groups[-1][0], x0)
            groups[-1][1] = max(groups[-1][1], x1)
            groups[-1][2].append(label)
        else:
            groups.append([x0, x1, [label]])
    out = []
    for group in groups:
        out.extend(_apart(np.isin(labels, group[2])))
    return out


def _apart(ink: np.ndarray) -> list[np.ndarray]:
    """One piece, or two where it is as wide as two digits joined by a thin
    neck: a scan's grey joins the foot of a 1 to its neighbour's by one
    pixel (a "12" over a rest went unread).  No font's digit is wider than
    WIDEST of its height; the cut is at the thinnest column of the middle
    half, and only where that column holds under a quarter of the height."""
    ys, xs = np.nonzero(ink)
    x0, x1, h = int(xs.min()), int(xs.max()) + 1, int(ys.max() - ys.min() + 1)
    if x1 - x0 <= WIDEST * h:
        return [ink]
    columns = ink[:, x0:x1].sum(axis=0)
    lo, hi = (x1 - x0) // 4, 3 * (x1 - x0) // 4
    cut = lo + int(np.argmin(columns[lo:hi]))
    if columns[cut] > 0.25 * h:
        return [ink]
    # The neck itself goes with neither: from the cut outwards, columns as
    # thin as it are left out of both halves.
    thin = columns <= 0.25 * h
    a = cut
    while a > 0 and thin[a - 1]:
        a -= 1
    b = cut
    while b < len(columns) - 1 and thin[b + 1]:
        b += 1
    left, right = ink.copy(), ink.copy()
    left[:, x0 + a:] = False
    right[:, :x0 + b + 1] = False
    return [p for p in (left, right) if p.any()]


def read(gray: np.ndarray, threshold: int = 160) -> list[Digit]:
    """Each digit-sized piece of ink in `gray`, left to right, as the digit
    it looks most like."""
    out = []
    for ink in pieces(gray, threshold):
        ys, xs = np.nonzero(ink)
        box = (int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1),
               int(ys.max() - ys.min() + 1))
        if box[2] < NARROWEST * box[3]:
            # A bare upright stroke -- a stem, a barline's piece -- matches a
            # sans-serif 1 once scaled; no font's 1 is that narrow.
            out.append(Digit(1, 0.0, 0.0, box))
            continue
        digit, score, margin = classify(ink)
        out.append(Digit(digit, score, margin, box))
    return out
