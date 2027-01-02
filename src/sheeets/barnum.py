"""Bar numbers — the one piece of ground truth a part prints about itself.

An engraved part puts a small italic number above the left end of every system
after the first: 9, 27, 41, 51.  It is there for the player, but it is worth
more to a machine than to a person, because it says *exactly* how many bars
have gone before — including the ones hidden inside a multi-measure rest,
which is the number optical recognition is worst at.

Measured on a publisher's timpani part, the engine read 255 written bars where
the printed numbers say the piece is 401 bars long: nearly every multi-measure
rest came back short.  Nothing inside the MusicXML can catch that.  The printed
numbers can, one system at a time, and they can say by how much.

Two things make them readable where a whole page is not.  They sit in a known
place — a small box above the staff's own left end, which is why
`Staff.x0` has to be the staff's real start — and they are digits, so the OCR
question is narrow.  What is *not* narrow is the neighbourhood: a rehearsal
box, a tempo word and a dynamic can share that band.  So the digits are found
as ink first, clustered, and only the leftmost cluster is read.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from .reflow import system_barlines


@dataclass(frozen=True)
class BarNumber:
    """What was read above one system, and where."""

    page_index: int
    system_index: int
    value: int | None
    x: int = 0
    y: int = 0


@dataclass(frozen=True)
class Candidate:
    """One reading of one cluster of digits above a system."""

    value: int
    x: int
    y: int


def _clusters(
    image: np.ndarray, left: int, right: int, top: int, space: float, threshold: int,
    joined: bool = False, under: bool = False,
) -> list[tuple[int, int, int, int]]:
    """Digit-sized ink in the band above a staff, grouped into numbers.
    `joined`: a piece may be two digits touching (a rest's count, whose
    digits' shapes are checked after, `count_digits`).  `under`: the band
    under the staff instead, `top` then being its bottom line -- a count some
    publishers print under the rest, hanging from the bottom line."""
    from scipy import ndimage

    y1 = max(0, int(top - 0.3 * space))
    # Six spaces up, not five: a born-digital part prints its bar numbers in
    # boxes with the digit tops 5.3-5.5 spaces above the staff, and at five
    # every one was cut off (2026-11-11).  The box itself, about 3 spaces
    # tall and 3.3 wide, is still too big to pass for a digit below.
    y0 = max(0, int(top - 6.0 * space))
    if under:
        y0, y1 = int(top + 0.3 * space), min(image.shape[0], int(top + 6.0 * space))
    left = max(0, int(left))
    right = min(image.shape[1], int(right))
    if y1 - y0 < 4 or right - left < 4:
        return []
    band = image[y0:y1, left:right] < threshold
    if under:
        # The staff's bottom line, where the band starts on it (the line's
        # place taken from the bar boxes was 2 px high on a photocopy, and
        # a 3 with the line through it became one piece with the line).
        near = band[:max(1, int(space))]
        near[near.mean(axis=1) >= LINE_ROW] = False
    elif joined:
        near = band[-max(1, int(space)):]       # the top line, the same way
        near[near.mean(axis=1) >= LINE_ROW] = False
    labels, _ = ndimage.label(band, structure=np.ones((3, 3), dtype=int))
    pieces: list[tuple[int, int, int, int]] = []
    found = [one for one in ndimage.find_objects(labels) if one is not None]
    if joined and not under:
        found = _mended(found, band.shape[0], space)
    for ys, xs in found:
        height, width = ys.stop - ys.start, xs.stop - xs.start
        # A digit at this size is between two thirds of a staff space and two
        # and a half, and taller than it is wide.  That rejects the staff line
        # itself, a slur, a hairpin, and the frame of a rehearsal box.
        if not (0.6 * space <= height <= 2.6 * space):
            continue
        if not (0.15 * space <= width <= (3.6 if joined else 2.0) * space):
            continue
        if width > (2.4 if joined else 1.4) * height:
            continue
        pieces.append((int(xs.start), int(ys.start), int(width), int(height)))
    if not pieces:
        return []
    # Digits of one number share a baseline, and they have to be grouped by
    # that *first*.  Grouping left to right and rejecting a neighbour on a
    # different line looks equivalent and is not: on a score page the "102"
    # above the staff has a notehead between its "10" and its "2", a few
    # pixels lower, and walking in x order the notehead ends the group and
    # orphans the 2.  The number then reads 10, which is a plausible bar
    # number and wrong.  Bucket by baseline, then walk each bucket.
    by_height = sorted(pieces, key=lambda piece: piece[1] + piece[3] / 2)
    rows: list[list[tuple[int, int, int, int]]] = [[by_height[0]]]
    for piece in by_height[1:]:
        last = rows[-1][-1]
        # A chain, not a grid: bucketing centres into fixed bands splits a
        # number whose digits happen to straddle a boundary, and two digits of
        # the same number can sit a pixel or two apart vertically.
        if (piece[1] + piece[3] / 2) - (last[1] + last[3] / 2) <= 0.5 * space:
            rows[-1].append(piece)
        else:
            rows.append([piece])
    groups: list[list[tuple[int, int, int, int]]] = []
    for row in rows:
        row = sorted(row)
        run = [row[0]]
        for piece in row[1:]:
            last = run[-1]
            if piece[0] - (last[0] + last[2]) <= 0.9 * space:
                run.append(piece)
            else:
                groups.append(run)
                run = [piece]
        groups.append(run)
    out = []
    for group in groups:
        gx0 = min(p[0] for p in group)
        gy0 = min(p[1] for p in group)
        gx1 = max(p[0] + p[2] for p in group)
        gy1 = max(p[1] + p[3] for p in group)
        # One number sits on one line.  A cluster three staff spaces tall has
        # swept up something above or below it — a dynamic, the tail of a
        # slur — and reads as a run-together number ("3231" for 323).
        if gy1 - gy0 > 2.8 * space:
            continue
        if gx1 - gx0 > 6.0 * space:
            continue
        top_y = y0 + gy0
        if under and gy0 <= space:
            out.append(_hanging(image, (left + gx0, y0 + gy0, gx1 - gx0, gy1 - gy0),
                                top, space, threshold))
            continue
        if joined and not under and y0 + gy1 >= y1 - 1:
            out.append(_standing(image, (left + gx0, top_y, gx1 - gx0, gy1 - gy0),
                                 top, space, threshold))
            continue
        out.append((left + gx0, top_y, gx1 - gx0, y0 + gy1 - top_y))
    return out


def _hanging(image: np.ndarray, box: tuple[int, int, int, int], line: float, space: float,
             threshold: int) -> tuple[int, int, int, int]:
    """The whole of digits that hang from the staff's bottom line (`line`),
    of which the band under the staff holds the part in `box`: their top was
    cut where the band starts, and a 7's top stroke with it (left a narrow
    stem, too narrow and too tall for a digit) or a 2's (too wide for one).
    The ink round the box, up to a space over the line, is taken as far as
    it is joined to the box's own, with the staff line's rows left out
    where nothing goes on through them."""
    from scipy import ndimage

    x, y, w, h = box
    x0, x1 = max(0, int(x - space)), min(image.shape[1], int(x + w + space))
    y0 = max(0, int(line - space))
    ink = image[y0: y + h, x0: x1] < threshold
    wide = image[y0: y + h, max(0, int(x - 3 * space)): int(x + w + 3 * space)] < threshold
    rows = wide.mean(axis=1) >= LINE_ROW
    for row in np.nonzero(rows)[0]:
        lo, hi = row, row
        while lo - 1 >= 0 and wide[lo - 1].mean() >= LINE_EDGE:
            lo -= 1
        while hi + 1 < len(wide) and wide[hi + 1].mean() >= LINE_EDGE:
            hi += 1
        above = ink[lo - 1] if lo >= 1 else np.zeros(ink.shape[1], bool)
        below = ink[hi + 1] if hi + 1 < len(ink) else np.zeros(ink.shape[1], bool)
        # The line's last row over a digit's ink is the digit's top, where
        # the digit touches the line: a 6 lost it and read as a 0.
        ink[lo:hi] &= above & below
        ink[hi] &= below
    labels, _ = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    mine = set(np.unique(labels[y - y0: y + h - y0, x - x0: x + w - x0])) - {0}
    if not mine:
        return box
    ys, xs = np.nonzero(np.isin(labels, list(mine)))
    whole = (x0 + int(xs.min()), y0 + int(ys.min()), int(xs.max() - xs.min() + 1),
             int(ys.max() - ys.min() + 1))
    # joined to more than a number is (a stem, a slur): the band's part stands
    if whole[3] > 3.2 * space or whole[2] > 6.0 * space:
        return box
    return whole


def _line_rows(image: np.ndarray, x: int, w: int, y0: int, y1: int) -> tuple[int, int] | None:
    """(first, last) row of the staff line between rows `y0` and `y1`, looked
    for across three times the width of the digits at `x`, `w`: a 7's or a
    5's own stroke can fill theirs.  With its ragged edges (LINE_EDGE)."""
    wide = (image[:, max(0, x - w): x + 2 * w] < THRESHOLD_FOR_EDGES)
    y0, y1 = max(0, int(y0)), min(image.shape[0], int(y1))
    if y1 <= y0 or not wide.shape[1]:
        return None
    rows = np.nonzero(wide[y0:y1].mean(axis=1) >= LINE_ROW)[0]
    if not rows.size:
        return None
    first = last = y0 + int(rows[0])
    while first - 1 >= y0 and wide[first - 1].mean() >= LINE_EDGE:
        first -= 1
    while last + 1 < image.shape[0] and wide[last + 1].mean() >= LINE_EDGE:
        last += 1
    return first, last


