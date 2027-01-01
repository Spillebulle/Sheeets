"""Segno, coda and the words that send a player on (`jumps`)."""

import base64
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sheeets import digit_shapes, digits, jump_shapes, jumps

STAFF = (200.0, 240.0)                       # ten pixels between its lines


def _ink(shapes, name, size):
    from scipy import ndimage

    packed = next(p for font, what, p in shapes.SHAPES if font == "Bravura" and what == name)
    bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:576].reshape(24, 24)
    return ndimage.zoom(bits.astype(float), size / 24, order=1) > 0.5


def _page(*things):
    """A page with one staff and ink at places over it."""
    page = np.full((400, 900), 255.0)
    for k in range(5):
        page[int(STAFF[0] + 10 * k)] = 0
    for ink, x, y in things:
        page[y:y + ink.shape[0], x:x + ink.shape[1]][ink] = 0
    return page


def _circled(number):
    yy, xx = np.mgrid[:60, :60]
    away = np.hypot(yy - 30, xx - 30)
    ink = (away < 29) & (away > 26)
    for k, digit in enumerate(number):
        small = _ink(digit_shapes, int(digit), 26)
        ink[17:17 + small.shape[0], 6 + 22 * k:6 + 22 * k + small.shape[1]] |= small
    return ink


@pytest.mark.parametrize("sign", ["segno", "coda"])
def test_a_sign_is_known_by_its_shape_and_found_on_the_page(sign):
    found = jumps.search(_page((_ink(jump_shapes, sign, 40), 300, 130)), [STAFF])
    assert [seen.sign for seen in found] == [sign]


def test_a_number_in_a_circle_or_over_a_rest_is_no_sign():
    """48 codas in one score were rehearsal numbers in circles, and segnos on
    others the count over a rest."""
    page = _page((_circled("63"), 100, 120), (_ink(digit_shapes, 8, 20), 300, 170), (_ink(digit_shapes, 4, 20), 500, 170))
    assert jumps.search(page, [STAFF]) == []
    assert jumps.at_box(page, (100, 120, 160, 180)).sign() is None


def _token(cls, box):
    return {"cls": {"v": cls}, "real": {"p": 1.0}, "box": list(box)}


def _score(*bars):
    return ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'><part-name>Percussion</part-name></score-part></part-list><part id='P1'>"
        + "".join(f"<measure number='{k + 1}'>{held}<note><rest/><duration>4</duration></note></measure>"
                  for k, held in enumerate(bars)) + "</part></score-partwise>"))


def _sign(name):
    return f"<direction placement='above'><direction-type><{name}/></direction-type></direction>"


def _said(words):
    return f"<direction placement='above'><direction-type><words>{words}</words></direction-type></direction>"


SPAN = SimpleNamespace(page=1, first_measure=0, measures=3, parts=1)


def _held(monkeypatch, tree, page, boxes=()):
    """`as_printed` on a page of three bars of 300 px each, with the engine's
    own sign boxes at (bar, class, box)."""
    from sheeets import staff_text

    bars = [staff_text.Bar((300.0 * k, 200.0, 300.0 * (k + 1), 240.0), 0, k,
                           [_token(cls, box) for at, cls, box in boxes if at == k]) for k in range(3)]
    monkeypatch.setattr(staff_text, "bars_of", lambda *_args: bars)
    monkeypatch.setattr(staff_text, "_box", lambda token: tuple(token["box"]))
    return jumps.as_printed(tree, [SPAN], {1: ({}, page)})[0]


def test_a_sign_that_is_something_else_is_taken_out_and_that_is_said(monkeypatch):
    tree = _score("", _sign("coda"), "")
    found = _held(monkeypatch, tree, _page((_circled("63"), 330, 120)), [(1, "repeatMark_coda", (330, 120, 390, 180))])
    assert tree.find(".//coda") is None and tree.find(".//direction") is None
    assert found[0]["resolved"] and "bar 2" in found[0]["detail"] and found[0]["measure"] == 1


def test_a_sign_with_its_shape_stays_and_nothing_is_said(monkeypatch):
    tree = _score("", _sign("segno"), "")
    ink = _ink(jump_shapes, "segno", 40)
    found = _held(monkeypatch, tree, _page((ink, 330, 130)), [(1, "repeatMark_segno", (330, 130, 370, 170))])
    assert tree.find(".//segno") is not None and found == []


def test_a_missed_sign_is_written_where_a_word_sends_the_player_there_and_else_asked_about(monkeypatch):
    page = _page((_ink(jump_shapes, "segno", 40), 330, 130))
    tree = _score("", "", _said("Dal Segno"))
    found = _held(monkeypatch, tree, page)
    assert jumps._written(tree.findall(".//measure")[1], "segno") and found[0]["resolved"]
    assert jumps.unanswered(tree) == []

    tree = _score("", "", "")
    found = _held(monkeypatch, tree, page)
    assert tree.find(".//segno") is None and not found[0]["resolved"] and found[0]["number"] == "2"


def test_a_sign_whose_place_is_not_found_again_is_kept_and_said(monkeypatch):
    tree = _score("", _sign("coda"), "")
    found = _held(monkeypatch, tree, _page())
    assert tree.find(".//coda") is not None and not found[0]["resolved"]


