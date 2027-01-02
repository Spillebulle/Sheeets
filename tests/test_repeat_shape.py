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


@pytest.mark.parametrize("half", [6, 7, 8, 9])
def test_a_thick_stroke_is_taken_at_its_own_slope_and_not_at_the_first_that_is_dark(half):
    """Of two signs side by side on one printed line, alike to the pixel, the
    second was not found: a thick stroke is as dark at half its slope."""
    page = _staff()
    _sign(page, half=half, off=18)
    ink = page[TOP - 2:TOP + 4 * SPACE + 3] < 128
    for k in range(5):
        ink[k * SPACE:k * SPACE + 6, :130] = ink[k * SPACE:k * SPACE + 6, 170:] = False
    ink[:, :60] = ink[:, 240:] = False
    _x, slope = repeat_shape._stroke(ink, MIDDLE - TOP + 2, SPACE)[0]
    assert abs(slope - 0.9) <= 0.15 and _find(page) is not None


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


def _long(strokes, tilt=0.0, half=6, apart=22, run=18):
    page = _staff(tilt=tilt)
    x = 150
    page[TOP:TOP + 4 * SPACE + 2, x:x + 3] = 0
    for s in range(strokes):
        _stroke(page, x + 1 + apart * (s - (strokes - 1) / 2), half, run=run)
    out = apart * (strokes - 1) / 2 + 16
    _disc(page, x + 1 - out, MIDDLE - 9, 5)
    _disc(page, x + 1 + out, MIDDLE + 11, 5)
    return page


def _across(page, boxed=False):
    return repeat_shape.across(page, (150, 153), LEFT, RIGHT, TOP, TOP + 4 * SPACE, boxed)


@pytest.mark.parametrize("strokes, tilt", [(2, 0.0), (2, 0.02), (4, 0.0)])
def test_a_sign_across_a_barline_repeats_as_many_bars_as_it_has_strokes(strokes, tilt):
    assert _across(_long(strokes, tilt)) == strokes


def test_strokes_a_pen_ran_together_are_two_bars_where_the_detector_saw_the_sign():
    page = _long(2, half=11, apart=20)
    assert _across(page) is None and _across(page, boxed=True) == 2


def test_a_thick_stroke_taken_for_a_barline_is_no_sign_across_one():
    page = _staff()
    _sign(page)
    assert _across(page, boxed=True) is None


def test_a_barline_with_notes_either_side_has_no_sign_across_it():
    page = _staff()
    page[TOP:TOP + 4 * SPACE + 2, 150:153] = 0
    for x in (120, 180):
        _disc(page, x, MIDDLE, 9)
        page[MIDDLE - 60:MIDDLE, x + 8:x + 10] = 0
    assert _across(page) is None and _across(page, boxed=True) is None


def _box(x=150, reach=32):
    return (x - reach, TOP + 10, x + reach, TOP + 70)


def _slashed(page):
    return repeat_shape.slashed(page, _box(), TOP, TOP + 4 * SPACE)


@pytest.mark.parametrize("half, dot, off", [(6, 5, 16), (9, 7, 13)])     # engraved; a pen's, the dots run in
def test_a_box_with_a_slanting_stroke_is_a_repeat_sign_whatever_it_was_called(half, dot, off):
    page = _staff()
    _sign(page, half=half, dot=dot, off=off)
    assert _slashed(page)


def test_a_rest_of_many_bars_has_no_slanting_stroke():
    thick, old = _staff(), _staff()
    thick[MIDDLE - 7:MIDDLE + 8, 110:190] = 0
    old[TOP + SPACE:TOP + 3 * SPACE, 125:140] = 0       # six bars: a block for four and one for two,
    old[TOP + SPACE:TOP + 2 * SPACE, 155:170] = 0       # which was taken for a slant until it was asked to lean
    assert not _slashed(thick) and not _slashed(old)


def test_a_two_bar_sign_whose_strokes_ran_together_needs_the_detectors_word():
    page = _staff()
    page[TOP:TOP + 4 * SPACE, 149:152] = 0
    for x in (139, 161):
        _stroke(page, x, 4)
    at = ((149, 152), LEFT, RIGHT, TOP, TOP + 4 * SPACE)
    assert repeat_shape.across(page, *at, boxed=True) == 2
