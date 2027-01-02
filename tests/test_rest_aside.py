"""The bar whose second voice only rests (`rest_aside`): a small reading beside a small file."""

from types import SimpleNamespace as N
from xml.etree import ElementTree as ET

import pytest

from sheeets import rest_aside, witness

SPAN = N(page=1, first_measure=0, measures=1, parts=1)


def _note(kind, ticks, dots=0, place="C5", hidden=False, accidental=False):
    what = "<rest/>" if kind in ("rest", "hidden") else (
        f"<pitch><step>{place[0]}</step><octave>{place[1]}</octave></pitch>")
    name = "" if hidden else f"<type>{kind}</type>"
    return (f"<note{' print-object=\'no\'' if hidden else ''}>{what}<duration>{ticks}</duration><voice>1</voice>"
            f"{name}{'<dot/>' * dots}{'<accidental>flat</accidental>' if accidental else ''}</note>")


def _tree(*notes, key=0):
    return ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'/></part-list><part id='P1'><measure number='1'>"
        f"<attributes><divisions>4</divisions><key><fifths>{key}</fifths></key><time><beats>3</beats>"
        "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        + "".join(notes) + "</measure></part></score-partwise>"))


def _token(cls, onset=None, dots=0, pos=1, **more):
    return {"cls": {"v": cls}, "dots": {"v": dots}, "pos": {"v": pos}, "voice": {"v": 1}, "tup": {"v": "none"},
            "grace": {"v": "none"}, "alter": {"v": "key"}, "onset": onset, "tie": 0.0, **more}


#: quarter, dotted eighth, 16th, [the rest], dotted eighth, 16th
READ = [_token("note_quarter", 0.0), _token("note_eighth", 1.0, 1), _token("note_16th", 1.75),
        {"cls": {"v": "mRest_measure"}}, _token("note_eighth", 2.0, 1, pos=3), _token("note_16th", 2.75)]
HELD = [_note("quarter", 4), _note("eighth", 3, 1), _note("16th", 1), _note("hidden", 12, hidden=True)]


@pytest.fixture
def lined_up(monkeypatch):
    def give(tokens):
        monkeypatch.setattr(witness, "tokens_by_bar", lambda *_a: {(0, 0): tokens})
    return give


def _say(tree):
    return [(n.findtext("voice"), n.findtext("type") or "bar", len(n.findall("dot")),
             (n.findtext("pitch/step") or "r") + (n.findtext("pitch/alter") or ""), n.findtext("duration"))
            for n in tree.iter("note")]


def test_the_notes_behind_the_silent_voices_rest_are_put_back(lined_up):
    """Ten bars of three scans had lost them, and were as printed after."""
    lined_up(READ)
    tree = _tree(*HELD)
    found = rest_aside.put_back(tree, [SPAN], {1: {"tokens": {}}})
    assert _say(tree) == [("1", "quarter", 0, "C", "4"), ("1", "eighth", 1, "C", "3"), ("1", "16th", 0, "C", "1"),
                          ("1", "eighth", 1, "E", "3"), ("1", "16th", 0, "C", "1"), ("2", "bar", 0, "r", "12")]
    assert tree.findtext(".//backup/duration") == "12"
    assert all(n.get("print-object") is None for n in tree.iter("note"))
    assert "the 2 notes printed behind it left out" in found[0]["detail"] and found[0]["resolved"]


def test_a_bar_that_lost_nothing_only_gets_its_rest_beside_the_notes(lined_up):
    lined_up([_token("note_half", 0.0, 1), {"cls": {"v": "mRest_measure"}}])
    tree = _tree(_note("half", 12, 1), _note("hidden", 12, hidden=True))
    assert "left out" not in rest_aside.put_back(tree, [SPAN], {1: {"tokens": {}}})[0]["detail"]
    assert _say(tree) == [("1", "half", 1, "C", "12"), ("2", "bar", 0, "r", "12")]


def test_a_note_put_in_is_in_the_key(lined_up):
    lined_up([*READ[:4], _token("note_eighth", 2.0, 1, pos=0), READ[5]])
    tree = _tree(*HELD, key=-2)
    rest_aside.put_back(tree, [SPAN], {1: {"tokens": {}}})
    assert _say(tree)[3][3] == "B-1"


@pytest.mark.parametrize("tokens, notes", [
    ([*READ[:4], READ[4]], HELD),                                                 # the bar is not full
    ([*READ[:4], _token("note_eighth", 2.25, 1), READ[5]], HELD),                 # a gap
    ([*READ[:4], _token("note_eighth", 2.0, 1, tup={"v": "3/2"}), READ[5]], HELD),
    ([*READ[:4], _token("note_eighth", 2.0, 1, alter={"v": -1}), READ[5]], HELD),
    ([*READ[:4], _token("note_eighth", 2.0, 1, tie=0.9), READ[5]], HELD),
    (READ, [_note("quarter", 4, accidental=True), *HELD[1:]]),                    # a sign that may still hold
    (READ, [_note("half", 8), HELD[-1]]),                                         # other notes than the reader's
    ([t for t in READ if "onset" in t], HELD),                                    # no such rest on the page
])
def test_a_bar_with_anything_left_to_guess_stays(lined_up, tokens, notes):
    lined_up(tokens)
    tree = _tree(*notes)
    was = ET.tostring(tree.getroot())
    assert rest_aside.put_back(tree, [SPAN], {1: {"tokens": {}}}) == [] and ET.tostring(tree.getroot()) == was
