"""A rest of many bars run into the bar of music beside it.

On 34 bars of 25 of the owner's scans and PDFs the first engine closed one bar
with the barlines of two: a rest of 9 and the bar after it, a bar and the
rests of 2 and 4 after it.  The notes came back right, the bar added up, and
the rest was in no bar and no doubt (2027-01-01).
"""
from types import SimpleNamespace

import numpy as np
import pytest

from sheeets import drawn, rest_cells, rest_counts, rest_run_in, witness
from sheeets.transcribe import Doubt, PageRead
from tests.test_rest_cells import (DOUBLE, NOTE, REST, SPACE, TOP, barline, head, numbers, picture,
                                   reading, score, token)


def double(x):
    return token("barLine_double", x - 3, x + 3)


def put(tree, bars, page, answers, **more):
    part = tree.getroot().find("part")
    spans = [PageRead(page=1, first_measure=0, measures=len(part.findall("measure")), parts=1)]
    doubts, moved, done = rest_run_in.as_printed(tree, spans, {1: reading(bars)}, {1: page},
                                                 numbers(answers), **more)
    return part.findall("measure"), doubts, moved, done


def rest_of(measure):
    return measure.findtext("attributes/measure-style/multiple-rest")


def test_a_rest_before_the_music_is_put_in_before_it():
    """The opening rest of 8 of a bass drum part: 61 bars for 69, and nothing said."""
    tree = score(NOTE + DOUBLE, NOTE)
    bars = [(10, 600, [double(300), head(450)]), (600, 990, [head(800)])]
    now, doubts, moved, _done = put(tree, bars, picture((60, 260)), {1: 8, 2: 8})
    assert len(now) == 10 and moved == [(0, 8, 1)]
    assert rest_of(now[0]) == "8" and now[0].find("attributes/time") is not None
    assert all(m.find("note/rest") is not None for m in now[:8])
    assert now[8].find("note/pitch") is not None and now[8].get("number") == "9"
    # the double bar the page prints between them is the rest's
    assert now[7].findtext("barline/bar-style") == "light-light" and now[8].find("barline") is None
    assert [(d["measure"], d["number"], d["resolved"]) for d in doubts] == \
        [(0, "1", rest_counts.RESOLVED)]
    # the reading has no bar for it
    assert witness.printed_bars(tree.getroot().find("part"), 0, 10) == [8, 9]


def test_rests_after_the_music_are_put_in_after_it():
    tree = score(NOTE, NOTE + DOUBLE, NOTE)
    bars = [(10, 200, [head(100)]),
            (200, 800, [head(250), barline(300), barline(550)]), (800, 990, [head(900)])]
    now, doubts, moved, _done = put(tree, bars, picture((340, 510), (590, 760)),
                                    {4: 2, 6: 4, 7: 4})
    assert len(now) == 9 and moved == [(2, 6, 1)]
    assert [rest_of(now[k]) for k in (2, 4)] == ["2", "4"]
    assert now[1].find("note/pitch") is not None and now[8].get("number") == "9"
    assert now[7].find("barline") is not None and now[1].find("barline") is None
    assert [d["measure"] for d in doubts] == [2, 4]


def test_what_the_engine_made_of_the_rest_goes_and_the_notes_stay():
    """A hidden rest of a whole bar stood after the notes, and the bar was twice too long."""
    hidden = REST.replace("<note>", '<note print-object="no">')
    tree = score(NOTE, NOTE + hidden)
    bars = [(10, 300, [head(150)]), (300, 990, [head(400), barline(500)])]
    now, _doubts, _moved, _done = put(tree, bars, picture((540, 940)), {7: 7})
    assert len(now) == 9 and len(now[1].findall("note")) == 1 and rest_of(now[2]) == "7"


def test_a_bar_with_other_notes_than_are_printed_there_is_not_taken_apart_but_said():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [head(350), head(420), barline(500)])]
    now, doubts, moved, _done = put(tree, bars, picture((540, 940)), {7: 7})
    assert len(now) == 2 and not moved
    assert [(d["kind"], d["resolved"], d["measure"]) for d in doubts] == [(rest_counts.UNREAD, "", 1)]


