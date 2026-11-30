"""The number printed on a tuplet figure, read off the picture.

Copisteria's detector has a class for a tuplet figure (`tupletNum`) that does
not say which number it saw.  The figures here are drawn with Pillow's own
font, in the size LilyPond prints them on a page at 300 dpi (about 27 px
tall, the staff space 22 px), and read with tesseract, which must be on PATH.
"""

import shutil

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from sheeets import tupletnum

needs_tesseract = pytest.mark.skipif(not shutil.which("tesseract"), reason="no tesseract")
HEAD = 28           # a notehead's width on such a page


def _figure(text, line_at=None):
    """A page with `text` at (100, 60), about 27 px tall; its box."""
    page = Image.new("L", (300, 160), 255)
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=34)
    draw.text((100, 60), text, fill=0, font=font)
    gray = np.array(page)
    ys, xs = np.nonzero(gray < 160)
    box = [xs.min() - 1, ys.min() - 1, xs.max() + 1, ys.max() + 1]
    if line_at is not None:
        gray[line_at:line_at + 2, :] = 0           # a staff line across the page
    return gray, box


@needs_tesseract
@pytest.mark.parametrize("digit", ["3", "5", "6", "7"])
def test_each_tuplet_number_is_read(digit):
    """On the 43 engraved percussion pieces (2026-11-14), of 270 figures whose
    number the key tells, 267 were read right and none wrong clean, and 256
    right and 2 wrong photocopied; the rest gave no answer."""
    gray, box = _figure(digit)
    assert tupletnum.read(gray, box, HEAD) == int(digit)


@needs_tesseract
def test_a_staff_line_through_the_figure_is_taken_out_before_it_is_read():
    """xylophone-03: a 3 printed on the top line of the staff read as 5 until
    the line was taken out of the crop."""
    gray, box = _figure("3")
    gray, _box = _figure("3", line_at=(box[1] + box[3]) // 2)
    assert tupletnum.read(gray, box, HEAD) == 3


def test_a_box_much_taller_than_a_figure_is_not_read():
    """timpani-06: a `tupletNum` box twice a figure's height stood on a roll's
    strokes and an arpeggio, and read as 5.  A figure is about a head's width
    tall and less wide."""
    gray = np.full((200, 200), 255, dtype=np.uint8)
    assert tupletnum.read(gray, [50, 20, 71, 75], HEAD) is None
    assert tupletnum.read(gray, [50, 20, 90, 47], HEAD) is None


@needs_tesseract
def test_a_box_with_nothing_in_it_gives_no_number():
    gray = np.full((200, 200), 255, dtype=np.uint8)
    assert tupletnum.read(gray, [50, 50, 70, 77], HEAD) is None
