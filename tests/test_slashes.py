"""Rhythm slashes written as slashes, on drawn staves (as `test_repeat_ink`)."""

from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sheeets import slashes
from sheeets.transcribe import Doubt, PageRead
from test_repeat_ink import (A, MIDDLE, SPACE, TOP, _n, _note, _page, _reading, _score,
                             _sign, _token)


def _slash(page, x):
    for t in np.linspace(-1, 1, 200):
        cx, cy = x + 15 * t, MIDDLE + 1 - 19 * t
        page[int(cy) - 2:int(cy) + 3, int(cx) - 3:int(cx) + 4] = 0
    return [x - 18, MIDDLE - 20, x + 18, MIDDLE + 22]


def _place(x0, x1):
    return x0, x1, TOP, TOP + 4 * SPACE


def _run(tree, page, *bars, doubts=None):
    count = len(tree.getroot().find("part").findall("measure"))
    doubts = [] if doubts is None else doubts
    spans = [PageRead(page=1, first_measure=0, measures=count, parts=1)]
    done = slashes.as_printed(tree, spans, {1: (_reading(*bars), page)}, doubts)
    return done, doubts


def _heads(tree, index):
    return [(n.findtext("unpitched/display-step") or "r", n.findtext("notehead"), n.findtext("type"),
             n.findtext("stem"))
            for n in tree.getroot().find("part").findall("measure")[index].findall("note")]


BEAT = ("B", "slash", "quarter", "none")


def test_four_strokes_and_nothing_else_are_beats():
    page = _page()
    for x in (450, 515, 580, 645):
        _slash(page, x)
    assert len(slashes.beats(page, *_place(403, 700))) == 4
    assert slashes.beats(page, *_place(703, 1000)) == []


@pytest.mark.parametrize("what", ["sign", "note", "rest"])
def test_a_bar_that_holds_anything_else_is_not_beats(what):
    page = _page()
    if what == "sign":
        _sign(page, 550)
    else:
        for x in (450, 515, 580):
            _slash(page, x)
        if what == "note":
            _note(page, 645)
        else:
            page[MIDDLE - 20:MIDDLE + 20, 640:650] = 0
    assert slashes.beats(page, *_place(403, 700)) == []


def test_a_bar_of_slashes_is_written_as_one_slash_a_beat_whatever_was_read():
    """Real parts: read as quarters on B, C and D, as rests, or two of four."""
    page = _page()
    groove = [_token("note_quarter", _note(page, x)) for x in (160, 220, 280, 340)]
    boxes = [_slash(page, x) for x in (450, 515, 580, 645)]
    for x in (750, 815, 880, 945):
        _slash(page, x)
    tree = _score(A, _n("D") * 3 + _n("E"), _n("C") + _n(rest=True))
    doubts = [Doubt("second-reading-differs", "x", page=1, part="P1", measure=1, number="2")]
    done, doubts = _run(tree, page, groove, [_token("note_quarter", box) for box in boxes], [],
                        doubts=doubts)
    assert done == {(0, 1), (0, 2)}
    assert _heads(tree, 0)[0][:2] == ("C", None)
    assert _heads(tree, 1) == _heads(tree, 2) == [BEAT] * 4
    assert doubts[0].resolved and [d.measure for d in doubts[1:]] == [1, 2]


def test_a_bar_of_noteheads_is_not_beats():
    """A poor print's heads lean to the right as strokes do: six bars of one
    real part, and quarter rests between crosses on another."""
    page = _page()
    for x in (480, 620):
        yy, xx = np.ogrid[:page.shape[0], :page.shape[1]]
        u, v = (xx - x) * 0.8 - (yy - MIDDLE) * 0.6, (xx - x) * 0.6 + (yy - MIDDLE) * 0.8
        page[(u / 15) ** 2 + (v / 11) ** 2 <= 1] = 0
    assert slashes.beats(page, *_place(403, 700)) == []


def test_slashes_under_a_note_over_the_staff_keep_that_note():
    page = _page()
    boxes = [_slash(page, x) for x in (450, 515, 580, 645)]
    over = _token("note_quarter", [440, TOP - 30, 460, TOP - 10])
    tree = _score(A, _n("G") + _n("B") * 4)
    done, _doubts = _run(tree, page, [], [over, *(_token("note_quarter", b) for b in boxes)])
    assert done == set() and _heads(tree, 1)[0][:2] == ("G", None)


