"""The one-bar repeat sign known by its own shape, on drawn staves.

Measured on the 153 allowed server pieces and the pieces' own readings
(`NOTES.md`, "Repeat signs known by their shape"): on real scans a page often
has no sign the detector was sure of, or prints each a little differently.
"""

import numpy as np
import pytest

from sheeets import repeat_shape

TOP, SPACE, LEFT, RIGHT = 60, 20, 40, 260
MIDDLE = TOP + 2 * SPACE


def _staff(line=2, tilt=0.0):
    page = np.full((200, 320), 255.0, dtype=np.float32)
    for k in range(5):
        for x in range(10, 310):
            y = int(round(TOP + k * SPACE + tilt * (x - 150)))
            page[y:y + line, x] = 0
    for x in (LEFT - 3, RIGHT):
        page[TOP:TOP + 4 * SPACE + 2, x:x + 3] = 0
    return page


def _disc(page, x, y, r):
    yy, xx = np.ogrid[:page.shape[0], :page.shape[1]]
    page[(yy - y) ** 2 + (xx - x) ** 2 <= r * r] = 0


def _stroke(page, x, half=6, rise=20, run=18):
    for t in np.linspace(-1, 1, 400):
        cx, cy = x + run * t, MIDDLE + 1 - rise * t
        page[int(round(cy)), int(cx - half):int(cx + half) + 1] = 0


def _sign(page, x=150, half=6, dot=5, off=16):
    _stroke(page, x, half)
    _disc(page, x - off, MIDDLE - 9, dot)
    _disc(page, x + off, MIDDLE + 11, dot)


def _find(page):
    return repeat_shape.find(page, LEFT, RIGHT, TOP, TOP + 4 * SPACE)


@pytest.mark.parametrize("line, tilt, half, dot, off", [
    (2, 0.0, 6, 5, 16),      # an engraved one
    (2, 0.0, 3, 4, 14),      # a thin stroke and small dots
    (6, 0.0, 6, 5, 15),      # lines a photocopy has thickened, the dots run into them
    (3, 0.03, 7, 6, 14),     # a crooked page, the dots run into the stroke
])
def test_a_stroke_with_a_dot_either_side_is_the_repeat_sign(line, tilt, half, dot, off):
    page = _staff(line, tilt)
    _sign(page, half=half, dot=dot, off=off)
    found = _find(page)
    assert found is not None and 110 < found[0] < 150 < found[1] < 190


def test_an_empty_bar_and_a_whole_rest_are_not_the_sign():
    page = _staff()
    assert _find(page) is None
    page[TOP + SPACE:TOP + SPACE + 10, 138:162] = 0
    assert _find(page) is None


def test_a_slash_without_dots_is_not_the_sign():
    """Slashes on the staff say "fill in", a beat each."""
    page = _staff()
    _stroke(page, 150)
    assert _find(page) is None


def test_a_stroke_falling_to_the_right_is_not_the_sign():
    page = _staff()
    _sign(page)
    page[TOP:TOP + 4 * SPACE + 2] = page[TOP:TOP + 4 * SPACE + 2][::-1]
    assert _find(page) is None


def test_two_strokes_are_not_the_one_bar_sign():
    page = _staff()
    _stroke(page, 142)
    _stroke(page, 164)
    _disc(page, 126, MIDDLE - 9, 5)
    _disc(page, 180, MIDDLE + 11, 5)
    assert _find(page) is None


def test_the_half_of_a_longer_sign_that_stands_on_the_barline_is_not_the_sign():
    """A four-bar sign on the barline shows its last stroke and dot in the
    bar after it: two such bars of one real part."""
    page = _staff()
    _sign(page, x=LEFT + 18)
    assert _find(page) is None


def test_a_note_beside_the_sign_is_something_else():
    page = _staff()
    _sign(page, x=120)
    _disc(page, 220, MIDDLE, 9)
    page[MIDDLE - 60:MIDDLE, 228:230] = 0
    assert _find(page) is None


def test_dirt_by_the_outer_lines_is_looked_past():
    page = _staff()
    _sign(page)
    page[TOP - 2:TOP + 8, 80:90] = 0
    assert _find(page) is not None
