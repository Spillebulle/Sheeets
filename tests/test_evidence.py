"""What a doubt is about, shown: the place on the page, what the file has
there, and the second reading's where it differs (`server/evidence.py`).

Small scores built here and boxes written by hand; the drawing is Verovio's.
"""

from xml.etree import ElementTree as ET

from sheeets.server import evidence
from sheeets.server.evidence import WHOLE, Evidence
from tests.test_dropped_bars import A, B, C, D, E, score

SIZE = (1000.0, 2000.0)
# Two lines of two bars on page 1 and one bar on page 2, whose box is not known.
BOXES = {"P1": {"0": [1, 0.1, 0.1, 0.5, 0.2], "1": [1, 0.5, 0.1, 0.9, 0.2],
                "2": [1, 0.1, 0.4, 0.5, 0.5], "3": [1, 0.5, 0.4, 0.9, 0.5]}}


def look(doubt, own=None, report=None, boxes=BOXES, tree=None):
    tree = tree or score([A, B], [C, D], [E])
    report = {"pages": [{"page": 1, "first_measure": 0, "measures": 4},
                        {"page": 2, "first_measure": 4, "measures": 1}], **(report or {})}
    base = {"kind": "bar-length", "detail": "", "page": None, "part": None, "measure": None,
            "number": None}
    return Evidence(tree, report, boxes, lambda page: SIZE, own).places({**base, **doubt})


def test_a_doubt_on_a_bar_shows_it_on_the_page_and_in_the_file():
    (place,) = look({"part": "P1", "measure": 1, "number": "2", "page": 1})
    assert (place["label"], place["page"], place["box"]) == ("Bar 2", 1, [0.5, 0.1, 0.9, 0.2])
    assert place["svg"].startswith("<svg")
    assert place["again"] is None and place["agree"] is False       # there was no second reading


def test_the_second_reading_is_shown_only_where_it_differs():
    at = {"part": "P1", "measure": 1, "number": "2", "page": 1}
    (same,) = look(at, own=score([A, B], [C, D], [E]))
    assert same["agree"] is True and same["again"] is None
    (other,) = look(at, own=score([A, C], [C, D], [E]))
    assert other["agree"] is False and other["again"]["differs"] > 0
    assert "differs" in other["again"]["svg"] and "differs" in other["svg"]


def test_a_bar_with_no_known_place_shows_its_page():
    (place,) = look({"part": "P1", "measure": 4, "number": "5"})
    assert place["page"] == 2 and place["box"] == WHOLE and place["svg"]


def test_a_doubt_that_names_a_line_shows_the_line():
    (place,) = look({"kind": "bar-count", "detail": "page 1 system 2: 4 bar(s) the page has and …"})
    assert (place["label"], place["box"]) == ("Line 2 of page 1", [0.1, 0.4, 0.9, 0.5])


def test_a_doubt_that_names_bars_shows_each():
    found = look({"kind": "repeat-signs", "page": 1,
                  "detail": "3 bars of page 1 are printed as a sign: bars 1, 3 to 4"})
    assert [p["label"] for p in found] == ["Bar 1", "Bars 3 to 4"] or \
        [p["label"] for p in found] == ["Bar 1", "Bar 3", "Bar 4"]


def test_words_beside_the_staff_are_outlined_and_said_where_they_are_in_the_file():
    report = {"staff_text": {"items": [
        {"text": "Tub. Bells", "page": 1, "box": [100, 180, 200, 200], "measure": 1,
         "part": "P1", "written": True},
        {"text": "l.v.", "page": 1, "box": [700, 180, 740, 200], "measure": None,
         "part": None, "written": False}]}}
    (place,) = look({"kind": "staff-text", "page": 1, "detail": "1 text: bar 2 'Tub. Bells'"},
                    report=report)
    assert place["mark"] == [0.1, 0.09, 0.2, 0.1]
    assert place["text"] == "Tub. Bells" and place["where"] == "in the reading, at bar 2"
    box = place["box"]
    assert box[0] < 0.1 and box[2] > 0.2 and box[1] < 0.09 and box[3] > 0.1
    (left,) = look({"kind": "staff-text", "page": 1, "detail": "left out: 'l.v.'"}, report=report)
    assert left["where"] == "not in the reading"


def test_a_title_is_outlined_where_it_was_read():
    report = {"front_matter": {"fields": {"title": {
        "text": "A March", "page": 1, "box": [0.3, 0.02, 0.7, 0.05], "written": False}}}}
    (place,) = look({"kind": "front-matter", "page": 1,
                     "detail": "title read as 'A March' (read from the image, 10 % sure)"},
                    report=report)
    assert place["label"] == "Title" and place["mark"] == [0.3, 0.02, 0.7, 0.05]


def test_a_doubt_on_a_page_shows_the_page_and_one_on_the_whole_piece_nothing():
    (place,) = look({"kind": "page-failed", "page": 2})
    assert place["box"] == WHOLE and place["label"] == "Page 2" and place["svg"] == ""
    assert look({"kind": "text", "detail": "titles and names as they were read"}) == []


def test_what_is_shown_round_a_box_stays_on_the_page():
    assert evidence.around([0.0, 0.0, 0.1, 0.01]) == [0.0, 0.0, 0.3, 0.07]
    assert evidence.around([0.95, 0.99, 1.0, 1.0]) == [0.7, 0.93, 1.0, 1.0]


def test_a_doubt_on_a_second_printed_part_is_shown_on_that_parts_page():
    """Of a file read as several printed parts each counts its own bars, so
    bar 1 of the second is not on the first's page 1 (`several_parts`)."""
    root = ET.Element("score-partwise")
    listing = ET.SubElement(root, "part-list")
    for part in ("P1", "P2"):
        ET.SubElement(ET.SubElement(listing, "score-part", id=part), "part-name").text = part
        held = ET.SubElement(root, "part", id=part)
        for k in range(2):
            measure = ET.SubElement(held, "measure", number=str(k + 1))
            note = ET.SubElement(measure, "note")
            ET.SubElement(note, "rest").set("measure", "yes")
            ET.SubElement(note, "duration").text = "4"
    report = {"pages": [{"page": 1, "first_measure": 0, "measures": 2, "parts": 1, "part": "P1"},
                        {"page": 2, "first_measure": 0, "measures": 2, "parts": 1, "part": "P2",
                         "box": [0.0, 0.5, 1.0, 1.0]}]}
    seen = Evidence(ET.ElementTree(root), report, {}, lambda page: SIZE, None)
    assert seen._page_of(0) == 1 and seen._page_of(0, "P2") == 2
    assert seen._lines(2) == [[0, 1]]
    assert seen._bars("P2", 0, 0, "Bar 1", "x")["box"] == [0.0, 0.5, 1.0, 1.0]