def _mended(found: list, end: int, space: float) -> list:
    """The pieces of ink in a band over the staff, with one that runs into
    the staff (the band ends at row `end`) and is cut off from the ink
    straight over it made one with it: a 5 whose thin stroke the print has
    lost is a flag over a bowl, neither tall enough for a digit."""
    out = list(found)
    for low in found:
        ys, xs = low
        if ys.stop < end - 1 or not 0.25 * space <= ys.stop - ys.start < 1.2 * space \
                or xs.stop - xs.start > 1.8 * space:
            continue
        over = [one for one in out if one is not low
                and -0.1 * space <= ys.start - one[0].stop <= 0.3 * space
                and one[0].stop - one[0].start < 1.2 * space
                and min(xs.stop, one[1].stop) - max(xs.start, one[1].start)
                >= 0.6 * min(xs.stop - xs.start, one[1].stop - one[1].start)
                and one[1].stop - one[1].start >= 0.4 * space]
        if len(over) != 1 or low not in out:
            continue
        top = over[0]
        out.remove(low)
        out[out.index(top)] = (slice(top[0].start, ys.stop),
                               slice(min(xs.start, top[1].start), max(xs.stop, top[1].stop)))
    return out


def _standing(image: np.ndarray, box: tuple[int, int, int, int], line: float, space: float,
              threshold: int) -> tuple[int, int, int, int]:
    """The whole of digits the staff's top line (`line`) goes through: a
    count a publisher prints low, its foot nearly on the second line (eight
    files of the owner's, 25 of 27 unread counts, 2026-12-31).  The band over
    the staff holds only its upper part, `box`.  Nothing else is printed in
    the white under the top line over a rest, so what stands there in the
    digits' columns is theirs; digits that end at the line keep `box`."""
    from scipy import ndimage

    x, y, w, h = box
    found = _line_rows(image, x, w, line - 0.4 * space, line + 0.4 * space)
    if found is None:
        # No line there: over a one-line staff the digits stand on the thick
        # bar itself, a space lower than over five lines.
        below = y + h
        second = _line_rows(image, x, w, below, line + 1.6 * space)
        if second is None:
            return box
        end = second[0]
    else:
        below = found[1] + 1
        second = _line_rows(image, x, w, below + 0.4 * space, line + 1.4 * space)
        end = second[0] if second else int(line + 1.1 * space)
    if end <= below:
        return box
    x0, x1 = max(0, int(x - 0.5 * space)), min(image.shape[1], int(x + w + 0.5 * space))
    ink = image[below:end, x0:x1] < threshold
    labels, _ = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    mine = set(np.unique(labels[:max(1, int(0.2 * space)), x - x0: x + w - x0])) - {0}
    if not mine:
        return box
    ys, xs = np.nonzero(np.isin(labels, list(mine)))
    if ys.max() + 1 < 0.15 * space:
        return box              # the line's own ragged edge
    left, right = min(x, x0 + int(xs.min())), max(x + w, x0 + int(xs.max()) + 1)
    return left, y, right - left, below + int(ys.max()) + 1 - y


