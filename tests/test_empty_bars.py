"""Bars the reading holds nothing in (`sheeets.empty_bars`)."""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import empty_bars, places
from sheeets.transcribe import Doubt

SPACE, TOP = 20, 100


def _page(draw=()):
    """A staff with a barline each 400 px; `draw`: filled boxes in spaces
    from a bar's middle and the top line."""
    page = np.full((300, 1300), 255, dtype=np.uint8)
    for k in range(5):
        page[TOP + k * SPACE - 1:TOP + k * SPACE + 2, 40:1250] = 0
    for x in (40, 440, 840, 1240):
        page[TOP:TOP + 4 * SPACE, x:x + 3] = 0
    for bar, x0, x1, y0, y1 in draw:
        middle = 240 + 400 * bar
        page[int(TOP + y0 * SPACE):int(TOP + y1 * SPACE), int(middle + x0 * SPACE):int(middle + x1 * SPACE)] = 0
    return page


WHOLE = (-0.6, 0.6, 1.0, 1.5)
TWO = (-0.3, 0.3, 1.0, 2.0)


def _bar(index):
    return places.Bar(0, index, 40 + 400 * index, 440 + 400 * index, TOP, TOP + 4 * SPACE)


def _tree():
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">'
        '<measure number="1"><attributes><divisions>4</divisions><time><beats>3</beats>'
        '<beat-type>4</beat-type></time></attributes><forward><duration>12</duration></forward></measure>'
        '<measure number="2"><forward><duration>12</duration></forward></measure>'
        '<measure number="3"><forward><duration>12</duration></forward></measure></part></score-partwise>'))


def _run(monkeypatch, draw, doubts=(), known=(0, 1, 2), tree=None):
    tree = tree or _tree()
    monkeypatch.setattr(places, "on_page", lambda *_: [_bar(k) for k in known])
    span = SimpleNamespace(page=1, first_measure=0, measures=3)
    doubts = list(doubts)
    return tree, doubts, empty_bars.as_printed(tree, [span], {1: {}}, {1: _page(draw)}, doubts)


def test_a_bars_rest_nobody_read_is_written_in_and_a_bar_with_something_else_is_listed(monkeypatch):
    """2027-01-01: 190 bars of 35 pieces held nothing and no doubt said so."""
    note = (-0.6, 0.6, 2.0, 3.0)
    tree, _d, found = _run(monkeypatch, [(0, *WHOLE), (1, *note), (2, *WHOLE)])
    measures = tree.getroot().findall("part/measure")
    assert [m.find("note/rest") is not None for m in measures] == [True, False, True]
    assert measures[0].findtext("note/duration") == "12" and measures[0].find("forward") is None
    written, left = found
    assert written["resolved"] and written["detail"].startswith("bars 1, 3:")
    assert left["kind"] == empty_bars.KIND and not left["resolved"] and "in bar 2," in left["detail"]


def test_the_old_signs_for_two_bars_are_said_with_their_count(monkeypatch):
    tree, _d, found = _run(monkeypatch, [(0, *WHOLE), (1, *TWO), (2, *WHOLE)])
    [said] = [d for d in found if d["kind"] == "rest-count-unread"]
    assert said["measure"] == 1 and "a rest of 2 bars" in said["detail"] and not said["resolved"]
    assert tree.getroot().findall("part/measure")[1].find("note") is None


def test_a_bar_whose_place_is_not_known_is_listed_and_one_with_a_doubt_is_not_said_twice(monkeypatch):
    has = Doubt("repeat-sign-unread", "nothing was read", part="P1", measure=1)
    _tree_, doubts, found = _run(monkeypatch, [(0, *WHOLE)], [has], known=(0,))
    assert "in bar 3," in found[-1]["detail"]
    answered = Doubt("repeat-sign-unread", "nothing was read", part="P1", measure=0)
    _tree_, doubts, _found = _run(monkeypatch, [(0, *WHOLE)], [answered])
    assert doubts[0].resolved == empty_bars.RESOLVED


def test_a_bar_under_a_repeat_sign_is_empty_by_rights(monkeypatch):
    tree = _tree()
    for k, kind in ((1, "start"), (2, "stop")):
        attributes = ET.Element("attributes")
        ET.SubElement(ET.SubElement(attributes, "measure-style"), "measure-repeat", type=kind).text = "1"
        tree.getroot().findall("part/measure")[k].insert(0, attributes)
    assert empty_bars.empty(tree.getroot().find("part")) == [0, 2]


def test_a_rest_at_the_side_of_its_bar_or_beside_a_head_the_engine_saw_is_not_a_bars_rest():
    page = _page([(0, -7.0, -5.8, 1.0, 1.5), (1, *WHOLE)])
    assert empty_bars.look(page, _bar(0)) is None
    head = {"box": (600, 60, 620, 80), "cls": {"det": "note_quarter", "v": None}, "real": {"det": 0.4, "p": 0.1}}
    assert empty_bars.look(page, _bar(1)) is not None
    assert empty_bars.look(page, _bar(1), [head]) is None


def test_a_box_that_ends_inside_the_bar_counts_no_signs_and_two_bars_at_one_place_are_listed(monkeypatch):
    """A rest of 6 was counted 4 where the box stopped before its second sign."""
    page = _page([(0, *TWO)])
    short = places.Bar(0, 0, 40, 300, TOP, TOP + 4 * SPACE)
    assert empty_bars.look(page, _bar(0))[0] == 2 and empty_bars.look(page, short) is None
    tree = _tree()
    monkeypatch.setattr(places, "on_page", lambda *_: [_bar(0), places.Bar(0, 1, 60, 430, TOP, TOP + 4 * SPACE), _bar(2)])
    found = empty_bars.as_printed(tree, [SimpleNamespace(page=1, first_measure=0, measures=3)], {1: {}},
                                  {1: _page([(0, *WHOLE), (2, *WHOLE)])}, [])
    assert "bar 3:" in found[0]["detail"] and "in bars 1, 2," in found[1]["detail"]
