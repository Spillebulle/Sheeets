"""Edits in a piece of several printed parts, each its own paper, and bar numbers that begin again."""

import copy
import re
from xml.etree import ElementTree as ET

import pytest

from sheeets import dropped_bars, edits, page_spans
from sheeets.server import desk, viewer
from test_part_maps import file_of, music


def notes_of(tree, part):
    """Each bar of a part by its pitches; an empty bar is ''."""
    return ["".join(f"{n.findtext('pitch/step')}{n.findtext('pitch/octave')}" for n in m.iter("note") if n.find("pitch") is not None)
            for m in tree.getroot().findall("part")[part].findall("measure")]


def edited(tree, *ops):
    tree = edits.begin(copy.deepcopy(tree))
    for op in ops:
        edits.apply(tree, op)
    return tree


def test_a_bar_goes_into_the_printed_part_alone():
    """It went into every part, an empty bar in the middle of the others' music."""
    tree, pages = file_of(music([12, 9]))
    was = [notes_of(tree, p) for p in (0, 1)]
    now = edited(tree, {"op": "insert-bar", "measure": 4, "alone": ["P2"]})
    assert notes_of(now, 0) == was[0]
    assert notes_of(now, 1) == was[1][:5] + [""] + was[1][5:9] + ["", ""]          # one filling bar fewer
    now = edited(tree, {"op": "insert-bar", "measure": 4, "alone": ["P1"]})
    assert notes_of(now, 0) == was[0][:5] + [""] + was[0][5:]
    assert notes_of(now, 1) == was[1] + [""]
    assert [m.get("number") for m in now.getroot().findall("part")[1].findall("measure")] == [str(k) for k in range(1, 14)]


def test_a_bar_taken_out_and_one_written_again_stay_in_the_printed_part():
    tree, _ = file_of(music([12, 9]))
    was = [notes_of(tree, p) for p in (0, 1)]
    now = edited(tree, {"op": "delete-bar", "measure": 2, "alone": ["P2"]})
    assert notes_of(now, 0) == was[0] and notes_of(now, 1) == was[1][:2] + was[1][3:] + [""]
    now = edited(tree, {"op": "delete-bar", "measure": 2, "alone": ["P1"]})
    assert notes_of(now, 0) == was[0][:2] + was[0][3:] and notes_of(now, 1) == was[1][:11]
    now = edited(tree, {"op": "duplicate-bar", "measure": 2, "alone": ["P1"]})
    assert notes_of(now, 0) == was[0][:3] + was[0][2:] and notes_of(now, 1) == was[1] + [""]


def test_a_part_s_own_last_empty_bar_is_kept():
    parts = music([12, 9])
    last = parts[1][-1]
    for note in last.findall("note"):
        last.remove(note)
    note = ET.SubElement(last, "note")
    ET.SubElement(note, "rest", {"measure": "yes"})
    ET.SubElement(note, "duration").text = "4"
    ET.SubElement(ET.SubElement(last, "barline", location="right"), "bar-style").text = "light-heavy"
    tree, _ = file_of(parts)
    for _ in range(5):
        tree = edited(tree, {"op": "insert-bar", "measure": 0, "alone": ["P2"]})
    bars = tree.getroot().findall("part")[1].findall("measure")
    assert bars[13].find("barline") is not None and len(bars) == 14


def test_a_bar_goes_into_every_staff_of_a_score_as_ever():
    tree, _ = file_of(music([12, 12]))
    now = edited(tree, {"op": "insert-bar", "measure": 4})
    assert [notes_of(now, p)[5] for p in (0, 1)] == ["", ""]
    assert edits.origins(now) == [0, 1, 2, 3, 4, None, *range(5, 12)]