def test_a_rest_whose_number_is_not_read_is_one_bar_and_said():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [head(400), barline(500)])]
    now, doubts, moved, _done = put(tree, bars, picture((540, 940)), {})
    assert len(now) == 3 and moved == [(2, 1, 1)] and rest_of(now[2]) is None
    assert [d["kind"] for d in doubts] == [rest_counts.UNREAD] and not doubts[0]["resolved"]


def test_a_rest_the_drawing_has_put_in_already_is_not_put_in_twice():
    tree = score(NOTE, NOTE, REST)
    measures = tree.getroot().find("part").findall("measure")
    measures[2].set("id", witness.PUT_IN + "1")
    bars = [(10, 300, [head(150)]), (300, 990, [head(400), barline(500)])]
    now, doubts, moved, _done = put(tree, bars, picture((540, 940)), {7: 7})
    assert (len(now), doubts, moved) == (3, [], [])


def test_a_time_signature_after_the_rest_is_the_musics_and_the_rest_keeps_the_old_one():
    """A rest of 8 in 2/2, then 4/4 and a bar of notes, all in one bar."""
    change = ("<attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>"
              '<note><pitch><step>C</step><octave>5</octave></pitch><duration>3</duration>'
              "<voice>1</voice></note>")
    tree = score(NOTE, change)
    bars = [(10, 200, [head(100)]),
            (200, 990, [barline(600), token("meterSig_3_4", 620, 640), head(800)])]
    now, _doubts, _moved, _done = put(tree, bars, picture((240, 560)), {4: 6})
    assert len(now) == 8 and now[1].findtext("note/duration") == "4"
    assert now[1].find("attributes/time") is None
    assert now[7].findtext("attributes/time/beats") == "3"


def test_words_over_the_rest_go_with_it_and_every_other_words_bar_moves():
    said = ('<direction><direction-type><words>Broad</words></direction-type></direction>'
            '<direction><direction-type><words>solo</words></direction-type></direction>')
    tree = score(said + NOTE, NOTE)
    bars = [(10, 600, [barline(300), head(450)]), (600, 990, [head(800)])]
    items = [{"text": "Broad", "measure": 0, "box": [60, 50, 90, 70]},
             {"text": "solo", "measure": 0, "box": [440, 50, 470, 70]},
             {"text": "cresc.", "measure": 1, "box": [700, 50, 790, 70]}]
    now, _doubts, _moved, _done = put(tree, bars, picture((60, 260)), {1: 5, 2: 5}, items=items)
    assert [w.text for w in now[0].iter("words")] == ["Broad"]
    assert [w.text for w in now[5].iter("words")] == ["solo"]
    assert [item["measure"] for item in items] == [0, 5, 6]


def _marked(tree):
    return [(m.get("number"), r.text) for m in tree.getroot().iter("measure") for r in m.iter("rehearsal")]


def test_a_letter_over_the_barline_between_rest_and_music_goes_to_the_bar_of_music():
    """B of a timpani part, over the end of a rest of 4: it was looked for
    before the reading had a bar there, and refused."""
    tree = score(NOTE, NOTE)
    bars = [(10, 600, [barline(300), head(450)]), (600, 990, [head(800)])]
    box = drawn.Mark("B", 306, TOP - 4 * SPACE, 30, 30)
    put(tree, bars, picture((60, 260)), {1: 8, 2: 8}, marks=lambda: {1: [box]})
    assert _marked(tree) == [("9", "B")]
    told = [Doubt(page=1, part="P1", staff=None, measure=None, number=None, kind=drawn.MARKS,
                  detail=f"rehearsal letter(s) {letters} stand on this page; not written",
                  suggestions=[drawn.NOT_WRITTEN + letters]) for letters in ("B", "B F")]
    drawn.letters_now_in(tree, told)
    assert told[0].resolved and not told[1].resolved
    assert told[1].suggestions == [drawn.NOT_WRITTEN + "F"] and "letter(s) F stand" in told[1].detail


