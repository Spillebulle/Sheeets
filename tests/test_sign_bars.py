"""Bars of repeat signs the reading ran into the bar before, put in; and the
bars under a sign that repeats several, written out.

Drawn as in `test_repeat_ink`: one line of bars on an array, Copisteria's
reading of it, and the MusicXML it would write.
"""

from xml.etree import ElementTree as ET

import numpy as np

from sheeets import repeat_ink, repeat_signs, sign_bars
from sheeets.transcribe import Doubt, PageRead
from test_repeat_ink import (A, BARLINES, BOTTOM, EMPTY, MIDDLE, REST, SPACE, TOP, _disc, _n, _note,
                             _page, _score, _sign, _token, _unread, _whole_rest)

B = _n("E") * 4


def _reading(*measures):
    """Each measure of the reading: its tokens and how many of the line's
    barlines were put to it."""
    tokens, i, line = {}, 0, 0
    for b, (bar, closes) in enumerate(measures):
        tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                          "clef": {"v": "percussion" if b == 0 else None}}
        i += 1
        extra = [_token("clef_perc", [30, TOP + SPACE, 80, BOTTOM - SPACE])] if b == 0 else []
        ends = [_token("barLine_single", [x, TOP, x + 3, BOTTOM + 2])
                for x in BARLINES[line:line + closes]]
        line += closes
        for token in [*extra, *bar, *ends]:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


def _long_sign(page, barline, strokes=2):
    for s in range(strokes):
        x = barline + 1 + 22 * (s - (strokes - 1) / 2)
        for t in np.linspace(-1, 1, 200):
            cx, cy = x + 16 * t, MIDDLE - 18 * t
            page[int(cy) - 3:int(cy) + 4, int(cx) - 4:int(cx) + 5] = 0
    out = 11 * (strokes - 1) + 16
    _disc(page, barline - out, MIDDLE - 9, 5)
    _disc(page, barline + 2 + out, MIDDLE + 11, 5)


def _head(page, x):
    return [_token("note_quarter", _note(page, x))]


def _put(tree, page, reading, doubts=()):
    count = len(tree.getroot().find("part").findall("measure"))
    spans = [PageRead(page=1, first_measure=0, measures=count, parts=1)]
    return sign_bars.put_in(tree, spans, {1: (reading, page)}, doubts if isinstance(doubts, list) else [])


def _bars(tree):
    return ["".join(n.findtext("unpitched/display-step") or "r" for n in m.findall("note"))[:1]
            for m in tree.getroot().find("part").findall("measure")]


def _numbers(tree):
    return [m.get("number") for m in tree.getroot().find("part").findall("measure")]


def test_bars_of_repeat_signs_run_into_the_bar_before_are_put_in():
    """The commonest loss of a bar on the scans: a line's last bars hold
    signs the detector did not see, and all their barlines close the bar of
    notes before them."""
    page = _page()
    first = _head(page, 200)
    for x in (550, 850):
        _sign(page, x)
    tree = _score(A, B)
    doubts = [Doubt("engines-differ", "bar 2 is read two ways", page=1, part="P1", measure=1, number="2"),
              Doubt("bar-count", "page 1 system 1: 2 bar(s) the original has and the recognition does "
                    "not; nothing was put in", page=1)]
    spans, put, single, longer = _put(tree, page, _reading((first, 3), (_head(page, 1100), 1)), doubts)
    assert _bars(tree) == ["C", "C", "C", "E"] and _numbers(tree) == ["1", "2", "3", "4"]
    assert put == single == [1, 2] and longer == [] and spans[0].measures == 4
    assert all(m.get("id").startswith("not-read-")
               for m in tree.getroot().find("part").findall("measure")[1:3])
    assert (doubts[0].measure, doubts[0].number, doubts[0].detail) == (3, "4", "bar 4 is read two ways")
    assert doubts[1].resolved
    assert doubts[2].resolved == sign_bars.PUT and doubts[2].measure == 1


def test_more_signs_put_in_than_were_asked_for_answer_what_was_asked():
    """The page's bars are counted by its barlines, and one of those missed is
    a bar too few asked for: 7 signs went in where 6 bars were said to lack
    (one real page, 2027-01-01), and the question stayed open.  A place named
    that got none keeps it open."""
    said = "about 1 bar of this page may be missing"
    there = "put back the 1 bar the original prints after bar {}: a bar-repeat sign"
    for bars, answered in ((["1"], True), (["1", "4"], False)):
        page = _page()
        first = _head(page, 200)
        for x in (550, 850):
            _sign(page, x)
        doubts = [Doubt("missing-bars", said, page=1, part="P1", measure=0, number="1",
                        suggestions=[there.format(bar) for bar in bars])]
        _put(_score(A, B), page, _reading((first, 3), (_head(page, 1100), 1)), doubts)
        assert "2 put in since" in doubts[0].detail and bool(doubts[0].resolved) == answered


