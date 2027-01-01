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
    def longest(most_gap, most_run, solid):
        best = None
        for x in range(max(0, int(lo)), min(width, int(hi) + 1)):
            y, gap, run, dark = cy, 0, 0, 0
            while 0 <= y < height and gap <= most_gap and abs(y - cy) <= most_run:
                if ink[y, x]:
                    gap, run, dark = 0, abs(y - cy), dark + 1
                else:
                    gap += 1
                y += step
            if run and dark < solid * run:
                continue
            if best is None or run > best[0]:
                best = (run, x)
        return best

    best = longest(2, height, 0.0)
    if best is None or best[0] < 2 * space:
        # a stem a photocopy has broken: gaps of half a space, no further than a stem goes
        best = longest(int(0.6 * space), int(4.2 * space), 0.6)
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


def direction(ink: np.ndarray, box: Sequence[float],
              others: Sequence[Sequence[float]] = ()) -> str | None:
    """Which way the stem of the head in `box` goes, seen in the ink: past
    the outermost head of its chord (`others`) by two spaces on one side and
    not on the other.  None where neither or both are seen."""
    space = box[3] - box[1]
    if box[2] - box[0] <= 2 or space <= 2:
        return None
    heads = [box, *others]
    seen = []
    for stem, outer in (("up", min(heads, key=lambda b: b[1])), ("down", max(heads, key=lambda b: b[3]))):
        try:
            if _stem(ink, outer, stem, space) is not None:
                seen.append(stem)
        except IndexError:
            continue
    return seen[0] if len(seen) == 1 else None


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


BEYOND = 0.3             # of a space: the stem goes on so far past a stroke
GOES_ON = 0.6            # and is inked in so much of that


def _goes_on(ink, sx: int, left: int, right: int, y: int, step: int, space: float) -> bool:
    """Whether the stem goes on past row `y`, away from the head.

    A stroke stands on a stem; an accent stands at its tip, its lower arm
    touching it, and nothing is beyond.  Twenty-four accented cymbal notes of
    one part were given a roll of one stroke (2027-01-01)."""
    far = max(3, int(round(BEYOND * space)))
    rows = [k for k in range(y + step, y + step * (far + 1), step) if 0 <= k < ink.shape[0]]
    return len(rows) == far and ink[rows, max(0, left):right + 1].any(axis=1).mean() >= GOES_ON


TOGETHER = 1.0           # of a space: strokes of one roll stand no further apart


def _strokes(found: Sequence[tuple[float, bool]], space: float) -> int:
    """How many of the marks crossing a stem are strokes: (where, whether the
    stem goes on past it) of each.  One at the stem's very tip is an accent,
    unless it stands as close to another stroke as the strokes of a roll do:
    a hand ends its stem at the last of three."""
    on = [y for y, goes in found if goes]
    return len(on) + sum(1 for y, goes in found if not goes and any(abs(y - o) <= TOGETHER * space for o in on))


SLOPES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)


