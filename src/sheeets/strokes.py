"""A roll's stroke on a stem, and the beams at the stem's end, read off the picture.

Neither engine reads a roll.  Copisteria has no class for the stroke drawn
across a stem, and Audiveris returns no tremolo: in the engraved percussion
keys 159 notes carry one and no file had a mark.  Worse, where the stroke is
on a beamed note Copisteria's detector counts it as one more beam, so an
eighth comes back a sixteenth (`NOTES.md`, "Snare parts, tuplet numbers and
rolls (2026-11-14)").  The detector gives one `beam` box for a group however
many beams it has, so the detections cannot tell the two apart; the picture
can.

Along the stem, row by row from the head to the stem's far end, how far the
ink runs out on either side of the stem says what crosses it there:

- a staff line, or a beam passing through, runs out a long way on both sides;
- a beam ending at this stem, a broken beam, a flag or the head of a second
  runs out on one side only;
- a **stroke** runs out a little on both sides -- about a third of a head each
  -- and stands on the stem alone, with bare stem above and below it.  Its
  ink, the stem and the staff lines taken away, is no wider than a head and a
  half and no taller than a space (a beam across two staves at a steep slope
  cuts the stem in short slices too, and runs on far past that).

The beams are the blocks with no stroke in them, at least 0.3 of a space
thick, stacked at the far end of the stem.

Measured against the keys on the 43 engraved pieces (heads paired one for one
with the key's notes in bars that line up, one voice): of 7,773 heads with no
roll none was given a stroke, clean or photocopied; of 91 and 92 rolls, 86
and 86 were found.  Where a roll was found on a beamed note, the beams counted
gave the key's value in 73 of 73 clean and 69 of 70 photocopied, where the
detector's value was right in 22 and 33.

Pure functions over a picture (a boolean array, True where there is ink).
"""

from __future__ import annotations

import re
from typing import Sequence

import numpy as np

# What a note with this many beams is.
BEAMED = {1: "eighth", 2: "16th", 3: "32nd", 4: "64th"}


def _stem(ink: np.ndarray, box: Sequence[float], stem: str, space: float):
    """(x of the stem, its left and right edge, how far it runs from the
    head's middle) or None where no stem two spaces long is found."""
    x1, _y1, x2, _y2 = box
    w = x2 - x1
    height, width = ink.shape
    cy = int(round((box[1] + box[3]) / 2))
    step = -1 if stem == "up" else 1
    lo, hi = (x2 - 0.35 * w, x2 + 0.2 * w) if stem == "up" else (x1 - 0.2 * w, x1 + 0.35 * w)
    best = None
    for x in range(max(0, int(lo)), min(width, int(hi) + 1)):
        y, gap, run = cy, 0, 0
        while 0 <= y < height and gap <= 2:
            if ink[y, x]:
                gap, run = 0, abs(y - cy)
            else:
                gap += 1
            y += step
        if best is None or run > best[0]:
            best = (run, x)
    if best is None or best[0] < 2 * space:
        return None
    run, sx = best
    widths = []                     # the narrowest run across it: not at a stroke
    for frac in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        my = cy + step * int(run * frac)
        a = sx
        while a - 1 >= 0 and ink[my, a - 1] and sx - a < space * 0.3:
            a -= 1
        b = sx
        while b + 1 < width and ink[my, b + 1] and b - sx < space * 0.3:
            b += 1
        widths.append((b - a, a, b))
    _w, left, right = min(widths)
    return sx, left, right, run