def test_a_run_of_signs_stops_at_a_bar_that_is_not_one():
    """What stands between is not known, so a sign after it cannot be said to
    repeat anything."""
    page = _page()
    first = _head(page, 200)
    _sign(page, 550)
    _whole_rest(page, 850)
    _sign(page, 1150)
    tree = _score(A)
    doubts = [Doubt("missing-bars", "about 3 bars of this page may be missing", page=1)]
    _spans, put, single, _longer = _put(tree, page, _reading((first, 4)), doubts)
    assert put == single == [1] and _bars(tree) == ["C", "C"]
    assert not doubts[0].resolved and "1 put in since" in doubts[0].detail


def test_no_bar_is_put_in_after_a_bar_of_rest():
    page = _page()
    _sign(page, 550)
    rest = [_token("mRest_measure", _whole_rest(page, 250))]
    tree = _score(REST)
    assert _put(tree, page, _reading((rest, 2)))[1] == [] and _bars(tree) == ["r"]


def test_a_measure_that_holds_two_bars_of_notes_is_left():
    page = _page()
    _sign(page, 850)
    both = [*_head(page, 200), *_head(page, 550)]
    tree = _score(A, B)
    assert _put(tree, page, _reading((both, 3), (_head(page, 1100), 1)))[1] == []


def test_the_bars_under_a_sign_across_a_barline_are_the_two_bars_before_again():
    page = _page()
    first, second = _head(page, 200), _head(page, 550)
    _long_sign(page, 1000)
    tree = _score(A, B, EMPTY, EMPTY)
    doubts = [_unread(2), _unread(3)]
    _spans, put, _single, longer = _put(
        tree, page, _reading((first, 1), (second, 1), ([], 1), ([], 1)), doubts)
    assert put == [] and longer == [(2, 2)] and _bars(tree) == ["C", "E", "C", "E"]
    assert all("bars 1 to 2" in d.resolved for d in doubts)
    repeat_signs.mark_longer(tree, [(0, 2, 2)])
    sign = tree.getroot().find("part").findall("measure")[2].find(
        "attributes/measure-style/measure-repeat")
    assert sign.get("type") == "start" and sign.text == "2"


def test_a_bar_under_a_longer_sign_that_the_reading_lacks_is_put_in():
    page = _page()
    first, second = _head(page, 200), _head(page, 550)
    _long_sign(page, 1000)
    tree = _score(A, B, EMPTY)
    _spans, put, single, longer = _put(tree, page, _reading((first, 1), (second, 1), ([], 2)),
                                       [_unread(2)])
    assert put == [3] and single == [] and longer == [(2, 2)]
    assert _bars(tree) == ["C", "E", "C", "E"]


def test_a_longer_sign_over_a_bar_with_notes_of_its_own_is_left():
    page = _page()
    first, second = _head(page, 200), _head(page, 550)
    _long_sign(page, 1000)
    tree = _score(A, B, _n("G") * 4, EMPTY)
    assert _put(tree, page, _reading((first, 1), (second, 1), ([], 1), ([], 1)))[3] == []
    assert _bars(tree) == ["C", "E", "G", ""]


def test_a_longer_sign_after_a_bar_nobody_read_is_left_to_its_doubt():
    page = _page()
    first = _head(page, 200)
    _long_sign(page, 1000)
    tree = _score(A, EMPTY, EMPTY, EMPTY)
    doubts = [_unread(k) for k in (1, 2, 3)]
    assert _put(tree, page, _reading((first, 1), ([], 1), ([], 1), ([], 1)), doubts)[3] == []
    assert not any(d.resolved for d in doubts)


def test_place_is_shared_with_the_step_that_fills_bars():
    page = _page()
    reading = _reading((_head(page, 200), 1), ([], 1))
    assert repeat_ink.place(reading, repeat_ink._bars(reading)[1])[:2] == (403.0, 700.0)


def _closed(reading, nth, name):
    """The `nth` barline of a reading as another kind of barline."""
    lines = [t for t in reading["tokens"].values() if "box" in t and "barLine" in str(t)]
    lines[nth].update(_token(name, lines[nth]["box"]))
    return reading


def test_a_sign_at_the_head_of_a_line_takes_the_break_and_the_repeat_it_ends():
    """A line that began with a sign and the end of a repeat had no bar for
    either: two repeats opened one after the other, and nothing said so
    (2027-01-01)."""
    page = _page()
    _sign(page, 250)
    tree = _score(A, B)
    part = tree.getroot().find("part")
    bar = part.findall("measure")[1]
    bar.insert(0, ET.Element("print", {"new-system": "yes"}))
    reading = _closed(_reading((_head(page, 550), 2)), 0, "barLine_repeat_end")
    spans = [PageRead(page=1, first_measure=0, measures=1, parts=1),
             PageRead(page=2, first_measure=1, measures=1, parts=1)]
    _spans, put, single, _longer = sign_bars.put_in(tree, spans, {2: (reading, page)}, [])
    assert put == single == [1] and _bars(tree) == ["C", "C", "E"]
    made, after = part.findall("measure")[1:]
    assert made.find("print") is not None and after.find("print") is None
    assert made.find("barline/repeat").get("direction") == "backward"


