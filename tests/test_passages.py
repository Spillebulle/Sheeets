"""Writing into full bars, and copying, pasting and deleting passages
(`sheeets.passages`)."""

import json
import random
from fractions import Fraction as F
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, notes, passages
from sheeets.edits import Refused

from tests.test_edits import FOUR, bar, do, note, score, state

EMPTY = note("bar", ticks=16)


def told(tree, index=0, part=0):
    """A bar's notes with their values, the way the record says them."""
    found = tree.getroot().findall("part")[part]
    return [t.strip() for t in edits._told(found.findall("measure")[index], edits.frames(found)[index])]


def full(tree):
    return all(state_of["adds_up"] for part in tree.getroot().findall("part")
               for state_of in (edits.bar_state(m, f) for m, f in zip(part.findall("measure"), edits.frames(part))))


def write(tree, onset, step="G", octave=4, **more):
    return do(tree, "write", onset=str(onset), step=step, octave=octave, **more)


# ------------------------------------------------------------- writing over


def test_a_note_written_into_an_empty_bar_leaves_rests_round_it():
    tree = score(EMPTY)
    done = write(tree, 1, type="eighth")
    assert told(tree) == ["rest quarter", "G4 eighth", "rest eighth", "rest half"]
    assert done.select == [("P1", 0, 1)] and full(tree)


def test_a_note_takes_the_place_of_what_it_lies_over():
    tree = score(FOUR)
    write(tree, 1, type="half")
    assert told(tree) == ["C4 quarter", "G4 half", "F4 quarter"]
    write(tree, F(1, 2), type="quarter")
    assert told(tree) == ["C4 eighth", "G4 quarter", "rest eighth", "rest quarter", "F4 quarter"]


def test_a_note_too_long_for_its_bar_is_tied_into_the_next():
    tree = score(FOUR, FOUR)
    write(tree, 3, type="half")
    assert told(tree)[-1] == "G4 quarter tied" and told(tree, 1)[0] == "G4 quarter"
    assert bar(tree, 1).find("note/tie").get("type") == "stop"
    assert full(tree)


def test_writing_past_the_last_bar_adds_one():
    tree = score(FOUR)
    write(tree, 3, type="half")
    assert len(tree.getroot().find("part").findall("measure")) == 2
    assert told(tree, 1) == ["G4 quarter", "rest quarter", "rest half"]


def test_a_second_voice_has_nothing_where_it_does_not_play():
    tree = score(FOUR)
    write(tree, 2, "C", 4, layer=2, type="quarter")
    assert told(tree)[-1] == "C4 quarter v2" and len(told(tree)) == 5
    assert [c.tag for c in bar(tree)][-2:] == ["backup", "note"] and full(tree)
    do(tree, "clear", measure=0, onset="2", to_measure=0, to_onset="3")
    assert told(tree) == ["C4 quarter", "D4 quarter", "rest quarter", "F4 quarter"]


def test_a_length_takes_from_what_follows_and_leaves_rest_behind():
    tree = score(FOUR)
    do(tree, "length", note=0, type="half")
    assert told(tree) == ["C4 half", "E4 quarter", "F4 quarter"]
    do(tree, "length", note=0, type="eighth")
    assert told(tree) == ["C4 eighth", "rest eighth", "rest quarter", "E4 quarter", "F4 quarter"]


def test_a_slur_stays_on_a_note_given_another_length():
    slur = '<notations><slur type="{}" number="1"/></notations>'
    tree = score(note("C4", extra=slur.format("start")) + note("D4", extra=slur.format("stop"))
                 + note("rest", "half", 8))
    do(tree, "length", note=0, type="eighth")
    assert [s.get("type") for s in bar(tree).iter("slur")] == ["start", "stop"]


def test_a_note_written_over_one_end_of_a_slur_takes_the_slur_away():
    slur = '<notations><slur type="{}" number="1"/></notations>'
    tree = score(FOUR, note("C4", extra=slur.format("start")) + note("D4") * 3,
                 note("D4", extra=slur.format("stop")) + note("D4") * 3)
    do(tree, "write", measure=2, onset="0", step="A", octave=4)
    assert not list(tree.getroot().iter("slur"))


