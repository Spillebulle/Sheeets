"""A piece as times, for playing it back (`sheeets.sounding`)."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from sheeets import blank, edits, instruments, sounding, texts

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


def test_a_roll_is_one_sound_and_slashes_are_counted():
    tree = score(note("x:C5", "whole", 16), clef="percussion")
    do(tree, "text", kind="tempo", text="1/4 = 60")
    do(tree, "tremolo", notes=[0], strokes=1)
    assert len(heard(tree, "strokes")) == 8
    do(tree, "tremolo", notes=[0], strokes=3)
    made = sounding.sound(tree)
    assert not made["strokes"] and [r[:4] for r in made["rolls"]] == [[0.0, 4.0, "snare", None]]


def test_a_roll_tied_over_the_barline_goes_on_and_follows_the_hairpin():
    tree = score(note("x:C5", "whole", 16), note("x:C5", "whole", 16), clef="percussion")
    do(tree, "dynamic", onset="0", value="p")
    do(tree, "tremolo", notes=[0], strokes=3)
    do(tree, "tremolo", measure=1, notes=[0], strokes=3)
    assert len(heard(tree, "rolls")) == 2
    do(tree, "line", kind="crescendo", note=0, to_measure=1, to_note=0)
    do(tree, "dynamic", measure=1, onset="0", value="ff")
    do(tree, "tie", notes=[0])
    (roll,) = heard(tree, "rolls")
    assert roll[:2] == [0.0, 4.8] and roll[4][0] == [0.0, 50] and roll[4][-1][1] == 106
    assert [at for at, _ in roll[4]] == sorted(at for at, _ in roll[4])


def test_a_rolled_chord_is_struck_hand_after_hand():
    tree = score(note("C4", "whole", 16) + note("E4", "whole", 16, chord=True))
    do(tree, "tremolo", notes=[0], strokes=3)
    assert [(r[3], r[7]) for r in heard(tree, "rolls")] == [(60, 0.0), (64, 0.5)]


def test_a_transposing_instrument_sounds_where_it_sounds():
    tree = blank.piece({"title": "x", "instruments": [{"name": "Glockenspiel", "clefs": ["treble"], "transpose": [14, 24]}], "bars": 1})
    tree = edits.begin(tree)
    do(tree, "write", onset="0", step="C", octave=5, type="quarter")
    made = sounding.sound(tree)
    assert made["notes"][0][2] == 96 and made["parts"] == [{"name": "Glockenspiel", "sound": "glockenspiel"}]


@pytest.mark.parametrize("pitch, head, drum", [
    ("x:F4", None, "kick"), ("x:C5", None, "kitsnare"), ("x:G5", "x", "hat"), ("x:F5", "x", "ride"), ("x:A5", "x", "crash"),
    ("x:D4", "x", "pedal"), ("x:A4", None, "kitfloor"), ("x:E5", None, "kithightom"), ("x:C5", "x", "kitcross"), ("x:G5", "circle-x", "openhat")])
def test_a_drum_kit_is_told_by_place_and_head(pitch, head, drum):
    tree = score(note(pitch, "whole", 16, head=head), clef="percussion")
    named(tree, "Drum Set")
    assert heard(tree, "strokes")[0][1] == drum


def named(tree, name):
    tree.getroot().find("part-list/score-part/part-name").text = name


def test_percussion_with_no_hi_hat_is_the_drums_of_an_orchestra():
    low, middle = note("x:F4", "half", 8), note("x:C5", "half", 8)
    tree = score(low + middle, clef="percussion")
    named(tree, "Percussion 1")
    assert [s[1] for s in heard(tree, "strokes")] == ["bass", "snare"]
    tree = score(low + middle, note("x:G5", "whole", 16, head="x"), clef="percussion")
    assert [s[1] for s in heard(tree, "strokes")] == ["kick", "kitsnare", "hat"]


@pytest.mark.parametrize("name, sounds", [
    ("Sus. Cym.", ("suspended",)), ("Clash Cymbals", ("clash",)), ("Crash Cymbals", ("clash",)), ("Cymbals a2", ("clash",)), ("Crash Cymbal", ("crash",)),
    ("Tam-tam", ("tamtam",)), ("Gong", ("gong",)), ("S. Dr.", ("snare",)), ("B.D.", ("bass",)), ("Snares off", ("snareoff",)), ("Side Drum", ("snare",)),
    ("Temple Blocks", ("temple",)), ("W.B.", ("wood",)), ("4 Toms", ("tom",)), ("Mark Tree", ("marktree",)), ("Snare Drum, Bass Drum & Triangle", ("snare", "bass", "triangle")),
    ("Percussion", ()), ("Timpani", ()), ("solo", ()), ("Wind Chimes", ("marktree",)), ("Rim shot", ("rim",))])
def test_a_drum_is_known_by_its_name(name, sounds):
    assert sounding._drums_of(name) == sounds


@pytest.mark.parametrize("name, sound", [
    ("Tubular Bells", "chimes"), ("Chimes", "chimes"), ("Wind Chimes", None), ("Mark Tree", None), ("Solo Cornet", "trumpet"), ("Tenor Horn", "horn"), ("Eb Bass", "tuba"),
    ("Bass Trombone", "trombone"), ("Double Bass", "contrabass"), ("Vibraslap", None), ("Vibes", "vibraphone"), ("Bass Drum", None), ("Cowbell", None), ("Jingle Bells", None)])
def test_what_has_a_pitch_is_known_by_its_name(name, sound):
    assert sounding._pitched_of(name) == sound


def test_several_instruments_on_one_staff_are_told_by_place():
    tree = score(note("x:F4", "half", 8) + note("x:C5", "half", 8), note("x:G5", "whole", 16, head="x"), clef="percussion")
    named(tree, "Snare Drum, Bass Drum, Cymbals")
    assert [s[1] for s in heard(tree, "strokes")] == ["bass", "snare", "clash"]


def test_a_set_goes_up_with_the_staff():
    tree = score("".join(note(p, "quarter", 4) for p in ("x:F4", "x:A4", "x:C5", "x:E5")), clef="percussion")
    named(tree, "Temple Blocks")
    blocks = [s[1] for s in heard(tree, "strokes")]
    assert blocks == sorted(blocks) and len(set(blocks)) == 4
    named(tree, "Bongos")
    assert [s[1] for s in heard(tree, "strokes")] == ["bongolow", "bongolow", "bongohigh", "bongohigh"]


def test_a_file_that_says_which_drum_is_believed():
    tree = score(note("x:C5", "whole", 16).replace("<duration>", "<duration>", 1), clef="percussion")
    root = tree.getroot()
    listed = root.find("part-list/score-part")
    given = ET.SubElement(listed, "midi-instrument", {"id": "P1-I82"})
    ET.SubElement(given, "midi-unpitched").text = "82"
    ET.SubElement(root.find("part/measure/note"), "instrument", {"id": "P1-I82"})
    assert heard(tree, "strokes")[0][1] == "triangle"


def test_a_file_that_does_not_say_how_it_transposes_is_played_as_its_name_is_written():
    for name, up in (("Glockenspiel", 24), ("Xylophone", 12), ("Marimba", 0), ("Solo Cornet", -2), ("Tenor Horn", -9), ("Horn in F", -7), ("Euphonium", -14)):
        tree = score(FOUR)
        named(tree, name)
        assert heard(tree)[0][2] == 60 + up, name


def test_the_instrument_named_over_the_staff_is_the_one_that_sounds():
    tree = score(note("x:C5", "whole", 16), note("x:C5", "whole", 16), clef="percussion")
    do(tree, "text", measure=1, kind="instrument", text="Triangle")
    assert [s[1] for s in heard(tree, "strokes")] == ["snare", "triangle"]


def test_a_mallet_instrument_on_a_percussion_part_is_not_a_drum():
    tree = score(FOUR)
    tree.getroot().find("part-list/score-part/part-name").text = "Xylophone"
    made = sounding.sound(tree)
    assert made["parts"][0]["sound"] == "xylophone" and not made["strokes"]


def test_a_piece_with_nothing_in_it_is_silent():
    assert sounding.sound(score(note("bar", ticks=16)))["notes"] == []


def recordings():
    """The names the app has a recording for.  The server's image has no app."""
    listed = Path(__file__).parents[1] / "app/src/lib/sounds.json"
    if not listed.exists():
        pytest.skip("no app beside this")
    made = json.loads(listed.read_text(encoding="utf8"))
    return {*made["sounds"], *made["like"]}


