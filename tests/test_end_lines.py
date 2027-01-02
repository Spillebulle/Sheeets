"""A final barline inside a part, held against its ink (`end_lines`)."""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import end_lines, staff_text

BOX = (290.0, 100.0, 312.0, 180.0)                 # twenty pixels between the staff lines


def _page(*runs, digits=False):
    page = np.full((260, 400), 255.0)
    for k in range(5):
        page[100 + 20 * k:102 + 20 * k] = 0
    for x0, x1 in runs:
        page[100:181, x0:x1] = 0
    if digits:                                     # a figure: wide, narrow, wide
        for y in range(100, 181):
            page[y, 303:303 + 6 + 14 * (y // 12 % 3 != 0)] = 0
    return page


def test_the_strokes_say_which_barline_it_is():
    def read(page):
        return end_lines.style(end_lines.strokes(page, BOX, 20.0), 20.0)

    assert read(_page((292, 296), (301, 311))) == "light-heavy"
    assert read(_page((294, 298), (305, 309))) == "light-light"
    assert read(_page((296, 300))) == ""
    assert read(_page((294, 298), digits=True)) == ""
    assert read(_page()) is None


def _held(monkeypatch, page, box=BOX):
    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'/></part-list><part id='P1'>"
        "<measure number='1'><barline location='right'><bar-style>light-heavy</bar-style></barline></measure>"
        "<measure number='2'/></part></score-partwise>"))
    token = {"cls": {"v": "barLine_final"}, "box": list(box)}
    monkeypatch.setattr(staff_text, "bars_of", lambda *_a: [staff_text.Bar((0.0, 100.0, 312.0, 180.0), 0, 0, [token])])
    monkeypatch.setattr(staff_text, "_box", lambda t: tuple(t["box"]))
    return tree, end_lines.as_printed(tree, [SimpleNamespace(page=1, first_measure=0, measures=2, parts=1)], {1: ({}, page)})


def test_two_strokes_alike_are_a_double_barline_and_that_is_said(monkeypatch):
    """20 of 45 final barlines inside a part were double ones."""
    tree, found = _held(monkeypatch, _page((294, 298), (305, 309)))
    assert tree.findtext(".//bar-style") == "light-light"
    assert found[0]["resolved"] and "a double barline at bar 1" in found[0]["detail"]


def test_a_true_final_barline_stays(monkeypatch):
    tree, found = _held(monkeypatch, _page((292, 296), (301, 311)))
    assert tree.findtext(".//bar-style") == "light-heavy" and found == []


def test_one_that_cannot_be_told_stays_and_is_said(monkeypatch):
    tree, found = _held(monkeypatch, _page())
    assert tree.findtext(".//bar-style") == "light-heavy"
    assert [(d["number"], d["resolved"]) for d in found] == [("1", "")]


def test_a_box_shorter_than_the_staff_is_no_barline(monkeypatch):
    tree, found = _held(monkeypatch, _page(), (290.0, 120.0, 312.0, 160.0))
    assert tree.find(".//barline") is None and "a plain barline at bar 1" in found[0]["detail"]


def test_a_pale_double_barline_is_told_by_the_paper_beside_it(monkeypatch):
    """Thin pale double barlines on four scans were asked about as final ones."""
    page = _page((294, 297), (305, 308))
    page[100:181, 294:297] = page[100:181, 305:308] = 180
    page[100:181, 307] = 215
    tree, found = _held(monkeypatch, page)
    assert tree.findtext(".//bar-style") == "light-light" and found[0]["resolved"]
    thick = _page((301, 311))
    thick[100:181, 292:295] = 170
    assert end_lines.style(end_lines.strokes(thick, BOX, 20.0), 20.0) == "light-heavy"


def _unplaced(monkeypatch, page, boxes):
    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'/></part-list><part id='P1'>"
        "<measure number='1'><barline location='right'><bar-style>light-heavy</bar-style></barline></measure>"
        "<measure number='2'/></part></score-partwise>"))
    monkeypatch.setattr(staff_text, "bars_of", lambda *_a: [])
    monkeypatch.setattr(staff_text, "_box", lambda t: tuple(t["box"]))
    tokens = {str(k): {"cls": {"v": "barLine_final"}, "box": list(box)} for k, box in enumerate(boxes)}
    found = end_lines.as_printed(tree, [SimpleNamespace(page=1, first_measure=0, measures=2, parts=1)],
                                 {1: ({"tokens": tokens}, page)})
    return tree, found


def test_a_bar_with_no_known_place_is_told_where_every_such_barline_of_the_page_is_alike(monkeypatch):
    """Twelve of the twenty asked about stood in a bar the page's reading did
    not line up with; six pages drew no final barline but the music's last."""
    page = np.hstack([_page((294, 298), (305, 309)), _page((294, 298), (305, 309))])
    other = (690.0, 100.0, 712.0, 180.0)
    tree, found = _unplaced(monkeypatch, page, [BOX, other])
    assert tree.findtext(".//bar-style") == "light-light" and found[0]["resolved"]
    page = np.hstack([_page((292, 296), (301, 311)), _page((294, 298), (305, 309))])
    tree, found = _unplaced(monkeypatch, page, [BOX, other])
    assert tree.findtext(".//bar-style") == "light-heavy" and not found[0]["resolved"]
    tree, found = _unplaced(monkeypatch, page, [])
    assert tree.findtext(".//bar-style") == "light-heavy" and not found[0]["resolved"]