def test_a_length_is_divided_and_put_together_again():
    tree = score(FOUR)
    do(tree, "divide", note=1, actual=3)
    assert told(tree) == ["C4 quarter", "D4 eighth 3:2", "rest eighth 3:2", "rest eighth 3:2", "E4 quarter",
                          "F4 quarter"]
    write(tree, F(4, 3), type="eighth")
    write(tree, F(5, 3), "A", type="eighth")
    assert told(tree)[1:4] == ["D4 eighth 3:2", "G4 eighth 3:2", "A4 eighth 3:2"] and full(tree)
    assert [t.get("type") for t in bar(tree).iter("tuplet")] == ["start", "stop"]
    with pytest.raises(Refused):
        write(tree, F(1, 2), type="quarter")        # ends inside it
    write(tree, 1, type="quarter", plain=True)
    assert told(tree) == ["C4 quarter", "G4 quarter", "E4 quarter", "F4 quarter"]
    do(tree, "divide", note=0, actual=5)
    assert told(tree)[0] == "C4 16th 5:4" and full(tree)
    do(tree, "divide", note=2, actual=0)
    assert told(tree)[0] == "rest quarter" and full(tree)


def test_a_dotted_length_is_divided_by_its_three():
    tree = score(note("C4", "quarter", 6, dots=1) * 2, time=(6, 8))
    do(tree, "divide", note=0, actual=4)
    assert told(tree)[0] == "C4 eighth 4:3" and full(tree)


def test_an_accidental_is_printed_where_the_bar_would_read_wrong_without():
    tree = score(FOUR, key=2)
    write(tree, 0, "F", 4, alter=0)
    assert bar(tree).find("note/accidental").text == "natural"
    # the F after it is a sharp by the key and has to say so now
    tree = score(note("C4") + note("F#4") * 3, key=2)
    write(tree, 0, "F", 4, alter=0)
    assert [n.findtext("accidental") for n in bar(tree).findall("note")] == ["natural", "sharp", None, None]


def test_whatever_is_written_the_bars_stay_full():
    random.seed(4)
    tree = score(*[FOUR] * 6, time=(4, 4))
    for _ in range(300):
        op = random.choice(["write", "write", "length", "divide", "clear"])
        m = random.randrange(5)
        have = bar(tree, m).findall("note")
        try:
            if op == "write":
                do(tree, op, measure=m, onset=str(F(random.randrange(16), 4)), step=random.choice("CDEFGAB"),
                   octave=4, type=random.choice(["half", "quarter", "eighth", "16th"]), dots=random.choice([0, 0, 1]),
                   rest=random.random() < .2, layer=random.choice([1, 1, 1, 2]))
            elif op == "length":
                do(tree, op, measure=m, note=random.randrange(len(have)), type=random.choice(["half", "quarter", "eighth"]),
                   dots=0)
            elif op == "divide":
                do(tree, op, measure=m, note=random.randrange(len(have)), actual=random.choice([0, 3, 5]))
            else:
                a, b = sorted(random.sample(range(17), 2))
                do(tree, op, measure=m, to_measure=m, onset=str(F(a, 4)), to_onset=str(F(b, 4)))
        except Refused:                     # nothing was begun
            pass
        assert full(tree), (op, m, told(tree, m))


# -------------------------------------------------------------- copy and paste


def music(tree, part=0):
    return [[(str(e.onset), str(e.duration), e.pitch) for e in b.events]
            for b in notes.staves(tree)[part].bars]


def over(tree, op, first, last, **more):
    return do(tree, op, measure=first, to_measure=last, **more)


def test_three_bars_go_from_one_piece_to_another():
    one = score(FOUR, note("G4", "whole", 16), note("A4", "half", 8) * 2, FOUR)
    other = score(EMPTY, EMPTY, EMPTY, EMPTY, EMPTY, divisions=1, key=-3)
    held = json.loads(json.dumps(passages.copied(one, {"part": "P1", "measure": 0, "to_measure": 2})))
    assert held["whole"] and len(held["bars"]) == 3
    do(other, "paste", measure=1, passage=held)
    assert music(other)[1:4] == music(one)[:3]
    assert told(other, 0) == told(other, 4) == ["rest bar"] and full(other)
    # E and A are flat by this key: what was copied says it is not
    assert bar(other, 1).findall("note")[2].findtext("accidental") == "natural"


