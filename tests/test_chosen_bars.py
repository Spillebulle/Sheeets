"""Bars put in, taken out and written out on a person's choice.

The ingest offers these and changes nothing (`dropped_bars`, `repeat_signs`);
here someone has looked at the bar beside the scan and chosen.  The doubts are
the sidecar's own, as dicts, and after a bar goes in or comes out every one of
them still names the bar it was about.
"""

from dataclasses import asdict

import pytest

from sheeets import decisions, dropped_bars, repeat_signs
from sheeets.transcribe import Doubt
from tests.test_dropped_bars import A, B, C, D, bars, every, lines, put_in, score


def numbers(tree):
    return [m.get("number") for m in tree.getroot().find("part").findall("measure")]


def listed(doubts):
    return [asdict(d) for d in doubts]


def offered():
    """A file a bar short, the second engine's with the bar, and the doubt
    that offers it (a guard failed), between a doubt before and one after."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("bar-length", "bar 2 is short", part="P1", measure=1, number="2"),
              Doubt("bar-length", "bar 4 is short; see bar 3", part="P1", measure=3, number="4")]
    put_in(tree, other, lines(4, 2), settled=every(other) - {("P1", 2)}, doubts=doubts)
    return tree, other, listed(doubts)


def test_an_offered_bar_is_put_in_and_every_doubt_keeps_its_bar():
    tree, other, doubts = offered()
    assert doubts[2]["kind"] == "missing-bars" and doubts[2]["measure"] == 2
    said, at, count = dropped_bars.put_in_chosen(tree, other, doubts, 2)
    assert (at, count) == (2, 1) and "bar 3" in said
    assert bars(tree) == bars(other)
    assert numbers(tree) == list("123456")
    assert [(d["measure"], d["number"]) for d in doubts[:3]] == [(1, "2"), (4, "5"), (2, "3")]
    assert doubts[1]["detail"] == "bar 5 is short; see bar 4"
    # the bar is listed as one put in, with taking it out again as its candidate
    assert doubts[3]["kind"] == "bar-put-in" and doubts[3]["measure"] == 2
    assert doubts[3]["resolved"] == dropped_bars.PUT_IN
    assert doubts[3]["suggestions"][0].startswith("take this bar out again")


def test_a_bar_put_in_on_a_choice_comes_out_again_and_the_doubts_follow_back():
    tree, other, doubts = offered()
    was = bars(tree)
    dropped_bars.put_in_chosen(tree, other, doubts, 2)
    said, at, count = dropped_bars.take_out(tree, doubts, 3)
    assert (at, count) == (2, -1) and "bar 3" in said
    assert bars(tree) == was and numbers(tree) == list("12345")
    assert [(d["measure"], d["number"]) for d in doubts[:2]] == [(1, "2"), (3, "4")]
    assert doubts[1]["detail"] == "bar 4 is short; see bar 3"
    # the doubt of the bar that is gone names no bar
    assert doubts[3]["measure"] is None and doubts[3]["number"] is None


def test_a_bar_the_ingest_put_in_is_taken_out_and_the_doubts_follow():
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("bar-length", "x", part="P1", measure=1, number="2"),
              Doubt("bar-length", "y", part="P1", measure=3, number="4"),
              Doubt("missing-bars", "about 1 bar of this page may be missing", page=1)]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    doubts = listed(doubts)
    assert [(d["measure"], d["number"]) for d in doubts] == [
        (1, "2"), (4, "5"), (None, None), (2, "3")]
    assert doubts[2]["resolved"]
    dropped_bars.take_out(tree, doubts, 3)
    assert numbers(tree) == list("12345")
    assert bars(tree) == [bars(other)[i] for i in (0, 1, 3, 4, 5)]
    assert [(d["measure"], d["number"]) for d in doubts] == [
        (1, "2"), (3, "4"), (None, None), (None, None)]
    # the page is a bar short again, and says so
    assert doubts[2]["resolved"] == "" and "taken out again" in doubts[2]["detail"]


def test_a_bar_is_not_taken_out_twice():
    tree, other, doubts = offered()
    dropped_bars.put_in_chosen(tree, other, doubts, 2)
    dropped_bars.take_out(tree, doubts, 3)
    doubts[3]["resolved"] = "you chose: taken out"
    held = bars(tree)
    with pytest.raises(decisions.Refused):
        dropped_bars.take_out(tree, doubts, 3)
    assert bars(tree) == held


def test_a_bar_changed_since_it_was_put_in_is_not_taken_out():
    """Taking it out is the undoing of putting it in; a bar that has since
    been given other notes is somebody's later decision."""
    tree, other, doubts = offered()
    dropped_bars.put_in_chosen(tree, other, doubts, 2)
    measure = tree.getroot().find("part").findall("measure")[2]
    measure.find("note/pitch/step").text = "B"
    before = [dict(d) for d in doubts]
    with pytest.raises(decisions.Refused, match="changed"):
        dropped_bars.take_out(tree, doubts, 3)
    assert len(bars(tree)) == 6 and doubts == before


