"""Bar numbers that begin again at a movement, where the page's own say so."""
import xml.etree.ElementTree as ET

from sheeets import begins_again
from sheeets.transcribe import Doubt, PageRead


def part(bars, heads=()):
    root = ET.Element("score-partwise")
    one = ET.SubElement(root, "part", id="P1")
    for k in range(bars):
        measure = ET.SubElement(one, "measure", number=str(k + 1))
        if k in heads:
            ET.SubElement(measure, "print", {"new-system": "yes"})
        ET.SubElement(ET.SubElement(measure, "note"), "rest")
    return ET.ElementTree(root)


HEADS = (9, 21, 31, 35, 39)
SPANS = [PageRead(page=1, first_measure=0, measures=45, parts=1)]
FRONT = {"movements": [{"measure": 0, "title": "I. Dawn", "written": True, "first": False},
                       {"measure": 31, "title": "II. The Mill", "written": True, "first": False}]}


def run(monkeypatch, numbers, on="1"):
    monkeypatch.setenv(begins_again.SWITCH, on)
    monkeypatch.setattr(begins_again, "printed_numbers", lambda _s, _p: {(1, k): n for k, n in numbers.items()})
    tree = part(45, HEADS)
    doubts = [Doubt("bar-length", "too long", part="P1", measure=36, number="37")]
    found = begins_again.as_printed(tree, SPANS, FRONT, "x.pdf", doubts, lambda _line: None)
    return [m.get("number") for m in tree.getroot().iter("measure")], found, doubts, tree


def test_the_second_movement_is_numbered_from_1_as_the_page_does(monkeypatch):
    numbers, found, doubts, tree = run(monkeypatch, {1: 10, 2: 22, 4: 5, 5: 9})
    assert numbers == [str(n) for n in range(1, 32)] + [str(n) for n in range(1, 15)]
    assert [d["measure"] for d in found] == [31] and "'II. The Mill'" in found[0]["detail"]
    assert doubts[0].number == "6"
    assert list(tree.getroot().iter("measure"))[30].findtext("barline/bar-style") == "light-heavy"


def test_a_page_that_counts_on_keeps_counting(monkeypatch):
    numbers, found, *_ = run(monkeypatch, {1: 10, 2: 22, 4: 36, 5: 40})
    assert numbers[-1] == "45" and found == []


def test_numbers_that_do_not_say_what_the_bars_say_change_nothing(monkeypatch):
    assert run(monkeypatch, {1: 10, 2: 22, 4: 7, 5: 19})[1] == []


def test_it_waits_for_the_app(monkeypatch):
    assert run(monkeypatch, {1: 10, 2: 22, 4: 5, 5: 9}, on="")[1] == []
