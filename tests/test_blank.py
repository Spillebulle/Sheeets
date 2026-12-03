"""An empty piece, and the instruments of a score (`sheeets.blank`)."""

from xml.etree import ElementTree as ET

import pytest

from sheeets import blank, edits, front_matter, signs
from sheeets.edits import Refused

from tests.test_edits import FOUR, do, note, score
from tests.test_passages import full, told

SNARE = {"name": "Snare drum", "short": "S.D.", "clefs": ["percussion"], "lines": 1}
PIANO = {"name": "Piano", "clefs": ["treble", "bass"]}


def test_an_empty_piece_is_bars_of_rest_with_everything_it_was_asked_for():
    tree = blank.piece({"title": "March", "composer": "Me", "instruments": [PIANO, SNARE], "time": [3, 4],
                        "key": -2, "bars": 8, "tempo": "Allegro 1/4 = 120", "pickup": "1"})
    root = tree.getroot()
    assert [len(p.findall("measure")) for p in root.findall("part")] == [8, 8]
    assert front_matter.fields(tree)["title"] == "March" and front_matter.fields(tree)["composer"] == "Me"
    assert edits.frames(root.find("part"))[0].clefs == {1: ("G", 2, 0), 2: ("F", 4, 0)}
    assert edits.frames(root.findall("part")[1])[0].lines == {1: 1}
    assert root.findall("part")[1].find(".//key") is None
    assert [m.get("number") for m in root.find("part")][:2] == ["0", "1"] and full(tree)
    assert signs.barlines_of(root.find("part")[-1])["right"] == "final"
    assert edits.model(tree, {"m-0-0"})[0]["texts"][0]["kind"] == "tempo"
    assert "sheeets" not in ET.tostring(root, encoding="unicode")


def test_an_empty_piece_is_written_in_like_any_other():
    tree = edits.begin(blank.piece({"title": "Solo", "instruments": [SNARE], "bars": 2}))
    do(tree, "write", onset="1", step="E", octave=4, type="eighth")
    assert told(tree)[1] == "x:E4 eighth" and full(tree)


@pytest.mark.parametrize("spec", [
    {}, {"instruments": []}, {"instruments": [{"name": ""}]}, {"instruments": [{"name": "X", "clefs": ["soprano"]}]},
    {"instruments": [SNARE], "time": [4, 5]}, {"instruments": [SNARE], "key": 9}, {"instruments": [SNARE], "bars": 0.5}])
def test_what_is_no_piece_is_refused(spec):
    with pytest.raises(Refused):
        blank.piece(spec)


def test_an_instrument_is_put_in_with_the_bars_the_score_has():
    tree = score(FOUR, note("C4", "whole", 16), FOUR)
    edits.apply(tree, {"op": "time", "measure": 2, "beats": 2, "beat_type": 2})
    edits.apply(tree, {"op": "key", "measure": 1, "fifths": 3})
    done = edits.apply(tree, {"op": "part", "add": PIANO})
    part = tree.getroot().findall("part")[1]
    assert done.select == [(part.get("id"), 0, 0)] and full(tree)
    assert [(f.time, f.keys.get(1)) for f in edits.frames(part)] == [((4, 4), 0), ((4, 4), 3), ((2, 2), 3)]
    assert [m.get("number") for m in part] == ["1", "2", "3"]
    assert [s.get("id") for s in tree.getroot().iter("score-part")] == ["P1", "P2"]
    edits.apply(tree, {"op": "part", "part": "P2", "to": 0})
    assert [p.get("id") for p in tree.getroot().findall("part")] == ["P2", "P1"]
    edits.apply(tree, {"op": "part", "part": "P2", "name": "Celesta", "short": "Cel."})
    assert tree.getroot().find("part-list/score-part/part-abbreviation").text == "Cel."
    edits.apply(tree, {"op": "part", "part": "P1", "remove": True})
    assert [p.get("id") for p in tree.getroot().findall("part")] == ["P2"]
    with pytest.raises(Refused):
        edits.apply(tree, {"op": "part", "part": "P2", "remove": True})
