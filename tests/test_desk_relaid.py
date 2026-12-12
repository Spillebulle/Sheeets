"""Lines laid out again after a paste or a multi-bar rest changed
(`desk.relays`).  The editor keeps the lines of the page it opened, and bars
pasted over a multi-bar rest were all drawn on the one line the rest had
stood on: 13 bars on a line of 6 (the owner, 2026-12-12)."""

import copy

import pytest

pytest.importorskip("verovio")

from sheeets import edits, passages  # noqa: E402
from sheeets.server import desk, viewer  # noqa: E402

from tests.test_edits import FOUR, note, score  # noqa: E402

EMPTY = note("bar", ticks=16)
BUSY = (note("C5", "eighth", 2) + note("D5", "eighth", 2)) * 4
JOIN = {"op": "multi-rest", "part": "P1", "measure": 8, "to_measure": 15}


def bars():
    """Eight busy bars, eight empty ones, four of crotchets; named, so that
    the editor keeps every line it opened with (`viewer.labelled`)."""
    return score(*([BUSY] * 8 + [EMPTY] * 8 + [FOUR] * 4))


class Shelf:
    """A version whose eight empty bars are one rest, laid out as the viewer lays it out."""
    id = "v1"

    def __init__(self):
        tree = bars()
        edits.begin(tree)
        edits.apply(tree, dict(JOIN))
        self.tree = edits.finish(tree)

    def source(self):
        return copy.deepcopy(self.tree)

    def spans(self):
        return []

    def index(self, how):
        tree = copy.deepcopy(self.tree)
        return viewer.index_of(how.pages(tree, ""), tree)

    def page(self, how, page):
        return None

    def title(self):
        return ""


def lines_of(svg):
    boxes, _w, _h = viewer.page_boxes(svg, 1)
    rows, seen = [], None
    for _page, bar, _staff, left, *_rest in boxes:
        if seen is None or left < seen - 1e-6:
            rows.append([])
        if bar not in rows[-1]:
            rows[-1].append(bar)
        seen = left
    return rows


def pasted(shelf):
    tree = shelf.source()
    held = passages.copied(tree, {"part": "P1", "measure": 0, "to_measure": 7})
    return {"op": "paste", "part": "P1", "measure": 8, "passage": held}


def test_bars_pasted_over_a_rest_are_laid_out_as_the_viewer_lays_them_out():
    work, shelf = desk.Desk(), Shelf()
    before = lines_of(work.preview(shelf, [], page=1)["svg"])
    assert [4, 5, 6, 7, 8, 16] in before                  # the rest is one bar of a line
    paste = pasted(shelf)
    after = lines_of(work.preview(shelf, [paste], page=1)["svg"])
    tree = edits.finish(copy.deepcopy(work.replay(shelf, [paste])["tree"]))
    assert after == lines_of(viewer.Print().pages(tree, "")[0])
    assert max(len(line) for line in after) < 8           # was 13 on one line
    # undone, the lines are the ones it had
    assert lines_of(work.preview(shelf, [], page=1)["svg"]) == before


def test_a_rest_written_as_single_bars_is_laid_out_again_and_a_note_after_it_keeps_those_lines():
    work, shelf = desk.Desk(), Shelf()
    single = {"op": "multi-rest", "part": "P1", "measure": 8, "on": False}
    after = lines_of(work.preview(shelf, [single], page=1)["svg"])
    tree = edits.finish(copy.deepcopy(work.replay(shelf, [single])["tree"]))
    assert after == lines_of(viewer.Print().pages(tree, "")[0])
    assert max(len(line) for line in after) < 13              # 13 on one line without it
    write = {"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": 1}
    assert lines_of(work.preview(shelf, [single, write], page=1)["svg"]) == after


def test_lay_out_again_gives_a_line_squeezed_by_writing_play_s_lines_and_changes_no_note():
    """Sixteen semiquavers written into each of bars 6 to 8 of a named part
    left its lines as they were, each bar written into squeezing the rest of
    its line (measured 2026-12-12); "Lay out lines again" draws Play's."""
    from fractions import Fraction

    class Plain(Shelf):
        def __init__(self):
            self.tree = score(*([FOUR] * 20))

    work, shelf = desk.Desk(), Plain()
    before = lines_of(work.preview(shelf, [], page=1)["svg"])
    ops = [{"op": "write", "part": "P1", "measure": m, "onset": str(Fraction(k, 16)), "type": "16th",
            "step": "C", "octave": 5} for m in (5, 6, 7) for k in range(16)]
    assert lines_of(work.preview(shelf, ops, page=1)["svg"]) == before        # squeezed, not moved
    written = edits.finish(copy.deepcopy(work.replay(shelf, ops)["tree"]))
    again = work.preview(shelf, ops + [{"op": "relayout"}], page=1)
    assert lines_of(again["svg"]) == lines_of(viewer.Print().pages(copy.deepcopy(written), "")[0]) != before
    assert again["said"][-1] == "the lines laid out again"
    relaid = edits.finish(copy.deepcopy(work.replay(shelf, ops + [{"op": "relayout"}])["tree"]))
    from xml.etree import ElementTree as ET
    assert ET.tostring(relaid.getroot()) == ET.tostring(written.getroot())
