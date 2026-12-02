"""Barlines and hairpin tips of a drawn page, read off its lines (`vector`).

- `endings`: every barline that is not plain, with its style: a double one on
  a five-line staff or on one line (there it is two spaces tall, not four),
  and a final one, a thin line and a thick one.
- `plain_at`: one line alone at a place, which is a plain barline whatever
  the detector called it (a thick rest's own end stroke beside a barline is
  boxed as a double one).
- `rings`: the small circle at the tip of a hairpin that comes from nothing
  or goes to nothing (niente), a character that stands nowhere else.

Pure functions over a layer.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Callable, Mapping, Sequence

import numpy as np

from . import vector

LIGHT_LIGHT, LIGHT_HEAVY = "light-light", "light-heavy"


def uprights(layer: vector.Layer) -> list[tuple[float, float, float, float]]:
    """(left, right, top, bottom) of each upright line, thin or thick, five
    points tall at least and five thick at most."""
    point = layer.scale
    found = [(b.x0, b.x1, b.y0, b.y1) for b in layer.boxes if b.filled]
    found += [(s.x0 - s.width / 2, s.x0 + s.width / 2, min(s.y0, s.y1), max(s.y0, s.y1))
              for s in layer.strokes if abs(s.x1 - s.x0) < 0.5 * point]
    return sorted((u for u in found if u[3] - u[2] >= 5 * point and u[1] - u[0] <= 5 * point),
                  key=lambda u: (u[2], u[0]))


def _repeat_dots(layer: vector.Layer, x: float, top: float, bottom: float) -> bool:
    """Two like characters beside `x`, one over another, inside the staff:
    the dots of a repeat sign."""
    height = bottom - top
    here = defaultdict(list)
    for g in layer.glyphs:
        if x - 0.4 * height <= g.x <= x and top <= g.y <= bottom + 0.1 * height:
            here[(g.key, round(g.x / (0.05 * height)))].append(g.y)
    return any(len(ys) == 2 for ys in here.values())


def endings(layer: vector.Layer) -> list[tuple[float, float, float, str]]:
    """(x of the right line's middle, top, bottom, style) of each double and
    each final barline: two upright lines level at both ends, side by side.

    Both thin, of one thickness: a double one.  On a five-line staff (twelve
    points tall at least) they may be five points apart.  On one line the
    barline is as tall as a thick rest's end stroke, which stands beside a
    plain barline at the end of every such rest (1.05 spaces off on a drawn
    part, the double barline's two lines 0.53), so there they have to be
    within two fifths of their height.  Thin, then one twice as thick and
    more than a point: a final one, unless repeat dots stand before it."""
    point = layer.scale
    lines = uprights(layer)
    out = []
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            if b[2] - a[2] > point:
                break
            left, right = (a, b) if a[0] <= b[0] else (b, a)
            if abs(a[3] - b[3]) >= point:
                continue
            tall, thin, second = a[3] - a[2], left[1] - left[0], right[1] - right[0]
            apart, between = right[0] - left[0], right[0] - left[1]
            if max(thin, second) <= 1.5 * point and abs(thin - second) < 0.2 * point:
                most = 5 * point if tall >= 12 * point else 0.4 * tall
                if 0.5 * point < apart < most:
                    out.append(((right[0] + right[1]) / 2, a[2], a[3], LIGHT_LIGHT))
            elif thin <= 1.5 * point and second >= max(2 * thin, 1.2 * point) \
                    and 0 < between < min(5 * point, 0.4 * tall) \
                    and not _repeat_dots(layer, left[0], a[2], a[3]):
                out.append(((right[0] + right[1]) / 2, a[2], a[3], LIGHT_HEAVY))
    return out


def plain_at(layer: vector.Layer, x: float, top: float, bottom: float, space: float) -> bool:
    """Whether one thin line and no other ends a bar at `x` on the staff from
    `top` to `bottom`: of the uprights two spaces tall at least, on the
    staff's middle, within a space and a half of `x`, the only one that is
    not a thick rest's end stroke (those stand at the ends of its bar)."""
    middle = (top + bottom) / 2
    near = [u for u in uprights(layer) if abs((u[0] + u[1]) / 2 - x) <= 1.5 * space
            and abs((u[2] + u[3]) / 2 - middle) <= 0.5 * space and u[3] - u[2] >= 1.8 * space]
    ends = [end for s in layer.slabs if s.x1 - s.x0 >= 2 * space and s.thick >= 0.3 * space
            and abs(s.y - middle) < space for end in (s.x0, s.x1)]
    alone = [u for u in near
             if not any(u[0] - 0.15 * space <= end <= u[1] + 0.15 * space for end in ends)]
    return len(alone) == 1 and alone[0][1] - alone[0][0] <= 0.3 * space


def _ring(grey: np.ndarray, space: float) -> bool:
    """A closed ring in the middle of the picture: white that no path leads
    out of, a tenth to two thirds of a space across and about round."""
    from scipy import ndimage

    ink = grey < 128
    rows, columns = ink.shape
    labels, _n = ndimage.label(~ink)
    border = set(labels[0]) | set(labels[-1]) | set(labels[:, 0]) | set(labels[:, -1])
    middle = labels[rows * 3 // 8:rows * 5 // 8 + 1, columns * 3 // 8:columns * 5 // 8 + 1]
    for label in set(middle.ravel().tolist()) - {0} - border:
        yy, xx = np.nonzero(labels == label)
        tall, wide = int(np.ptp(yy)) + 1, int(np.ptp(xx)) + 1
        if min(tall, wide) >= 0.1 * space and max(tall, wide) <= 0.67 * space \
                and 0.6 <= tall / wide <= 1.67:
            return True
    return False


def rings(drawn: Mapping[int, vector.Layer], tips: Sequence[tuple[int, float, float, bool]],
          spaces: Mapping[int, float], look: Callable | None) -> set[int]:
    """Which hairpins have the small circle of niente at their closed end:
    indexes into `tips` (page, x, y, whether the hairpin opens to the right).

    A character is that circle where every glyph of it on the pages stands
    against a tip, on the hairpin's own axis, and is a ring when it is drawn
    large.  (A dynamic's letter before a hairpin stands elsewhere too.)"""
    if look is None:
        return set()
    at: dict[tuple, list[tuple[int, vector.Glyph, int]]] = defaultdict(list)
    count: dict[tuple, int] = defaultdict(int)
    for page, layer in drawn.items():
        space = spaces.get(page)
        mine = [(n, x, y, grows) for n, (p, x, y, grows) in enumerate(tips) if p == page]
        for g in layer.glyphs:
            count[g.key] += 1
            for n, x, y, grows in mine if space else ():
                if abs((g.right if grows else g.x) - x) <= 0.5 * space \
                        and abs(g.y - y) <= 0.5 * space and g.right - g.x <= 1.5 * space:
                    at[g.key].append((n, g, page))
                    break
    out: set[int] = set()
    for key, found in at.items():
        if len(found) < count[key]:
            continue
        good = []
        for _n, g, page in found:
            space, x = spaces[page], (g.x + g.right) / 2
            grey = look(page, x - 0.8 * space, g.y - 0.8 * space,
                        x + 0.8 * space, g.y + 0.8 * space)
            good.append(_ring(grey, grey.shape[1] / 1.6))
        if all(good):
            out.update(n for n, _g, _page in found)
    return out
