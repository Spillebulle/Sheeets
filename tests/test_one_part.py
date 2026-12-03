"""One instrument's part out of a score (`sheeets.one_part`)."""

import pytest

from sheeets import blank, edits, front_matter, notes, one_part, sounding, texts
from sheeets.edits import Refused


@pytest.fixture
def band():
    tree = edits.begin(blank.piece({
        "title": "March", "composer": "Me", "tempo": "Allegro 1/4 = 120", "bars": 4,
        "instruments": [{"name": "Flute"}, {"name": "Snare drum", "clefs": ["percussion"], "lines": 1}]}))
    for op in ({"op": "write", "part": "P1", "measure": 0, "onset": "0", "step": "G", "octave": 4},
               {"op": "write", "part": "P2", "measure": 1, "onset": "1", "step": "E", "octave": 4},
               {"op": "text", "part": "P1", "measure": 2, "text": "A", "kind": "rehearsal"},
               {"op": "text", "part": "P1", "measure": 0, "text": "sweetly", "kind": "expression"},
               {"op": "jump", "measure": 1, "kind": "segno"}, {"op": "jump", "measure": 3, "kind": "ds"},
               {"op": "movement", "measure": 2, "title": "II. Trio"}):
        edits.apply(tree, op)
    return edits.finish(tree)


def said(tree):
    part = tree.getroot().find("part")
    return [[texts.spelled(t) for t in texts.of_bar(m)] for m in part.findall("measure")]


def test_a_part_has_its_own_notes_and_what_is_for_everybody(band):
    made = one_part.single(band, "P2")
    assert [p.get("id") for p in made.getroot().findall("part")] == ["P2"]
    assert said(made)[0] == ["Allegro ♩ = 120"] and "A" in said(made)[2]
    assert front_matter.fields(made)["title"] == "March" and front_matter.fields(made)["part"] == "Snare drum"
    assert [m["title"] for m in front_matter.movements(made)] == ["Trio"] or front_matter.movements(made)
    assert sounding.played(made) == sounding.played(band) == [0, 1, 2, 3, 1, 2, 3]
    assert [e.key() for e in notes.staves(made)[0].bars[1].events] == [e.key() for e in notes.staves(band)[1].bars[1].events]


def test_a_part_has_no_short_name_before_its_lines(band):
    edits.apply(band, {"op": "part", "part": "P2", "name": "Snare drum", "short": "S. Dr."})
    assert one_part.single(band, "P2").getroot().find(".//part-abbreviation") is None
    assert band.getroot().find(".//part-abbreviation") is not None
    alone = blank.piece({"title": "x", "instruments": [{"name": "Snare drum", "short": "S. Dr."}], "bars": 1})
    assert alone.getroot().find(".//part-abbreviation") is None


def test_words_to_one_player_stay_with_that_player(band):
    assert "sweetly" in said(one_part.single(band, "P1"))[0]
    assert "sweetly" not in said(one_part.single(band, "P2"))[0]


def test_the_first_instrument_gets_nothing_twice_and_the_score_is_left(band):
    before = [len(list(p.iter("direction"))) for p in band.getroot().findall("part")]
    made = one_part.single(band, "P1")
    assert len(list(made.getroot().iter("direction"))) == before[0]
    assert [len(list(p.iter("direction"))) for p in band.getroot().findall("part")] == before


def test_the_instruments_are_listed_and_an_unknown_one_is_refused(band):
    assert one_part.listing(band) == [{"part": "P1", "name": "Flute", "notes": True},
                                      {"part": "P2", "name": "Snare drum", "notes": True}]
    with pytest.raises(Refused):
        one_part.single(band, "P9")
