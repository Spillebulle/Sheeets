"""Edits in a piece of several printed parts, each its own paper, and bar numbers that begin again."""

import copy
import re
from xml.etree import ElementTree as ET

import pytest

from sheeets import dropped_bars, edits, page_spans
from sheeets.server import desk, viewer
from test_breaks import Shelf as Opened
from test_part_maps import file_of, music
from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_viewer import ink, push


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


def test_lines_and_pages_stay_when_one_printed_part_is_edited():
    """A bar put into one part crammed 35 bars on one line, and taking it back left them there: every bar after it
    counted as new, so no line or page began where it had (2027-01-01)."""
    tree, _ = file_of(music([41, 40]))
    how = viewer.Print.of("page")
    shelf, work = Opened(ET.tostring(tree.getroot(), encoding="unicode"), how), desk.Desk()
    first = work.preview(shelf, [], page=1)

    def bars(got):
        return [len(re.findall(r'id="m-0-\d+"', line)) for line in re.split(r'class="[^"]*\bsystem\b[^"]*"', got["svg"])[1:]]
    assert len(first["starts"]) > 1 and max(bars(first)) < 9
    put = [{"op": "insert-bar", "measure": 5, "alone": ["P2"]}]
    out = [*put, {"op": "delete-bar", "measure": 20, "alone": ["P1"]}, {"op": "delete-bar", "measure": 21, "alone": ["P1"]}]
    for ops in (put, out, put, []):
        got = work.preview(shelf, ops, page=1)
        assert len(got["starts"]) == len(first["starts"]) and abs(got["starts"][1] - first["starts"][1]) <= 2, (ops, got["starts"])
        assert max(bars(got)) < 9, (ops, bars(got))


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


def test_a_marking_stays_on_its_part_s_bar_through_an_edit_and_the_app_knows_each_part_s_pages(signed_in, worker):
    client = signed_in
    piece = upload(client).json()["piece"]["id"]
    tree, pages = file_of(music([12, 9]))
    first = finish(client, worker, tree, [{"kind": "engines-differ", "part": "P2", "staff": 1, "measure": 6, "number": "7",
                                           "page": 2, "detail": "", "suggestions": [], "resolved": ""}], pages=pages)
    row = client.get(f"/api/versions/{first}").json()
    assert row["printed"] == [{"parts": ["P1"], "pages": [[1, 0, 12]]}, {"parts": ["P2"], "pages": [[2, 0, 9]]}]
    upper, lower = ink("upper001", first, 6), ink("lower001", first, 6)
    upper["anchor"]["staff"], lower["anchor"]["staff"] = 0, 1
    assert push(client, piece, {"op": "add", "annotation": upper}, {"op": "add", "annotation": lower}).status_code == 200
    done = client.post(f"/api/versions/{first}/edits", json={"ops": [{"op": "insert-bar", "measure": 2, "alone": ["P2"]}]})
    second = done.json()["version"]
    maps = client.get(f"/api/pieces/{piece}/annotations", params={"version": second}).json()["maps"]
    assert maps[f"{first}/0"][12:14] == [0, 6] and maps[f"{first}/1"][12:14] == [1, 7]
    assert maps[first][:3] == [0, 1, 2] and maps[first][6] is None         # an app that reads only this one shows it nowhere
    after = client.get(f"/api/versions/{second}").json()
    assert after["printed"][1]["pages"] == [[2, 0, 10]]
    assert (after["doubts"][0]["measure"], after["doubts"][0]["number"]) == (7, "8")
