"""A take played on a keyboard written as one edit (`sheeets.record`), and
the spelling of a key pressed (`passages.spelled_key`), which the app's
`spell.ts` must say the same as."""

import json
from pathlib import Path

import pytest

from sheeets import edits, passages, record
from sheeets.edits import Refused

from tests.test_edits import FOUR, bar, do, note, score
from tests.test_passages import full, told

EMPTY = note("bar", ticks=16)
TABLE = Path(__file__).resolve().parent.parent / "app" / "src" / "lib" / "spelling.json"


def take(tree, notes, length, **more):
    return do(tree, "record", staff=1, onset="0", length=str(length), notes=notes, **more)


def p(step="C", octave=4, alter=0, head=None):
    return [step, octave, alter, head]


# ------------------------------------------------------------ spelling a key


def test_the_app_spells_every_key_in_every_key_signature_as_the_editor_does():
    """`app/src/lib/spelling.json` is what both hold to: 15 keys x 128 keys
    pressed.  Made again with `python tests/test_record.py` where the rule
    changes on purpose."""
    want = {str(fifths): [list(passages.spelled_key(m, fifths)) for m in range(128)] for fifths in range(-7, 8)}
    assert json.loads(TABLE.read_text(encoding="utf-8")) == want


def test_a_black_key_is_spelled_by_the_key_signature():
    assert passages.spelled_key(61, 0) == ("C", 4, 1)            # C sharp in C
    assert passages.spelled_key(61, -3) == ("D", 4, -1)          # D flat with three flats
    assert passages.spelled_key(66, -6) == ("G", 4, -1)          # G flat in six flats
    assert passages.spelled_key(65, 6) == ("E", 4, 1)            # E sharp in F sharp major
    assert passages.spelled_key(60, 7) == ("B", 3, 1)            # B sharp, an octave below


# -------------------------------------------------------------------- a take


def test_a_take_is_written_with_rests_where_nothing_was_played():
    tree = score(EMPTY)
    done = take(tree, [["0", "1", 1, [p("C")]], ["2", "1/2", 1, [p("E")]]], 4)
    assert told(tree) == ["C4 quarter", "rest quarter", "E4 eighth", "rest eighth", "rest quarter"]
    assert full(tree) and "a take of 2 notes recorded in bar 1" == done.said
    assert done.select == [("P1", 0, 0)]


def test_a_note_held_over_the_barline_is_tied_and_bars_are_added_at_the_end():
    tree = score(EMPTY)
    take(tree, [["3", "2", 1, [p("G")]], ["5", "1", 1, [p("A")]]], 8)
    assert len(tree.getroot().find("part").findall("measure")) == 2
    assert told(tree)[-1] == "G4 quarter tied" and told(tree, 1)[0] == "G4 quarter"
    assert bar(tree, 1).find("note/tie").get("type") == "stop"
    assert told(tree, 1)[1] == "A4 quarter" and full(tree)


def test_lengths_are_spelled_as_the_editor_spells_them():
    tree = score(EMPTY)
    take(tree, [["1/2", "3/2", 1, [p("D")]], ["5/2", "3/2", 1, [p("E")]]], 4)
    # a syncope from an off-beat is one value, as a written note is
    assert told(tree) == ["rest eighth", "D4 quarter.", "rest eighth", "E4 quarter."]
    assert full(tree)


def test_keys_pressed_together_are_one_chord_with_their_accidentals():
    tree = score(EMPTY, key=-1)
    take(tree, [["0", "4", 1, [p("C"), p("E", 4, -1), p("B", 4, -1)]]], 4)
    assert [edits._spelled(n) for n in bar(tree).findall("note")] == ["C4", "Eb4", "Bb4"]
    assert bar(tree).findall("note")[1].find("chord") is not None and full(tree)


