"""A page's reading lined up with the file's bars where the whole page is not.

`witness.tokens_by_bar` places a page's tokens only when the reading's lines
are exactly the file's staves, system after system.  On real paper that
refused 13 of 100 piano systems and 11 of 22 fleet pages (`NOTES.md`, "Lining
up the part of a page that is certain (2026-11-13)"), and a refused page gets
none of what is read off Copisteria's own detections -- the frame, the rhythm,
the witness.  What is done here, when that refuses:

- **One staff to a system, and as many bars read as written.**  The tokens
  are in the file's order, so they are dealt out in a row; where a line ends
  does not come into it.  (A clef head not read runs two lines together in
  the reading and changes nothing about which bar is which.)  A bar read
  with nothing in it, where the reading has exactly that many bars more than
  the file, is one the writer joined to its neighbour, and is stepped over.
- **A clef in mid-line, or a clef head not read.**  The reader marks a bar
  that opens a line by the clef it read there, and marks a change of clef the
  same way.  Where the marks are more or fewer than the staves its own layout
  counted, the lines are the one choice of marks (or the one place for the
  missing ones) that makes every system's staves hold as many bars and the
  page as many as the file.
- **A system with fewer staves than the file** -- a fragment of the line
  above or below caught in the picture, a staff the page hides.  Copisteria
  writes it as bars of its own; which of the file's staves it wrote them on
  is its writer's guess and is not looked for.  The systems that show every
  staff are lined up and the others are left out: their bars are simply not
  in what is returned.
- **A page that has fewer parts than the file** (pages are joined from the
  top) is lined up with the parts it has.

Nothing is placed on arithmetic alone.  A line-up found here is used only if
the heads in its bars are the file's notes -- same places on the staff
counted from the lowest, same values and dots -- in at least two of every
three bars that hold any, and only if no other line-up the counts allow comes
near that.  Measured on the 643 cached readings of a page that line up
without any of this: the right line-up scores under two thirds on four (of
four bars or fewer each); the same line-up moved one bar late reaches two
thirds on 19, where bars repeat; with the staves changed over, on none of
309.  So the check can refuse a wrong line-up and cannot prove a right one,
and it is the counts that have to leave one answer.

Pure functions over a reading and the file's staves.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from typing import Sequence
from xml.etree import ElementTree as ET

from .recognize.engines import opens_line

# Ways of choosing the lines' first bars that are tried before giving up.
_LIMIT = 2000
_STEPS = "CDEFGAB"
_REPEATS = ("mRpt", "multiRpt")

Row = tuple[ET.Element, int]            # a part and the number of a staff in it


def _value(token: dict, name: str):
    return (token.get(name) or {}).get("v") if isinstance(token.get(name), dict) else None


def _bars(reading: dict) -> list[tuple[bool, list[dict]]]:
    """Each bar of the reading in its order: whether its measure token has a
    clef (the first always counts), and the tokens after it."""
    out: list[tuple[bool, list[dict]]] = []
    for token in (reading.get("tokens") or {}).values():
        if not isinstance(token, dict):
            continue
        if _value(token, "cls") == "measure":
            out.append((opens_line(token) or not out, []))
        elif out:
            out[-1][1].append(token)
    return out


def _groupings(counts: Sequence[int], systems: int, staves: int, bars: int) -> list[list[tuple]]:
    """Every way of cutting the lines into `systems` systems of one to
    `staves` lines that hold as many bars each, `bars` in all: each a list of
    (first line, lines, bars)."""
    out: list[list[tuple]] = []

    def go(at: int, left: int, held: int, so_far: list[tuple]) -> None:
        if len(out) > 16:
            return
        if not left:
            if at == len(counts) and held == bars:
                out.append(list(so_far))
            return
        for size in range(1, staves + 1):
            if at + size > len(counts) or len(set(counts[at:at + size])) != 1:
                break
            if held + counts[at] <= bars:
                so_far.append((at, size, counts[at]))
                go(at + size, left - 1, held + counts[at], so_far)
                so_far.pop()

    go(0, systems, 0, [])
    return out


def candidates(reading: dict, staves: int, bars: int) -> list[dict[int, tuple[int, int]]]:
    """Every line-up the counts allow: bar of the reading (from 0) -> (staff
    from the top, bar of the page), for the systems that show every staff."""
    read = _bars(reading)
    lines, systems = reading.get("staves"), reading.get("systems")
    if not read or not isinstance(lines, int) or not isinstance(systems, int) \
            or lines < 1 or systems < 1 or staves < 1:
        return []
    if staves == 1 and lines == systems:
        if len(read) == bars:
            return [{k: (0, k) for k in range(len(read))}]
        # Copisteria writes two boxes of one staff under one bar column as one
        # bar (`write.build`), so a box with nothing in it is no bar of the
        # file.  Where the reading holds exactly that many more bars than the
        # file, the others are dealt out in a row (the heads' check in
        # `partly` still has to pass).  The owner's second part, page 2: 67
        # read, 62 written, 5 empty; the other 62 hold the file's notes in 15
        # of the 15 bars with any.  In one other page of 303 the reading had
        # empty bars, and there the file wrote them (48 and 48).
        full = [k for k, (_mark, tokens) in enumerate(read) if tokens]
        return [{k: (0, at) for at, k in enumerate(full)}] if len(full) == bars < len(read) else []
    marked = [k for k, (mark, _tokens) in enumerate(read) if mark]
    if len(marked) >= lines:            # every line's head read, and clefs changed in mid-line
        if math.comb(len(marked) - 1, lines - 1) > _LIMIT:
            return []
        choices = ([0, *rest] for rest in itertools.combinations(marked[1:], lines - 1))
    else:                               # heads not read: lines begin where no mark is
        free = [k for k in range(1, len(read)) if k not in set(marked)]
        if math.comb(len(free), lines - len(marked)) > _LIMIT:
            return []
        choices = (sorted([*marked, *more])
                   for more in itertools.combinations(free, lines - len(marked)))
    found: dict[tuple, dict[int, tuple[int, int]]] = {}
    for starts in choices:
        counts = [b - a for a, b in zip(starts, [*starts[1:], len(read)])]
        for grouping in _groupings(counts, systems, staves, bars):
            placed: dict[int, tuple[int, int]] = {}
            at = 0
            for first, size, count in grouping:
                if size == staves:
                    for row in range(staves):
                        for bar in range(count):
                            placed[starts[first + row] + bar] = (row, at + bar)
                at += count
            if placed:
                found[tuple(sorted(placed.items()))] = placed
    return list(found.values())


def _height(note: ET.Element) -> int | None:
    pitch = note.find("pitch")
    if pitch is None:
        pitch = note.find("unpitched")
    if pitch is None:
        return None
    step = (pitch.findtext("step") or pitch.findtext("display-step") or "").strip()
    octave = (pitch.findtext("octave") or pitch.findtext("display-octave") or "").strip()
    if step not in _STEPS or not octave.lstrip("-").isdigit():
        return None
    return int(octave) * 7 + _STEPS.index(step)


def agreement(placed: dict[int, tuple[int, int]], read: Sequence[tuple[bool, list[dict]]],
              rows: Sequence[Row], bars: Sequence[int]) -> tuple[int, int]:
    """(bars whose heads are the file's notes, bars that hold a head or a
    note) under a line-up.  A head and a note are the same when they stand as
    far above the lowest of their bar and have the same value and dots."""
    same = holding = 0
    measures = {id(part): part.findall("measure") for part, _number in rows}
    for k, (row, at) in placed.items():
        part, number = rows[row]
        index = bars[at]
        if index >= len(measures[id(part)]):
            continue
        written = [n for n in measures[id(part)][index].findall("note")
                   if n.find("rest") is None
                   and (n.findtext("staff") or "1").strip() == str(number)]
        heads = [t for t in read[k][1] if str(_value(t, "cls") or "").startswith("note_")
                 and float((t.get("real") or {}).get("p", 1.0)) >= 0.5]
        if not heads and (not written or any(
                str((t.get("cls") or {}).get("det") or "").split("_", 1)[0] in _REPEATS
                for t in read[k][1])):
            continue            # nothing there, or a sign for the bar before written out in notes
        holding += 1
        heights = [_height(n) for n in written]
        if len(heads) != len(written) or any(h is None for h in heights):
            continue
        low, base = min(heights), min(_value(t, "pos") or 0 for t in heads)
        seen = Counter(((_value(t, "pos") or 0) - base, str(_value(t, "cls"))[5:],
                        int(_value(t, "dots") or 0)) for t in heads)
        wrote = Counter((h - low, (n.findtext("type") or "").strip(), len(n.findall("dot")))
                        for n, h in zip(written, heights))
        same += seen == wrote
    return same, holding


def partly(reading: dict, rows: Sequence[Row], bars: Sequence[int], by_place: bool = False
           ) -> dict[tuple[int, int], list[dict]] | None:
    """(staff from the top, measure index) -> the tokens of that bar, for the
    bars of the page that can be lined up (see the module); None where none
    can.  `rows` are the file's staves this page has, top to bottom, and
    `bars` the measure index of each bar the page prints.  A printed bar that
    is not in the answer was not lined up: nothing is known about it.  With
    `by_place`, its place in `bars` instead of the measure index."""
    if not rows or not bars:
        return None
    read = _bars(reading)
    scored = []
    for placed in candidates(reading, len(rows), len(bars)):
        same, holding = agreement(placed, read, rows, bars)
        scored.append((same, holding, placed))
    good = [s for s in scored if s[1] and s[0] * 3 >= s[1] * 2]
    # Any other line-up must be plainly wrong: under a third of its bars.
    if len(good) != 1 or any(s is not good[0] and (not s[1] or s[0] * 3 >= s[1])
                             for s in scored):
        return None
    return {(row, at if by_place else bars[at]): read[k][1] for k, (row, at) in good[0][2].items()}