def _standing_crop(image: np.ndarray, box: tuple[int, int, int, int], pad: int) -> np.ndarray | None:
    """A count the staff's top line goes through, as `_count_crop` gives one
    clear of it: the line taken out except where the digits' own strokes
    cross it, and nothing under the digits' foot kept.  None where no line
    goes through the lower part of `box`."""
    from scipy import ndimage

    x, y, w, h = box
    found = _line_rows(image, x, w, y + h // 3, y + h)
    if found is None or found[1] >= y + h - 1:
        return None
    first, last = found
    top, left = max(0, y - pad), max(0, x - pad)
    crop = image[top: y + h + pad, left: x + w + pad].copy()
    if crop.size == 0:
        return None
    crop[y + h - top:] = 255
    ink = crop < THRESHOLD_FOR_EDGES
    over, under = ink[first - top - 1], ink[last - top + 1]

    def crossed(reach: int) -> np.ndarray:
        """The crop with the line kept only where ink stands over it and
        under it, each within `reach` columns."""
        near = np.ones(2 * reach + 1, dtype=bool)
        keep = ndimage.binary_dilation(over, near) & ndimage.binary_dilation(under, near)
        out = crop.copy()
        out[first - top: last - top + 1, ~keep] = 255
        return out

    def pieces(picture: np.ndarray) -> int:
        return ndimage.label(picture < THRESHOLD_FOR_EDGES, structure=np.ones((3, 3), dtype=int))[1]

    # A stroke crosses the line straight, or leans as it does, and a bowl's
    # foot closes across it: as little of the line as leaves the digits whole.
    tries = [crossed(reach) for reach in range(2 * (last - first + 1) + 1)]
    whole = pieces(tries[-1])
    best = next(t for t in tries if pieces(t) <= whole)
    # A thin stroke the print has lost (`_mended`) is drawn again: ink over
    # ink, a tenth of the digits' height apart.
    gap = max(1, int(round(0.1 * h)))
    joined = ndimage.binary_closing(np.pad(best < THRESHOLD_FOR_EDGES, gap),
                                    np.ones((gap + 1, 1), dtype=bool))[gap:-gap, gap:-gap]
    if pieces(np.where(joined, 0, 255)) < pieces(best):
        best = np.where(joined, np.minimum(best, THRESHOLD_FOR_EDGES // 2), best).astype(best.dtype)
    return _only_what_is_inside(best, THRESHOLD_FOR_EDGES)


# Which of tesseract's page-segmentation modes to ask, per kind of number.
# These were measured, not guessed, against a page whose numbers were read off
# by eye first — and they do not agree, which is why there are two settings
# rather than one:
#
#   bar numbers (small light italic, above the staff's left end)
#       psm 8 and psm 13 got 18 of 19; psm 7 got 14 to 17 depending on scale.
#   multi-measure rest counts (large bold italic, over the thick bar)
#       psm 7 got 16 of 16 at every scale tried; 8 and 13 got 11 to 14, and
#       agreed with *each other* on the wrong answer, so a majority vote across
#       all three is worse than psm 7 alone.
#
# Scale matters as much as the mode.  At about 70 px tall the bold italic 7 of
# this engraving came back as 4, 2 and 5 on different pages; at 150 px the same
# crops read 7 every time.  Two scales are tried and the answers voted.
NUMBER_MODES = ("8", "13")
COUNT_MODES = ("7",)
# Enlarge to about this tall, and again half as much again.  The number that
# matters is the height on screen, not the multiplier: a score's bar number is
# eighteen pixels tall and a part's rest count is thirty-six, so a fixed
# multiplier reads one of them well and the other badly.
TARGET_HEIGHTS = (150, 230)


THRESHOLD_FOR_EDGES = 160


def _only_what_is_inside(crop: np.ndarray, threshold: int) -> np.ndarray:
    """The crop with every piece of ink that touches its edge made white.

    A crop is the digits and a margin round them, so ink that runs off the
    edge belongs to something else: the side of the box a born-digital part
    draws round its bar numbers was read as a leading 1, 25 coming back as
    125 (2026-11-11), and a staff line or stem in the margin is the same.
    """
    from scipy import ndimage

    labels, _ = ndimage.label(crop < threshold, structure=np.ones((3, 3), dtype=int))
    edge = set(np.unique(np.concatenate(
        [labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    if not edge:
        return crop
    out = crop.copy()
    out[np.isin(labels, list(edge))] = 255
    return out


def _ocr_digits(
    image: np.ndarray, box: tuple[int, int, int, int], pad: int,
    modes: tuple[str, ...] = NUMBER_MODES,
) -> str:
    if not shutil.which("tesseract"):
        return ""
    x, y, w, h = box
    inside = image[max(0, y - pad) : y + h + pad, max(0, x - pad) : x + w + pad]
    if inside.size == 0:
        return ""
    inside = _only_what_is_inside(inside, THRESHOLD_FOR_EDGES)
    return _digits_in(inside.tobytes(), inside.shape, modes)


# A row of the crop this much ink across is a staff line, not a digit's stroke.
LINE_ROW = 0.8
# A row beside such a line this much ink across is still the line.
LINE_EDGE = 0.5


def _count_crop(image: np.ndarray, box: tuple[int, int, int, int], pad: int,
                lines: bool = False, under: bool = False) -> np.ndarray:
    """A count's digits and the margin round them, with the ink that runs off
    the crop's edge made white (`_only_what_is_inside`).  `lines`: first make
    white the rows a staff line crosses the whole crop on below the digits,
    where the digits stand on the line and do not go through it: a hand's
    digit standing on the staff's top line went white with the line, and the
    shapes saw nothing.  Digits the line goes through are cut by the crop's
    foot, and what is left of them is no digit (a 13 through the line read
    as 12 once the line was gone)."""
    x, y, w, h = box
    top, left = max(0, y - pad), max(0, x - pad)
    if under:
        return _hanging_crop(image, box, pad)
    across = _standing_crop(image, box, pad)
    if across is not None:
        return across
    inside = image[top: y + h + pad, left: x + w + pad]
    if inside.size == 0:
        return inside
    plain = _only_what_is_inside(inside, THRESHOLD_FOR_EDGES)
    if not lines:
        return plain
    # The box can stop short of the digits' foot (the band they are found in
    # ends above the staff), so the line is looked for a little further down.
    deeper = image[top: y + h + pad + h // 2, left: x + w + pad] < THRESHOLD_FOR_EDGES
    rows = np.nonzero(deeper.mean(axis=1) >= LINE_ROW)[0]
    rows = rows[rows >= y - top + h // 2]
    if not rows.size:
        return plain
    first = last = int(rows[0])
    while last + 1 < deeper.shape[0] and deeper[last + 1].mean() >= LINE_ROW:
        last += 1
    while top + last + 1 < image.shape[0] \
            and (image[top + last + 1, left: x + w + pad] < THRESHOLD_FOR_EDGES).mean() >= LINE_ROW:
        last += 1
    below = top + last + 1
    if (image[below: below + max(2, h // 4), x: x + w] < THRESHOLD_FOR_EDGES).any():
        return plain            # the line goes through the digits
    above = image[top: below, left: x + w + pad].copy()
    above[first:] = 255         # the line, and the crop ends with it
    return _only_what_is_inside(above, THRESHOLD_FOR_EDGES)


def _hanging_crop(image: np.ndarray, box: tuple[int, int, int, int], pad: int) -> np.ndarray:
    """A count under the staff, as `_count_crop` gives one over it with
    `lines`.  One publisher hangs the digits from the bottom line, touching
    it or with their top inside the staff and the line through them (two
    of the owner's parts, 2026-12-19); `_clusters` with `under` then
    reaches the box up as far as the ink goes on in the digits' columns.
    With the line, the digits run off the crop's edge and
    `_only_what_is_inside` makes them white, so a staff line across the
    box's upper half is made white, except where a stroke goes on through
    it from above to below; and nothing over the box's top is kept."""
    x, y, w, h = box
    start, left = max(0, y - pad), max(0, x - pad)
    crop = image[start: y + h + pad, left: x + w + pad].copy()
    if crop.size == 0:
        return crop
    crop[:y - start] = 255
    # A line is looked for across three times the digits' width: a 7's or a
    # 5's top stroke can fill the crop's width, and taken for the line it is
    # made white (a 7 left as a 1).
    strip = image[y: y + h // 2 + 1, max(0, x - w - pad): x + 2 * w + pad] < THRESHOLD_FOR_EDGES
    rows = np.nonzero(strip.mean(axis=1) >= LINE_ROW)[0]
    if rows.size:
        first, last = y + int(rows[0]), y + int(rows[-1])
        # and its ragged edges, half across (a photocopy's line is three
        # rows solid and a fourth half there)
        wide = image[:, max(0, x - w - pad): x + 2 * w + pad] < THRESHOLD_FOR_EDGES
        while first - 1 >= y and wide[first - 1].mean() >= LINE_EDGE:
            first -= 1
        while last + 1 < image.shape[0] and wide[last + 1].mean() >= LINE_EDGE:
            last += 1
        ink = crop < THRESHOLD_FOR_EDGES
        above, below = first - 1 - start, last + 1 - start
        none = np.zeros(crop.shape[1], bool)
        through = (ink[above] if 0 <= above < crop.shape[0] else none) \
            & (ink[below] if 0 <= below < crop.shape[0] else none)
        touching = ink[below] if 0 <= below < crop.shape[0] else none
        for row in range(max(0, first - start), min(crop.shape[0], last + 1 - start)):
            # the line's last row stays over the digits' ink: their top
            crop[row, ~(through | touching if row == last - start else through)] = 255
    return _only_what_is_inside(crop, THRESHOLD_FOR_EDGES)


def _ocr_count(image: np.ndarray, box: tuple[int, int, int, int], pad: int,
               under: bool = False) -> tuple[str, bool]:
    """tesseract's reading of a rest's count, as `_ocr_digits` gives it with
    `COUNT_MODES`, and whether tesseract is sure of it: the same digits at
    every enlargement, each with confidence at least TESS_SURE."""
    if not shutil.which("tesseract"):
        return "", False
    inside = _count_crop(image, box, pad, under=under)
    if inside.size and not (inside < THRESHOLD_FOR_EDGES).any():
        inside = _count_crop(image, box, pad, lines=True, under=under)      # it stood on a line
    if inside.size == 0:
        return "", False
    answers = _count_answers(inside.tobytes(), inside.shape)
    texts = [t for t, _ in answers if t]
    if not texts:
        return "", False
    # Where the enlargements differ, the surer one: a clear 5 came back as 0
    # at 50 and 5 at 86, and the first was taken (2026-12-31).  `count_digits`
    # still wants the digits' shape to say the same.
    text = max(set(texts), key=lambda a: (
        texts.count(a), max(c for t, c in answers if t == a), -texts.index(a)))
    sure = len(answers) >= 2 and all(t == text and c >= TESS_SURE for t, c in answers)
    return text, sure


@lru_cache(maxsize=4096)
def _count_answers(pixels: bytes, shape: tuple[int, int]) -> tuple[tuple[str, float], ...]:
    """(digits, least confidence of its words) for each enlargement of one
    count's crop, nearest the first target height first, read as
    `_digits_in` reads them with `COUNT_MODES`."""
    from PIL import Image

    inside = np.frombuffer(pixels, dtype=np.uint8).reshape(shape)
    scales: list[int] = []
    for want in TARGET_HEIGHTS:
        scale = max(2, int(round(want / max(1, inside.shape[0]))))
        if scale not in scales:
            scales.append(scale)

    def ask(path: Path, mode: str) -> tuple[str, float]:
        result = subprocess.run(
            ["tesseract", str(path), "stdout", "--psm", mode,
             "-c", "tessedit_char_whitelist=0123456789", "-c", "tessedit_create_tsv=1"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            return "", -1.0
        words = []
        for line in result.stdout.splitlines()[1:]:
            cells = line.split("\t")
            if len(cells) >= 12 and cells[11].strip():
                try:
                    words.append((cells[11].strip(), float(cells[10])))
                except ValueError:
                    continue
        text = "".join(c for word, _ in words for c in word if c.isdigit())
        return text, min((conf for _, conf in words), default=-1.0)

    asked: list[tuple[Path, str]] = []
    with tempfile.TemporaryDirectory(prefix="sheeets-barnum-") as tmp:
        for scale in scales:
            picture = Image.fromarray(inside)
            picture = picture.resize(
                (picture.width * scale, picture.height * scale), Image.LANCZOS
            )
            path = Path(tmp) / f"n{scale}.png"
            canvas = Image.new("L", (picture.width + 60, picture.height + 60), 255)
            canvas.paste(picture, (30, 30))
            canvas.save(path)
            asked += [(path, mode) for mode in COUNT_MODES]
        with ThreadPoolExecutor(max_workers=len(asked)) as pool:
            return tuple(pool.map(lambda one: ask(*one), asked))


# A count's digits are taken where tesseract and their shapes say the same,
# every digit at least AGREE like a font's; or from the shapes alone where
# tesseract said something else and every digit is at least ALONE like a
# font's and MARGIN more like it than like any other digit.  Measured on the
# owner's backup made into pictures (`NOTES.md`, "The scan campaign, round
# s2"): real digits come to 0.85-0.99, words and signs read as digits to
# 0.2-0.89 with at least one piece under 0.8.
AGREE = 0.8
ALONE = 0.88
MARGIN = 0.08
# tesseract is sure of a count where it reads the same digits at both
# enlargements (`TARGET_HEIGHTS`), each time with at least this confidence.
# Measured on the owner's real scans (`NOTES.md`, "The scan campaign, round
# s7"): of 19 counts tesseract read right and the shapes could not vouch
# for, 17 were read alike at 51-96.  Words and signs read alike come to
# anything from 0 to 88, so the confidence alone does not tell them apart:
# of the 14 of 134 over this, 10 had more digits than pieces of ink, 2 were
# a 0 and 2 had ink beside them, and none was taken.  On the drawn pictures
# two letter o's came through as 0 and 00, so a leading 0 is refused too.
TESS_SURE = 50.0


class ByOne(str):
    """A count only tesseract vouches for: the shapes are of no font known here.

    It is right for most such figures, and it reads a copyist's 3 as a 5 and is
    sure of it (two of a part's three rests of 3 that were read at all,
    2027-01-01), so a length written from one is asked about."""


class CountByOne(int):
    """A rest's count only one of the number readers vouches for (`ByOne`)."""


def seen_whole(image: np.ndarray, box, top: float, space: float, said):
    """What is read over a long rest, held against the reader of the whole
    window there (`count_net`); `said` is a count, None or NOTHING.

    The two know different things: tesseract and the shapes read print, and the
    network was taught on hundreds of typefaces, so a number both give is two
    readers' whichever way the first came to it.  Where they differ the network's is
    taken and asked about (it was right in all eight on real paper),
    and so is a number only it reads, but only over a thick line: over one bar of rest
    a bar number may stand.  A number in the window's corner can be half of one
    ("6" of 16), so it has to be read alike from half a space to either side."""
    from . import count_net

    centre = (box[0] + box[2]) / 2
    number, sure = count_net.read(count_net.window(image, centre, top, space))
    if isinstance(said, int) and said == number and sure >= count_net.LIKE:
        return number
    if number is None or sure < count_net.SURE:
        return said
    if not isinstance(said, int) and not _thick_at(image, box, top, space):
        return said
    for off in (-0.5, 0.5):
        if count_net.read(count_net.window(image, centre + off * space, top, space))[0] != number:
            return said
    return CountByOne(number)


def _thick_at(image: np.ndarray, box, top: float, space: float) -> bool:
    """Whether the thick bar of a long rest stands where the sign in `box` is."""
    from types import SimpleNamespace

    left = max(0, int(box[0] - 2 * space))
    piece = image[:, left:int(box[2] + 2 * space)]
    return any(a + left < box[2] and b + left > box[0] for off in (0.0, -0.2, 0.2)
               for a, b in thick_bars(piece, SimpleNamespace(
                   lines=[top + (k + off) * space for k in range(5)], space=space)))


def count_digits(image: np.ndarray, box: tuple[int, int, int, int], pad: int,
                 under: bool = False) -> str | None:
    """The digits of the count over a multi-bar rest; "" where nothing is
    read as digits or the ink is not digit-shaped (a word), None where
    digit-shaped ink cannot be vouched for (the caller looks no further: the
    next piece of ink is not the count).

    tesseract reads text, and a music font's 7 is not a text 7: on the
    owner's parts made into pictures it read the 7 as 4 on eight works, and
    a wrong count written in renumbers every bar after it.  So what it reads
    is held against the shape of each piece of ink (`digits`), and a count
    is given where the two agree, or, where tesseract said another thing,
    where the shapes alone are beyond doubt.

    The shapes know the fonts they were made from and no hand: a copyist's
    pen 2 is a "1" at 0.6 like a font's.  So where tesseract is sure of its
    reading (`_ocr_count`), one piece of ink stands for each digit it read,
    and no piece is like a font's digit (AGREE) other than the one tesseract
    read there, its reading stands: the shapes overrule tesseract only where
    they say another digit, not where they say nothing.

    `under`: the count is printed under the staff (`_hanging_crop`), and a
    frame round it is looked for under it, away from the staff."""
    from . import digits

    text, sure = _ocr_count(image, box, pad, under)
    inside = _count_crop(image, box, pad, lines=True, under=under)
    if inside.size == 0:
        return ""
    seen = digits.read(inside, THRESHOLD_FOR_EDGES)
    shape = "".join(str(d.digit) for d in seen)
    digit_like = bool(seen) and all(d.score >= AGREE for d in seen)
    if digit_like and _framed(image, box, 2 * pad, under):
        return None
    if seen and _one_number(seen):
        if text == shape and digit_like:
            return text
        if all(d.score >= ALONE and d.margin >= MARGIN for d in seen):
            return shape
        # No count starts with 0; a letter o does (raster-clean: "Poco" read
        # as 00 and "tempo" as 0, sure, one piece each, nothing beside).
        if sure and len(seen) == len(text) and not text.startswith("0") \
                and not any(d.score >= AGREE and str(d.digit) != c for d, c in zip(seen, text)):
            if _framed(image, box, 2 * pad, under):
                return None
            if _alone(image, box):
                return ByOne(text)
    # Digits that cannot be vouched for stop the search; a word tesseract
    # made digits of does not (a count printed under "poco piu" was found
    # only past the words).
    return None if text and digit_like else ""


def _framed(image: np.ndarray, box: tuple[int, int, int, int], reach: int,
            under: bool = False) -> bool:
    """Whether ink stands close left of, right of and above the number: a
    frame round it.  A number in a frame or an oval is a mark (a bar number,
    a rehearsal number), not a rest's count: one in an oval over a rest of 4
    was written as a rest of 140.  `under`: below it instead of above, the
    side away from the staff (above a count under the staff is the staff)."""
    x, y, w, h = box
    ink = image < THRESHOLD_FOR_EDGES
    # a staff line through the number is no side of a frame
    rows = np.arange(y, min(y + h, image.shape[0]))
    rows = rows[ink[rows, max(0, x - w - reach): x + 2 * w + reach].mean(axis=1) < LINE_EDGE]
    left = ink[rows, max(0, x - reach):max(0, x - 1)]
    right = ink[rows, x + w + 1:x + w + reach]
    above = ink[y + h + 1:y + h + reach, x:x + w] if under \
        else ink[max(0, y - reach):max(0, y - 1), x:x + w]
    return all(part.size and part.any() for part in (left, right, above)) \
        or _in_a_box(ink, box)


def _in_a_box(ink: np.ndarray, box: tuple[int, int, int, int]) -> bool:
    """Whether a drawn rectangle stands round the number, up to a number's
    height off it: an upright each side as tall as the number, and a level
    line over it and under it.  A publisher's boxed rehearsal number has a
    whole space of white round it, more than `_framed` looks through for any
    ink at all, and 55 in such a box was written as a rest of 55 bars
    (2026-12-31).  Unbroken strokes only, so it may look further."""
    x, y, w, h = box
    x0, y0 = max(0, x - h), max(0, y - h)
    near = ink[y0:y + 2 * h, x0:x + w + h]
    if near.size == 0:
        return False
    tall = near[y - y0:y - y0 + h].mean(axis=0) >= 0.95
    wide = near[:, x - x0:x - x0 + w].mean(axis=1) >= 0.95
    return bool(tall[:x - x0].any() and tall[x - x0 + w:].any()
                and wide[:y - y0].any() and wide[y - y0 + h:].any())


# How far either side of a count no other ink may stand, for its height.
BESIDE = 0.5


def _alone(image: np.ndarray, box: tuple[int, int, int, int]) -> bool:
    """Whether no ink stands within BESIDE of the number's height either
    side of it, level with it: a letter of a word does not stand alone (the
    last "e" of "Andante" read as a 6 that tesseract was sure of)."""
    from scipy import ndimage

    x, y, w, h = box
    reach = max(1, int(round(BESIDE * h)))
    x0, y0 = max(0, x - reach), max(0, y - reach)
    labels, _ = ndimage.label(image[y0:y + h + reach, x0:x + w + reach] < THRESHOLD_FOR_EDGES,
                              structure=np.ones((3, 3), dtype=int))
    bx, by = x - x0, y - y0
    mine = set(np.unique(labels[by:by + h, bx:bx + w])) - {0}
    # Ink joined to the number's own is the number: the box can be cut short
    # of a digit's tail, which then stands beside it.
    beside = np.concatenate([labels[by:by + h, :bx].ravel(), labels[by:by + h, bx + w:].ravel()])
    return not (set(np.unique(beside)) - {0} - mine)


def _one_number(seen) -> bool:
    """Whether the pieces stand as the digits of one number do: as tall as
    one another and level.  A stem, a hairpin's end or a bar number's digit
    beside the count is not (9 read as 19, 2 as 12, 4 as 140)."""
    tall = max(d.box[3] for d in seen)
    top = min(d.box[1] for d in seen)
    return all(d.box[3] >= 0.8 * tall and d.box[1] - top <= 0.2 * tall for d in seen)


@lru_cache(maxsize=4096)
def _digits_in(pixels: bytes, shape: tuple[int, int], modes: tuple[str, ...]) -> str:
    """The digits in one crop, as tesseract reads them.  Kept by what is in
    the crop: a page is read twice, and its numbers are the same both times
    (about 500 starts of tesseract on an eight-page part)."""
    from PIL import Image

    inside = np.frombuffer(pixels, dtype=np.uint8).reshape(shape)
    scales: list[int] = []
    for want in TARGET_HEIGHTS:            # nearest the first target first
        scale = max(2, int(round(want / max(1, inside.shape[0]))))
        if scale not in scales:
            scales.append(scale)
    asked: list[tuple[Path, str]] = []

    def ask(one: tuple[Path, str]) -> str:
        result = subprocess.run(
            ["tesseract", str(one[0]), "stdout", "--psm", one[1],
             "-c", "tessedit_char_whitelist=0123456789"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return "".join(c for c in result.stdout if c.isdigit()) if result.returncode == 0 else ""

    with tempfile.TemporaryDirectory(prefix="sheeets-barnum-") as tmp:
        for scale in scales:
            picture = Image.fromarray(inside)
            picture = picture.resize(
                (picture.width * scale, picture.height * scale), Image.LANCZOS
            )
            path = Path(tmp) / f"n{scale}.png"
            canvas = Image.new("L", (picture.width + 60, picture.height + 60), 255)
            canvas.paste(picture, (30, 30))
            canvas.save(path)
            asked += [(path, mode) for mode in modes]
        with ThreadPoolExecutor(max_workers=len(asked)) as pool:
            answers = list(pool.map(ask, asked))         # in the order asked
    answers = [a for a in answers if a]
    if not answers:
        return ""
    # Most often given, and on a tie the one from the first setting tried,
    # which is the enlargement nearest the size tesseract reads best.  Tying
    # on length instead prefers the *shorter* answer, and the common failure
    # is a digit dropped: "363" against "36" went the wrong way every time.
    return max(set(answers), key=lambda a: (answers.count(a), -answers.index(a)))


def read_candidates(
    image: np.ndarray, x0: int, top: int, space: float, threshold: int = 160,
) -> list[Candidate]:
    """Every digit cluster above one system, read.  Order: left to right."""
    out: list[Candidate] = []
    pad = max(1, int(round(0.4 * space)))
    window = (int(x0 - 7.0 * space), int(x0 + 12.0 * space))
    for box in _clusters(image, window[0], window[1], top, space, threshold):
        text = _ocr_digits(image, box, pad)
        if text and text.isdigit() and len(text) <= 4:
            out.append(Candidate(int(text), box[0], box[1]))
    return out


def read_page(detected, page_index: int, threshold: int = 160) -> list[list[Candidate]]:
    """Per system on this page, what numbers could be printed above it."""
    out: list[list[Candidate]] = []
    for system in detected.systems:
        if not system.staves:
            out.append([])
            continue
        staff = system.staves[0]
        out.append(read_candidates(detected.image, staff.x0, int(staff.top),
                                   staff.space, threshold))
    return out


def choose(
    per_system: list[tuple[int, int, list[Candidate]]],
    starts_the_piece: bool = False,
) -> tuple[list[BarNumber], list[str]]:
    """One number per system, chosen so the whole page-set ascends.

    Each system offers several digit clusters — the number itself, but often
    also a dynamic misread as a figure, or the neighbouring system's ink caught
    at the edge of the window.  Read one system at a time there is no way to
    tell them apart; read as a sequence there is, because bar numbers ascend
    and nothing else in the band does.

    So this is the rehearsal letters' problem again in another costume, and it
    gets the same answer: take the longest strictly ascending selection over
    the systems in playing order, at most one per system, and drop everything
    that is not on it.  A system with no plausible number simply has none —
    that is the honest answer, and the caller can still use its neighbours.
    """
    items: list[tuple[int, Candidate]] = []
    for slot, (_page, _system, candidates) in enumerate(per_system):
        for candidate in candidates:
            # The first system of a piece is bar 1 and is not numbered, so
            # anything else read over it is a tempo mark or a bracket: "(" of
            # "Andante (c. = 62)" read 11 and pushed the true 6 off the run.
            if starts_the_piece and slot == 0 and candidate.value != 1:
                continue
            if candidate.value >= 1:
                items.append((slot, candidate))
    if not items:
        return [], []

    best = [1] * len(items)
    previous = [-1] * len(items)
    for i, (slot_i, cand_i) in enumerate(items):
        for j, (slot_j, cand_j) in enumerate(items[:i]):
            if slot_j >= slot_i or cand_j.value >= cand_i.value:
                continue
            # A system holds at least one bar, so the number cannot climb
            # slower than one per system, and a part that jumps hundreds of
            # bars in one system is a misread rather than a very long rest.
            gap = cand_i.value - cand_j.value
            systems = slot_i - slot_j
            if gap < systems or gap > 120 * systems:
                continue
            if best[j] + 1 > best[i]:
                best[i] = best[j] + 1
                previous[i] = j
    end = max(range(len(items)), key=lambda i: best[i])
    chain: list[int] = []
    while end != -1:
        chain.append(end)
        end = previous[end]
    chain.reverse()

    chosen: list[BarNumber] = []
    for i in chain:
        slot, candidate = items[i]
        page, system, _ = per_system[slot]
        chosen.append(BarNumber(page, system, candidate.value, candidate.x, candidate.y))
    notes: list[str] = []
    on_chain = {items[i][0] for i in chain}
    for slot, (page, system, candidates) in enumerate(per_system):
        if candidates and slot not in on_chain:
            notes.append(
                f"page {page + 1} system {system + 1}: read "
                + ", ".join(str(c.value) for c in candidates)
                + " above the staff; none of it fits the run of bar numbers"
            )
    return chosen, notes


def with_first_bar(
    chosen: list[BarNumber], first_page: int, first_system: int,
) -> list[BarNumber]:
    """Put bar 1 in front when the first system printed no number.

    Engravers do not number the first bar of a piece; the first printed number
    is above the second system.  Bar 1 is not a guess, so it is filled in.
    """
    if chosen and (first_page, first_system) < (chosen[0].page_index, chosen[0].system_index):
        return [BarNumber(first_page, first_system, 1)] + chosen
    return chosen


@dataclass(frozen=True)
class MultiRest:
    """A multi-measure rest: the thick bar, and the count printed over it."""

    x0: int
    x1: int
    count: int | None
    like: int | None = None     # where no count is vouched for, what the number looks like

    @property
    def centre_x(self) -> int:
        return (self.x0 + self.x1) // 2


def thick_bars(image: np.ndarray, staff, threshold: int = 160,
               min_width_spaces: float = 1.2) -> list[tuple[int, int]]:
    """(left, right) of every thick bar on one staff's middle line
    (`multi_rests`, which has the shape), without its number.

    A bar a whole space thick is one only where it is FULL spaces long: a
    publisher draws its rests so (no rest of 14 on a page was found, and two run
    into one bar took a rehearsal number for their count, 2026-12-31), and a
    notehead on the middle line is as high."""
    lines = [float(y) for y in staff.lines]
    if len(lines) < 5:
        return []
    space = float(staff.space)
    middle = lines[2]

    def rows(a: float, b: float) -> slice:
        return slice(max(0, int(round(middle + a * space))),
                     max(0, int(round(middle + b * space))))

    ink = image < threshold
    core = ink[rows(-0.28, 0.28)]
    if core.size == 0:
        return []
    solid = core.mean(axis=0) >= 0.9

    def runs(clear: float) -> list[tuple[int, int]]:
        white = ~ink[rows(-0.82, -clear)].any(axis=0) & ~ink[rows(clear, 0.82)].any(axis=0)
        return _solid_runs(solid, solid & white, max(2, int(0.5 * space)))

    out = [run for run in runs(0.45) if run[1] - run[0] >= min_width_spaces * space]
    for a, b in runs(0.62):
        if b - a >= FULL * space and not any(x0 <= b and a <= x1 for x0, x1 in out):
            out.append((a, b))
    return sorted(out)


def _bars_followed(image: np.ndarray, staff, threshold: int, min_width_spaces: float
                   ) -> list[tuple[int, int, float]]:
    """(left, right, middle row) of each thick bar, whole where the line bends.

    `thick_bars` asks for the same rows from end to end.  Where a page is curled
    at its edge only a piece of the last rest of a line answered: a 2 and a 4
    were looked for beside their bars, not over them, came back as no number, and the next
    printed bar number made them 17 and 21 (2027-01-02)."""
    from . import rest_cells

    lines = [float(y) for y in staff.lines]
    space = float(staff.space)
    flat = thick_bars(image, staff, threshold, min_width_spaces)
    if getattr(image, "ndim", 0) != 2:
        return [(a, b, lines[2]) for a, b in flat]
    whole = rest_cells.followed(image, 0, image.shape[1], lines[2] - 2 * space, space, threshold)
    out = []
    for a, b in flat:
        over = [one for one in whole if one[0] <= b and a <= one[1]]
        if not any(one[1] - one[0] > b - a + space for one in over):
            out.append((a, b, lines[2]))        # it stands level: as it was seen
    return sorted(out + [one for one in whole
                         if not any(one[0] <= b and a <= one[1] for a, b, _y in out)])


#: The least length, in spaces, of a rest's bar drawn a whole space thick.
FULL = 4.0


def _solid_runs(solid: np.ndarray, hit: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """(first, last) of each run of columns that `hit`, across what is no
    end of a bar."""
    columns = np.nonzero(hit)[0]
    if columns.size == 0:
        return []
    groups: list[list[int]] = [[int(columns[0])]]
    for x in columns[1:]:
        # A speck on the white over a long bar, or a stretch where a tilted
        # line comes near it, does not end the bar: it goes on as long as its
        # own ink does (a rest of 8 came as three pieces, its number over none).
        if x - groups[-1][-1] <= gap or solid[groups[-1][-1]:x].all():
            groups[-1].append(int(x))
        else:
            groups.append([int(x)])
    return [(group[0], group[-1]) for group in groups]


def multi_rests(
    image: np.ndarray, staff, threshold: int = 160, min_width_spaces: float = 1.2,
    others: tuple[tuple[float, float], ...] = (),
) -> list[MultiRest]:
    """Every multi-measure rest on one staff, with the number above it.

    This is the number optical recognition gets wrong most often and the one
    with the largest consequences: Audiveris read the timpani part's rests as
    7, 5, 7, 2, 4, 6 … where the page prints 7, 5, 7, 2, 4, 16, 24, 14, 34 —
    the tens digit dropped from every two-digit count.  A part 146 bars short
    is not a part.

    The glyph is easier to find than to read: a thick bar centred on the middle
    staff line, about seven tenths of a space deep, one and a half spaces or
    more wide, with clear white above and below it inside the staff.  That last
    condition is what separates it from a barline, a stem and a beam, all of
    which cross the middle line too — and the white has to be looked for
    *between* the staff lines, not across them, or the lines themselves answer
    for it.

    Only then is the number read, from the band above, exactly as the bar
    numbers are, and from the band under the staff, where some publishers
    print it (`count_beside`).  `others`: (top line, bottom line) of the
    page's other staves, so that a number nearer one of them is not taken.
    Finding the shape first is what makes the reading narrow enough to trust.
    """
    lines = [float(y) for y in staff.lines]
    if len(lines) < 5:
        return []
    space = float(staff.space)
    out: list[MultiRest] = []
    pad = max(1, int(round(0.4 * space)))
    for x0, x1, middle in _bars_followed(image, staff, threshold, min_width_spaces):
        lines = [middle + (k - 2) * space for k in range(5)]

        def side(found: list, under: bool):
            said, box = read(found, under)
            if under or any(0 <= lines[0] - bottom < 7 * space for _top, bottom in others):
                return said, box
            whole = seen_whole(image, (x0, lines[2], x1, lines[2]), lines[0], space, said)
            return (said if isinstance(whole, int) and whole < 2 else whole), box

        def read(found: list, under: bool):
            for box in found:
                if under and abs(box[0] + box[2] / 2 - (x0 + x1) / 2) > space + 0.1 * (x1 - x0):
                    continue        # under the staff a count is centred on its rest
                if under and not _alone(image, box):
                    continue            # "(87-88)", the bars a rest stands for, under it
                text = count_digits(image, box, pad, under)
                if text is None:
                    return None, box    # digits there that cannot be vouched for: not the next ink
                if text and text.isdigit() and 2 <= int(text) <= 999:
                    return (CountByOne if isinstance(text, ByOne) else int)(text), box
            return NOTHING, None

        count = count_beside(
            lambda under: _clusters_between(image, x0, x1, int(lines[-1 if under else 0]),
                                            space, threshold, under),
            side, lines[0], lines[-1], space, others)
        out.append(MultiRest(x0, x1, count, _looks_like(image, x0, x1, lines[0], space)
                             if count is None else None))
    return out


def _looks_like(image: np.ndarray, x0: int, x1: int, top: float, space: float) -> int | None:
    """The number over a long rest as `count_net` sees it where it is not sure
    enough to be a reading.  It writes nothing: it is held against what the
    bar numbers make of that rest (`reconcile._fit_counts`)."""
    from . import count_net

    if getattr(image, "ndim", 0) != 2:
        return None
    number, sure = count_net.read(count_net.window(image, (x0 + x1) / 2, top, space))
    return number if number is not None and number >= 2 and sure >= count_net.LIKE else None


#: What a side of the staff gives where no ink there is a number at all.
NOTHING = "nothing"
#: How much nearer another staff a number must stand to be that staff's.
NEARER = 0.5


def gap_to(box: tuple[int, int, int, int], edge: float, under: bool) -> float:
    """How far the ink in `box` stands from the staff's line `edge` (its top
    line, or with `under` its bottom line)."""
    x, y, w, h = box
    return y - edge if under else edge - (y + h)


def nearer_another(box: tuple[int, int, int, int], edge: float, under: bool, space: float,
                   others: tuple[tuple[float, float], ...]) -> bool:
    """Whether the ink in `box`, on its side of the staff whose line is
    `edge`, stands clearly nearer another staff (`others`: (top line, bottom
    line) each) than this one: between two parts' staves a number belongs to
    the staff it is nearest.  Within NEARER of a space it is as near both,
    and neither is denied it (one player's two staves resting together, one
    number printed between them, 2026-12-19)."""
    x, y, w, h = box
    mine = gap_to(box, edge, under)
    for top, bottom in others:
        if under and top >= edge:
            theirs = top - (y + h)
        elif not under and bottom <= edge:
            theirs = y - bottom
        else:
            continue
        if theirs < mine - NEARER * space:
            return True
    return False


def count_beside(clusters, side, top: float, bottom: float, space: float,
                 others: tuple[tuple[float, float], ...] = ()) -> int | None:
    """A rest's count from over the staff or under it, whichever side's
    number stands nearer the staff.

    `clusters(under)` gives the digit-sized ink on one side, nearest the
    rest's middle first; `side(boxes, under)` reads them: (a count, or None
    where digits there cannot be vouched for, and the box that said so), or
    (NOTHING, None).  Ink nearer
    another staff is left out first (`nearer_another`).  A side's answer
    stands where the other side has nothing; where both have something, the
    nearer side's first box decides, so digits that cannot be vouched for
    close under the staff are not overruled by a number farther over it."""
    found = []
    for under in (False, True):
        edge = bottom if under else top
        boxes = [b for b in clusters(under) if not nearer_another(b, edge, under, space, others)]
        answer, box = side(boxes, under)
        if answer != NOTHING:
            found.append((gap_to(box, edge, under) if box else 0.0, answer))
    if not found:
        return None
    return min(found, key=lambda one: one[0])[1]


def _clusters_between(
    image: np.ndarray, x0: int, x1: int, top: int, space: float, threshold: int,
    under: bool = False,
) -> list[tuple[int, int, int, int]]:
    """Digit-sized ink above one span of staff (with `under`, under it, `top`
    then the bottom line), nearest its middle first."""
    centre = (x0 + x1) / 2
    found = _clusters(image, int(centre - 3.0 * space), int(centre + 3.0 * space),
                      top, space, threshold, joined=True, under=under)
    return sorted(found, key=lambda b: abs(b[0] + b[2] / 2 - centre))


@dataclass
class SystemFacts:
    """What the page itself says about one system."""

    page_index: int
    system_index: int
    number: int | None = None          # the printed bar number, if there is one
    rests: list[int | None] = None     # multi-measure rest counts, left to right
    rest_bars: list[int] = None        # which written bar each of those is
    written: int = 0                   # written bars in the system, from barlines
    likes: list[int | None] = None     # per rest, what an unread count looks like (`MultiRest.like`)

    def __post_init__(self) -> None:
        if self.likes is None:
            self.likes = []
        if self.rests is None:
            self.rests = []
        if self.rest_bars is None:
            self.rest_bars = []


def survey(detected_pages, staff_of_page=None, threshold: int = 160,
           starts_the_piece: bool = True) -> list[SystemFacts]:
    """Read every system's printed bar number and multi-measure rest counts.

    The two are read together because they check each other: the numbers say
    how many bars a system holds, the rests say where those bars are hiding,
    and a page where the two agree can be trusted without a second opinion.

    They are read in *different places*, and the difference is the whole reason
    this works on a score as well as on a part. A bar number belongs to the
    **system** — it is printed once, over the top staff, and it is as true of
    the percussion at the bottom as of the cornets at the top. A multi-measure
    rest belongs to **one staff**, so it is read on the staff being extracted,
    which `staff_of_page` names. Read the rests off the top staff of a score
    and they would be the first instrument's, which is the mistake this
    argument exists to avoid.

    `starts_the_piece=False` when the pages handed in begin part-way through
    (`transcribe --pages 3-6`): the unnumbered first system is then not bar 1,
    and saying it is would make the first span wrong by however many bars
    came before.
    """
    per_system: list[tuple[int, int, list[Candidate]]] = []
    facts: list[SystemFacts] = []
    for page in detected_pages:
        index = page.page.index
        mine = (staff_of_page or {}).get(index, 0)
        for system_index, system in enumerate(page.systems):
            if not system.staves:
                continue
            top = system.staves[0]
            per_system.append((
                index, system_index,
                read_candidates(page.image, top.x0, int(top.top), top.space,
                                threshold),
            ))
            staff = system.staves[mine if 0 <= mine < len(system.staves) else -1]
            # The page's other staves: a count printed between two of them
            # is the nearer one's (`nearer_another`).
            others = tuple((float(other.top), float(other.bottom))
                           for each in page.systems for other in each.staves
                           if other is not staff)
            rests = multi_rests(page.image, staff, threshold, others=others)
            # Which written bar each rest sits in.  `system_barlines` returns
            # the barlines it can see, and the one at the very start of a
            # system is not among them — the clef and key sit on top of it — so
            # bar 0 begins at the staff's own left edge and every barline found
            # opens the next bar.  Counting the barlines to the left of a rest
            # therefore gives its index directly.
            columns = system_barlines(page, system)
            facts.append(SystemFacts(
                index, system_index,
                rests=[r.count for r in rests],
                likes=[r.like for r in rests],
                rest_bars=[sum(1 for c in columns if c < r.centre_x) for r in rests],
                written=len(columns),
            ))
    if not facts:
        return []
    chosen, _notes = choose(per_system, starts_the_piece)
    if starts_the_piece:
        chosen = with_first_bar(chosen, facts[0].page_index, facts[0].system_index)
    numbers = {(n.page_index, n.system_index): n.value for n in chosen}
    for fact in facts:
        fact.number = numbers.get((fact.page_index, fact.system_index))
    return facts


def bars_wanted(facts: list[SystemFacts]) -> dict[tuple[int, int], int]:
    """How many bars each system holds, where the printed numbers can say.

    Where two numbers bracket the system the difference between them is the
    answer, and it is exact.  Where they bracket several, see the comment
    below: they are split only when the page's own rests account for it.  A system whose own number or whose successor's
    number was not read gets no entry, which is the honest result — the caller
    then leaves that system alone rather than repairing it on a guess.
    """
    out: dict[tuple[int, int], int] = {}
    known = [f for f in facts if f.number is not None]
    for this, following in zip(known, known[1:]):
        span = following.number - this.number
        first, last = facts.index(this), facts.index(following)
        if span <= 0:
            continue
        if last - first == 1:
            out[(this.page_index, this.system_index)] = span
            continue
        # Systems in between print no number, so the difference covers all of
        # them.  It is split only where the page accounts for it exactly:
        # each system's written bars plus what its rests hide, every count
        # read, adding up to the difference.  Then the arithmetic vouches for
        # each count; anything less and the systems are left alone.
        group = facts[first:last]
        if any(f.written < 1 or None in f.rests for f in group):
            continue
        each = [f.written + sum(count - 1 for count in f.rests) for f in group]
        if sum(each) == span:
            for f, bars in zip(group, each):
                out[(f.page_index, f.system_index)] = bars
    return out
