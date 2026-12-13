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


def test_a_sign_over_four_bars_repeats_the_four_before_and_is_one_sign():
    tree = part(9)
    done = edits.apply(tree, {"op": "simile", "part": "P1", "measure": 4, "to_measure": 7, "many": 4})
    assert signs(tree) == [(4, "start", "4"), (8, "stop", None)]
    assert "the 4 bars before" in done.said
    measures = tree.getroot().findall("part/measure")
    assert len([n for n in measures[4].findall("note") if n.find("rest") is None]) == 4
    played = sounding.sound(edits.finish(tree))
    assert len(played.get("strokes", [])) + len(played["notes"]) == 8


def test_a_one_bar_sign_is_put_in_beside_a_sign_over_four_bars_and_leaves_it_be():
    """The owner, 2026-12-13: three bars marked in a part that had a four-bar
    sign elsewhere, and "This part has a sign that repeats two or more bars"."""
    tree = part(12)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 4, "to_measure": 7, "many": 4})
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 9, "to_measure": 11})
    assert signs(tree) == [(4, "start", "4"), (8, "stop", None), (9, "start", "1")]


def test_a_run_of_one_bar_signs_ending_where_a_longer_sign_begins_is_closed_first():
    tree = part(10)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1, "to_measure": 4})
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 5, "to_measure": 6, "many": 2})
    assert signs(tree) == [(1, "start", "1"), (5, "stop", None), (5, "start", "2"), (7, "stop", None)]


def test_a_longer_sign_is_refused_over_another_sign_too_few_bars_before_or_a_part_of_it():
    tree = part(12)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 4, "to_measure": 7, "many": 4})
    with pytest.raises(Refused):
        edits.apply(tree, {"op": "simile", "part": "P1", "measure": 6, "to_measure": 9, "many": 2, "on": True})
    with pytest.raises(Refused):
        edits.apply(part(6), {"op": "simile", "part": "P1", "measure": 2, "to_measure": 5, "many": 4})
    with pytest.raises(Refused):
        edits.apply(part(12), {"op": "simile", "part": "P1", "measure": 4, "to_measure": 6, "many": 2})


def test_pressed_again_on_its_bars_the_longer_sign_comes_off():
    tree = part(9)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 4, "to_measure": 7, "many": 4})
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 4, "to_measure": 7, "many": 4})
    assert signs(tree) == []


def _held_empty(tree, k):
    """Bar `k` as the reading writes a bar under a sign: nothing in it but a
    forward over the bar."""
    import xml.etree.ElementTree as ET
    measure = tree.getroot().findall("part/measure")[k]
    length = sum(int(n.findtext("duration")) for n in measure.findall("note"))
    for child in [c for c in measure if c.tag in ("note", "backup", "forward")]:
        measure.remove(child)
    ET.SubElement(ET.SubElement(measure, "forward"), "duration").text = str(length)


def _notes(tree, k):
    return len([n for n in tree.getroot().findall("part/measure")[k].findall("note") if n.find("rest") is None])


def test_a_sign_over_bars_held_empty_under_a_sign_copies_what_they_play_and_comes_off_whole():
    """The owner put a sign over eight bars (2026-12-13) whose bars before
    stood under the reading's four-bar signs, held empty as the reading writes
    them: the first three bars came out empty, and taking the sign off again
    left them so."""
    tree = part(6)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    _held_empty(tree, 1)
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 2, "to_measure": 3, "many": 2})
    assert [_notes(tree, k) for k in range(4)] == [4, 0, 4, 4]
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 2, "to_measure": 3, "many": 2})
    assert signs(tree) == [(1, "start", "1"), (2, "stop", None)]
    assert [_notes(tree, k) for k in range(4)] == [4, 0, 4, 4]
    edits.apply(tree, {"op": "simile", "part": "P1", "measure": 1})
    assert signs(tree) == [] and _notes(tree, 1) == 4
