"""A rest whose count was not read, and the boxed bar numbers after it.

A bass drum part opens with a rest of 8 in a hand-drawn figure nothing could
read; the boxes 17, 25, 33 ... over it all stood 7 bars low (2027-01-01).
"""
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from sheeets import missing_bars, rest_by_marks, rest_counts

REST = '<note><rest measure="yes"/><duration>4</duration></note>'
NOTE = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration></note>"


def score(bars, rests=(), marked=None):
    marked = marked or {}
    inner = "".join(
        f'<measure number="{k + 1}">'
        + (f"<direction><direction-type><rehearsal>{marked[k]}</rehearsal></direction-type></direction>"
           if k in marked else "")
        + (REST if k in rests else NOTE) + "</measure>" for k in range(bars))
    return ET.ElementTree(ET.fromstring(
        f'<score-partwise><part id="P1">{inner}</part></score-partwise>'))


def unread(measure, kind=rest_counts.UNREAD):
    return SimpleNamespace(kind=kind, measure=measure, page=1, resolved="", detail="", suggestions=[])


def test_the_boxed_numbers_after_it_say_how_long_an_unread_rest_is():
    tree = score(30, rests={0}, marked={9: 17, 17: 25, 25: 33})
    doubt = unread(0)
    assert rest_by_marks.as_printed(tree, [doubt]) == [(1, 7, 1)]
    part = tree.getroot().find("part")
    assert len(part) == 37 and part[0].findtext("attributes/measure-style/multiple-rest") == "8"
    assert all(int(n) == k + 1 == int(part[k].get("number")) for k, n in rest_by_marks.marks(part))
    assert doubt.resolved and "rest of 8 bars" in doubt.detail


def test_two_marks_are_not_enough_and_marks_that_disagree_say_nothing():
    for marked in ({9: 17, 17: 25}, {9: 17, 17: 25, 25: 34}):
        assert rest_by_marks.solved(score(30, {0}, marked), [unread(0)]) == []


def test_a_mark_already_off_before_the_rest_leaves_it():
    """Something else is lost too, and this rest would be given its bars."""
    tree = score(30, {10}, {5: 8, 15: 20, 20: 25, 25: 30})
    assert rest_by_marks.solved(tree, [unread(10)]) == []


def test_another_bar_said_to_be_missing_on_the_way_leaves_it():
    tree = score(30, {3}, {10: 13, 15: 18, 25: 28})
    assert len(rest_by_marks.solved(tree, [unread(3)])) == 1
    assert rest_by_marks.solved(tree, [unread(3), unread(7, missing_bars.KIND)]) == []


def test_a_bar_that_is_not_a_rest_is_left():
    assert rest_by_marks.solved(score(30, (), {9: 17, 17: 25, 25: 33}), [unread(0)]) == []