def test_part_of_a_bar_is_pasted_at_another_place_and_tied_over_the_barline():
    tree = score(FOUR, note("G4", "half", 8) + note("A4", "half", 8), EMPTY, EMPTY)
    held = passages.copied(tree, {"part": "P1", "measure": 0, "onset": "2", "to_measure": 1, "to_onset": "2"})
    assert held["length"] == "4" and not held["whole"]
    do(tree, "paste", measure=2, onset="3", passage=held)
    assert told(tree, 2) == ["rest quarter", "rest half", "E4 quarter"] or told(tree, 2)[-1] == "E4 quarter"
    assert told(tree, 3) == ["F4 quarter", "G4 half", "rest quarter"] and full(tree)
    held = passages.copied(tree, {"part": "P1", "measure": 1})
    do(tree, "paste", measure=2, onset="1", passage=held)
    assert told(tree, 2)[-1] == "A4 quarter tied" and told(tree, 3)[0] == "A4 quarter"


def test_a_passage_put_in_as_new_bars_brings_its_time_signature_and_gives_it_back():
    waltz = score(note("C4") * 3, note("D4") * 3, time=(3, 4))
    tree = score(FOUR, FOUR)
    held = passages.copied(waltz, {"part": "P1", "measure": 0, "to_measure": 1})
    done = do(tree, "paste", measure=0, new="after", passage=held)
    assert "2 bars put in at bar 2" in done.said
    assert [m.get("number") for m in tree.getroot().iter("measure")] == ["1", "2", "3", "4"]
    assert [f.time for f in edits.frames(tree.getroot().find("part"))] == [(4, 4), (3, 4), (3, 4), (4, 4)]
    assert full(tree) and told(tree, 1) == ["C4 quarter"] * 3


def test_signs_go_along_and_a_hairpin_with_one_end_in_the_selection_does_not():
    loud = '<direction placement="below"><direction-type><dynamics><ff/></dynamics></direction-type></direction>'
    opens = '<direction placement="below"><direction-type><wedge type="crescendo"/></direction-type></direction>'
    shuts = '<direction placement="below"><direction-type><wedge type="stop"/></direction-type></direction>'
    letter = '<direction><direction-type><rehearsal>B</rehearsal></direction-type></direction>'
    tree = score(letter + loud + note("C4") + opens + note("D4") + note("E4") + shuts + note("F4"),
                 opens + FOUR, shuts + FOUR, EMPTY, EMPTY)
    do(tree, "paste", measure=3, passage=passages.copied(tree, {"part": "P1", "measure": 0, "to_measure": 1}))
    assert [w.get("type") for w in bar(tree, 3).iter("wedge")] == ["crescendo", "stop"]
    assert len({w.get("number", "1") for w in bar(tree, 3).iter("wedge")}) == 1
    assert bar(tree, 3).find(".//ff") is not None and bar(tree, 3).find(".//rehearsal") is None
    assert not list(bar(tree, 4).iter("wedge"))
    over(tree, "clear", 3, 4)
    assert told(tree, 3) == ["rest bar"] and not bar(tree, 3).findall("direction")


def test_music_under_a_pasted_passage_is_gone_in_every_voice():
    tree = score(FOUR, FOUR)
    do(tree, "write", measure=1, onset="0", step="C", octave=3, type="whole", layer=2)
    do(tree, "paste", measure=1, passage=passages.copied(tree, {"part": "P1", "measure": 0}))
    assert told(tree, 1) == told(tree, 0)


def test_a_drum_staff_takes_notes_on_the_lines_they_stood_on():
    tune, drums = score(note("B4", "whole", 16)), score(EMPTY, clef="percussion")
    do(drums, "paste", passage=passages.copied(tune, {"part": "P1", "measure": 0}))
    assert told(drums) == ["x:B4 whole"]


def test_a_selection_over_two_parts_is_copied_from_both_and_needs_room():
    tree = score(FOUR, EMPTY, parts=2)
    held = passages.copied(tree, {"part": "P1", "measure": 0, "to_part": "P2"})
    assert len(held["staves"]) == 2
    do(tree, "paste", measure=1, passage=held)
    assert told(tree, 1, 1) == told(tree, 1, 0) == told(tree, 0)
    with pytest.raises(Refused, match="staves"):
        edits.apply(tree, {"op": "paste", "part": "P2", "measure": 1, "passage": held})


def test_a_passage_from_a_device_is_not_trusted():
    tree = score(FOUR)
    held = passages.copied(tree, {"part": "P1", "measure": 0})
    for bad in (None, {}, {**held, "length": "x"}, {**held, "staves": []}, {**held, "length": "0"},
                {**held, "staves": [{**held["staves"][0], "signs": [{"at": "0", "xml": "<sound/>"}]}]}):
        with pytest.raises(Refused):
            do(tree, "paste", passage=bad)


