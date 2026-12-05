"""A bar-repeat sign put on a bar in the editor, or taken off it."""

import pytest

from sheeets import blank, edits, sounding
from sheeets.edits import Refused


def part(bars: int = 4, clefs=("percussion",)):
    tree = edits.begin(blank.piece({"title": "An invented groove", "bars": bars,
                                    "instruments": [{"name": "Drum kit", "clefs": list(clefs)}]}))
    for k in range(4):
        edits.apply(tree, {"op": "write", "part": "P1", "measure": 0, "staff": 1, "layer": 1, "onset": str(k),
                           "type": "quarter", "dots": 0, "step": "C", "octave": 5})
    return tree


def signs(tree):
    return [(k, s.get("type"), s.text) for k, m in enumerate(tree.getroot().findall("part/measure"))
            for s in m.iterfind("attributes/measure-style/measure-repeat")]


def test_a_bar_given_the_sign_is_opened_and_the_bar_after_closes_it():
    tree = part()
    done = edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    assert signs(tree) == [(1, "start", "1"), (2, "stop", None)]
    assert done.bars == [("P1", 1), ("P1", 2)] and "with the sign" in done.said


def test_the_bar_under_the_sign_holds_the_bar_before_so_any_program_plays_it():
    tree = part()
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    second = tree.getroot().findall("part/measure")[1]
    assert len([n for n in second.findall("note") if n.find("rest") is None]) == 4
    played = sounding.sound(edits.finish(tree))
    assert len(played.get("strokes", [])) + len(played["notes"]) == 8


def test_signs_side_by_side_are_one_run_and_one_taken_off_splits_it():
    tree = part(5)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1, "to_measure": 3})
    assert signs(tree) == [(1, "start", "1"), (4, "stop", None)]
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 2, "on": False})
    assert signs(tree) == [(1, "start", "1"), (2, "stop", None), (3, "start", "1"), (4, "stop", None)]


def test_the_sign_on_the_last_bar_has_no_bar_to_close_it_and_needs_none():
    tree = part(2)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    assert signs(tree) == [(1, "start", "1")]


def test_pressed_again_the_sign_comes_off_and_the_notes_stay():
    tree = part()
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    assert signs(tree) == []
    assert len(tree.getroot().findall("part/measure")[1].findall("note")) == 4


def test_the_first_bar_and_a_part_of_two_staves_are_refused():
    with pytest.raises(Refused):
        edits.apply(part(), {"op": "simile", "part": "P1", "measure": 0})
    with pytest.raises(Refused):
        edits.apply(part(clefs=("G", "F")), {"op": "simile", "part": "P1", "measure": 1})