def _crossings(ink, box, stem, others, sx, left, right, run, w, space) -> int:
    """Strokes counted along their own slope.  The staff lines looked
    through, each row of the picture beside the stem is taken on a slant --
    a stroke rises to the right -- and a stroke is a run of such rows with
    ink a quarter of a head out on both sides of the stem and none a head
    of a head away (16ths in a triplet stand a head apart, and the second beam
    between two of them is otherwise a level stroke).  The slant that finds most is taken.

    This is how strokes are told apart where they stand close, lie on a staff
    line or lean into one another: on a publisher's part three strokes inside
    the staff leave no row of bare stem between them, and reading the stem
    row by row found one or none (`NOTES.md`, "Rolls and multi-bar rests on
    real parts")."""
    height, width = ink.shape
    cy = int(round((box[1] + box[3]) / 2))
    if stem == "up":
        y0, y1 = cy - run, int(box[1]) - 1
    else:
        y0, y1 = int(box[3]) + 2, cy + run + 1
    y0, y1 = max(0, y0), min(height, y1)
    half = int(round(1.3 * w))
    x0, x1 = max(0, sx - 3 * int(w)), min(width, sx + 3 * int(w) + 1)
    if y1 - y0 < 3 or sx - half < 0 or sx + half >= width:
        return 0
    wide = ink[y0:y1, x0:x1]
    full = wide.mean(axis=1) > 0.6                 # a staff line, or a beam passing through
    win = ink[y0:y1, sx - half:sx + half + 1].copy()
    y = 0
    while y < len(full):
        if not full[y]:
            y += 1
            continue
        end = y
        while end < len(full) and full[end]:
            end += 1
        if end - y <= 0.3 * space and y > 0 and end < len(full):
            win[y:end, :] = win[y - 1, :] & win[end, :]      # a line: what stands on both sides of it
        else:
            win[y:end, :] = False
        y = end
    # Past a beam there is no stem.  The first stem of a beamed group has its
    # beam on one side only, so the rows of it are not full, and a word
    # printed over the group ("Reff", close above the beam) crossed the
    # followed column on both sides: two notes of a held-out kit part were
    # given a roll.  A beam here is 0.3 of a space of rows solid for 0.9 of a
    # head on either side of the stem.
    span = int(round(0.9 * w))
    a, b = left - (sx - half), right - (sx - half)
    solid = win[:, max(0, a - span):a].all(axis=1) | win[:, b + 1:b + 1 + span].all(axis=1)
    beams, y = [], 0
    while y < len(solid):
        if not solid[y]:
            y += 1
            continue
        end = y
        while end < len(solid) and solid[end]:
            end += 1
        if end - y >= 0.3 * space:
            beams.append((y, end))
        y = end
    if beams and stem == "up":
        win[:max(end for _start, end in beams), :] = False
    elif beams:
        win[min(start for start, _end in beams):, :] = False
    for o in others:
        win[max(0, int(o[1]) - 1 - y0):max(0, int(o[3]) + 2 - y0),
            max(0, int(o[0]) - 1 - (sx - half)):max(0, int(o[2]) + 2 - (sx - half))] = False
    rows, cols = win.shape
    xs = np.arange(cols) - half                    # from the stem
    lo, hi = left - 1 - sx, right + 1 - sx
    near = max(3, int(round(0.5 * w)))
    side_l = (xs < lo) & (xs >= lo - near)
    side_r = (xs > hi) & (xs <= hi + near)
    from scipy import ndimage

    cut = win.copy()
    cut[:, (xs >= lo) & (xs <= hi)] = False
    labels, n = ndimage.label(cut, structure=np.ones((3, 3), dtype=int))
    long = np.zeros(n + 1, dtype=bool)             # pieces that run on a head from the stem
    edge = int(round(1.0 * w))
    for label in set(labels[:, np.abs(xs) >= edge].ravel().tolist()) - {0}:
        long[label] = True
    short = cut & ~long[labels]
    reaches = long[labels]
    need = 0.22 * w
    best = 0
    for slope in SLOPES:
        shift = np.round(slope * xs).astype(int)   # ink at (y, x) is on the slanted row y + slope * x
        count_l, count_r, count_long = np.zeros(rows), np.zeros(rows), np.zeros(rows)
        for c in np.nonzero(side_l | side_r)[0]:
            k = shift[c]
            moved = np.zeros(rows, dtype=bool)
            gone = np.zeros(rows, dtype=bool)
            if k > 0:
                moved[k:], gone[k:] = short[:rows - k, c], reaches[:rows - k, c]
            elif k < 0:
                moved[:k], gone[:k] = short[-k:, c], reaches[-k:, c]
            else:
                moved, gone = short[:, c], reaches[:, c]
            if side_l[c]:
                count_l += moved
            else:
                count_r += moved
            count_long += gone
        on = (count_l >= need) & (count_r >= need)
        crossed, y = [], 0
        while y < rows:
            if not on[y]:
                y += 1
                continue
            end = y
            while end < rows and on[end]:
                end += 1
            # A ledger line or a slur's end crosses a stem too, and is thin:
            # a tenth of a space by a head of ink is asked for.  The reach
            # rule above is what stops a ledger line; 0.18 here lost the thin
            # strokes of a hand-engraved part (12 found of 45).
            mass = float((count_l[y:end] + count_r[y:end]).sum())
            if 0.12 * space <= end - y <= 0.65 * space and count_long[y:end].max() < need \
                    and mass >= 0.10 * space * w:
                crossed.append(((y + end) / 2, _goes_on(ink, sx, left, right, y0 + (y if stem == "up" else end - 1),
                                                        -1 if stem == "up" else 1, space)))
            y = end
        best = max(best, _strokes(crossed, space))
    return best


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
    crossed = []
    for m in re.finditer(r"[slo]+", text):
        seg = m.group(0)
        core = max((len(c) for c in re.findall(r"[sl]*s[sl]*", seg)), default=0)
        plain = max((len(c) for c in re.findall(r"s+", seg)), default=0)
        before = text[m.start() - 1] if m.start() else "."
        after = text[m.end()] if m.end() < len(text) else "x"
        if plain >= 2 and core >= 0.25 * space and before in ".h" and after in ".h" \
                and _short(ink, rows, ys, m.start(), m.end(), left, right, w, space):
            crossed.append(((ys[m.start()] + ys[m.end() - 1]) / 2,
                            _goes_on(ink, sx, left, right, ys[m.end() - 1], -1 if stem == "up" else 1, space)))
    return max(_strokes(crossed, space), _crossings(ink, box, stem, others, sx, left, right, run, w, space)), _beams(text, space)


