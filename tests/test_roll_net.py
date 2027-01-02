"""The strokes of a roll read from the picture round a note's head
(`sheeets.roll_net`), on notes drawn here: staff, head, stem and strokes."""

import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image, ImageDraw

from sheeets import rhythm, roll_net

SPACE, X, Y = 20, 200, 200
BOX = (X - 13, Y - 10, X + 13, Y + 10)


def page(strokes=0, whole=False, black=False, z=False, slash=False, pale=0):
    """A note on the middle line, its stem up, as grey values."""
    im = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(im)
    for k in range(-2, 3):
        d.line((0, Y + k * SPACE, 400, Y + k * SPACE), fill=pale, width=2)
    if slash:
        d.polygon([(X - 16, Y + 18), (X - 8, Y + 18), (X + 16, Y - 18), (X + 8, Y - 18)], fill=pale)
        return np.asarray(im)
    d.ellipse(BOX, fill=pale)
    if not black:
        d.ellipse((X - 8, Y - 5, X + 8, Y + 5), fill=255)
    at = X if whole else X + 12
    if not whole:
        d.line((at, Y - 3, at, Y - 72), fill=pale, width=3)
    for k in range(strokes):
        y = Y - (30 if whole else 28) - 13 * k
        d.polygon([(at - 12, y + 5), (at + 12, y - 3), (at + 12, y - 10), (at - 12, y - 2)], fill=pale)
    if z:
        d.line((at - 9, Y - 48, at + 9, Y - 48), fill=pale, width=3)
        d.line((at + 9, Y - 48, at - 9, Y - 32), fill=pale, width=4)
        d.line((at - 9, Y - 32, at + 9, Y - 32), fill=pale, width=3)
    return np.asarray(im)


@pytest.mark.parametrize("how", [{}, {"black": True}, {"whole": True}])
def test_three_strokes_are_read_on_a_half_a_quarter_and_a_whole_note(how):
    assert roll_net.settled(0, page(3, **how), BOX, SPACE) == 3


def test_grey_strokes_the_rules_do_not_see_are_read():
    """A grey scan: nothing on it is darker than 150, where the rules take
    ink from 128 (126 and 081, 2027-01-02)."""
    assert roll_net.settled(0, page(3, pale=150), BOX, SPACE) == 3


def test_a_z_across_the_stem_is_a_buzz_roll():
    assert roll_net.settled(2, page(z=True), BOX, SPACE) == roll_net.BUZZ


@pytest.mark.parametrize("how", [{}, {"black": True}, {"whole": True}, {"slash": True}])
def test_a_note_without_strokes_is_given_none(how):
    assert roll_net.settled(0, page(0, **how), BOX, SPACE) is None


def test_a_stroke_counted_where_none_is_printed_is_taken_back():
    assert roll_net.settled(1, page(0), BOX, SPACE) == 0


def test_four_strokes_counted_stand():
    """The reader was not taught a four."""
    assert roll_net.settled(4, page(3), BOX, SPACE) is None


def _reading(value="half", **more):
    return {"tokens": {"1": {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": f"note_{value}", "det": f"note_{value}"},
                             "grace": {"v": "none"}, "stem": "up", "box": list(BOX), **more}}}


def test_the_reader_overrules_the_count_and_a_z_is_marked_as_one():
    said = _reading()
    gray = page(z=True)
    rhythm.rolled(said, gray < 128, gray)
    token = said["tokens"]["1"]
    assert token["buzz"] and token["roll"][0] == 1
    said = _reading()
    rhythm.rolled(said, page(3, pale=150) < 128, page(3, pale=150))
    assert said["tokens"]["1"]["roll"][0] == 3


def test_a_z_is_written_as_a_roll_that_is_not_measured():
    note = ET.fromstring("<note><type>half</type></note>")
    rhythm._tremolo(note, 0)
    mark = note.find("notations/ornaments/tremolo")
    assert (mark.get("type"), mark.text) == ("unmeasured", "0")
