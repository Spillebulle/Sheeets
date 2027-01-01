"""Whose page is whose in a file of several printed parts."""

from xml.etree import ElementTree as ET

from sheeets import edits, page_spans

PAGES = [{"page": 1, "first_measure": 0, "measures": 2, "parts": 1, "part": "P1"},
         {"page": 2, "first_measure": 2, "measures": 2, "parts": 1, "part": "P1"},
         {"page": 3, "first_measure": 0, "measures": 3, "parts": 1, "part": "P2"}]


def score(bars=4):
    root = ET.Element("score-partwise")
    listing = ET.SubElement(root, "part-list")
    for part in ("P1", "P2"):
        ET.SubElement(listing, "score-part", id=part)
        held = ET.SubElement(root, "part", id=part)
        for k in range(bars):
            measure = ET.SubElement(held, "measure", {"number": str(k + 1), edits.WAS: str(k)})
            note = ET.SubElement(measure, "note")
            ET.SubElement(note, "rest")
            ET.SubElement(note, "duration").text = "4"
    return ET.ElementTree(root)


def test_a_bar_is_on_a_page_of_its_own_part():
    ids = ["P1", "P2"]
    assert [s["page"] for s in page_spans.of_part(PAGES, "P2", ids)] == [3]
    assert [s["page"] for s in page_spans.of_part(PAGES, None, ids)] == [1, 2]
    assert edits.scan_page(PAGES, score(), 2) == 2
    assert edits.scan_page(PAGES, score(), 2, "P2") == 3


def test_every_part_has_every_page_of_an_ordinary_file():
    plain = [{k: v for k, v in span.items() if k != "part"} for span in PAGES]
    assert page_spans.of_part(plain, "P2", ["P1", "P2"]) == plain


def test_a_printed_part_read_as_two_holds_both():
    spans = [{"page": 1, "part": "P1", "parts": 2}, {"page": 2, "part": "P3", "parts": 1}]
    ids = ["P1", "P2", "P3"]
    assert [s["page"] for s in page_spans.of_part(spans, "P2", ids)] == [1]
    assert [s["page"] for s in page_spans.of_part(spans, "P3", ids)] == [2]


def test_a_page_sees_its_own_parts_and_writes_into_the_file():
    tree = score()
    seen = page_spans.view(tree, PAGES[2])
    parts = seen.getroot().findall("part")
    assert [p.get("id") for p in parts] == ["P2"] and parts[0] is tree.getroot().findall("part")[1]
    assert page_spans.view(tree, {"page": 1}) is tree


def test_pages_after_an_edit_are_counted_for_each_part():
    assert edits.spans(PAGES, score())[2] == {**PAGES[2], "measures": 4}    # an empty bar fills it
    assert edits.spans(PAGES, score())[:2] == PAGES[:2]