def _rows(ink, box, stem, others, sx, left, right, run, w):
    """What crosses the stem on each row from the head outwards: `l` a line
    or a beam passing through, `s` a short crossing on both sides, `o` ink on
    one side, `.` the stem alone, `h` a head."""
    height, width = ink.shape
    cy = int(round((box[1] + box[3]) / 2))
    step = -1 if stem == "up" else 1
    start = int(box[1]) - 1 if stem == "up" else int(box[3]) + 1
    end = cy + step * run
    rows, ys = [], []
    heads = [box, *others]
    for y in range(start, end, step):
        if not 0 <= y < height:
            break
        ys.append(y)
        if any(o[1] - 1 <= y <= o[3] + 1 and o[0] - w <= sx <= o[2] + w for o in heads):
            rows.append("h")
            continue
        out_left, x = 0, left - 1
        while x >= 0 and ink[y, x] and out_left < 4 * w:
            out_left, x = out_left + 1, x - 1
        out_right, x = 0, right + 1
        while x < width and ink[y, x] and out_right < 4 * w:
            out_right, x = out_right + 1, x + 1
        if out_left + out_right > 2.6 * w:
            rows.append("l")
        elif 0.22 * w <= out_left <= 1.05 * w and 0.22 * w <= out_right <= 1.05 * w:
            rows.append("s")
        elif out_left < 0.15 * w and out_right < 0.15 * w:
            rows.append(".")
        else:
            rows.append("o")
    return rows, ys


def _short(ink, rows, ys, i, j, left, right, w, space) -> bool:
    """The ink of rows i..j, the stem and staff lines taken out, is a short
    bar: no wider than 1.7 heads and no taller than a space."""
    from scipy import ndimage

    top, bottom = min(ys[i:j]), max(ys[i:j])
    y0, y1 = max(0, top - int(space)), min(ink.shape[0], bottom + int(space) + 1)
    x0, x1 = max(0, int(left - 3 * w)), min(ink.shape[1], int(right + 3 * w) + 1)
    win = ink[y0:y1, x0:x1].copy()
    win[:, left - x0:right - x0 + 1] = False
    for kind, y in zip(rows, ys):
        if kind == "l" and y0 <= y < y1:
            win[y - y0, :] = False
    win[win.mean(axis=1) > 0.4, :] = False          # staff lines, broken or not
    labels, _count = ndimage.label(win, structure=np.ones((3, 3), dtype=int))
    near = set(labels[top - y0:bottom - y0 + 1, max(0, left - x0 - 2)].tolist()) | \
        set(labels[top - y0:bottom - y0 + 1, min(win.shape[1] - 1, right - x0 + 2)].tolist())
    near.discard(0)
    if not near:
        return False
    yy, xx = np.nonzero(np.isin(labels, list(near)))
    return xx.max() - xx.min() + 1 <= 1.7 * w and yy.max() - yy.min() + 1 <= 1.0 * space


def _beams(text: str, space: float) -> int:
    """Blocks with no stroke in them, at least 0.3 of a space thick, stacked
    at the stem's far end with gaps under 0.6 of a space."""
    blocks = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[^.h]+", text)]
    count, edge = 0, len(text)
    for a, b, seg in reversed(blocks):
        if edge - b > (0.6 * space if count else 0.3 * space):
            break
        if "s" in seg or b - a < 0.3 * space:
            break
        count, edge = count + 1, a
    return count


def across(ink: np.ndarray, box: Sequence[float], stem: str | None,
           others: Sequence[Sequence[float]] = ()) -> tuple[int, int] | None:
    """(strokes across the stem, beams at its end) for the head in `box`
    (x1, y1, x2, y2) whose stem goes `stem` ("up" or "down"); `others` are
    the boxes of other heads on the same stem.  None where no stem is found.
    A head is about a space tall, and that is the space used."""
    if stem not in ("up", "down"):
        return None
    w, space = box[2] - box[0], box[3] - box[1]
    if w <= 2 or space <= 2:
        return None
    found = _stem(ink, box, stem, space)
    if found is None:
        return None
    sx, left, right, run = found
    rows, ys = _rows(ink, box, stem, others, sx, left, right, run, w)
    text = "".join(rows)
    count = 0
    for m in re.finditer(r"[slo]+", text):
        seg = m.group(0)
        core = max((len(c) for c in re.findall(r"[sl]*s[sl]*", seg)), default=0)
        plain = max((len(c) for c in re.findall(r"s+", seg)), default=0)
        before = text[m.start() - 1] if m.start() else "."
        after = text[m.end()] if m.end() < len(text) else "x"
        if plain >= 2 and core >= 0.25 * space and before in ".h" and after in ".h" \
                and _short(ink, rows, ys, m.start(), m.end(), left, right, w, space):
            count += 1
    return count, _beams(text, space)
