"""A piece as times, for playing it back (`sheeets.sounding`)."""

import pytest

from sheeets import blank, edits, sounding

from tests.test_edits import FOUR, do, note, score

WHOLE = note("C4", "whole", 16)


def order(tree):
    return sounding.played(tree)


def heard(tree, which="notes"):
    return sounding.sound(tree)[which]


def test_bars_come_one_after_another_at_the_tempo_that_is_printed():
    tree = score(FOUR, FOUR)
    do(tree, "text", kind="tempo", text="1/4 = 60")
    made = sounding.sound(tree)
    assert [b[:3] for b in made["bars"]] == [[0, 0.0, 4.0], [1, 4.0, 8.0]] and made["seconds"] == 8
    assert [n[:3] for n in made["notes"]][:3] == [[0.0, 1.0, 60], [1.0, 1.0, 62], [2.0, 1.0, 64]]


def test_a_new_tempo_holds_from_where_it_stands():
    tree = score(FOUR, FOUR)
    do(tree, "text", kind="tempo", text="1/4 = 60")
    do(tree, "text", kind="tempo", text="1/4 = 120", note=2)
    assert [n[0] for n in heard(tree)][:6] == [0.0, 1.0, 2.0, 2.5, 3.0, 3.5]


def test_a_tempo_word_with_no_number_is_what_it_usually_means():
    assert sounding._speed("Allegro") == 132 and sounding._speed("Allegretto") == 112
    assert sounding._speed("Allegro ♩ = 80") == 80
    assert sounding._speed("with love") is None


def bars(count):
    return score(*[WHOLE] * count)


def test_a_repeat_is_played_twice_and_endings_one_each():
    tree = bars(5)
    do(tree, "barline", measure=1, kind="repeat-start")
    do(tree, "barline", measure=2, kind="repeat-end")
    assert order(tree) == [0, 1, 2, 1, 2, 3, 4]
    do(tree, "ending", measure=2, to_measure=2, number="1")
    do(tree, "ending", measure=3, to_measure=3, number="2")
    assert order(tree) == [0, 1, 2, 1, 3, 4]


def test_a_repeat_with_no_beginning_goes_back_to_the_last_one_or_the_start():
    tree = bars(4)
    do(tree, "barline", measure=1, kind="repeat-end")
    do(tree, "barline", measure=3, kind="repeat-end")
    assert order(tree) == [0, 1, 0, 1, 2, 3, 2, 3]


def test_dal_segno_al_coda_takes_the_repeats_once():
    tree = bars(7)
    do(tree, "barline", measure=2, kind="repeat-end")
    do(tree, "jump", measure=1, kind="segno")
    do(tree, "jump", measure=3, kind="to-coda")
    do(tree, "jump", measure=4, kind="ds-coda")
    do(tree, "jump", measure=5, kind="coda")
    assert order(tree) == [0, 1, 2, 0, 1, 2, 3, 4, 1, 2, 3, 5, 6]


def test_da_capo_al_fine_stops_there():
    tree = bars(4)
    do(tree, "jump", measure=1, kind="fine")
    do(tree, "jump", measure=3, kind="dc-fine")
    assert order(tree) == [0, 1, 2, 3, 0, 1]


def test_a_dynamic_and_a_hairpin_are_how_loud():
    tree = score(FOUR, FOUR)
    do(tree, "dynamic", onset="0", value="p")
    do(tree, "line", kind="crescendo", note=0, to_note=3)
    do(tree, "dynamic", measure=1, onset="0", value="ff")
    level = [n[3] for n in heard(tree)]
    assert level[0] == 50 and level == sorted(level) and level[4] == level[7] == 106


def test_a_tied_note_is_one_and_a_tied_drum_is_struck_once():
    tree = score(WHOLE, WHOLE)
    do(tree, "tie", notes=[0])
    assert [n[1:3] for n in heard(tree)] == [[4.8, 60]]
    drum = score(note("x:C5", "whole", 16), note("x:C5", "whole", 16), clef="percussion")
    do(drum, "tie", notes=[0])
    assert [s[1] for s in heard(drum, "strokes")] == ["snare"]


def test_a_roll_is_many_strokes_and_slashes_are_counted():
    tree = score(note("x:C5", "whole", 16), clef="percussion")
    do(tree, "text", kind="tempo", text="1/4 = 60")
    do(tree, "tremolo", notes=[0], strokes=1)
    assert len(heard(tree, "strokes")) == 8
    do(tree, "tremolo", notes=[0], strokes=3)
    assert len(heard(tree, "strokes")) > 40


def test_a_transposing_instrument_sounds_where_it_sounds():
    tree = blank.piece({"title": "x", "instruments": [{"name": "Glockenspiel", "clefs": ["treble"], "transpose": [14, 24]}], "bars": 1})
    tree = edits.begin(tree)
    do(tree, "write", onset="0", step="C", octave=5, type="quarter")
    made = sounding.sound(tree)
    assert made["notes"][0][2] == 96 and made["parts"] == [{"name": "Glockenspiel", "sound": "bell"}]


@pytest.mark.parametrize("pitch, head, drum", [
    ("x:F4", None, "kick"), ("x:C5", None, "snare"), ("x:G5", "x", "hat"), ("x:F5", "x", "ride"), ("x:A5", "x", "crash"),
    ("x:D4", "x", "pedal"), ("x:A4", None, "floor"), ("x:E5", None, "hightom"), ("x:C5", "x", "cross")])
def test_a_drum_kit_is_told_by_place_and_head(pitch, head, drum):
    assert heard(score(note(pitch, "whole", 16, head=head), clef="percussion"), "strokes")[0][1] == drum


def test_the_instrument_named_over_the_staff_is_the_one_that_sounds():
    tree = score(note("x:C5", "whole", 16), note("x:C5", "whole", 16), clef="percussion")
    do(tree, "text", measure=1, kind="instrument", text="Triangle")
    assert [s[1] for s in heard(tree, "strokes")] == ["snare", "triangle"]


def test_a_mallet_instrument_on_a_percussion_part_is_not_a_drum():
    tree = score(FOUR)
    tree.getroot().find("part-list/score-part/part-name").text = "Xylophone"
    made = sounding.sound(tree)
    assert made["parts"][0]["sound"] == "mallet" and not made["strokes"]


def test_a_piece_with_nothing_in_it_is_silent():
    assert sounding.sound(score(note("bar", ticks=16)))["notes"] == []
