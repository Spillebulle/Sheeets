"""One staff of the page is one staff of copisteria's layout, and a line of one is a system.

Its front end chains the detector's measure boxes into staves and takes five
long lines in the ink for one, and either can find a staff twice: cut where a
clef stands in the middle of a line, or as two rows of boxes that lie on each
other, with the barlines and beams in one and the notes in the other.  Every
staff under it then goes to the wrong part of the system and the page gets a
part too many (2027-01-01: 3 pages of a three-stave score and one of a
two-stave one, about 300 bars).

`joined` puts such a pair together.

Two staves are one system where a line opens them both.  Copisteria looks for it
in the white between them at their left end and leaves it to a learned guess
where ink fills only some of that: the frame of a rehearsal letter standing there
does, most of all where staves stand close, and two lines of a part became one
system of two parts (2027-01-01: the whole page then had no lines and a part of
empty bars).  `opens_both` asks that the ink come from the one staff to the other.

`patch` wraps the functions staves and links come from.  Loaded by `copisteria-safe.py`, before copisteria runs.
"""

from __future__ import annotations

#: How near each other, in staff spaces, the middles of one staff's two halves are.
LEVEL = 1.5
#: The same for two that lie over each other from end to end: a staff is four
#: spaces tall, so two real ones are never this near.  (One page had its middle
#: staff again 27 px lower, 1.6 spaces.)
OVER = 3.0
#: The widest gap between the two: two pages side by side on one sheet have a
#: margin between them.  A wider gap that most of the page's staves run across is
#: no margin (most: a false staff can cross one).
APART = 4.0
#: How much of the white between two staves a worn line that opens both can leave
#: at either end, and in one hole.
SHORT, HOLE = 0.2, 1 / 3


def _one_line(a, b, staves: list) -> bool:
    """Nothing but a hole in one line lies between `a` and `b`, which are level."""
    start, end = min(a.x1, b.x1), max(a.x0, b.x0)
    if end - start <= APART * a.sp:
        return True
    others = [st for st in staves if st is not a and st is not b]
    return 2 * sum(st.x0 < start and st.x1 > end for st in others) > len(others)


def _same(a, b, staves: list) -> bool:
    """`a` and `b` are one staff found twice."""
    space, off = min(a.sp, b.sp), abs(a.mid - b.mid)
    shared = min(a.x1, b.x1) - max(a.x0, b.x0)
    if shared > 0.8 * max(a.x1 - a.x0, b.x1 - b.x0):
        return off < OVER * space
    return off < LEVEL * space and _one_line(a, b, staves)


def joined(syms: list, staves: list) -> list:
    """`staves` with those of one height that meet, overlap or lie in one line as one."""
    out: list = []
    for staff in sorted(staves, key=lambda st: st.mid):
        twin = next((st for st in out if _same(st, staff, staves)), None)
        if twin is None:
            out.append(staff)
            continue
        more, less = (twin, staff) if twin.x1 - twin.x0 >= staff.x1 - staff.x0 else (staff, twin)
        bars: list[int] = []
        for i in sorted({*twin.bars, *staff.bars}, key=lambda i: syms[i].cx):
            if bars:
                a, b = syms[bars[-1]], syms[i]
                over = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
                if over > 0.5 * min(a.box[2] - a.box[0], b.box[2] - b.box[0]):
                    if b.p > a.p:
                        bars[-1] = i
                    continue
            bars.append(i)
        more.bars = bars
        more.x0, more.x1 = min(more.x0, less.x0), max(more.x1, less.x1)
        out[out.index(twin)] = more
    return sorted(out, key=lambda st: st.mid)


def opens_both(mask, a, b, left: int, right: int, least: float) -> bool:
    """Ink in one column from `left` to `right` comes from staff `a` to staff `b`, small holes and all.

    `least`: how much of the white between them such a column has to fill.
    """
    top, bottom = max(0, round(a.y1 + 1)), min(mask.shape[0], round(b.y0 - 1))
    tall = bottom - top
    for x in range(max(2, left), min(mask.shape[1] - 3, right) + 1):
        rows = mask[top:bottom, x - 2:x + 3].any(axis=1)
        inked = rows.nonzero()[0]
        if len(inked) < max(1, least * tall):
            continue
        holes = [after - before - 1 for before, after in zip(inked, inked[1:])]
        if (inked[0] <= SHORT * tall and tall - 1 - inked[-1] <= SHORT * tall
                and max(holes, default=0) <= HOLE * tall):
            return True
    return False


def patch(front) -> None:
    """Have copisteria's `front` put such pairs together as it finds staves, and
    take two staves for two systems where the ink between them opens only one."""
    boxes, ink, links = front._staves, front._ink_staves, front._ink_links

    def _ink_links(gray, syms, a, b, page_left):
        left, bars = links(gray, syms, a, b, page_left)
        if (front.INK_SPLIT <= left < front.INK_LINK and bars < 0.1
                and not front._braced(syms, a, b)
                and not opens_both(gray, a, b, *front._left_span(a, b, page_left), front.INK_SPLIT)):
            return 0.0, bars
        return left, bars

    def _staves(syms):
        return joined(syms, boxes(syms))

    def _ink_staves(gray, syms):
        found = ink(gray, syms)
        return joined(syms, found) if found else found

    front._staves, front._ink_staves, front._ink_links = _staves, _ink_staves, _ink_links
