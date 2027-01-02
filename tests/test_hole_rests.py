"""The printed rest that fills a hole in a bar, known by the shape of the
page's own rests (`sheeets.hole_rests`)."""

from fractions import Fraction
from types import SimpleNamespace

import numpy as np
from sheeets import hole_rests, holes
from sheeets.transcribe import Doubt

from test_gap_fill import score
from test_holes import SPANS, WHOLE

SPACE, TOP = 20, 100
# Strokes of a made-up rest, in staff spaces: (x0, x1, y0, y1).
QUARTER = ((0.3, 0.6, 0.5, 1.5), (0.5, 1.0, 1.4, 1.9), (0.2, 0.7, 1.9, 2.3), (0.1, 0.4, 2.3, 3.2))
EIGHTH = ((0.0, 0.4, 1.0, 1.4), (0.3, 0.9, 1.3, 1.5), (0.6, 0.8, 1.5, 3.0))
HEAD = ((0.0, 1.2, 1.5, 2.5),)


def page(*signs):
    """(a staff with `signs`, each (strokes, x in spaces); their boxes)."""
    gray = np.full((300, 1000), 255, dtype=np.float32)
    for k in range(5):
        gray[TOP + k * SPACE - 1:TOP + k * SPACE + 2] = 0
    boxes = []
    for strokes, x in signs:
        for x0, x1, y0, y1 in strokes:
            gray[int(TOP + y0 * SPACE):int(TOP + y1 * SPACE), int((x + x0) * SPACE):int((x + x1) * SPACE)] = 0
        boxes.append([(x + min(s[0] for s in strokes)) * SPACE, TOP + min(s[2] for s in strokes) * SPACE,
                      (x + max(s[1] for s in strokes)) * SPACE, TOP + max(s[3] for s in strokes) * SPACE])
    return gray, boxes


def token(name, box, onset=None):
    return {"cls": {"v": name}, "det": {"cls": name}, "real": {"v": 1.0, "det": 0.9}, "box": box, "onset": onset}


def own(strokes, x=0):
    gray, [box] = page((strokes, x))
    x0, y0, x1, y1 = map(int, box)
    return [gray[y0:y1, x0:x1]]


SHAPES = {"rest_quarter": own(QUARTER), "rest_eighth": own(EIGHTH)}


def bar(boxes, *onsets):
    """A bar from x = 0 to 40 spaces whose reader has heads at `boxes`."""
    return SimpleNamespace(box=(0, TOP, 40 * SPACE, TOP + 4 * SPACE),
                           tokens=[token("note_quarter", box, onset) for box, onset in zip(boxes, onsets)])


def test_a_rest_between_two_notes_is_found_by_its_shape():
    gray, boxes = page((HEAD, 3), (HEAD, 20), (QUARTER, 11))
    assert hole_rests.printed(gray, bar(boxes, 0, 2), Fraction(1), Fraction(2), SHAPES) == ["rest_quarter"]
    assert not hole_rests.absent(gray, bar(boxes, 0, 2), Fraction(1), Fraction(2), SHAPES)


def test_two_rests_fill_a_hole_as_long_as_both():
    gray, boxes = page((HEAD, 3), (HEAD, 30), (EIGHTH, 11), (QUARTER, 18))
    held = bar(boxes, 0, 2.5)
    assert hole_rests.printed(gray, held, Fraction(1), Fraction(5, 2), SHAPES) == ["rest_eighth", "rest_quarter"]
    assert hole_rests.printed(gray, held, Fraction(1), Fraction(3), SHAPES) is None


def test_a_rest_that_does_not_fill_the_hole_is_not_written():
    gray, boxes = page((HEAD, 3), (HEAD, 20), (EIGHTH, 11))
    assert hole_rests.printed(gray, bar(boxes, 0, 2), Fraction(1), Fraction(2), SHAPES) is None


def test_anything_else_printed_in_the_hole_leaves_it():
    """A note nobody read beside the rest."""
    gray, boxes = page((HEAD, 3), (HEAD, 30), (QUARTER, 11), (HEAD, 20))
    del boxes[2:]
    assert hole_rests.printed(gray, bar(boxes, 0, 2), Fraction(1), Fraction(2), SHAPES) is None


def test_a_hole_the_reader_has_something_in_is_left():
    gray, boxes = page((HEAD, 3), (HEAD, 20), (QUARTER, 11))
    assert hole_rests.printed(gray, bar(boxes, 0, 1.5), Fraction(1), Fraction(2), SHAPES) is None


def notes(tree, k):
    return [("f" if n.tag == "forward" else "r" if n.find("rest") is not None else "n", int(n.findtext("duration")))
            for n in tree.getroot().findall("part/measure")[k] if n.tag in ("note", "forward")]


def test_the_rest_takes_its_part_of_what_the_voice_steps_over():
    tree = score([("n", "C", 4), ("f", 12)])
    measure = tree.getroot().find("part/measure")
    assert hole_rests.write(measure, 1, 4, Fraction(2), ["rest_quarter"])
    assert notes(tree, 0) == [("n", 4), ("f", 4), ("r", 4), ("f", 4)]
    assert measure.findall("note")[1].findtext("type") == "quarter"
    assert not hole_rests.write(measure, 1, 4, Fraction(0), ["rest_quarter"])


class Shown:
    def __init__(self, names=None, none=False):
        self.names, self.none = names, none

    def printed(self, *_hole):
        return self.names

    def absent(self, *_hole):
        return self.none


def test_a_printed_rest_is_written_and_nothing_asked():
    tree = score([("n", "C", 8), ("f", 4), ("n", "C", 4)], [("n", "A", 16)])
    [found] = holes.as_printed(tree, SPANS, [], Shown(["rest_quarter"]))
    assert found["resolved"] and "beat 3 to 4" in found["detail"]
    assert notes(tree, 0) == [("n", 8), ("r", 4), ("n", 4)]


def test_like_bars_fill_no_quarter_rest_where_none_is_printed():
    """A half note and two signs for the bar before were filled with two
    quarter rests each, from bars that held nothing else alike (2027-01-02)."""
    hole = [("n", "C", 8), ("f", 4), ("n", "C", 4)]
    like = [("n", "C", 8), ("r", 4), ("n", "C", 4)]
    tree = score(like, hole)
    [found] = holes.as_printed(tree, SPANS, [], Shown(none=True))
    assert not found["resolved"] and notes(tree, 1) == [("n", 8), ("f", 4), ("n", 4)]
    assert "rest" in found["suggestions"][0]
    tree = score(like, hole)
    holes.as_printed(tree, SPANS, [], Shown())
    assert notes(tree, 1)[1] == ("r", 4)


def test_a_rest_of_the_second_reading_that_is_printed_is_not_asked_about():
    doubt = Doubt("second-reading-differs", "left part of this bar unread (nothing written where rest@2+1 stand in "
                  "its second reading)", part="P1", measure=1, resolved=holes.gap_fill.RESOLVED)
    holes.as_printed(score(WHOLE, [("n", "C", 8), ("r", 4), ("r", 4)]), SPANS, [doubt], Shown(["rest_quarter"]))
    assert doubt.resolved