def test_no_bar_stands_before_the_start_of_a_repeat_in_the_middle_of_a_line():
    """A repeat's start put to the bar after it closed a bar of its own, the
    sign before it a second time (2027-01-01: one bar too many at a letter)."""
    page = _page()
    _sign(page, 250)
    x = BARLINES[0]
    sign = _token("mRpt", [230, MIDDLE - 20, 270, MIDDLE + 20])
    start = _token("barLine_repeat_start", [x - 2, TOP, x + 14, BOTTOM + 2])
    tree = _score(A, A, B)
    spans = [PageRead(page=1, first_measure=0, measures=1, parts=1),
             PageRead(page=2, first_measure=1, measures=2, parts=1)]
    reading = _reading(([sign], 1), ([start, *_head(page, 550)], 1))
    assert sign_bars.put_in(tree, spans, {2: (reading, page)}, [])[1] == []
    assert _bars(tree) == ["C", "C", "E"]


def test_a_sign_read_among_others_run_together_does_not_hide_them():
    page = _page()
    first = _head(page, 200)
    for x in (550, 850, 1150):
        _sign(page, x)
    tree = _score(A)
    sign = _token("mRpt", [830, MIDDLE - 20, 870, MIDDLE + 20])
    assert _put(tree, page, _reading(([*first, sign], 4)))[1] == [1, 2, 3]
    assert _bars(tree) == ["C"] * 4


def test_a_sign_with_one_dot_is_one_only_on_a_page_of_sure_signs(monkeypatch):
    monkeypatch.setattr(sign_bars, "SURE", 2)

    def put(*whole):
        page = _page()
        first = _head(page, 200)
        for x in whole:
            _sign(page, x)
        _sign(page, 550)
        page[MIDDLE - 14:MIDDLE - 3, 525:541] = 255          # its upper dot
        return _put(_score(A), page, _reading((first, 2 + len(whole))))[1]

    assert put() == [] and put(850) == []
    assert put(850, 1150) == [1, 2, 3]


def _called(x, name="multiRpt"):
    return _token(name, [x - 24, MIDDLE - 24, x + 24, MIDDLE + 24])


def test_a_one_bar_sign_called_a_two_bar_sign_is_put_in_before_the_bar_it_was_run_into():
    page = _page()
    first = _head(page, 200)
    _sign(page, 550)
    notes = _head(page, 850)
    tree = _score(A, B)
    doubts = [Doubt(repeat_ink.TWO, "a two-bar repeat sign", page=1, part="P1", measure=1, number="2")]
    _spans, put, _single, longer = _put(tree, page, _reading((first, 1), ([_called(550), *notes], 2)), doubts)
    assert put == [1] and longer == [] and _bars(tree) == ["C", "C", "E"]
    assert doubts[0].resolved == repeat_ink.COUNTED and doubts[0].measure == 2


def test_a_sign_behind_the_last_barline_the_engine_saw_is_put_in():
    page = _page()
    first = _head(page, 200)
    _sign(page, 550)
    tree = _score(A)
    page[TOP:BOTTOM + 2, BARLINES[1] + 12:] = 255       # the staff ends at the second barline
    _spans, put, _single, _longer = _put(tree, page, _reading((first, 1)))
    assert put == [1] and _bars(tree) == ["C", "C"]


def test_a_speck_of_dirt_beside_a_sign_over_two_bars_does_not_hide_it():
    page = _page()
    a, b = _head(page, 200), _head(page, 550)
    _long_sign(page, BARLINES[2] + 1)
    page[MIDDLE + 14:MIDDLE + 18, BARLINES[2] + 150:BARLINES[2] + 154] = 0
    tree = _score(A, B, EMPTY, EMPTY)
    _spans, _put_, _single, longer = _put(tree, page, _reading((a, 1), (b, 1), ([], 1), ([], 1)))
    assert longer == [(2, 2)] and _bars(tree) == ["C", "E", "C", "E"]


def test_the_end_of_a_repeat_and_the_start_of_the_next_have_no_bar_between_them():
    page = _page()
    first = _head(page, 200)
    reading = _reading((first, 1), ([], 1))
    start = _token("barLine_repeat_start", [BARLINES[0] + 8, TOP, BARLINES[0] + 14, BOTTOM + 2])
    bars = {(0, 0): [t for t in list(reading["tokens"].values())[1:4]],
            (0, 1): [start, _token("barLine_single", [BARLINES[1], TOP, BARLINES[1] + 3, BOTTOM + 2])]}
    found = sign_bars.slots(reading, bars, 1)
    assert [(slot.index, slot.after) for slot in found] == [(0, 0), (1, 0)]
