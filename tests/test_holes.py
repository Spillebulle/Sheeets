"""Part of a bar nothing was read in (`holes`): always asked about, filled
where the like bars of the piece fill it in one way."""

from types import SimpleNamespace

from sheeets import gap_fill, holes
from sheeets.transcribe import Doubt

from test_gap_fill import score

SPANS = [SimpleNamespace(page=1, first_measure=0, measures=99)]
WHOLE = [("n", "C", 8), ("n", "G", 4), ("r", 4)]
HOLE = [("n", "C", 8), ("f", 4), ("r", 4)]
OTHER = [("n", "C", 8), ("n", "D", 4), ("r", 4)]


def held(tree, bar):
    return [(n.findtext("pitch/step") or "r", int(n.findtext("duration")))
            for n in tree.getroot().findall("part/measure")[bar].findall("note")]


def test_a_hole_no_other_bar_fills_is_asked_about_and_left():
    tree = score(HOLE, [("n", "A", 16)])
    found = holes.as_printed(tree, SPANS, [])
    assert [(f["measure"], f["resolved"], f["kind"]) for f in found] == [(0, "", "nothing-read")]
    assert "beat 3 to 4" in found[0]["detail"]
    assert held(tree, 0) == [("C", 8), ("r", 4)]


def test_a_hole_is_filled_as_the_like_bars_fill_it_and_still_asked_about():
    """17 of 17 judged on pictures with a known answer; no bar with a hole was
    right before, of 122."""
    tree = score(WHOLE, HOLE, WHOLE)
    found = holes.as_printed(tree, SPANS, [])
    assert held(tree, 1) == [("C", 8), ("G", 4), ("r", 4)]
    assert found[0]["resolved"] == "" and "bars 1, 3" in found[0]["detail"]


def test_like_bars_that_differ_fill_nothing_and_are_offered():
    tree = score(WHOLE, HOLE, OTHER)
    found = holes.as_printed(tree, SPANS, [])
    assert held(tree, 1) == [("C", 8), ("r", 4)]
    assert len(found[0]["suggestions"]) == 2


def test_a_second_voice_that_begins_late_is_no_hole():
    tree = score([("n", "C", 16), ("b", 16), ("f", 8), ("n", "E", 8)])
    assert holes.as_printed(tree, SPANS, []) == []


def test_a_bar_asked_about_already_gets_no_second_question():
    tree = score(HOLE, [("n", "A", 16)])
    doubt = Doubt("second-reading-differs", "the two differ", part="P1", measure=0)
    assert holes.as_printed(tree, SPANS, [doubt]) == []
    tree = score(HOLE, WHOLE)
    assert holes.as_printed(tree, SPANS, [doubt]) == []
    assert held(tree, 0)[1] == ("G", 4) and "Listed before: the two differ" in doubt.detail


def _filled_with_a_rest():
    return Doubt("second-reading-differs", "copisteria left part of this bar unread (nothing written where "
                 "rest@2+1 stand in its second reading); and so on", part="P1", measure=1,
                 resolved=gap_fill.RESOLVED)


def test_a_rest_put_in_a_hole_is_asked_about_where_a_like_bar_has_a_note():
    """A bass drum part with the same bar eleven times: in two of them the
    second reading saw a rest where a roll is printed (2027-01-01)."""
    rest = [("n", "C", 8), ("r", 4), ("r", 4)]
    doubt = _filled_with_a_rest()
    holes.as_printed(score(WHOLE, rest), SPANS, [doubt])
    assert doubt.resolved == "" and "G4@2+1 there, as in bar 1" in doubt.suggestions[0]
    doubt = _filled_with_a_rest()
    holes.as_printed(score([("n", "A", 16)], rest), SPANS, [doubt])
    assert doubt.resolved == gap_fill.RESOLVED