def test_strokes_that_do_not_fill_the_bar_are_left():
    page = _page()
    for x in (450, 515, 580, 612 + 40, 690 - 10):
        _slash(page, x)
    tree = _score(A, A)
    assert _run(tree, page, [], [])[0] == set()
    assert _heads(tree, 1)[0][:2] == ("C", None)


def test_a_note_among_others_that_is_a_plain_stroke_gets_the_slash_head():
    page = _page()
    notes = [_token("note_quarter", _slash(page, 450)), _token("note_quarter", _slash(page, 515)),
             _token("note_quarter", _note(page, 580)), _token("note_quarter", _note(page, 645))]
    for token, pos in zip(notes, (0, 0, 1, 1)):
        token["pos"] = {"v": pos, "p": 1.0}
    tree = _score(A, _n("C") * 2 + _n("D") * 2)
    done, doubts = _run(tree, page, [], notes)
    assert done == set() and "2 of the notes" in doubts[0].detail
    assert [h[:2] for h in _heads(tree, 1)] == [("B", "slash")] * 2 + [("D", None)] * 2


def test_what_stands_between_the_notes_keeps_its_place():
    words = ('<direction><direction-type><words>fill</words></direction-type></direction>')
    tree = _score(_n("D") + _n("E") + words + _n("E") * 2)
    measure = tree.getroot().find("part").find("measure")
    assert slashes._written(measure, 4, 1, 1, "percussion")
    assert [c.tag for c in measure] == ["attributes", "note", "note", "direction", "note", "note"]


def test_a_repeat_sign_after_slashes_repeats_slashes():
    """The engine writes the bar before into a bar with a sign: the copy of
    the notes it had taken the slashes for goes with them."""
    page = _page()
    for x in (150, 215, 280, 345):
        _slash(page, x)
    sign = [_token("mRpt", _sign(page, 550))]
    for x in (750, 815, 880, 945):
        _slash(page, x)
    tree = _score(A, A, A)
    done, _doubts = _run(tree, page, [], sign, [])
    spans = [PageRead(page=1, first_measure=0, measures=3, parts=1)]
    still, again = slashes.follow(tree, spans, [(0, 1), (0, 2)], done)
    assert done == {(0, 0), (0, 2)} and still == again == [(0, 1)]
    assert _heads(tree, 1) == [BEAT] * 4


def test_six_eight_is_two_slashes_of_a_dotted_quarter():
    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part id="P1"><measure number="1"><attributes><divisions>2</divisions>'
        "</attributes></measure></part></score-partwise>"))
    measure = tree.getroot().find("part").find("measure")
    assert slashes._written(measure, 2, slashes.Fraction(3, 2), 2, "percussion")
    assert [(n.findtext("duration"), n.findtext("type"), len(n.findall("dot")))
            for n in measure.findall("note")] == [("3", "quarter", 1)] * 2


def test_one_stroke_among_notes_in_a_part_without_slashes_is_not_one():
    page = _page()
    notes = [_token("note_quarter", _slash(page, 450)), _token("note_quarter", _note(page, 580))]
    for token, pos in zip(notes, (0, 1)):
        token["pos"] = {"v": pos, "p": 1.0}
    tree = _score(A, _n("C") + _n("D"))
    assert _run(tree, page, [], notes) == (set(), []) and _heads(tree, 1)[0][:2] == ("C", None)


def _bent(page, x0, x1, fall):
    """The page with its staff falling `fall` px from x0 to x1."""
    out = page.copy()
    for x in range(x0, x1):
        down = int(round(fall * (x - x0) / (x1 - x0)))
        out[:, x] = np.roll(page[:, x], down)
    return out


def test_slashes_on_a_line_that_bends_are_slashes_and_no_repeat_signs():
    """A "fill" of four slashes, three of them boxed as repeat signs, was the
    bar before it again: the line falls most of a space within the bar
    (2027-01-02)."""
    page = _page()
    for x in (150, 215, 280, 345):
        box = _slash(page, x)
    bent = _bent(page, 100, 420, int(0.8 * SPACE))
    boxed = [_token("mRpt", box)]
    tree = _score(A, A)
    assert _run(tree, bent, [], [])[0] == set()         # nothing says it may be a sign
    done, _doubts = _run(tree, bent, boxed, [])
    assert done == {(0, 0)} and _heads(tree, 0) == [BEAT] * 4


def test_a_level_staff_is_left_as_it_is():
    page = _page()
    assert slashes.levelled(page, 105, 395, TOP, TOP + 4 * SPACE) is None
