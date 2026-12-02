"""The head that is a circle with a cross in it, on pictures drawn here."""
from __future__ import annotations

from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from PIL import Image, ImageDraw

from sheeets import drawn_heads, places, vector

WIDE, TALL = 80, 66


def _head(shape, line=True, tilt=20):
    """One head's box, large, with a staff line through its middle or not."""
    big = Image.new("L", (3 * WIDE, 3 * WIDE), 255)
    draw, mid = ImageDraw.Draw(big), 1.5 * WIDE
    box = [mid - 37, mid - 30, mid + 37, mid + 30]
    if shape in ("circled", "ring", "slashed"):
        draw.ellipse(box, outline=0, width=6)
    if shape in ("circled", "cross"):
        draw.line([mid - 24, mid - 21, mid + 24, mid + 21], fill=0, width=6)
    if shape in ("circled", "cross", "slashed"):
        draw.line([mid - 24, mid + 21, mid + 24, mid - 21], fill=0, width=6)
    if shape == "black":
        draw.ellipse(box, fill=0)
    if shape == "diamond":
        draw.polygon([(mid - 37, mid), (mid, mid - 30), (mid + 37, mid), (mid, mid + 30)],
                     outline=0, width=9)
    big = big.rotate(tilt if shape != "diamond" else 0, fillcolor=255)
    if line:
        ImageDraw.Draw(big).line([0, mid, 3 * WIDE, mid], fill=0, width=6)
    return np.asarray(big.crop((int(mid - WIDE / 2), int(mid - TALL / 2),
                                int(mid + WIDE / 2), int(mid + TALL / 2))))


@pytest.mark.parametrize("line", [True, False])
@pytest.mark.parametrize("tilt", [0, 20])
def test_a_cross_in_a_ring_is_seen_with_a_staff_line_through_it_or_not(line, tilt):
    assert drawn_heads.circled_cross(_head("circled", line, tilt))


@pytest.mark.parametrize("line", [True, False])
@pytest.mark.parametrize("shape", ["ring", "slashed", "cross", "black", "diamond"])
def test_a_plain_hollow_head_a_stroke_a_bare_cross_and_a_diamond_are_not_one(shape, line):
    assert not drawn_heads.circled_cross(_head(shape, line))


def _written(shapes, monkeypatch, kind="whole"):
    """A bar a head, all one character, each looking as `shapes` says."""
    glyphs, bars, notes = [], [], ""
    for n, _shape in enumerate(shapes):
        x = 100 + 100 * n
        token = {"cls": {"v": f"note_{kind}", "p": 1.0}, "real": {"p": 1.0, "det": 0.99},
                 "grace": {"v": "none"}, "pos": {"v": 0}, "box": [x, 95, x + 14, 106]}
        glyphs.append(vector.Glyph("Perc", 89, x, 100, 40, x + 16))
        bars.append(places.Bar(0, n, x - 20, x + 80, 80, 120, [token]))
        notes += (f'<measure number="{n + 1}">' + ("<attributes><divisions>4</divisions></attributes>"
                                                  if not n else "")
                  + "<note><pitch><step>B</step><octave>4</octave></pitch><duration>16</duration>"
                    f"<voice>1</voice><type>{kind}</type></note></measure>")
    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list>'
        f'<part id="P1">{notes}</part></score-partwise>'))
    monkeypatch.setattr(places, "on_page", lambda *_args: bars)
    spans = [SimpleNamespace(page=1, first_measure=0, measures=len(shapes))]
    found = drawn_heads.as_printed(tree, spans, {}, {1: vector.Layer(glyphs)},
                                   lambda _p, x0, *_rest: _head(shapes[int(x0 - 95) // 100]))
    return [n.findtext("notehead") for n in tree.iter("note")], found


def test_the_whole_notes_of_that_character_are_written_with_the_head(monkeypatch):
    """Nine whole notes and a half note of a drawn part were plain in the file."""
    heads, found = _written(["circled", "circled"], monkeypatch)
    assert heads == ["circle-x", "circle-x"]
    assert len(found) == 2 and all(f["resolved"] for f in found)


def test_a_character_seen_once_or_unlike_itself_is_left_alone(monkeypatch):
    assert _written(["circled"], monkeypatch) == ([None], [])
    assert _written(["circled", "ring"], monkeypatch) == ([None, None], [])
