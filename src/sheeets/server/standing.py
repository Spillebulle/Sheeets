"""Where the lines of a page stand, worked out rather than drawn (2026-12-22).

A press changes one line of a page.  Drawn alone that line is the page's own,
unit for unit (`desk.Desk.line`), so the page is known without drawing it
where three things are: that the lines still break where they did, that they
still fill the page as they did, and how far down each then stands.  All three
are the engraver's own arithmetic, read in Verovio 6.4.1's source and held
against its pages:

*   **Down** (`AlignSystemsFunctor`, `Page::JustifyVertically`): a line stands
    under the one before it by that one's height and a fixed space, and on a
    page that is filled (`justifyVertically`) what is left of the height goes
    between the lines, as much between each, in whole units.  So of a line that
    grew only by how much is needed, and of the page what it was with none
    of its lines spread, and where the last one ended (`plain`).
*   **Along** (`CastOffSystemsFunctor`): a bar goes to the next line where the
    natural widths from the line's first bar to it are more than the line
    has, or where the file breaks there and the line is `breaksSmartSb` full.

Whatever is not certain is None, and the page is drawn.  Units are the
engraver's, ten to a pixel.
"""

from __future__ import annotations

import re

from . import one_page

MARGIN = 500                    # Verovio's own, all round
# What stands between the end of the last line and the engraver's footer.
_FOOTER = 180
# How much lower and higher a page is tried to be sure that it holds the lines
# it holds (`viewer.Print.plain`), in pixels; and by how much, in units, its lines may then
# have grown or shrunk since.  The engraver fills a page with lines not yet
# drawn out to its width, a little higher or lower than they end up.
SPARE = 80
DRIFT = 400
# How much of a page's height may be spread between its lines
# (`justificationMaxVertical`); of its last page, of the height used.
_MOST = 0.2
# What the engraver adds to a line's width for the clef and key at its head,
# as they were at the last change of key or time on the page: nothing before
# the first one, then a clef, or a clef and a key's sign.  Found from where
# lines of made-up bars break, so each is known to a few units only.
_HEADS = {None: (0, 0), "time": (622, 680), "key": (879, 901)}
# How near its limit a line may be and still not be told by the file's break.
_NEAR = 700

_STAFF = re.compile(r'class="staff"[^>]*>\s*<path d="M(-?\d+) (-?\d+) L\s*(-?\d+) ')
_AT = re.compile(r"translate\((-?\d+)[, ]+(-?\d+)\)")


def unspread(height: int, lines: int | None = None) -> dict:
    """The engraver's options for a page drawn to be measured: nothing
    spread, a footer under the last line, and room for all of it; or only the
    first `lines` lines."""
    return {"justifyVertically": False, "adjustPageHeight": True, "footer": "always",
            "pageHeight": 2 * height, **({"systemMaxPerPage": lines} if lines else {})}


def foot(svg: str) -> int | None:
    """Where the last line of a page drawn `unspread` ends."""
    at = svg.rfind('class="pgFoot')
    found = _AT.search(svg, at) if at >= 0 else None
    return int(found.group(2)) - _FOOTER if found else None


def tops(svg: str) -> list[tuple[int, int]] | None:
    """The first bar of each line of a page and how far down its first staff begins."""
    out = []
    for system in one_page._SYSTEM.finditer(svg):
        bar = one_page._BAR.search(svg, system.end())
        staff = _STAFF.search(svg, system.end())
        if bar is None or staff is None:
            return None
        out.append((int(bar.group(1)), int(staff.group(2))))
    return out


def plain(svg: str) -> dict | None:
    """A page drawn `unspread`: {"tops", "foot"}."""
    found, end = tops(svg), foot(svg)
    return {"tops": [y for _bar, y in found], "first": [bar for bar, _y in found], "foot": end} if found and end is not None else None


def staves(svg: str, first: int) -> list[int] | None:
    """How far down each staff of the bar `first` begins."""
    for measure in one_page._MEASURE_AT.finditer(svg):
        named = one_page._BAR.search(measure.group())
        if named is None or int(named.group(1)) != first:
            continue
        after = one_page._MEASURE_AT.search(svg, measure.end())
        return [int(m.group(2)) for m in _STAFF.finditer(svg, measure.end(), after.start() if after else len(svg))] or None
    return None


