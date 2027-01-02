"""What stands between two barlines, where the original prints a rest of many bars.

A rest of many bars is a thick line across its whole bar with a number over
it, and nothing else is ever printed in that bar.  The first engine does not
always see it so.  On a scan it takes the line for the staff's own, the number
for a note ("11" over a rest came back as a whole note), or misses the barline
between two rests and writes the two as one bar; `rest_counts.found` then has
no rest's sign to read, or two for one bar, and 25 bars of rest are one bar of
a note (`NOTES.md`, "Rests of many bars that were lost").

Here each bar of the reading is looked at as the page prints it: the *cells*
between its barlines, and in each cell the thick lines the picture shows and
the signs the engine read.  A cell with a thick line is a rest, whatever was
read there, where all that was read stands where the number does or on the
line itself; one real note elsewhere in the cell and nothing is said of the
bar.  A bar all of whose cells are rests is those rests, one after the other.

Pure over tokens, a picture and a reader for the number.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Sequence

from . import rest_signs, witness

REAL = witness.REAL
#: A thick line the engine has no sign for is at least this long, in spaces:
#: a rest of one bar or half a bar is under two.
LONG = 3.0
AWAY = 15.0         # staff spaces: nothing of a bar stands further from its staff
TORN = 4.0          # staff spaces: how wide a hole a worn line may have, inside one sign


@dataclass(frozen=True)
class Cell:
    """What one printed bar is: a rest of `count` bars (None: a thick line
    whose number was not read, or old signs that say another count than the
    number by them, `differs`)."""

    count: int | None
    box: tuple[float, float, float, float]
    thick: bool = True
    signs: int | None = None        # what the old signs count, where they are drawn (`rest_signs`)
    number: int | None = None       # and the number read by them
    metre: tuple[int, int] | None = None    # the time signature printed before the rest, in its own bar

    @property
    def many(self) -> bool:
        """A rest of more bars than one, or of a number not known."""
        return self.thick or self.signs is not None


def _cls(token: dict) -> str:
    return str(witness._value(token, "cls") or "")


def _middle(token: dict) -> tuple[float, float]:
    x0, y0, x1, y1 = token["box"]
    return (x0 + x1) / 2, (y0 + y1) / 2


def barlines(tokens: Sequence[dict], space: float, top: float | None = None) -> list[float]:
    """The x of each barline of a bar's tokens, a double one once.  With
    `top`, the staff's top line, not what is only two spaces tall and called
    a barline (`rest_signs.is_barline`)."""
    out: list[float] = []
    for x in sorted(_middle(t)[0] for t in tokens
                    if "box" in t and _cls(t).startswith("barLine") and witness._real(t) >= REAL
                    and (top is None or rest_signs.is_barline(t["box"], top, space))):
        if out and x - out[-1] <= 1.5 * space:
            out[-1] = x
        else:
            out.append(x)
    return out


def staff(tokens: Sequence[dict]) -> tuple[float, float] | None:
    """(top line, space) of the staff a line's tokens stand on: a single or a
    double barline is as tall as the staff, and a final one where the line has
    no other: a part's last line was two rests between a double barline boxed
    as a final one and the end, and was not looked at (2027-01-01)."""
    def tall(*names: str) -> list:
        return sorted((t["box"][1], t["box"][3]) for t in tokens
                      if "box" in t and _cls(t) in names
                      and witness._real(t) >= REAL and t["box"][3] - t["box"][1] > 8)

    boxes = tall("barLine_single", "barLine_double") or tall("barLine_final")
    if not boxes:
        return None
    tops, feet = sorted(b[0] for b in boxes), sorted(b[1] for b in boxes)
    top, foot = tops[len(tops) // 2], feet[len(feet) // 2]
    return float(top), (foot - top) / 4.0


def followed(gray, left: float, right: float, top: float, space: float,
             threshold: int = 160) -> list[tuple[int, int, float]]:
    """(left, right, middle row) of each thick line near the staff's middle
    between two x, followed from column to column.

    `barnum.thick_bars` asks for the same rows from end to end, and a page
    that leans a fifth of a degree, or is curled, leaves them within a few
    spaces (three parts of one print, each opening with a rest of 9, the line
    five pixels down and up again: 2027-01-01).  Here a column is part of it
    where the dark run nearest the middle is half again as thick as the page's
    own staff lines and no thicker than a space, white above and below, and the
    line may only drift.  (A bold print's staff lines are a third of a space:
    a repeat sign's bar and a coda sign were taken for rests.)"""
    import numpy as np

    lo, hi = int(round(top + 0.9 * space)), int(round(top + 3.1 * space))
    a, b = max(0, int(left)), min(gray.shape[1], int(right))
    if lo < 0 or hi > gray.shape[0] or b - a < LONG * space:
        return []
    ink = gray[lo:hi, a:b] < threshold
    thin = _line_width(gray[max(0, int(top - 0.5 * space)):int(top + 4.5 * space), a:b]
                       < threshold, space)
    least = max(0.3 * space, 1.5 * thin, thin + 2)
    out: list[tuple[int, int, float]] = []
    run: list[tuple[int, float]] = []

    def close() -> None:
        if run and run[-1][0] - run[0][0] >= LONG * space:
            ys = sorted(y for _x, y in run)
            out.append((a + run[0][0], a + run[-1][0], float(lo + ys[len(ys) // 2])))
        run.clear()

    for x in range(b - a):
        column = np.concatenate([[0], ink[:, x].astype(np.int8), [0]])
        edges = np.flatnonzero(np.diff(column))
        best = None
        for start, stop in zip(edges[::2], edges[1::2]):
            if least <= stop - start <= 1.1 * space:
                y = (start + stop - 1) / 2
                near = run[-1][1] if run else 1.1 * space
                if abs(y - near) <= (0.15 * space if run else 0.9 * space) \
                        and (best is None or abs(y - near) < abs(best - near)):
                    best = y
        if best is not None:
            run.append((x, best))
        elif run and x - run[-1][0] > 0.5 * space:
            close()
    close()
    return out


def _line_width(ink, space: float) -> float:
    """How thick the staff lines in this band are: the middle one of every
    short dark run in it."""
    import numpy as np

    padded = np.pad(ink.astype(np.int8), ((1, 1), (0, 0))).T
    change = np.diff(padded, axis=1)
    runs = np.nonzero(change == -1)[1] - np.nonzero(change == 1)[1]
    runs = runs[runs < 0.6 * space]
    return float(np.median(runs)) if runs.size else 0.0


def end_of(tokens: Sequence[dict], left: float, edges: Sequence[float]) -> float:
    """Where the next bar begins: at this one's last barline, or after the
    last thing read in it where that barline has no place.

    The reader can keep a sign the page's boxes have no place for.  A double
    barline without one left the next bar beginning a bar too early, with the
    thick line of the rest before it inside: a cymbal's note was written over as
    that rest (2027-01-01)."""
    if edges:
        return max(left, edges[-1])
    return max([left, *(float(t["box"][2]) for t in tokens if "box" in t and witness._real(t) >= REAL
                        and _cls(t).startswith(("note_", "rest_", "mRest", "multiRest")))])


def _whole(lines: Sequence[tuple], signs: Sequence[tuple], space: float) -> list[tuple]:
    """`lines` with the pieces of one worn line made one: those inside one
    sign the engine boxed, no more than `TORN` apart, and as long as that sign
    where they are much shorter.

    The line of a rest of 8 was white for a space's width at a third of its
    length, and was two rests with no number (2027-01-01); of a rest of 11
    three quarters were left, and the number was looked for to the left of
    where it stands."""
    out = sorted(lines)
    for box in signs:
        mine = [l for l in out if min(box[2], l[2]) - max(box[0], l[0]) > 0.7 * (l[2] - l[0])]
        if not mine or any(b[0] - a[2] > TORN * space for a, b in zip(mine, mine[1:])):
            continue
        x0, x1 = mine[0][0], mine[-1][2]
        if x1 - x0 < 0.8 * (box[2] - box[0]):
            x0, x1 = min(x0, float(box[0])), max(x1, float(box[2]))
        out = sorted([*(l for l in out if l not in mine), (x0, mine[0][1], x1, mine[0][3])])
    return out


def metre_before(tokens: Sequence[dict], a: float, x: float) -> tuple[int, int] | None:
    """The one time signature surely seen between a barline at `a` and `x`."""
    seen = set()
    for token in tokens:
        name = witness._detected(token).split("_")
        if "box" in token and len(name) == 3 and name[0] == "meterSig" and name[1].isdigit() and name[2].isdigit() \
                and witness._real(token) >= REAL and witness._confidence(token) >= witness.SEEN \
                and a - 1 <= token["box"][0] and _middle(token)[0] < x:
            seen.add((int(name[1]), int(name[2])))
    return seen.pop() if len(seen) == 1 else None


def of_bar(tokens: Sequence[dict], left: float, top: float, space: float,
           thick: Sequence[tuple[float, float]],
           read: Callable[[tuple[float, float, float, float]], int | None],
           signs_in: Callable[[float, float, Sequence], tuple[int, tuple] | None] | None = None
           ) -> list[Cell] | None:
    """The cells of one bar of the reading, from `left` (the barline before
    it) to its own last barline; None where any of them holds music, or
    nothing that can be told.  `thick`: the thick lines the picture shows on
    this staff.  `read` gives the number over a line in a box, `signs_in`
    what the old signs between two barlines count (`rest_signs.count`).

    What stands more than AWAY spaces off the staff is another line's: the
    reader's signs and the page's boxes are paired by kind and likelihood, and
    now and then the wrong two."""
    tokens = [{k: v for k, v in t.items() if k != "box"}
              if "box" in t and not top - AWAY * space < _middle(t)[1] < top + (4 + AWAY) * space else t
              for t in tokens]
    edges = [x for x in barlines(tokens, space, top if signs_in else None) if x > left + space]
    if not edges:
        return None
    # music somewhere in the bar that has no place: the number over a thick line, or it is no rest
    unplaced = any("box" not in t and witness._real(t) >= REAL
                   and _cls(t).startswith(("note_", "rest_")) for t in tokens)
    middle = top + 2 * space
    signs = [tuple(t["box"]) for t in tokens
             if "box" in t and _cls(t).startswith("multiRest") and witness._real(t) >= REAL]
    lines = [(float(a), middle - 0.3 * space, float(b), middle + 0.3 * space)
             for a, b in thick if b - a >= LONG * space]
    lines = _whole(lines, signs, space)
    for box in signs:               # what the engine calls one, where the ink is worn
        if not any(min(box[2], l[2]) - max(box[0], l[0]) > 0.3 * min(box[2] - box[0], l[2] - l[0])
                   for l in lines):
            lines.append(box)
    out: list[Cell] = []
    for a, b in zip([left, *edges], edges):
        here = sorted(l for l in lines if a < (l[0] + l[2]) / 2 < b)
        music = [t for t in tokens if "box" in t and witness._real(t) >= REAL
                 and _cls(t).startswith(("note_", "rest_", "mRest")) and a < _middle(t)[0] < b]
        if not here:
            if b - a < 2 * space:
                continue            # two strokes of one barline
            if unplaced:
                return None
            old = signs_in(a, b, [t["box"] for t in tokens if "box" in t
                                  and _cls(t).startswith(rest_signs.BESIDE)
                                  and a - space < _middle(t)[0] < b + space]) \
                if signs_in and not any(_cls(t).startswith("note_") for t in music) else None
            if old is not None:
                bars, box = old
                number = read(box)
                out.append(Cell(bars if number in (None, bars) else None, box, thick=False,
                                signs=bars, number=number))
                continue
            if len(music) != 1 or not _cls(music[0]).startswith(("mRest", "rest_whole")):
                return None
            out.append(Cell(1, tuple(music[0]["box"]), thick=False))
            continue
        if any(not _of_a_rest(t, here, top, space) for t in music):
            return None
        out += [Cell(read(l), l) for l in here]
    for k, cell in enumerate(out):
        before = [x for x in (left, *edges) if x < cell.box[0]]
        if before:
            out[k] = replace(cell, metre=metre_before(tokens, max(before), cell.box[0] + 0.5 * space))
    return out or None


def by_blocks(tokens: Sequence[dict], left: float, top: float, space: float) -> bool:
    """Whether one of a bar's cells is a long rest as a copyist draws it: a
    small black block on the bottom line near each end, and the number between.

    The engine reads each block as a half rest and the number as a note or as
    nothing, so a rest of 8 was a chord and one of 5 a bar that adds up.  A
    block is a whole space tall and stands on the bottom line; a half rest is
    at most 0.7 of one, and stands so low only for a second voice (13 rests of
    one part, no other bar of it: 2027-01-01)."""
    edges = [x for x in barlines(tokens, space, top) if x > left + space]
    blocks = [t["box"] for t in tokens if "box" in t and witness._real(t) >= REAL
              and _cls(t).startswith(("rest_half", "rest_whole", "mRest"))
              and 0.85 * space <= t["box"][3] - t["box"][1] <= 1.5 * space
              and abs(t["box"][3] - top - 4 * space) <= 0.4 * space]
    for a, b in zip([left, *edges], edges):
        here = sorted(box for box in blocks if a < (box[0] + box[2]) / 2 < b)
        if len(here) == 2 and here[1][0] - here[0][2] >= 2 * space \
                and abs(here[0][0] + here[1][2] - a - b) / 2 <= 0.15 * (b - a):
            return True
    return False


def _of_a_rest(token: dict, lines: Sequence[tuple], top: float, space: float) -> bool:
    """Whether what was read here is a piece of a rest of many bars: the
    number over it read as a note, or the line or its end read as a sign."""
    x, y = _middle(token)
    for x0, _y0, x1, _y1 in lines:
        middle = (x0 + x1) / 2
        if abs(x - middle) <= 1.7 * space + 0.1 * (x1 - x0) and top - 4 * space <= y <= top + 1.4 * space:
            return True
        if not _cls(token).startswith("note_") and x0 - space <= x <= x1 + space \
                and top + 0.8 * space <= y <= top + 3.4 * space:
            return True
    return False