def test_a_stretch_marked_as_a_triplet_is_written_as_one():
    tree = score(EMPTY)
    third = "1/3"
    take(tree, [["0", third, 1, [p("C")]], [third, third, 1, [p("D")]], ["2/3", third, 1, [p("E")]],
                ["1", "1", 1, [p("F")]]], 4, tuplets=[["0", "1"]])
    notes = bar(tree).findall("note")
    assert [n.findtext("time-modification/actual-notes") for n in notes[:3]] == ["3", "3", "3"]
    assert [n.findtext("type") for n in notes[:3]] == ["eighth"] * 3
    assert notes[0].find("notations/tuplet").get("type") == "start"
    assert notes[2].find("notations/tuplet").get("type") == "stop"
    assert full(tree)


def test_a_second_voice_is_laid_beside_the_first():
    tree = score(EMPTY)
    take(tree, [["0", "1", 1, [p("E", 5)]], ["1", "1", 1, [p("F", 5)]], ["0", "4", 2, [p("C", 4)]]], 4,
         layers=[1, 2])
    said = told(tree)
    assert "C4 whole v2" in " ".join(said) or any(s.startswith("C4 whole") for s in said)
    assert full(tree)


def test_a_take_writes_over_what_was_in_its_voice_and_leaves_the_rest():
    tree = score(FOUR, FOUR)
    take(tree, [["0", "1", 1, [p("G")]]], 2)
    assert told(tree) == ["G4 quarter", "rest quarter", "E4 quarter", "F4 quarter"]
    assert told(tree, 1) == told(score(FOUR))


def test_a_drum_take_is_written_on_the_drum_staff_with_its_heads():
    tree = score(EMPTY, clef="percussion")
    take(tree, [["0", "1", 1, [p("F", 4, None), p("G", 5, None, "x")]], ["1", "1", 1, [p("G", 5, None, "x")]]], 4)
    notes = bar(tree).findall("note")
    assert notes[0].find("unpitched/display-step").text == "F"
    assert notes[1].findtext("notehead") == "x" and notes[1].find("chord") is not None
    assert full(tree)


def test_an_unsure_bar_is_marked_and_becomes_a_doubt_offering_the_other_way():
    tree = score(EMPTY, EMPTY)
    other = {"staff": 1, "onset": "0", "length": "4", "notes": [["0", "4", 1, [p("C")]]], "layers": [1]}
    take(tree, [["0", "4", 1, [p("C")]], ["4", "2", 1, [p("D")]]], 8,
         unsure=[{"bar": 1, "why": "D was played between beats 2 and 3", "said": "D on beat 3", "other": other}])
    doubts = record.unsure_doubts(tree)
    assert len(doubts) == 1 and doubts[0]["measure"] == 1 and doubts[0]["kind"] == "recorded"
    assert doubts[0]["offer"] == other and doubts[0]["suggestions"] == ["D on beat 3"]
    edits.finish(tree)
    assert bar(tree, 1).get(edits.UNSURE) is None


def test_the_other_way_is_taken_over_its_bar_alone():
    tree = score(EMPTY, EMPTY)
    take(tree, [["0", "4", 1, [p("C")]], ["4", "2", 1, [p("D")]]], 8)
    other = {"staff": 1, "onset": "0", "length": "4", "notes": [["1", "2", 1, [p("D")]]], "layers": [1]}
    said = record.take_other(tree, {"part": "P1", "measure": 1, "number": "2", "offer": other,
                                    "suggestions": ["D on beat 2"]})
    assert told(tree, 1) == ["rest quarter", "D4 half", "rest quarter"] and told(tree)[0] == "C4 whole"
    assert "written the other way" in said


@pytest.mark.parametrize("bad", [
    {"notes": [["0", "1", 1, [["H", 4, 0, None]]]]},
    {"notes": [["5", "1", 1, [p()]]]},
    {"notes": [["0", "1", 1, [p()]], ["0", "1", 1, [p("D")]]]},
    {"notes": [["0", "1/3", 1, [p()]]], "tuplets": [["0", "5/2"]]},
    {"notes": [], "length": "0"},
])
def test_a_take_that_cannot_be_written_is_refused(bad):
    tree = score(EMPTY)
    with pytest.raises(Refused):
        do(tree, "record", staff=1, onset="0", **{"length": "4", **bad})


if __name__ == "__main__":
    TABLE.write_text(json.dumps({str(f): [list(passages.spelled_key(m, f)) for m in range(128)]
                                 for f in range(-7, 8)}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {TABLE}")
