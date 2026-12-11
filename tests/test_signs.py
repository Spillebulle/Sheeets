"""Signs written, changed and taken out (`sheeets.signs`)."""

from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, signs
from sheeets.edits import Refused

from tests.test_edits import FOUR, bar, do, note, score
from tests.test_passages import EMPTY, full, told


def listed(tree, index=0):
    return [(s["kind"], s["text"], s["at"]) for s in signs.of_bar(tree.getroot().find("part"), index)]


def shown(tree, index=0):
    return edits.model(tree, {f"m-0-{index}"})[0]


def numbers(tree):
    return [m.get("number") for m in tree.getroot().find("part").findall("measure")]


# ------------------------------------------------------------------- at a note


def test_a_mark_is_written_on_notes_and_taken_off_again():
    tree = score(FOUR)
    do(tree, "mark", notes=[0, 1], mark="accent")
    do(tree, "mark", notes=[0], mark="staccato")
    do(tree, "mark", notes=[0], mark="strong-accent")        # instead of the accent
    assert [e["marks"] for e in shown(tree)["events"]] == [["strong-accent", "staccato"], ["accent"], [], []]
    do(tree, "mark", notes=[0], mark="staccato", on=False)
    do(tree, "mark", notes=[1], mark="accent", on=False)
    assert [e["marks"] for e in shown(tree)["events"]] == [["strong-accent"], [], [], []]
    assert bar(tree).findall("note")[1].find("notations") is None
    with pytest.raises(Refused):
        do(tree, "mark", notes=[0], mark="wink")


@pytest.mark.parametrize("mark", sorted(signs.MARKS))
def test_every_mark_can_be_written_and_taken_off(mark):
    tree = score(note("C4") + note("E4", chord=True) + note("D4") * 3)
    do(tree, "mark", notes=[1], mark=mark)
    assert shown(tree)["events"][0]["marks"] == [mark]
    do(tree, "mark", notes=[0], mark=mark, on=False)
    assert bar(tree).find(".//notations") is None


def test_notations_stay_in_the_order_the_format_wants():
    tree = score(FOUR)
    for op in ({"op": "mark", "mark": "accent", "notes": [0]}, {"op": "fermata", "notes": [0]},
               {"op": "mark", "mark": "trill-mark", "notes": [0]}, {"op": "slur", "note": 0}):
        do(tree, **op)
    assert [c.tag for c in bar(tree).find("note/notations")] == ["slur", "ornaments", "articulations", "fermata"]


def test_sticking_and_words_stand_at_their_notes():
    tree = score(FOUR)
    do(tree, "sticking", notes=[0, 2], text="R")
    do(tree, "lyric", note=0, text="Glo-")
    do(tree, "lyric", note=1, text="ri-")
    do(tree, "lyric", note=2, text="a")
    assert [n.findtext("lyric/syllabic") for n in bar(tree).findall("note")] == ["begin", "middle", "end", None]
    assert [e["lyrics"].get("1") for e in shown(tree)["events"]] == ["Glo-", "ri-", "a", None]
    assert [e["sticking"] for e in shown(tree)["events"]] == ["R", "", "R", ""]
    do(tree, "sticking", notes=[0], text="")
    do(tree, "lyric", note=1, text="")
    assert shown(tree)["events"][0]["sticking"] == "" and not shown(tree)["events"][1]["lyrics"]


def test_grace_notes_come_before_their_note_and_share_a_beam():
    tree = score(FOUR)
    do(tree, "grace", note=1, step="B", octave=4)
    assert bar(tree).findall("note")[1].find("grace").get("slash") == "yes"
    do(tree, "grace", note=2, step="C", octave=5, type="16th")
    assert told(tree)[1:4] == ["grace B4 eighth", "grace C5 16th", "D4 quarter"] and full(tree)
    assert [n.findtext("beam") for n in bar(tree).findall("note")[1:3]] == ["begin", "end"]
    assert bar(tree).find("note/grace[@slash]") is None
    do(tree, "delete", notes=[1])
    assert told(tree)[1:3] == ["grace C5 16th", "D4 quarter"]


# --------------------------------------------------------------- beside the staff