def test_bars_are_deleted_with_the_lines_that_ran_into_them():
    slur = '<notations><slur type="{}" number="1"/></notations>'
    tree = score(note("C4", "whole", 16, extra=slur.format("start")), FOUR,
                 note("C4", "whole", 16, extra=slur.format("stop")), FOUR)
    over(tree, "delete-bars", 1, 2)
    assert len(tree.getroot().find("part").findall("measure")) == 2
    assert not list(tree.getroot().iter("slur"))
    assert [m.get("number") for m in tree.getroot().iter("measure")] == ["1", "2"]
    with pytest.raises(Refused):
        over(tree, "delete-bars", 0, 1)


def test_a_passage_is_written_once_more_after_itself():
    tree = score(FOUR)
    over(tree, "repeat", 0, 0)
    assert told(tree, 1) == told(tree, 0)
    tree = score(note("C4") + note("D4") + note("rest", "half", 8))
    over(tree, "repeat", 0, 0, onset="0", to_onset="2")
    assert told(tree) == ["C4 quarter", "D4 quarter"] * 2


def test_notes_are_moved_in_the_key_and_by_half_tones():
    tree = score(note("E4") + note("F#4") + note("B4") + note("C#5"), key=2)
    over(tree, "transpose", 0, 0, steps=1)
    assert [t.split()[0] for t in told(tree)] == ["F#4", "G4", "C#5", "D5"]
    over(tree, "transpose", 0, 0, semitones=-1)
    assert [t.split()[0] for t in told(tree)] == ["E#4", "F#4", "B#4", "C#5"] or \
        [t.split()[0] for t in told(tree)] == ["F4", "F#4", "C5", "C#5"]


def test_a_file_written_back_by_these_edits_is_still_in_order():
    """MusicXML wants a note's children in one order; some programs refuse a
    file that has them in another."""
    tree = score(FOUR, EMPTY)
    write(tree, F(1, 2), alter=1, head="x", type="eighth")
    do(tree, "divide", note=1, actual=3)
    over(tree, "repeat", 0, 0)
    for node in tree.getroot().iter("note"):
        ranks = [edits._ORDER.index(c.tag) for c in node]
        assert ranks == sorted(ranks), ET.tostring(node)
    assert state(tree)["adds_up"]


# ------------------------------------------------------------ notes one by one


def one_by_one(tree, *picked, **span):
    return json.loads(json.dumps(passages.copied(tree, {"part": "P1", "measure": 0, **span, "only": [f"n-0-{m}-{i}" for m, i in picked]})))


def test_single_notes_are_pasted_with_what_lies_between_them_left_alone():
    tree = score(FOUR, FOUR.replace(">G<", ">C<"))
    was = told(tree, 1)
    held = one_by_one(tree, (0, 0), (0, 2), to_onset="3")
    assert held["loose"] and not held["whole"]
    done = do(tree, "paste", measure=1, passage=held)
    now = told(tree, 1)
    assert [now[0], now[2]] == [told(tree, 0)[0], told(tree, 0)[2]] and [now[1], now[3]] == [was[1], was[3]]
    assert len(done.select) == 2 and full(tree) and "2 notes" in done.said


def test_one_note_of_a_chord_is_copied_alone():
    tree = score(note("C4", "half", 8) + note("E4", "half", 8).replace("<note>", "<note><chord/>") + note("G4", "half", 8), FOUR)
    do(tree, "paste", measure=1, passage=one_by_one(tree, (0, 1), to_onset="2"))
    assert told(tree, 1)[0] == "E4 half" and full(tree)


def test_a_picked_note_of_a_triplet_brings_the_triplet_with_rests():
    tree = score(FOUR, FOUR)
    do(tree, "divide", note=0, actual=3)
    for k in (1, 2):
        do(tree, "write", onset=f"{k}/3", step="A", octave=4, type="eighth")
    do(tree, "paste", measure=1, passage=one_by_one(tree, (0, 1), to_onset="1"))
    assert full(tree)
    assert [("rest" in t) for t in told(tree, 1)[:3]] == [True, False, True]


def test_only_the_picked_notes_are_transposed_and_no_note_is_refused():
    tree = score(FOUR)
    was = told(tree)
    do(tree, "transpose", steps=1, only=["n-0-0-1"])
    assert [a != b for a, b in zip(was, told(tree))] == [False, True, False, False]
    with pytest.raises(Refused):
        passages.copied(tree, {"part": "P1", "measure": 0, "only": []})