def test_every_sound_there_can_be_has_a_recording():
    there = recordings()
    kit = {sounding._kit(at, head) for at in range(-4, 14) for head in ("normal", "x", "circle-x", "diamond")}
    ways = [(), *((way,) for way in instruments._WAYS)]
    named = {sounding._stroke((one.key,), at, "normal", 5, set(), way, used)[0] for one in instruments.ALL if not one.pitched and one.key not in ("kit", "timpani")
             for at in range(-4, 14) for way in ways for used in ((), (0, 2, 4), (0, 2, 4, 6, 8))}
    pitched = {sounding._played(sounding._OWN.get(one.key, one.key), way) for one in instruments.ALL if one.pitched for way in ways} | {"timpani"}
    pitched |= {what for _, what in sounding._PITCHED} - {"organ", "voice"}          # these are made by the player
    assert (kit | named | pitched | set(sounding._MIDI.values()) | set(sounding._BAND.values())) - there == set()


def asked_for(*changes, pitches=("x:C5", "x:C5", "x:C5", "x:C5"), clef="percussion", name="Percussion"):
    """Four quarter notes with a text before some of them: what each is played with."""
    tree = score("".join(note(p, "quarter", 4) for p in pitches), clef=clef)
    named(tree, name)
    for at, kind, text in reversed(changes):
        do(tree, "text", kind=kind, text=text, note=at)
    made = sounding.sound(tree)
    return [s[1] for s in made["strokes"]] or [n[5] for n in made["notes"]]


