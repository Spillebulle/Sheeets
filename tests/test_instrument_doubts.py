"""Which instrument a text over the staff is, asked of a person and written down."""


import pytest

from sheeets import decisions, instrument_doubts, sounding, texts
from tests.test_edits import FOUR, do, score
from tests.test_server_actions import current, finish, music, shown
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_staff_text import _line, _write

from tests.test_sounding import named


def part(*said, name="Percussion", clef="G"):
    tree = score(FOUR, FOUR, clef=clef)
    named(tree, name)
    for measure, text in said:
        do(tree, "text", kind="instrument", text=text, measure=measure)
    return tree


def test_a_name_that_is_two_instruments_is_asked_about_with_both():
    (doubt,) = instrument_doubts.written(part((1, "To Bells")))
    assert (doubt["kind"], doubt["measure"], doubt["text"], doubt["resolved"]) == ("instrument", 1, "To Bells", "")
    assert doubt["instruments"][:2] == ["glockenspiel", "chimes"]


def test_a_change_to_something_unknown_is_asked_about_and_a_known_one_is_not():
    assert [d["text"] for d in instrument_doubts.written(part((0, "To Vib."), (1, "To Waterphone")))] == ["To Waterphone"]


def test_a_change_to_another_player_s_instrument_is_no_question():
    assert instrument_doubts.written(part((0, "To Flugelhorn"))) == []
    assert instrument_doubts.written(part((0, "To Mute"), name="Trombone", clef="F")) == []


def test_what_is_chosen_is_played_from_there_and_the_words_stay():
    tree = part((1, "To Bells"))
    (doubt,) = instrument_doubts.written(tree)
    said = instrument_doubts.choose(tree, doubt, "chimes")
    assert "tubular bells" in said
    heard = [n[5] for n in sounding.sound(tree)["notes"]]
    assert heard[-1] == "chimes" and heard[0] != "chimes"
    (text,) = [d for m in tree.getroot().iter("measure") for d in texts.of_bar(m)]
    assert texts.spelled(text) == "To Bells" and texts.instrument_of(text) == "Tubular bells"
    assert instrument_doubts.written(tree) == []              # said once, not asked again


def test_the_same_words_at_another_bar_are_settled_with_it():
    tree = part((0, "To Waterphone"), (1, "To Waterphone"))
    doubts = instrument_doubts.written(tree)
    instrument_doubts.choose(tree, doubts[0], "windchimes", doubts)
    assert doubts[0]["resolved"] == "" and "wind chimes" in doubts[1]["resolved"]      # the one chosen is the caller's to mark
    assert instrument_doubts.written(tree) == []


def test_back_to_the_percussion_is_no_question():
    """Five of the seven asked about in the first real part this was run on."""
    assert instrument_doubts.written(part((0, "To Perc."), (1, "To Percussion 2"))) == []


def test_words_not_surely_read_are_written_as_the_instrument_that_is_chosen():
    tree, doubts, _ = _write([_line("To Glocl", 320, 180, scanned=True, unsure="not one of the words known here")])
    (doubt,) = [d for d in doubts if d["kind"] == "instrument"]
    assert doubt["instruments"][0] == "glockenspiel" and not doubt["written"] and not doubt["resolved"]
    instrument_doubts.choose(tree, doubt, "glockenspiel")
    ((bar, made),) = [(i, d) for i, m in enumerate(tree.getroot().iter("measure")) for d in texts.of_bar(m)]
    assert bar == doubt["measure"] and texts.spelled(made) == "To Glock." and texts.kind_of(made) == "instrument"


def test_a_file_that_has_changed_is_refused_and_so_is_no_instrument():
    tree = part((1, "To Bells"))
    (doubt,) = instrument_doubts.written(tree)
    with pytest.raises(decisions.Refused):
        instrument_doubts.choose(tree, doubt, "kazoo")
    do(tree, "text", measure=1, index=0, remove=True)
    with pytest.raises(decisions.Refused):
        instrument_doubts.choose(tree, doubt, "chimes")


def test_other_words_mean_what_they_say_again():
    tree = part((1, "To Bells"))
    do(tree, "text", measure=1, index=0, instrument="chimes")
    assert texts.listing(tree.getroot().findall("part/measure")[1])[0]["instrument"] == "chimes"
    do(tree, "text", measure=1, index=0, text="To Vib.")
    assert texts.listing(tree.getroot().findall("part/measure")[1])[0]["instrument"] is None


def test_it_is_taken_through_the_api_with_the_instrument_chosen(signed_in, worker):  # noqa: F811
    piece = upload(signed_in).json()["piece"]["id"]
    tree = part((1, "To Bells"))
    first = finish(signed_in, worker, tree, instrument_doubts.written(tree))
    (doubt,) = shown(signed_in, first)["doubts"]
    assert doubt["take"] == "instrument" and doubt["instruments"][:2] == ["glockenspiel", "chimes"]
    url = f"/api/versions/{first}/doubts/0/take"
    assert signed_in.post(url).status_code == 409 and signed_in.post(url, json={"instrument": "kazoo"}).status_code == 409
    assert current(signed_in, piece) == first
    made = signed_in.post(url, json={"instrument": "chimes"})
    assert made.status_code == 200, made.text
    now = made.json()["version"]
    assert current(signed_in, piece) == now and "tubular bells" in made.json()["said"]
    assert [n[5] for n in sounding.sound(music(signed_in, now))["notes"]][-1] == "chimes"
    (doubt,) = shown(signed_in, now)["doubts"]
    assert doubt["state"] == "taken" and doubt["take"] is None
