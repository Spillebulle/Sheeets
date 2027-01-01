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


def run(monkeypatch, numbers, on=""):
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


def test_it_can_be_switched_off(monkeypatch):
    assert run(monkeypatch, {1: 10, 2: 22, 4: 5, 5: 9}, on="0")[1] == []


def lengths(tree, short):
    """Every bar four quarters of 4/4, those in `short` two."""
    for k, measure in enumerate(tree.getroot().iter("measure")):
        if k == 0:
            measure.insert(0, ET.fromstring(
                "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
                "</attributes>"))
        ET.SubElement(measure.find("note"), "duration").text = "2" if k in short else "4"


def test_a_movement_that_opens_with_a_pickup_is_counted_from_the_bar_after_it(monkeypatch):
    """Two quarters before the first barline, and the next lines print 5 and 9 one bar on."""
    monkeypatch.setenv(begins_again.SWITCH, "1")
    monkeypatch.setattr(begins_again, "printed_numbers", lambda _s, _p: {(1, 1): 10, (1, 4): 4, (1, 5): 8})
    for short, want in (({31}, ["31", "0", "1", "2"]), (set(), ["31", "32", "33", "34"])):
        tree = part(45, HEADS)
        lengths(tree, short)
        begins_again.as_printed(tree, SPANS, FRONT, "x.pdf", [], lambda _line: None)
        assert [m.get("number") for m in tree.getroot().iter("measure")][30:34] == want


def test_a_whole_first_bar_the_page_does_not_count_is_bar_0():
    """A rest of 4 opens the part and the next line is numbered 4; not where
    the drawing has a bar fewer on that line, nor where one line counts it."""
    def counted(numbers, opening=(4, 9 - 4)):
        tree, doubts = part(45, HEADS), [Doubt("bar-length", "bar 37 is too long", part="P1", measure=36, number="37")]
        found = begins_again.not_counted(tree, SPANS, {(1, k): n for k, n in numbers.items()}, opening, doubts,
                                         lambda _line: None)
        return [m.get("number") for m in tree.getroot().iter("measure")][:3], found, doubts[0]

    numbers, found, doubt = counted({1: 9, 2: 21, 3: 30})
    assert numbers == ["0", "1", "2"] and found[0]["resolved"]
    assert (doubt.number, doubt.detail) == ("36", "bar 36 is too long")
    assert counted({1: 9, 2: 21}, opening=[8])[0] == ["1", "2", "3"]
    assert counted({1: 9, 2: 21}, opening=[1, None])[1] == []      # a rest whose count is not known
    assert counted({1: 9, 2: 21, 3: 32})[1] == [] and counted({1: 9})[1] == []


def test_a_first_bar_the_page_counts_is_bar_1():
    """Four slashes read as three: called a pickup, numbered 0, and the part one too low."""
    def opening(numbers, long=3):
        tree = part(45, HEADS)
        lengths(tree, ())
        tree.getroot().find("part/measure/note/duration").text = str(long)
        for k, measure in enumerate(tree.getroot().iter("measure")):
            measure.set("number", str(k))
        tree.getroot().find("part/measure").set("implicit", "yes")
        doubts = [Doubt("bar-length", "too long", part="P1", measure=36, number="36")]
        found = begins_again.first_bar(tree, SPANS, None, doubts, lambda _line: None, numbers)
        first = tree.getroot().find("part/measure")
        return first.get("number"), first.get("implicit"), len(found), doubts[0].number

    assert opening({(1, 1): 10, (1, 2): 22}) == ("1", None, 1, "37")
    assert opening({(1, 1): 9, (1, 2): 21}) == ("0", "yes", 0, "36")        # a pickup, as printed
    assert opening({(1, 1): 10, (1, 2): 22, (1, 3): 31}) == ("0", "yes", 0, "36")  # they disagree
    assert opening({(1, 1): 10}) == ("0", "yes", 0, "36")                   # one line is not enough
    # a pickup this original counts: bar 1, and still as long as it is
    assert opening({(1, 1): 10, (1, 2): 22}, long=1) == ("1", "yes", 1, "37")


def test_what_the_doubts_say_of_a_bar_is_said_by_its_new_number(monkeypatch):
    """Lists of texts and dynamics named bars 59 and 81 of a tune that ends at 52 (2027-01-01)."""
    monkeypatch.setenv(begins_again.SWITCH, "1")
    monkeypatch.setattr(begins_again, "printed_numbers", lambda _s, _p: {(1, 1): 10, (1, 3): 5, (1, 4): 9})
    doubts = [Doubt("staff-text", "the original prints these words: bar 8, 'solo'; bar 40, 'rit.'; bars 41 to 45", resolved="written at bar 40"),
              Doubt("front-matter", "a movement starts at bar 32 (read)", part="P1", measure=31, number="32", suggestions=["repeat bar 33", "page 40"])]
    begins_again.as_printed(part(45, (9, 31, 35, 39)), SPANS, FRONT, "x.pdf", doubts, lambda _line: None)
    assert doubts[0].detail == "the original prints these words: bar 8, 'solo'; bar 9, 'rit.'; bars 10 to 14"
    assert doubts[0].resolved == "written at bar 9" and doubts[1].detail == "a movement starts at bar 1 (read)"
    assert doubts[1].number == "1" and doubts[1].suggestions == ["repeat bar 2", "page 40"]
