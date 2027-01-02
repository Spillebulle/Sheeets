"""The number over a long rest, read from the whole window over it.

The numbers here are drawn from the free fonts' digits in `digit_shapes`;
what it does on real pages is in `NOTES.md`, "A reader for the number over a rest".
"""

import base64

import numpy as np
import pytest

from sheeets import count_net
from sheeets.digit_shapes import SHAPES
from sheeets.digits import SIZE

SPACE, TOP = 20.0, 200.0


def page(number: str = "", at: float = 300.0, foot: float = TOP - 8, tall: int = 36, font: int = 0):
    """A staff's lines and `number` in a music font, its middle at `at` and its foot at `foot`."""
    from PIL import Image

    out = np.full((400, 600), 255, dtype=np.uint8)
    for k in range(5):
        y = int(TOP + k * SPACE)
        out[y - 1:y + 2] = 0
    names = list(dict.fromkeys(name for name, *_ in SHAPES))
    pieces = []
    for digit in number:
        packed = next(p for name, d, p in SHAPES if name == names[font] and int(d) == int(digit))
        bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:SIZE * SIZE].reshape(SIZE, SIZE)
        ys, xs = np.nonzero(bits)
        cut = Image.fromarray(bits[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255)
        pieces += [np.asarray(cut.resize((max(2, cut.width * tall // cut.height), tall), Image.BICUBIC)), np.zeros((tall, 3))]
    if pieces:
        ink = np.concatenate(pieces[:-1], axis=1)
        y, x = int(foot - tall), int(at - ink.shape[1] / 2)
        part = out[y:y + tall, x:x + ink.shape[1]]
        part[ink > 128] = 0
    return out


@pytest.mark.parametrize("number", ["2", "3", "7", "8", "12", "16", "24", "50"])
def test_a_number_over_the_staff_is_read(number):
    read, sure = count_net.read(count_net.window(page(number), 300, TOP, SPACE))
    assert read == int(number) and sure > .9


def test_a_number_the_top_line_goes_through_is_read():
    read, _sure = count_net.read(count_net.window(page("12", foot=TOP + 12), 300, TOP, SPACE))
    assert read == 12


def test_nothing_over_a_rest_is_no_number():
    assert count_net.read(count_net.window(page(), 300, TOP, SPACE))[0] is None


def test_a_window_past_the_pages_edge_is_white_there():
    picture = count_net.window(page(), 5, TOP, SPACE)
    assert picture.shape == (count_net.H, count_net.W) and (picture[:, :20] == 255).all()