def test_an_order_with_nowhere_to_go_is_said():
    """Played as it was read, "Dal Segno" with no segno goes back to bar 1."""
    told = jumps.unanswered(_score("", _said("To Coda 2nd time"), _said("Dal Segno")))
    assert [(d["number"], "segno" in d["detail"], bool(d["resolved"])) for d in told] == [("2", False, False), ("3", True, False)]
    assert jumps.unanswered(_score(_sign("segno"), _said("To Coda") , _said("D.S. al Coda") + _sign("coda"))) == []
    assert ["D.S." in d["detail"] for d in jumps.unanswered(_score(_sign("segno"), "", ""))] == [True]


def test_a_repeat_that_opens_and_never_ends_is_said():
    opens, ends = (f'<barline location="{side}"><repeat direction="{way}"/></barline>'
                   for side, way in (("left", "forward"), ("right", "backward")))
    told = jumps.unended(_score(opens, "", opens, ends, opens, ""))
    assert [d["number"] for d in told] == ["1", "5"] and not any(d["resolved"] for d in told)
    assert "before the next one opens at bar 3" in told[0]["detail"] and "the last bar" in told[1]["detail"]
    assert jumps.unended(_score(opens + ends, ends, opens, ends)) == []


def _over(first, last, number, *bars):
    """`bars` with a bracket over the bars `first` to `last`, as the file has it."""
    bars = list(bars)
    for at, side, kind in ((first, "left", "start"), (last, "right", "stop")):
        bars[at] += f'<barline location="{side}"><ending number="{number}" type="{kind}"/></barline>'
    return bars


_OPENS, _ENDS = (f'<barline location="{side}"><repeat direction="{way}"/></barline>'
                 for side, way in (("left", "forward"), ("right", "backward")))


def _written(tree):
    return jumps._brackets(tree.getroot().find("part").findall("measure"))


def test_a_first_bracket_runs_to_its_repeat():
    """The engine writes every bracket over one bar: the other bars of the
    first time were played both times."""
    bars = _over(4, 4, "2", *_over(1, 1, "1", _OPENS, "", "", _ENDS, ""))
    tree = _score(*bars)
    told = jumps.brackets(tree)
    assert _written(tree) == [[1, 3, [1]], [4, 4, [2]]]
    assert [bool(d["resolved"]) for d in told] == [True]
    assert tree.find(".//measure[4]/barline/repeat") is not None and jumps.brackets(tree) == []


def test_a_bracket_begins_at_the_barline_by_its_corner():
    tree = _score(*_over(4, 4, "2", *_over(1, 1, "1", _OPENS, "", "", _ENDS, "")))
    told = jumps.brackets(tree, begins={("P1", 1): 2})
    assert _written(tree) == [[2, 3, [1]], [4, 4, [2]]] and all(d["resolved"] for d in told)
    tree = _score(*_over(1, 1, "2", _ENDS, "", ""))          # never past the end of a repeat
    jumps.brackets(tree, begins={("P1", 0): 1})
    assert _written(tree) == [[1, 1, [2]]]


def test_the_corner_is_looked_for_in_the_engines_own_box(monkeypatch):
    from sheeets import staff_text

    bars = [staff_text.Bar((300.0 * k, 200.0, 300.0 * (k + 1), 240.0), 0, k, []) for k in range(3)]
    monkeypatch.setattr(staff_text, "bars_of", lambda *_args: bars)
    monkeypatch.setattr(staff_text, "_box", lambda token: tuple(token["box"]))
    for left, want in ((580, {("P1", 1): 2}), (310, {})):
        bars[1].tokens[:] = [_token("ending_1", (left, 150, 880, 190))]
        assert jumps.corners(_score("", "", ""), [SPAN], {1: ({}, None)}) == want


def test_a_number_no_reader_could_name_is_every_time_before_the_next():
    """"1-3." comes back as "x", and a player that finds no number in a
    bracket plays its bars never."""
    tree = _score(*_over(2, 2, "4", *_over(1, 1, "x", _OPENS, _ENDS, "")))
    assert all(d["resolved"] for d in jumps.brackets(tree)) and _written(tree)[0] == [1, 1, [1, 2, 3]]
    tree = _score(*_over(1, 1, "x", _OPENS, _ENDS, ""))      # nothing after it: asked
    told = jumps.brackets(tree)
    assert _written(tree) == [[1, 1, [1]]] and [bool(d["resolved"]) for d in told] == [False]


def test_a_second_bracket_gets_its_first_only_where_the_words_say_so():
    for words, want in ((_said("1. soli"), [[1, 1, [1]], [2, 2, [2]]]), ("", [[2, 2, [2]]])):
        tree = _score(*_over(2, 2, "2", _OPENS, words + _ENDS, ""))
        told = jumps.brackets(tree)
        assert _written(tree) == want and [bool(d["resolved"]) for d in told] == [len(want) == 2]


def test_a_first_bracket_with_no_repeat_after_it_is_asked_about():
    tree = _score(*_over(1, 1, "1", _OPENS, "", ""))
    told = jumps.brackets(tree)
    assert _written(tree) == [[1, 1, [1]]] and len(told) == 1 and not told[0]["resolved"]


def test_the_words_are_known_by_their_letters():
    assert [jumps.order(t) for t in ("D.S. al Coda", "To coda 2nd time", "D.C.", "Fine", "rall. al fine", "Cod")] == [
        "dal-segno", "to-coda", "da-capo", "fine", None, None]
    assert jumps.cleaned("4 Coda") == "Coda" and jumps.cleaned("Dal Segno") == "Dal Segno"
    assert jumps.cleaned("DS al") is None and jumps.speaks_of("DS al")
    assert not jumps.speaks_of("S. Dr.") and not jumps.speaks_of("Mam - bo!")