# ---------------------------------------------------------------- a note with no stem

WHOLE_REACH = 3.2        # how far from a whole note its strokes are looked for, in spaces
CHORD = 2.6              # heads no further apart than this are one chord
# (a row dark in this much of its width, strokes this far apart at least):
# what says there is a roll, and what counts its strokes.
SEEN, COUNTED = (0.9, 0.4), (0.8, 0.35)


def over_whole(ink: np.ndarray, box: Sequence[float], space: float,
               others: Sequence[Sequence[float]] = ()) -> int:
    """The strokes of a roll on a whole note, whose head is in `box`: they
    stand over it or under it (over or under the chord, where `others`, the
    heads near it, are in one), two to four bars of one thickness, evenly
    spaced, rising to the right, about a head wide and with nothing at their
    ends.  0 where there are none, and where there is only one (an accent, a
    tie's end and a ledger line are one mark too).  `space` is a staff space.

    Read twice (`NOTES.md`, "Rolls on whole notes").  At the first setting no
    whole note without a roll was given one: 279 on real piano systems, 78 on
    generated pages, 84 on real parts.  It counts thin strokes short, where
    they lie close or on a staff line: of 12 real rolls of three found, 7 were
    counted three.  At the second the strokes are counted right in all 12,
    and three whole notes with none have two; so it only counts."""
    height, width = ink.shape
    middle = (box[0] + box[2]) / 2
    left, right = int(round(middle - 1.5 * space)), int(round(middle + 1.5 * space)) + 1
    if left < 0 or right > width or space < 6:
        return 0
    chord, more = [box], True
    while more:
        more = [o for o in others if not any(o is c for c in chord)
                and any(min(abs(o[1] - c[3]), abs(o[3] - c[1]), abs(o[1] - c[1]))
                        <= CHORD * space for c in chord)]
        chord += more
    top, bottom = min(c[1] for c in chord), max(c[3] for c in chord)
    best = 0
    for y0, y1 in ((top - WHOLE_REACH * space, top - 1), (bottom + 1, bottom + WHOLE_REACH * space)):
        y0, y1 = max(0, int(round(y0))), min(height, int(round(y1)))
        if y1 - y0 < space:
            continue
        window = ink[y0:y1, left:right]
        seen = _bars_in(window, space, *SEEN)
        if seen:
            best = max(best, seen, _bars_in(window, space, *COUNTED))
    return best


def _bars_in(window: np.ndarray, space: float, dark: float, apart: float) -> int:
    """The most bars of one slant, rising to the right, the picture shows over
    one another, two to four; 0 for any other number, where they are not alike, and where they are
    a good deal thicker read level (ledger lines)."""
    rows, columns = window.shape
    xs = np.arange(columns) - columns // 2
    inner, outer = abs(xs) <= int(round(0.4 * space)), abs(xs) >= 1.15 * space
    best = level = 0
    for slope in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        pad = int(np.ceil(slope * columns / 2)) + 1
        held = np.zeros((rows + 2 * pad, columns), dtype=bool)
        for c, shift in enumerate(np.round(slope * xs).astype(int)):
            held[pad + shift:pad + shift + rows, c] = window[:, c]
        full = (held[:, inner].mean(axis=1) >= dark).astype(int)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], full, [0]])))
        bars = [(a, b) for a, b in zip(edges[::2], edges[1::2])
                if 0.15 * space <= b - a <= 0.65 * space]
        if slope == 0.0:
            level = sum(b - a for a, b in bars
                        if held[a:b, outer].mean() < 0.6)       # not a staff line's own rows
            continue
        bars = [(a, b) for a, b in bars if held[a:b, outer].mean() < 0.25]
        thick = [b - a for a, b in bars]
        if not 2 <= len(bars) <= 4 or sum(thick) <= level                 or max(thick) - min(thick) > 0.2 * space:
            continue
        steps = [(c + d - a - b) / 2 for (a, b), (c, d) in zip(bars, bars[1:])]
        if max(steps) - min(steps) <= 0.2 * space                 and all(apart * space <= step <= 1.1 * space for step in steps):
            best = max(best, len(bars))
    return best