def test_a_hairpin_drawn_on_over_the_note_it_arrives_at_is_as_loud_as_that_is_marked():
    """It stopped a quarter after the ff and went on to mf only: a roll's swell
    was 5 dB, measured off the player."""
    tree = score(WHOLE, FOUR)
    do(tree, "dynamic", measure=0, onset="0", value="p")
    do(tree, "dynamic", measure=1, onset="0", value="ff")
    do(tree, "line", kind="crescendo", measure=0, note=0, to_measure=1, to_note=0)
    (line,) = [sounding._levels(tree.getroot().find("part"), [sounding.Fraction(4)] * 2)[1]]
    assert sounding._level(line, sounding.Fraction(4)) == sounding.LEVELS["ff"] > 100
    assert sounding._level(line, sounding.Fraction(2)) == (sounding.LEVELS["p"] + sounding.LEVELS["ff"]) / 2


def test_back_to_the_percussion_is_the_staff_s_own_drums_again():
    assert asked_for((1, "instrument", "To Triangle"), (2, "instrument", "To Perc.")) == ["snare", "triangle", "snare", "snare"]


def test_a_change_of_instrument_holds_from_the_note_it_stands_at():
    assert asked_for((2, "instrument", "To Tri.")) == ["snare", "snare", "triangle", "triangle"]


def test_words_that_say_how_to_play_change_the_sound_until_others_do():
    assert asked_for((1, "expression", "bowed"), (3, "expression", "ord."), name="Suspended cymbal") == ["suspended", "cymbalbow", "cymbalbow", "suspended"]
    assert asked_for((2, "expression", "snares off"), name="S. Dr.") == ["snare", "snare", "snareoff", "snareoff"]
    assert asked_for((2, "instrument", "Sus. Cym. (with sticks)")) == ["snare", "snare", "cymbalstick", "cymbalstick"]
    assert asked_for((1, "expression", "arco"), pitches=("C5",) * 4, clef="G", name="Vibraphone") == ["vibraphone", *["vibraphonebow"] * 3]


def test_how_it_is_played_is_forgotten_with_the_instrument():
    assert asked_for((0, "expression", "bowed"), (2, "instrument", "Tam-tam"), name="Suspended cymbal") == ["cymbalbow", "cymbalbow", "tamtam", "tamtam"]


def test_an_instrument_named_where_an_engine_read_plain_words_changes_the_sound_too():
    assert asked_for((2, "expression", "Triangle")) == ["snare", "snare", "triangle", "triangle"]


def test_another_players_cue_over_a_percussion_staff_is_not_the_percussionists():
    assert asked_for((2, "instrument", "Solo Cornet")) == ["snare"] * 4


def test_what_a_person_said_a_text_means_is_what_sounds():
    tree = score(note("x:C5", "whole", 16), note("x:C5", "whole", 16), clef="percussion")
    do(tree, "text", measure=1, kind="instrument", text="Bells")
    direction = next(d for d in tree.iter("direction"))
    texts.mean(direction, "sleigh", "P1")
    assert texts.spelled(direction) == "Bells" and texts.instrument_of(direction) == "Sleigh bells"
    assert [s[1] for s in heard(tree, "strokes")] == ["snare", "sleigh"]
    texts.mean(direction, None, "P1")
    assert texts.instrument_of(direction) is None and direction.find("sound") is None


def test_five_temple_blocks_are_five_and_four_wood_blocks_four():
    five = [sounding._stroke(("temple",), at, "normal", 5, set(), (), (0, 2, 4, 6, 8))[0] for at in (0, 2, 4, 6, 8)]
    assert five == [f"temple{n}" for n in (1, 2, 3, 4, 5)]
    assert len({sounding._stroke(("wood",), at, "normal", 5, set(), (), (0, 2, 4, 6))[0] for at in (0, 2, 4, 6)}) == 4
