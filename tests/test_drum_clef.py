"""A percussion clef printed small at the end of a bar, found by its shape.

On the owner's pieces 32 were found and all 32 are printed there; the first
engine had seen 3 of them (2027-01-01; `NOTES.md`, "Clefs after a bar's rest").
"""
import numpy as np
import pytest

from sheeets import drum_clef

TOP, SPACE = 100, 10


def page():
    gray = np.full((240, 600), 255, dtype=np.uint8)
    for k in range(5):
        gray[TOP + SPACE * k, :] = 0
    return gray


def stroke(gray, x, wide, top=0.0, bottom=4.0):
    gray[int(TOP + top * SPACE):int(TOP + bottom * SPACE) + 1, x:x + wide] = 0


def clef(gray, x):
    stroke(gray, x, 4, 1, 3)
    stroke(gray, x + 7, 4, 1, 3)
    return gray


def reading(*boxes):
    return {"tokens": {str(k): {"box": list(box), "cls": {"v": "barLine"}, "real": {}}
                       for k, box in enumerate(boxes)}}


BARLINES = [(x, TOP, x + 2, TOP + 4 * SPACE) for x in (100, 300, 500)]


def found(gray, boxes=BARLINES):
    read = reading(*boxes)
    drum_clef.mark(read, gray)
    return [k for k, t in read["tokens"].items() if t.get("drums")]


def test_two_short_thick_bars_before_a_barline_are_a_percussion_clef():
    gray = page()
    stroke(gray, 300, 2)
    assert found(clef(gray, 282)) == ["1"]


def test_a_clef_printed_smaller_where_it_changes_inside_a_line_is_found():
    """1.6 spaces tall: 32 of 45 clefs of real parts were missed for it, and
    the notes after them got the pitches of the clef before, with no question."""
    gray = page()
    stroke(gray, 300, 2)
    for x in (282, 289):
        stroke(gray, x, 4, 1.2, 2.8)
    assert found(gray) == ["1"]


def test_a_clef_the_engine_boxed_as_the_barline_is_still_one():
    gray = clef(page(), 290)
    boxes = [BARLINES[0], (290, TOP + SPACE, 301, TOP + 3 * SPACE), BARLINES[2]]
    assert found(gray, boxes) == ["1"]


@pytest.mark.parametrize("what", ["nothing", "a double barline", "one bar alone", "a thick rest", "two stems"])
def test_other_uprights_are_no_clef(what):
    gray = page()
    stroke(gray, 300, 2)
    if what == "a double barline":
        stroke(gray, 288, 4), stroke(gray, 295, 4)
    elif what == "one bar alone":
        stroke(gray, 285, 4, 1, 3)
    elif what == "a thick rest":
        stroke(gray, 200, 90, 1.6, 2.4)
        stroke(gray, 288, 2, 1, 3)
    elif what == "two stems":
        stroke(gray, 282, 1, 1, 3), stroke(gray, 289, 1, 1, 3)
    assert found(gray) == []