def widths(svg: str) -> dict[int, tuple[int, int]]:
    """Where each bar begins and ends on a drawing with no line broken."""
    out = {}
    for measure in one_page._MEASURE_AT.finditer(svg):
        named, staff = one_page._BAR.search(measure.group()), _STAFF.search(svg, measure.end())
        if named and staff:
            out.setdefault(int(named.group(1)), (int(staff.group(1)), int(staff.group(3))))
    return out


def room(page: dict, height: int) -> int:
    """What a page `plain` leaves of its height (10 units a pixel)."""
    return 10 * height - 2 * MARGIN - page["foot"]


def spread(page: dict, height: int, last: bool, header: int = 0) -> list[int] | None:
    """Where the lines of a page stand once they are spread over it: `page`
    as `plain`, `height` in pixels, `last`: no page comes after it, `header`:
    what stands over its first line.  None where they do not fit."""
    left, down = room(page, height), page["tops"]
    if left < 0:
        return None
    if len(down) < 2 or not left:
        return list(down)
    whole = 10 * height
    # (as the engraver does it, in the same order: the last digit is its)
    most = _MOST * ((page["foot"] - header) / whole) if last else _MOST
    each = 1.0 / (len(down) - 1) * min(int(whole * most), left)
    out, moved = [], 0
    for k, y in enumerate(down):
        if k:
            moved = int(moved + each)
        out.append(y + moved)
    return out


def still_spread(before: dict, after: dict, height: int, last: bool, headed: bool, stood: list[int]) -> list[int] | None:
    """Where the lines of the page `after` stand, `before` being the page as
    it is shown, whose lines stand at `stood`: held against that first.
    `headed`: something may stand over its first line, whose height is only
    known from how they stood."""
    if not (last and headed):
        return spread(after, height, last) if spread(before, height, last) == stood else None
    # The heights of the head that would have the lines stand as they do.
    fits = [h for h in range(0, 4000, 5) if spread(before, height, last, h) == stood]
    if not fits:
        return None
    ends = [spread(after, height, last, h) for h in (max(fits[0] - 4, 0), fits[-1] + 4)]
    return ends[0] if ends[0] == ends[1] else None


def heads(measures: list, begins: int) -> dict[int, tuple[int, int]]:
    """What the engraver adds to a line's width at each bar, at least and at
    most: `measures` of every part, from the page's first, the piece's bar `begins`."""
    out, now = {}, _HEADS[None]
    for k, together in enumerate(zip(*measures)):
        said = [a for m in together for a in m.findall("attributes")]
        keys = [(key.findtext("fifths") or "").strip() for a in said for key in a.findall("key")]
        if k and (keys or any(a.find("time") is not None for a in said)):
            kind = _HEADS["key" if any(f not in ("0", "") for f in keys) else "time"]
            # (a key that is also said somewhere else, or not in every part: either)
            now = kind if len(set(keys)) < 2 else (_HEADS["time"][0], _HEADS["key"][1])
        elif k and any(child.tag != "clef" for a in said for child in a):
            now = (now[0], _HEADS["key"][1])                # (divisions alone may do it too)
        out[begins + k] = now
    return out


def headed_before(tree, first: int) -> bool:
    """Whether the engraver has come to add to its lines' widths (`heads`) by
    bar `first` of the piece, which a page drawn from there does not have."""
    return any(child.tag != "clef" for part in tree.getroot().findall("part")
               for m in part.findall("measure")[1:first + 1] for held in m.findall("attributes") for child in held)


def breaks_hold(bars: dict[int, tuple[int, int]], first: int, end: int, width: int, broken: set[int],
                head: dict[int, tuple[int, int]], last: bool) -> bool:
    """Whether a line that begins with bar `first` still ends before bar `end`
    and nowhere sooner, for certain: `bars` as `widths` of the line and the
    bar after it, `width` of the page in pixels, `broken` the bars the file
    begins a line with, `head` as `heads`, `last`: nothing comes after the line."""
    shown = sorted(b for b in bars if first <= b <= end)
    if first not in bars or (not last and end not in bars):
        return False
    across, begins = 10 * width - 2 * MARGIN, bars[first][0]
    full = 0.6 * across
    for b in shown[1:]:
        if b >= end:
            break
        if bars[b][1] - begins + head[b][1] > across or (b in broken and bars[b][0] - begins > full - _NEAR):
            return False
    if last:
        return True
    return bars[end][1] - begins + head[end][0] > across or (end in broken and bars[end][0] - begins > full + _NEAR)
