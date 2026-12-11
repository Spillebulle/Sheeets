"""Where lines begin: the reading's breaks, kept clear of multi-bar rests.

A reading's line breaks are where the original's lines began
(`<print new-system="yes">`, `new-page` at a page turn), and the editor keeps
the lines of the page it was opened on.  Bars of rest joined into one rest
afterwards (in the editor, or `viewer.joined_rests`) can hold such a bar inside
them, and the engraver cannot begin a line inside a rest it draws as one: the
break was lost and two lines ran together.  On the owner's part (2026-12-11)
joining rests on page 1 made the first line 13 bars where it had been 6, and
one line 10 rests and two bars of notes, every bar squeezed narrow
(`NOTES.md`, "Joined rests and lost line starts").

The drawing moves such a break to the rest's first bar or to the bar after it,
whichever leaves the two lines it divides nearer the widths they had before
the rest was joined (in bars drawn: a joined rest is one); the file is not
changed.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET


def breaking(node: ET.Element) -> bool:
    """A `<print>` that begins a line (a new page begins one too)."""
    return node.get("new-system") == "yes" or node.get("new-page") == "yes"


def rest_runs(measures: list[ET.Element]) -> list[tuple[int, int]]:
    """(first bar, bars) of each multi-bar rest of a part, from its count."""
    out = []
    for at, measure in enumerate(measures):
        said = None
        for attributes in measure.findall("attributes"):
            said = attributes.findtext("measure-style/multiple-rest")
            if said is not None:
                break
        said = (said or "").strip()
        if said.isdigit() and int(said) > 1:
            out.append((at, min(int(said), len(measures) - at)))
    return out


def moved_starts(bars: int, starts: list[int], runs: list[tuple[int, int]]) -> list[int]:
    """Line starts (bar indexes) none of which is inside a rest of `runs`.

    A start inside a rest goes to the rest's first bar or the bar after it.
    A line's width is counted in bars drawn, a rest being one, and the one
    chosen leaves the line before and the line after nearer (in the sum of
    the squares) the widths they had with the rests that held a start drawn
    as their bars; the first bar on a tie.  Starts are taken in order, each
    against the ones already placed."""
    inside = {}
    for first, count in runs:
        for k in range(first + 1, first + count):
            inside[k] = (first, first + count)
    if not any(s in inside for s in starts):
        return starts
    held = {first for first, _ in runs}
    opened = {inside[s][0] for s in starts if s in inside}

    def drawn(a: int, b: int, joined: bool) -> int:
        """Bars drawn from a to b (not included)."""
        out, k = 0, a
        while k < b:
            out += 1
            if k in held and (joined or k not in opened):
                k = next(f + n for f, n in runs if f == k)
            else:
                k += 1
        return out

    ordered = sorted(set(starts))
    out: list[int] = []
    for at, start in enumerate(ordered):
        if start not in inside:
            out.append(start)
            continue
        first, after = inside[start]
        before = out[-1] if out else 0
        following = next((s for s in ordered[at + 1:] if s > start), bars)
        if after > following:
            after = following
        was = (drawn(before, start, False), drawn(start, following, False))
        best = None
        for to in (first, after):
            if to <= before or to >= bars or (out and to == out[-1]):
                continue
            off = (drawn(before, to, True) - was[0]) ** 2 + (drawn(to, following, True) - was[1]) ** 2
            if best is None or off < best[0]:
                best = (off, to)
        if best is not None:
            out.append(best[1])
    out = sorted(set(out))
    # A line of one rest and nothing else, stretched across the page, is
    # joined by the line after it (rests whose lines all ran into each other).
    moved = set(out) - set(starts)
    k = 0
    while k + 1 < len(out):
        if out[k] in moved and drawn(out[k], out[k + 1], True) == 1:
            del out[k + 1]
            continue
        k += 1
    return out


def off_rests(root: ET.Element) -> bool:
    """Each line break inside a multi-bar rest moved out of it
    (`moved_starts`), in every part; whether anything changed.  A break
    already where one is moved to takes its place."""
    changed = False
    for part in root.findall("part"):
        measures = part.findall("measure")
        runs = rest_runs(measures)
        if not runs:
            continue
        nodes = {at: [n for n in m.findall("print") if breaking(n)] for at, m in enumerate(measures)}
        starts = [at for at, found in nodes.items() if found]
        wanted = moved_starts(len(measures), starts, runs)
        if wanted == starts:
            continue
        changed = True
        spare = []
        for at in starts:
            if at not in wanted:
                for node in nodes[at]:
                    measures[at].remove(node)
                    spare.append(node)
        for at in wanted:
            if at not in starts:
                node = spare.pop(0) if spare else ET.Element("print", {"new-system": "yes"})
                measures[at].insert(0, node)
    return changed