def test_until_it_is_saved_no_bar_is_taken_for_another():
    tree, pages = file_of(music([12, 9]))
    now = edited(tree, {"op": "insert-bar", "measure": 4, "alone": ["P2"]})
    assert edits.origins(now) == [0, 1, 2, 3, 4, *[None] * 7]
    assert edits.origins(now, "P1") == list(range(12))
    doubts = [{"part": p, "measure": 6, "number": "7"} for p in ("P1", "P2")]
    assert [(d["measure"], d["number"]) for d in edits.follow_doubts(doubts, tree, now)] == [(6, "7"), (7, "8")]
    assert [(s["first_measure"], s["measures"]) for s in edits.spans(pages, now)] == [(0, 12), (0, 10)]
    edits.finish(now)
    assert edits.APART not in now.getroot().attrib


def test_the_end_of_a_printed_part_is_where_its_own_music_ends():
    tree, _ = file_of(music([12, 9]))
    was = notes_of(tree, 1)
    now = edited(tree)
    done = edits.apply(now, {"op": "insert-bar", "measure": 11, "alone": ["P2"]})
    assert done.bars == [("P2", 9)] and notes_of(now, 1) == was


def test_an_unknown_part_is_refused():
    tree, _ = file_of(music([4, 4]))
    with pytest.raises(edits.Refused):
        edited(tree, {"op": "insert-bar", "measure": 1, "alone": ["P7"]})


class Shelf:
    id = "v1"

    def __init__(self, tree, pages, how):
        self.tree, self.pages = tree, pages
        self._index = viewer.index_of(how.pages(copy.deepcopy(tree), ""), tree)

    def source(self):
        return copy.deepcopy(self.tree)

    def spans(self):
        return self.pages

    def index(self, how):
        return self._index

    def page(self, how, page):
        return None

    def title(self):
        return ""


def same(svg):
    """What a drawing puts where: the engraver makes up its other names anew each time."""
    return re.findall(r' (?:d|transform|points|id)="(?:[mn]-\d|[^a-zE]|translate)[^"]*"', svg)


def test_the_editor_draws_what_a_fresh_one_draws_and_says_which_parts_are_printed():
    tree, pages = file_of(music([30, 22]))
    shelf = Shelf(tree, pages, viewer.Print())
    ops = [{"op": "insert-bar", "measure": 4, "alone": ["P2"]},
           {"op": "move", "part": "P2", "measure": 7, "notes": [0], "steps": 1},
           {"op": "delete-bar", "measure": 9, "alone": ["P1"]}]
    work = desk.Desk()
    for k in range(1, 4):
        got = work.preview(shelf, ops[:k], page=1)
        assert got["printed"] == [["P1"], ["P2"]]
        assert same(got["svg"]) == same(desk.Desk().preview(shelf, ops[:k], page=1)["svg"])
    assert got["measures"] == 29            # the longest, a bar shorter


@pytest.mark.parametrize("at, where", [(3, "after"), (7, "after"), (8, "before")])
def test_numbers_that_begin_again_stay_when_a_bar_goes_in(at, where):
    """One bar put in anywhere in the first tune made the second's 1-8 10-17 (2027-01-01)."""
    tree, _ = file_of(music([16]))
    for k, measure in enumerate(tree.getroot().iter("measure")):
        measure.set("number", str(k % 8 + 1))
    now = edited(tree, {"op": "insert-bar", "measure": at, "where": where})
    assert [int(m.get("number")) for m in now.getroot().iter("measure")] == [*range(1, 10), *range(1, 9)]
    bars = tree.getroot().find("part")
    bars.insert(at + (where == "after"), ET.Element("measure"))
    dropped_bars._renumber(bars.findall("measure"), {at + (where == "after")})
    assert [int(m.get("number")) for m in bars.findall("measure")] == [*range(1, 10), *range(1, 9)]


def test_the_printed_parts_of_a_file():
    spans = [{"page": 1, "part": "P1", "parts": 2}, {"page": 2, "part": "P3", "parts": 1}]
    assert page_spans.printed(spans, ["P1", "P2", "P3"]) == [["P1", "P2"], ["P3"]]
    assert page_spans.printed([{"page": 1}], ["P1", "P2"]) == []