def test_a_dynamic_takes_the_place_of_the_one_that_is_there():
    tree = score(FOUR)
    do(tree, "dynamic", note=2, value="pp")
    do(tree, "dynamic", note=2, value="ff")
    do(tree, "dynamic", note=0, value="mf")
    assert listed(tree) == [("dynamic", "mf", "0"), ("dynamic", "ff", "2")]
    do(tree, "dynamic", note=2, value=None)
    assert listed(tree) == [("dynamic", "mf", "0")]
    assert [c.tag for c in bar(tree)][:2] == ["attributes", "direction"]


def test_a_hairpin_goes_from_the_first_note_to_the_end_of_the_last():
    tree = score(FOUR, FOUR)
    do(tree, "line", kind="crescendo", note=1, to_measure=1, to_note=0)
    assert listed(tree) == [("crescendo", "crescendo", "1")] and listed(tree, 1) == []
    children = [c.tag for c in bar(tree, 1)]
    assert children[:2] == ["note", "direction"]
    do(tree, "line", kind="diminuendo", note=1, to_note=3)       # instead of it, and shorter
    assert [w.get("type") for w in tree.getroot().iter("wedge")] == ["diminuendo", "stop"]
    do(tree, "sign", index=0, remove=True)
    assert not list(tree.getroot().iter("direction"))


def test_two_hairpins_at_once_have_numbers_of_their_own():
    tree = score(FOUR)
    do(tree, "line", kind="crescendo", note=0, to_note=3)
    do(tree, "line", kind="diminuendo", note=1, to_note=2)
    found = [(w.get("type"), w.get("number")) for w in tree.getroot().iter("wedge")]
    assert found == [("crescendo", "1"), ("diminuendo", "2"), ("stop", "2"), ("stop", "1")]


def test_notes_under_an_octave_line_stand_where_they_stood_and_sound_higher():
    tree = score(FOUR)
    before = [e["position"] for e in shown(tree)["events"]]
    do(tree, "line", kind="8va", note=1, to_note=2)
    assert [t.split()[0] for t in told(tree)] == ["C4", "D5", "E5", "F4"]
    assert [e["position"] for e in shown(tree)["events"]] == before
    do(tree, "pitch", notes=[1], step="G", octave=4)             # put on the G line
    assert told(tree)[1] == "G5 quarter" and shown(tree)["events"][1]["position"] == 4 * 7 + 4
    do(tree, "sign", index=0, remove=True)
    assert [t.split()[0] for t in told(tree)] == ["C4", "G4", "E4", "F4"]


def test_a_slur_is_written_and_taken_out_at_either_end():
    tree = score(FOUR, FOUR)
    do(tree, "slur", note=0, to_note=3)
    do(tree, "slur", note=3, to_measure=1, to_note=0)
    assert [(s.get("type"), s.get("number")) for s in tree.getroot().iter("slur")] == [
        ("start", "1"), ("stop", "1"), ("start", "2"), ("stop", "2")]
    edits.apply(tree, {"op": "slur", "part": "P1", "measure": 1, "note": 0, "on": False})
    assert [(s.get("type"), s.get("number")) for s in tree.getroot().iter("slur")] == [("start", "1"), ("stop", "1")]
    do(tree, "slur", note=0, on=False)
    assert not list(tree.getroot().iter("slur")) and not list(tree.getroot().iter("notations"))


def test_a_trill_with_its_line():
    tree = score(FOUR)
    do(tree, "trill-line", note=0, to_note=2)
    assert [w.get("type") for w in bar(tree).iter("wavy-line")] == ["start", "stop"]
    assert bar(tree).find(".//trill-mark") is not None


@pytest.mark.parametrize("text, root, kind, bass", [
    ("C", "C", "major", None), ("F#m7", "F", "minor-seventh", None), ("Bb/D", "B", "major", "D"),
    ("Gsus4", "G", "suspended-fourth", None), ("E7b9", "E", "other", None)])
