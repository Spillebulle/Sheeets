"""Where the bars of one version are in another, for a piece of several
printed parts (`several_parts`).

In a score the bars of all staves are one thing, and one map from bar to bar
does for every marking on it (`server.viewer.bar_map`).  Printed parts only
stand under one another: each is its own paper, and a later reading that finds
a bar more in the second has not moved the first.  One map for both put every
marking after that bar on the wrong bar of the one or the other (2027-01-01).
So each printed part is lined up by itself, and where nothing says for certain
which part is which, its bars have no partner: a marking without a place is
listed, one on a wrong bar is played.

A piece read before there were several parts to a file has them one after
another in one part.  That long row is lined up with the parts end to end, so
a marking on its bar 130 finds bar 10 of the second part.

Pure functions over trees and the sidecar's `pages`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence
from xml.etree import ElementTree as ET

from . import notes, page_spans

Place = tuple[int, int]             # (staff from the top of the system, bar), from 0

ALIKE = 0.5         # of the notes of the shorter of two parts that are one
REACH = 40          # how far a bar of the long row may lie from where the parts' lengths put it


@dataclass
class _Printed:
    """One printed part: its staves, where the first stands, its own bars."""
    at: int
    staves: list[list[notes.Bar]]
    bars: int                       # without the empty ones that fill it up

    keys: list[Counter]             # the notes of each bar of its first staff, as numbers


class _Numbers(dict):
    """A number for each thing asked about, the same for the same: a note is
    known by two fractions and a pitch, and a book of fifty parts compared by
    those took 12 s (2027-01-01)."""

    def __missing__(self, key) -> int:
        self[key] = len(self)
        return self[key]


def _printed(tree: ET.ElementTree, spans: Sequence, known: _Numbers) -> list[_Printed]:
    found, ids = notes.staves(tree), page_spans.ids_of(tree)
    rows = notes.unpitched_as_pitches([s.bars for s in found])
    out = []
    for mine in page_spans.printed(spans, ids) or [ids]:
        where = [i for i, s in enumerate(found) if s.part in mine]
        if not where:
            continue
        ends = [int(page_spans._said(s, "first_measure") or 0) + int(page_spans._said(s, "measures") or 0)
                for s in spans if page_spans._said(s, "part") in (None, *mine)]
        most = min(len(rows[i]) for i in where)
        out.append(_Printed(where[0], [rows[i] for i in where], min(max(ends, default=most), most),
                            [Counter(known[e.key()] for e in bar.notes) for bar in rows[where[0]]]))
    return out


def _which(old: list[_Printed], new: list[_Printed]) -> dict[int, int]:
    """Which printed part is which: the most alike first, by whole bars and
    then by notes, and of two as alike the one in the same place.  One that
    is as it was, where it was, is not asked about."""
    mine, theirs = [p.keys for p in old], [p.keys for p in new]
    out = {k: k for k, (a, b) in enumerate(zip(mine, theirs)) if a == b}
    bars = [[Counter(frozenset(k.items()) for k in keys if k) for keys in side] for side in (mine, theirs)]
    total = [[Counter(n for bar in keys for n in bar.elements()) if k not in out else None for k, keys in enumerate(side)]
             for side in (mine, theirs)]
    ranked = []
    for i in (k for k in range(len(old)) if k not in out):
        for j in (k for k in range(len(new)) if k not in out):
            a, b = total[0][i], total[1][j]
            least = min(a.total(), b.total())
            notes_alike = (a & b).total() / least if least else float(a.total() == b.total())
            if notes_alike < ALIKE:
                continue
            fewest = max(min(bars[0][i].total(), bars[1][j].total()), 1)
            ranked.append((-(bars[0][i] & bars[1][j]).total() / fewest - notes_alike, abs(i - j), i, j))
    for _score, _far, i, j in sorted(ranked):
        if i not in out and j not in out.values():
            out[i] = j
    return out


def _in_a_row(mine: list[Counter], theirs: list[Counter]) -> list[tuple[int, int]]:
    """Pairs of bars of two long rows, in order, none far from the line from
    the first bars to the last: a whole book would be millions of pairs."""
    n, m = len(mine), len(theirs)
    if not n or not m:
        return []
    reach = REACH + abs(n - m)

    def gain(a: Counter, b: Counter) -> float:
        if not a or not b:
            return 0.25 if a or b else 0.5
        return 0.25 + sum(min(count, b[key]) for key, count in a.items() if key in b)

    best: list[dict[int, float]] = [{}]
    for i in range(1, n + 1):
        above, row = best[-1], {}
        for j in range(max(1, i - reach), min(m, i + reach) + 1):
            row[j] = max(above.get(j - 1, 0.0) + gain(mine[i - 1], theirs[j - 1]), above.get(j, 0.0), row.get(j - 1, 0.0))
        best.append(row)
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        here = best[i].get(j, 0.0)
        if j in best[i] and here == best[i - 1].get(j - 1, 0.0) + gain(mine[i - 1], theirs[j - 1]):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif here == best[i - 1].get(j, 0.0):
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def _alike_along(pairs: Sequence[tuple[int, int]], a: list[Counter], b: list[Counter]) -> bool:
    least = min(sum(a[i].total() for i, _ in pairs), sum(b[j].total() for _, j in pairs))
    return sum((a[i] & b[j]).total() for i, j in pairs) >= ALIKE * least


def places(old: ET.ElementTree, new: ET.ElementTree, old_pages: Sequence, new_pages: Sequence,
           ) -> list[list[Place | None]] | None:
    """For every staff of `old`, for every bar, the staff and bar of `new`
    that is the same music, or None where it has none.  None for the whole
    where neither file is of several printed parts: one map does then."""
    apart = page_spans.apart(old_pages), page_spans.apart(new_pages)
    if not any(apart):
        return None
    known = _Numbers()
    mine, theirs = _printed(old, old_pages, known), _printed(new, new_pages, known)
    out: list[list[Place | None]] = [[None] * len(bars) for p in mine for bars in p.staves]
    if all(apart):
        for i, j in _which(mine, theirs).items():
            a, b = mine[i], theirs[j]
            pairs = [(x, y) for x, y in notes.pair_bars(a.staves, b.staves) if x is not None and y is not None]
            if not _alike_along(pairs, a.keys, b.keys):
                continue
            for s in range(min(len(a.staves), len(b.staves))):
                for x, y in pairs:
                    out[a.at + s][x] = (b.at + s, y)
        return out
    # One long row against the parts end to end, by their first staves.
    row = [(p.at, k, key) for p in mine for k, key in enumerate(p.keys[:p.bars])]
    other = [(p.at, k, key) for p in theirs for k, key in enumerate(p.keys[:p.bars])]
    a, b = [key for *_, key in row], [key for *_, key in other]
    found: dict[Place, list[tuple[int, int]]] = {}
    for i, j in _in_a_row(a, b):
        found.setdefault((row[i][0], other[j][0]), []).append((i, j))
    for pairs in found.values():            # each printed part answers for itself
        if _alike_along(pairs, a, b):
            for i, j in pairs:
                out[row[i][0]][row[i][1]] = other[j][:2]
    return out


def for_all(found: Sequence[Sequence[Place | None]]) -> list[int | None]:
    """The one map an app that knows of no other is given: a bar has a
    partner where it is the same bar on every staff, and on the same staff."""
    bars = max(map(len, found), default=0)
    out: list[int | None] = []
    for k in range(bars):
        said = {row[k][1] if row[k] is not None and row[k][0] == s else None
                for s, row in enumerate(found) if k < len(row)}
        out.append(said.pop() if len(said) == 1 else None)
    return out


def sent(version: str, found: Sequence[Sequence[Place | None]]) -> dict[str, list[int | None]]:
    """As the markings' `maps` carry it: under the version the one map for
    all, and under `<version>/<staff>` that staff's own, two entries to a bar:
    the staff it is on now and the bar."""
    return {version: for_all(found), **{
        f"{version}/{s}": [n for place in row for n in (place or (None, None))] for s, row in enumerate(found)}}


def by_part(old: ET.ElementTree, new: ET.ElementTree, pages: Sequence) -> dict[str, dict[int, int]]:
    """For a file brought in over one of several printed parts: each part's
    bars in the new file, by the part's id."""
    found, rows = notes.staves(new), notes.staves(old)
    where = places(old, new, pages, pages) or []
    return {staff.part: {k: place[1] for k, place in enumerate(row) if place and found[place[0]].part == staff.part}
            for staff, row in reversed(list(zip(rows, where)))}