@pytest.mark.parametrize("x, bar", [(10, "2"), (450, "10")])
def test_a_letter_the_bar_had_goes_to_the_rest_it_is_printed_over(x, bar):
    letter = '<direction><direction-type><rehearsal>C</rehearsal></direction-type></direction>'
    tree = score(NOTE, letter + NOTE)
    bars = [(10, 20, [head(15)]), (20, 600, [barline(300), head(450)])]
    box = drawn.Mark("C", x + 10, TOP - 4 * SPACE, 30, 30)
    _now, doubts, _moved, _done = put(tree, bars, picture((60, 260)), {1: 8, 2: 8}, marks=lambda: {1: [box]})
    assert _marked(tree) == [(bar, "C")]
    # where it stands over neither barline a person is asked which it is
    assert ("look which of the two" in doubts[0]["detail"]) == (x == 450)


def test_a_bar_of_music_between_two_strokes_of_nothing_is_left():
    """No thick line, no rest of many bars: the other rules' business."""
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [head(400), barline(500)])]
    now, doubts, moved, _done = put(tree, bars, picture(), {7: 7})
    assert (len(now), doubts, moved) == (2, [], [])


def test_what_was_said_of_the_rest_before_is_answered():
    def doubt(text, measure=None):
        return SimpleNamespace(page=1, detail=text, measure=measure, resolved="")

    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [head(400), barline(500)])]
    _now, _doubts, moved, done = put(tree, bars, picture((540, 940)), {7: 7})
    said = [doubt("line 1 of this page shows a multi-bar rest (a thick line across the staff) that"),
            doubt("about 1 bar of this page may be missing from the reading"),
            doubt("about 1 bar of this page may be missing from the reading; 1 bar after bar 54 (the end of line 8)"),
            doubt("about 3 bars of this page may be missing from the reading"),
            doubt("the reading holds them as one; its notes could not be given", 1)]
    rest_run_in.settle(said, done, moved)
    assert [bool(d.resolved) for d in said] == [True, True, False, False, True]


def test_a_rest_on_curled_paper_is_found_whole():
    """A rest of 9 whose thick line left the rows it is looked for in after a few
    spaces: the middle of what was left was not under the number."""
    def down(x):                            # the line falls and rises again, half a space
        return int(round(7 * abs(x - 250) / 250)) if x < 500 else 7

    page = picture((60, 360))
    for x in range(page.shape[1]):
        page[:, x] = np.roll(page[:, x], down(x))
    assert rest_cells.followed(page, 10, 990, TOP + 7, SPACE) == [(60, 359, 122.0)]

    def bent(t):
        x0, y0, x1, y1 = t["box"]
        d = down((x0 + x1) / 2)
        return {**t, "box": [x0, y0 + d, x1, y1 + d]}

    made = reading([(10, 600, [double(400), head(500)]),
                    *[(x, x + 130, [head(x + 60)]) for x in (600, 730, 860)]])
    made["tokens"] = {k: bent(t) if t["cls"]["v"] != "measure" else t
                      for k, t in made["tokens"].items()}
    tree = score(*[NOTE] * 4)
    spans = [PageRead(page=1, first_measure=0, measures=4, parts=1)]
    _doubts, moved, done = rest_run_in.as_printed(tree, spans, {1: made}, {1: page},
                                                  numbers({2: 9}))
    assert moved == [(0, 9, 1)] and done[0].rests_before == (9,)


def test_staff_lines_noteheads_and_a_repeat_sign_are_no_thick_line():
    page = picture()
    for x in (100, 130, 160):               # heads on the middle line, joined by nothing
        page[TOP + 15:TOP + 26, x:x + 12] = 0
    for k in range(20):                     # the stroke of a repeat sign
        page[TOP + 30 - k:TOP + 35 - k, 400 + k:404 + k] = 0
    assert rest_cells.followed(page, 10, 990, TOP, SPACE) == []