def test_a_doubt_whose_bar_has_moved_is_refused():
    tree, other, doubts = offered()
    doubts[2]["measure"] = 1      # stale: the host is bar 3 and this names bar 2's place
    held = bars(tree)
    with pytest.raises(decisions.Refused, match="moved"):
        dropped_bars.put_in_chosen(tree, other, doubts, 2)
    assert bars(tree) == held


def test_an_offered_bar_is_not_put_in_twice():
    tree, other, doubts = offered()
    again = dict(doubts[2])
    dropped_bars.put_in_chosen(tree, other, doubts, 2)
    again.update(measure=3, number="4")     # the same offer, followed to where its host now is
    doubts.append(again)
    held, before = bars(tree), [dict(d) for d in doubts]
    with pytest.raises(decisions.Refused):
        dropped_bars.put_in_chosen(tree, other, doubts, 4)
    assert bars(tree) == held and doubts == before


def test_a_bar_offered_after_the_last_is_put_in_at_the_end():
    tree, other = score([A, B], [C]), score([A, B], [C, D])
    doubts = []
    put_in(tree, other, lines(2, 2), settled=every(other) - {("P1", 3)}, doubts=doubts)
    doubts = listed(doubts)
    assert "after bar 3" in doubts[0]["suggestions"][0]
    said, at, count = dropped_bars.put_in_chosen(tree, other, doubts, 0)
    assert (at, count) == (3, 1) and bars(tree) == bars(other) and numbers(tree) == list("1234")
    assert (doubts[0]["measure"], doubts[0]["number"]) == (3, "4")


def test_spans_follow_a_bar_put_in_or_taken_out():
    spans = [{"page": 1, "first_measure": 0, "measures": 4},
             {"page": 2, "first_measure": 4, "measures": 3}]
    assert dropped_bars.spans_after(spans, 2, 1) == [
        {"page": 1, "first_measure": 0, "measures": 5},
        {"page": 2, "first_measure": 5, "measures": 3}]
    assert dropped_bars.spans_after(spans, 5, -1) == [
        {"page": 1, "first_measure": 0, "measures": 4},
        {"page": 2, "first_measure": 4, "measures": 2}]
    # a bar put in after the last of a page belongs to that page
    assert dropped_bars.spans_after(spans, 4, 1, page=1)[0]["measures"] == 5


# ------------------------------------------------------- the bar before again


def test_an_empty_bar_is_written_out_as_the_bar_before():
    tree = score([A, B, "", C])
    said = repeat_signs.repeat_previous(tree, "P1", 2, "2")
    assert bars(tree)[2] == bars(tree)[1] and "bar 3" in said and "bar 2" in said
    assert numbers(tree) == list("1234")


def test_a_bar_that_is_no_longer_empty_is_not_overwritten():
    tree = score([A, B, C])
    with pytest.raises(decisions.Refused, match="empty"):
        repeat_signs.repeat_previous(tree, "P1", 2, "2")
    assert bars(tree)[2] != bars(tree)[1]


def test_the_bar_to_repeat_must_be_the_one_the_doubt_named():
    tree = score([A, B, "", C])
    with pytest.raises(decisions.Refused):
        repeat_signs.repeat_previous(tree, "P1", 2, "7")
    assert bars(tree)[2] == []


# ------------------------------------------------------------- stale indexes


def test_a_doubt_s_bar_is_found_only_under_the_number_it_was_listed_with():
    tree = score([A, B, C])
    assert decisions.bar_of(tree, "P1", 1, "2").get("number") == "2"
    with pytest.raises(decisions.Refused, match="moved"):
        decisions.bar_of(tree, "P1", 1, "3")
    with pytest.raises(decisions.Refused):
        decisions.bar_of(tree, "P1", 9, "2")
