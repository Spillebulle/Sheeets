"""One doubt about many bars for one cause: it follows its bars, and one answer holds for all of them."""

import random
from xml.etree import ElementTree as ET

import pytest

from sheeets import feedback, jumps, many_bars
from sheeets.server import offers
from tests.test_papers import marked
from tests.test_part_maps import bar, file_of
from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401

BARS = 12
ODD = [2, 5, 6, 9]


def odd_heads(part="P1", bars=ODD):
    """A tree of twelve bars with a G5 at the second quarter of some, and the doubt that they are crosses."""
    r = random.Random(3)
    made = [bar(r, k + 1) for k in range(BARS)]
    for at in bars:
        pitch = made[at].findall("note")[1].find("pitch")
        pitch.find("step").text, pitch.find("octave").text = "G", "5"
    tree, _ = file_of([made])
    return tree, {"kind": "notehead-differs", "detail": "crosses. Bars: 3, 6-7, 10.", "page": 1, "part": part, "staff": 1, "measure": bars[0], "number": str(bars[0] + 1),
                  "suggestions": [], "resolved": "", "bars": list(bars), "heads": [[at, "G5", 1.0] for at in bars], "shape": "x"}


@pytest.fixture
def piece(signed_in, worker):
    made = upload(signed_in, title="Invented").json()["piece"]["id"]
    tree, doubt = odd_heads()
    return signed_in, made, finish(signed_in, worker, tree, [doubt])


def now(client, piece):
    version = client.get(f"/api/pieces/{piece}").json()["current_version_id"]
    return version, client.get(f"/api/versions/{version}").json()["doubts"][0]


def test_it_follows_its_bars_through_edits(piece):
    client, made, version = piece
    def edit(op):
        at, _ = now(client, made)
        client.post(f"/api/versions/{at}/edits", json={"ops": [op]}).raise_for_status()
        return now(client, made)[1]
    found = edit({"op": "insert-bar", "measure": 5, "where": "before"})
    assert (found["bars"], found["measure"], found["number"]) == ([2, 6, 7, 10], 2, "3")
    assert found["heads"] == [[2, "G5", 1.0], [6, "G5", 1.0], [7, "G5", 1.0], [10, "G5", 1.0]]
    found = edit({"op": "delete-bar", "measure": 2})                     # its first bar: it stands at the next
    assert (found["bars"], found["measure"], found["number"]) == ([5, 6, 9], 5, "6")
    for at in (9, 6):
        found = edit({"op": "delete-bar", "measure": at})
    assert found["measure"] == 5 and "bars" not in found and len(found["heads"]) == 1       # one bar left: as any other
    assert edit({"op": "delete-bar", "measure": 5})["measure"] is None


def test_the_printed_head_is_written_in_every_bar_by_one_press(piece):
    client, made, version = piece
    doubt = now(client, made)[1]
    assert doubt["take"] == "heads-as-printed"
    taken = client.post(f"/api/versions/{version}/doubts/0/take", json={})
    assert taken.status_code == 200 and "4 noteheads written as x" in taken.json()["said"]
    fresh, doubt = now(client, made)
    assert doubt["state"] == "taken" and doubt["take"] is None and doubt["bars"] == ODD
    music = ET.fromstring(client.get(f"/api/versions/{fresh}/files/score.musicxml").content)
    heads = [[n.findtext("notehead") for n in m.findall("note")] for m in music.iter("measure")]
    assert heads == [[None, "x", None, None] if k in ODD else [None] * 4 for k in range(BARS)]


def test_it_is_shown_beside_the_reading_with_how_many_bars_it_is(piece):
    client, _made, version = piece
    choices = client.get(f"/api/versions/{version}/doubts/0/choices").json()["choices"]
    assert [c["id"] for c in choices] == ["file", "heads-as-printed"]
    assert choices[1]["take"] and choices[1]["note"] == "This puts it in all 4 bars." and choices[1]["differs"] == 1


