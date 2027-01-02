"""The number over a long rest, read from the whole window over it.

The numbers here are drawn from the free fonts' digits in `digit_shapes`;
what it does on real pages is in `NOTES.md`, "A reader for the number over a rest".
"""

import base64

import numpy as np
import pytest

from sheeets import barnum, count_net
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


def _resting(thick=True):
    """A staff with a long rest's thick bar on it, or a plain bar."""
    gray = np.full((240, 300), 255, dtype=np.uint8)
    for k in range(5):
        gray[120 + 10 * k] = 0
    if thick:
        gray[137:144, 60:140] = 0
    return gray


def _told(monkeypatch, *answers):
    """The network giving these answers, one a window, the last for ever."""
    left = list(answers)
    monkeypatch.setattr(count_net, "read", lambda _w: left.pop(0) if len(left) > 1 else left[0])


BOX = (60, 135, 140, 145)


def test_a_number_two_readers_give_is_not_asked_about(monkeypatch):
    _told(monkeypatch, (7, 0.6))
    said = barnum.seen_whole(_resting(), BOX, 120.0, 10.0, barnum.CountByOne(7))
    assert said == 7 and not isinstance(said, barnum.CountByOne)


def test_where_the_readers_differ_the_networks_number_is_asked_about(monkeypatch):
    """A copyist's 3 read as a 5: the network was right in all eight."""
    _told(monkeypatch, (3, 0.9))
    said = barnum.seen_whole(_resting(), BOX, 120.0, 10.0, 5)
    assert said == 3 and isinstance(said, barnum.CountByOne)


def test_a_number_nobody_else_read_is_taken_over_a_thick_line_only(monkeypatch):
    """Over one bar of rest a bar number may stand."""
    _told(monkeypatch, (12, 0.95))
    assert barnum.seen_whole(_resting(), BOX, 120.0, 10.0, None) == 12
    assert barnum.seen_whole(_resting(), BOX, 120.0, 10.0, barnum.NOTHING) == 12
    assert barnum.seen_whole(_resting(thick=False), BOX, 120.0, 10.0, None) is None


def test_half_a_number_in_the_windows_corner_is_not_a_number(monkeypatch):
    """The 6 of a 16 that stood left of its rest was read as 6, 0.94 sure."""
    _told(monkeypatch, (6, 0.94), (None, 0.5))
    assert barnum.seen_whole(_resting(), BOX, 120.0, 10.0, None) is None


def test_an_unsure_network_changes_nothing(monkeypatch):
    _told(monkeypatch, (3, 0.7))
    assert barnum.seen_whole(_resting(), BOX, 120.0, 10.0, 5) == 5
    assert barnum.seen_whole(_resting(), BOX, 120.0, 10.0, None) is None