def test_a_chord_symbol_is_read_as_it_is_typed(text, root, kind, bass):
    tree = score(FOUR)
    do(tree, "chord-symbol", note=1, text=text)
    made = bar(tree).find("harmony")
    assert (made.findtext("root/root-step"), made.findtext("kind"), made.findtext("bass/bass-step")) == (root, kind, bass)
    assert listed(tree) == [("chord", text, "1")]
    do(tree, "chord-symbol", note=1, text="")
    assert bar(tree).find("harmony") is None
    with pytest.raises(Refused):
        do(tree, "chord-symbol", note=1, text="H")


# ------------------------------------------------------- barlines and the way through


def test_repeats_endings_and_barlines_are_in_every_part():
    tree = score(FOUR, FOUR, FOUR, FOUR, parts=2)
    do(tree, "barline", kind="repeat-start")
    do(tree, "barline", measure=2, kind="repeat-end", times=3)
    do(tree, "ending", measure=2, number="1")
    do(tree, "ending", measure=3, number="2", open=True)
    do(tree, "barline", measure=3, kind="final")
    for part in tree.getroot().findall("part"):
        have = [signs.barlines_of(m) for m in part.findall("measure")]
        assert have[0]["repeat_start"] and have[2]["repeat_end"] == 3
        assert [h["ending"] for h in have] == ["", "", "1", "2"] and have[3]["right"] == "final"
        assert signs.endings(part) == [(2, 2), (3, 3)]
    assert [c.tag for c in bar(tree, 2).findall("barline")[-1]] == ["bar-style", "ending", "repeat"]
    do(tree, "ending", measure=2, number="")
    do(tree, "barline", measure=2, kind="repeat-end", on=False)
    do(tree, "barline", measure=3, kind="normal")
    assert not bar(tree, 2).findall("barline")


def test_signs_that_send_a_player_stand_at_the_head_or_the_end():
    tree = score(FOUR, FOUR)
    do(tree, "jump", kind="segno")
    do(tree, "jump", measure=1, kind="ds-fine")
    assert listed(tree) == [("segno", "segno", "0")]
    assert listed(tree, 1) == [("words", "D.S. al Fine", "3")] or \
        shown(tree, 1)["texts"][0]["text"] == "D.S. al Fine"
    assert bar(tree, 1).find("direction/sound").get("dalsegno") == "segno"


# ------------------------------------------------------------------ rests of many bars


def joined(tree, part=0):
    return signs.rests_joined(tree.getroot().findall("part")[part])


def test_a_rest_of_many_bars_is_written_in_one_go_and_made_longer_and_shorter():
    tree = score(FOUR, EMPTY, FOUR)
    do(tree, "multi-rest", measure=1, count=12)
    assert len(numbers(tree)) == 14 and joined(tree) == [(1, 12)] and numbers(tree)[-1] == "14"
    assert shown(tree, 1)["multi_rest"] == 12
    do(tree, "multi-rest", measure=1, count=3)
    assert len(numbers(tree)) == 5 and joined(tree) == [(1, 3)] and told(tree, 4) == told(tree, 0)
    do(tree, "multi-rest", measure=1, on=False)
    assert len(numbers(tree)) == 5 and joined(tree) == []
    with pytest.raises(Refused, match="played"):
        do(tree, "multi-rest", measure=0, count=4)


def test_a_rest_is_opened_in_the_middle_and_stays_a_rest_on_both_sides():
    tree = score(FOUR, EMPTY, FOUR)
    do(tree, "multi-rest", measure=1, count=12)
    done = do(tree, "multi-rest", measure=6, open=1)
    assert joined(tree) == [(1, 5), (7, 6)] and len(numbers(tree)) == 14 and done.select == [("P1", 6, 0)]
    do(tree, "write", measure=6, onset="0", step="C", octave=4)
    assert joined(tree) == [(1, 5), (7, 6)]
    do(tree, "multi-rest", measure=1, open=4)               # one bar left is a bar's rest
    assert joined(tree) == [(7, 6)]
    for at, many in ((7, 9), (7, 0), (0, 1)):
        with pytest.raises(Refused):
            do(tree, "multi-rest", measure=at, open=many)