def test_a_note_changed_since_is_left_and_said():
    tree, doubt = odd_heads()
    tree.getroot().find("part")[5].findall("note")[1].find("pitch/step").text = "A"
    assert offers.write_heads(tree, doubt) == "3 noteheads written as x; 1 changed since was left as it is"
    for measure in tree.getroot().iter("measure"):
        for note in measure.findall("note"):
            note.find("pitch/step").text = "B"
    with pytest.raises(offers.decisions.Refused):
        offers.write_heads(tree, doubt)


def test_without_a_shape_told_it_only_asks():
    _tree, doubt = odd_heads()
    assert offers.offered({**doubt, "shape": None}) is None and offers.offered({**doubt, "shape": "no such head"}) is None
    assert offers.offered({**doubt, "resolved": "written"}) is None


def test_an_offer_of_one_bar_is_none_for_many():
    """Taken, it put one bar right and closed the question for all."""
    one = {"kind": "engines-differ", "measure": 3, "part": "P1", "suggestions": ["C4@0+1"], "resolved": ""}
    assert offers.offered(one) == "second-engine-bar" and offers.offered({**one, "bars": [3, 4]}) is None
    other = {**one, "kind": "readings-disagree", "suggestions": []}
    assert offers.other_reading(other) and not offers.other_reading({**other, "bars": [3, 4]})


def test_one_answer_says_it_of_every_bar():
    tree, doubt = odd_heads()
    def known(state):
        said = feedback.Said(tree=tree, doubts=[doubt], reviews={0: state})
        return feedback.truth([said])
    assert sorted(known("right").right) == [("P1", at) for at in ODD]
    assert sorted(known("wrong").wrong) == [("P1", at) for at in ODD]
    assert not known("corrected").right                       # (which was put right, the edits say)


def test_split_off_it_counts_from_its_own_part_s_first_bar():
    doubt = {"bars": [12, 15], "heads": [[12, "G5", 0], [15, "G5", 2]], "measure": 2, "number": "13"}
    assert many_bars.moved(doubt, lambda b: b - 10)
    assert doubt["bars"] == [2, 5] and doubt["heads"] == [[2, "G5", 0], [5, "G5", 2]] and doubt["measure"] == 2


def test_the_bars_that_repeat_it_under_a_sign_are_moved_with_it():
    one = {"measure": 4, "repeats": [5, 6, 7]}
    assert not many_bars.moved(one, lambda b: None if b == 6 else b + 1)          # (its own bar is the caller's)
    assert one["repeats"] == [6, 8] and one["measure"] == 4
    many = {"measure": 1, "bars": [1, 3], "repeats": [2]}
    assert many_bars.moved(many, lambda b: None if b == 2 else b)
    assert many["repeats"] is None and many["bars"] == [1, 3]


def test_words_not_read_surely_are_written_at_their_own_bar_and_played(signed_in, worker):
    """A Dal Segno the reading was not sure of: its bar is known, so one press writes it there."""
    made = upload(signed_in, title="Invented").json()["piece"]["id"]
    tree, _ = odd_heads()
    jumps._put_in(tree.getroot().find("part")[4], "segno")
    version = finish(signed_in, worker, tree, [jumps.unread(1, tree.getroot().find("part"), 7, "Dal Segno", "below")])
    doubt = now(signed_in, made)[1]
    assert doubt["write"] == ["Dal Segno"] and doubt["measure"] == 7
    taken = signed_in.post(f"/api/versions/{version}/doubts/0/take", json={"part": "P1", "measure": 7, "text": "Dal Segno"})
    assert taken.status_code == 200, taken.text
    fresh, doubt = now(signed_in, made)
    assert doubt["state"] == "taken" and doubt["write"] == []
    played = [b[0] for b in signed_in.get(f"/api/versions/{fresh}/sound").json()["bars"]]
    assert played == [*range(8), *range(4, BARS)]
    music = ET.fromstring(signed_in.get(f"/api/versions/{fresh}/files/score.musicxml").content)
    assert [d.get("placement") for d in list(music.iter("measure"))[7].iter("direction")] == ["below"]