def test_empty_bars_that_are_there_are_joined():
    tree = score(FOUR, EMPTY, EMPTY, EMPTY, FOUR)
    do(tree, "multi-rest", measure=3, to_measure=1)
    assert joined(tree) == [(1, 3)]
    with pytest.raises(Refused, match="nothing is played"):
        do(tree, "multi-rest", measure=0, to_measure=2)


def test_empty_bars_are_joined_as_a_printed_part_splits_them():
    """The owner's 30 empty bars, with double barlines and a time change among
    them, became one rest of 30 (2026-12-11)."""
    tree = score(FOUR, *[EMPTY] * 9, FOUR)
    do(tree, "barline", measure=2, kind="double")          # ends bar 2: a rest begins at 3
    do(tree, "time", measure=5, beats=3, beat_type=4)       # a new time at 5
    do(tree, "jump", measure=7, kind="segno")               # a sign at 7
    done = do(tree, "multi-rest", measure=1, to_measure=9)
    assert joined(tree) == [(1, 2), (3, 2), (5, 2), (7, 3)]
    assert done.said.startswith("rests of 2, 2, 2 and 3 bars")


def test_a_clef_at_the_end_of_a_bar_splits_the_rest_after_it():
    tree = score(FOUR, *[EMPTY] * 4, FOUR)
    measure = tree.getroot().find("part").findall("measure")[2]
    clef = ET.SubElement(ET.SubElement(measure, "attributes"), "clef")
    ET.SubElement(clef, "sign").text = "F"; ET.SubElement(clef, "line").text = "4"
    do(tree, "multi-rest", measure=1, to_measure=4)
    assert joined(tree) == [(1, 2), (3, 2)]


def test_a_line_or_page_begun_inside_does_not_split_the_rest():
    tree = score(FOUR, *[EMPTY] * 4, FOUR)
    do(tree, "break", measure=3, kind="line")
    do(tree, "multi-rest", measure=1, to_measure=4)
    assert joined(tree) == [(1, 4)]


def test_a_rest_of_many_bars_stays_true_when_bars_go_and_music_comes():
    """Its count went on being what it was, and swallowed a bar of music."""
    tree = score(FOUR, EMPTY, EMPTY, EMPTY, EMPTY, FOUR)
    do(tree, "multi-rest", measure=1, to_measure=4)
    do(tree, "delete-bar", measure=1)
    assert joined(tree) == [(1, 3)] and told(tree, 4) == told(tree, 0)
    do(tree, "insert-bar", measure=2, where="after")
    assert joined(tree) == [(1, 4)]
    do(tree, "write", measure=2, onset="0", step="C", octave=4)
    assert joined(tree) == [(3, 2)]
    do(tree, "clear", measure=0, to_measure=0)
    assert joined(tree) == [(3, 2)]


# ----------------------------------------------------------------------- a pickup


def test_a_first_bar_is_made_a_pickup_and_the_numbers_follow():
    tree = score(EMPTY, FOUR, FOUR)
    do(tree, "pickup", length="1")
    assert told(tree) == ["rest quarter"] and numbers(tree) == ["0", "1", "2"] and full(tree)
    assert shown(tree)["pickup"]
    do(tree, "write", onset="0", step="G", octave=4, type="quarter")
    assert told(tree) == ["G4 quarter"] and full(tree)
    do(tree, "pickup", length=None)
    assert told(tree) == ["rest half", "rest quarter", "G4 quarter"] or told(tree)[-1] == "G4 quarter"
    assert numbers(tree) == ["1", "2", "3"] and full(tree)
    do(tree, "pickup", length="1")
    assert told(tree) == ["G4 quarter"]
    with pytest.raises(Refused, match="more music"):
        do(tree, "pickup", length="1/2")


def test_the_record_says_what_signs_were_written():
    tree = score(FOUR)
    parent = ET.ElementTree(ET.fromstring(ET.tostring(tree.getroot())))
    do(tree, "mark", notes=[0], mark="accent")
    do(tree, "dynamic", note=0, value="p")
    do(tree, "barline", kind="double")
    made = edits.record(parent, tree, [{}] * 3, [""] * 3)["bars"][0]
    assert made["after"][0] == "C4 quarter accent"
    assert "dynamic p" in made["stated"] and "barline double" in made["stated"]
