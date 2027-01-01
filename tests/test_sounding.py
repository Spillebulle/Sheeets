"""A piece as times, for playing it back (`sheeets.sounding`)."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from sheeets import blank, edits, front_matter, instruments, sounding, texts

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


def test_a_bracket_whose_number_was_not_read_is_no_bracket():
    """Nine brackets of the server's readings had "x" for a number (2027-01-01),
    and their bars were never played."""
    for number in ("x", "", " "):
        tree = bars(5)
        do(tree, "barline", measure=2, kind="repeat-end")
        do(tree, "ending", measure=2, to_measure=2, number="1")
        do(tree, "ending", measure=3, to_measure=3, number="2")
        endings = list(tree.getroot().iter("ending"))
        for one in endings[:2]:
            one.set("number", number)
        assert order(tree) == [0, 1, 2, 0, 1, 2, 3, 4]
        for one in endings:
            one.set("number", number)
        assert order(tree) == [0, 1, 2, 0, 1, 2, 3, 4]


def test_a_bracket_no_time_through_comes_to_is_played():
    tree = bars(5)
    do(tree, "ending", measure=2, to_measure=2, number="2")
    assert order(tree) == [0, 1, 2, 3, 4]
    do(tree, "barline", measure=1, kind="repeat-end")
    assert order(tree) == [0, 1, 0, 1, 2, 3, 4]
    do(tree, "ending", measure=2, to_measure=2, number="3")
    assert order(tree) == [0, 1, 0, 1, 2, 3, 4]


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


def test_what_stands_over_a_rest_of_several_bars_acts_at_its_end():
    """A real part has "To Coda" and "D.S. al Coda" over counted rests: played at the rest's first bar, all but that one were left out."""
    silent = "<note><rest measure='yes'/><duration>16</duration><voice>1</voice></note>"
    tree = score(WHOLE, silent, silent, silent, WHOLE, silent, silent, WHOLE)
    for at, many in ((1, 3), (5, 2)):
        bar = tree.getroot().find("part").findall("measure")[at]
        bar.insert(0, ET.fromstring(f"<attributes><measure-style><multiple-rest>{many}</multiple-rest></measure-style></attributes>"))
    do(tree, "jump", measure=1, kind="segno")
    do(tree, "jump", measure=1, kind="to-coda")
    do(tree, "jump", measure=5, kind="ds-coda")
    do(tree, "jump", measure=7, kind="coda")
    assert order(tree) == [0, 1, 2, 3, 4, 5, 6, 1, 2, 3, 7]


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
    ("x:D4", "x", "pedal"), ("x:A4", None, "kitfloor"), ("x:E5", None, "kithightom"), ("x:C5", "x", "kitcross"), ("x:G5", "circle-x", "openhat"),
    ("x:C5", "circled", "kitcross"), ("x:E5", "circled", "kitcross")])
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
    ("Bass Trombone", "trombonebass"), ("Trombone 1", "trombone"), ("Flugelhorn", "trumpet"), ("Euphonium", "horn"), ("Sousaphone", "tuba"), ("Double Bass", "contrabass"), ("Vibraslap", None), ("Vibes", "vibraphone"), ("Bass Drum", None), ("Cowbell", None), ("Jingle Bells", None),
    ("Harpsichord", "harpsichord"), ("Cembalo", "harpsichord"), ("Viola", "violas"), ("Violin II", "violins"), ("Bass Clarinet in Bb", "clarinetbass"),
    ("Clarinet in Bb", "clarinet"), ("Alto Saxophone", "saxophonealto"), ("Tenor Sax", "saxophone"), ("Piccolo", "piccolo"), ("Celesta", "celesta"),
    ("Guitar", "guitar"), ("Mandolin", "guitar"), ("Accordion", "accordion"), ("Baritone Saxophone", "saxophonebaritone"), ("Baritone", "horn"), ("Flute", "flute"),
    ("Solo Cello", "cellosolo"), ("Violoncello", "cellos"),
    ("Alto Flute", "flutealto"), ("Bass Flute", "flutebass"), ("Eb Clarinet", "clarineteb"), ("Clarinet in E♭", "clarineteb"), ("Soprano Saxophone", "saxophonesoprano"),
    ("Recorder", "recorder"), ("Descant Recorder", "recordersoprano"), ("Tenor Recorder", "recordertenor"), ("Bass Recorder", "recorderbass"),
    ("Cor Anglais", "oboe"), ("English Horn", "oboe"), ("Contrabassoon", "bassoon"), ("Alto Clarinet", "clarinet"), ("Contrabass Clarinet", "clarinetbass"),
    ("Bass Saxophone", "saxophonebaritone"), ("Flugelhorn", "trumpet")])
def test_what_has_a_pitch_is_known_by_its_name(name, sound):
    assert sounding._pitched_of(name) == sound


@pytest.mark.parametrize("name, standin", [
    ("Solo Cornet", "cornet"), ("Flugelhorn", "flugelhorn"), ("Tenor Horn 1", "tenor horn"), ("Euphonium", "euphonium"), ("Baritone 2", "baritone"),
    ("Eb Bass", "brass band bass"), ("Bb Bass", "brass band bass"), ("Sousaphone", "sousaphone"),
    ("Trumpet in Bb", None), ("Horn in F", None), ("Tuba", None), ("Bass Trombone", None), ("Baritone Saxophone", None), ("Bb Bass Clarinet", None)])
def test_a_brass_band_instrument_with_no_recording_says_what_it_is_played_with(name, standin):
    """No free recording of these was found anywhere (2026-12-22): they play the nearest real brass sound, and the list
    of parts says so."""
    assert (sounding.stand_in(name) or (None, None))[1] == standin


def test_a_part_with_no_recording_of_its_own_says_what_stands_in():
    """Cor anglais, contrabassoon, alto and contrabass clarinet and bass
    saxophone have no free recording anywhere found (2026-12-22): the part is
    played by the nearest sound, and says so."""
    tree = score(FOUR)
    named(tree, "Cor anglais")
    made = sounding.sound(tree)
    assert made["parts"][0] == {"name": "Cor anglais", "sound": "oboe", "standin": "cor anglais"}
    assert heard(tree)[0][2] == 60 - 7              # written a fifth over what sounds
    named(tree, "Oboe")
    assert "standin" not in sounding.sound(tree)["parts"][0]


def test_several_instruments_on_one_staff_are_told_by_place():
    tree = score(note("x:F4", "half", 8) + note("x:C5", "half", 8), note("x:G5", "whole", 16, head="x"), clef="percussion")
    named(tree, "Snare Drum, Bass Drum, Cymbals")
    assert [s[1] for s in heard(tree, "strokes")] == ["bass", "snare", "clash"]


@pytest.mark.parametrize("name", ["Snare Drum", "Snare Drum, Bass Drum, Cymbals", "Field Drum", "Percussion 1"])
def test_a_ringed_head_is_the_rim_even_where_no_word_says_so(name):
    """Two printed drum parts (2027-01-01): "on rim" stands over the first
    ringed head, "(hihat/rim)" on the other, and the rings go on for sixteen
    bars with no word near.  A cross beside a cymbal's name is the cymbal; a
    ring is still the drum."""
    tree = score(note("x:C5", "half", 8) + note("x:C5", "half", 8, head="circled"), note("x:F4", "whole", 16), clef="percussion")
    named(tree, name)
    plain, ring, _ = [s[1] for s in heard(tree, "strokes")]
    assert ring == "cross" and plain != "cross"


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
    for name, up in (("Glockenspiel", 24), ("Xylophone", 12), ("Marimba", 0), ("Solo Cornet", -2), ("Tenor Horn", -9), ("Horn in F", -7), ("Euphonium", -14),
                     ("Alto Flute", -5), ("Bass Flute", -12), ("Contrabass Clarinet", -26), ("Bass Clarinet", -14), ("Soprano Recorder", 12)):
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
    """The names the app has a recording for.  The Dockerfile copies the list."""
    listed = Path(__file__).parents[1] / "app/src/lib/sounds.json"
    made = json.loads(listed.read_text(encoding="utf8"))
    return {*made["sounds"], *made["like"]}


def test_every_sound_there_can_be_has_a_recording():
    there = recordings()
    kit = {sounding._kit(at, head) for at in range(-4, 14) for head in ("normal", "x", "circle-x", "diamond")}
    ways = [(), *((way,) for way in instruments._WAYS)]
    named = {sounding._stroke((one.key,), at, "normal", 5, set(), way, used)[0] for one in instruments.ALL if not one.pitched and one.key not in ("kit", "timpani")
             for at in range(-4, 14) for way in ways for used in ((), (0, 2, 4), (0, 2, 4, 6, 8))}
    pitched = {sounding._played(sounding._OWN.get(one.key, one.key), way) for one in instruments.ALL if one.pitched for way in ways} | {"timpani"}
    pitched |= {what for _, what in sounding._PITCHED} - {"voice"}          # made by the player
    pitched |= {_played for one in sounding._WAYS.values() for _played in one.values() if _played} | set(sounding._TREM.values())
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


def test_strings_plucked_muted_brass_and_a_superball_have_recordings_of_their_own():
    strings = dict(pitches=("C5",) * 4, clef="G")
    assert asked_for((1, "expression", "pizz."), (3, "expression", "arco"), name="Violin I", **strings) == ["violins", "violinspizz", "violinspizz", "violins"]
    assert asked_for((2, "expression", "con sord."), name="Trumpet in C", **strings) == ["trumpet", "trumpet", "trumpetmute", "trumpetmute"]
    assert asked_for((1, "expression", "superball"), name="Bass Drum") == ["bass", "bassrub", "bassrub", "bassrub"]
    assert asked_for((2, "expression", "bowed"), name="Brake Drum") == ["brake", "brake", "brakebow", "brakebow"]


def test_a_string_section_s_tremolo_is_its_tremolo_recording():
    """A roll on a violin played the held note: there were no recordings of
    strings in tremolo until 2026-12-20."""
    tree = score(note("C5", "whole", 16), clef="G")
    named(tree, "Violins")
    do(tree, "tremolo", notes=[0], strokes=3)
    assert [r[2] for r in sounding.sound(tree)["rolls"]] == ["violinstrem"]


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


KICK, SNARE, HAT, CRASH, TOM = (note("x:F4", "quarter", 4), note("x:C5", "quarter", 4), note("x:G5", "quarter", 4, head="x"),
                                note("x:C6", "quarter", 4, head="x"), note("x:E5", "quarter", 4))


def staff(*measures, texts=(), name="Percussion"):
    """Bars of a percussion staff and what each note is played with, bar by bar.
    `texts`: (bar, note, kind, text)."""
    tree = score(*measures, clef="percussion")
    named(tree, name)
    for bar, at, kind, text in reversed(texts):
        do(tree, "text", measure=bar, note=at, kind=kind, text=text)
    made = sounding.sound(tree)
    return [[s[1] for s in made["strokes"] if start - 0.01 <= s[0] < end - 0.01] for _, start, end, _ in made["bars"]]


def test_a_name_over_the_staff_is_for_its_own_line_and_the_others_keep_theirs():
    """On a real part "Snare" over a groove made the bass drum's line a snare
    drum too (18 strokes), and the hi-hat's crosses a rim."""
    groove = KICK + HAT + SNARE + CRASH
    assert staff(groove, groove, texts=[(1, 0, "instrument", "Snare")]) == [["kick", "hat", "kitsnare", "crash"]] * 2
    assert staff(groove, groove, texts=[(1, 0, "instrument", "Kick drum")]) == [["kick", "hat", "kitsnare", "crash"]] * 2


def test_a_staff_with_no_hi_hat_remembers_the_bass_drum_too():
    beat = KICK + SNARE + KICK + SNARE
    assert staff(beat, beat, texts=[(1, 0, "instrument", "S. Dr.")]) == [["bass", "snare"] * 2] * 2
    assert staff(beat, beat, texts=[(0, 0, "instrument", "B. D."), (0, 1, "instrument", "S. Dr."), (1, 1, "instrument", "Field drum")])         == [["bass", "snare"] * 2, ["bass", "field"] * 2]


def test_what_a_player_needs_for_a_part_is_not_what_the_percussion_staff_is():
    """The part's name lists a tam-tam and a tambourine: about 450 strokes of
    the hi-hat were played on the tam-tam."""
    groove = KICK + HAT + SNARE + HAT
    assert staff(groove, name="Glockenspiel, Percussion, Tam-tam, Tambourine, Bass Drum, Temple Blocks") == [["kick", "hat", "kitsnare", "hat"]]


def test_toms_in_a_groove_are_not_its_bass_drum_and_four_on_the_spaces_are_toms():
    groove = KICK + HAT + SNARE + TOM
    assert staff(groove, groove, texts=[(1, 0, "instrument", "To toms")])[1][:3] == ["kick", "hat", "kitsnare"]
    four = "".join(note(p, "quarter", 4) for p in ("x:F4", "x:A4", "x:C5", "x:E5"))
    assert staff(KICK + SNARE + KICK + SNARE, four, texts=[(1, 0, "instrument", "4 Toms")])[1] == ["floor", "tom", "midtom", "hightom"]


def test_one_instrument_alone_is_on_whatever_line_it_is_written():
    beat, middle = KICK + SNARE + KICK + SNARE, SNARE * 4
    for text, sound in (("B. D.", "bass"), ("Triangle", "triangle"), ("Sus. Cym.", "suspended"), ("Tam-tam", "tamtam")):
        assert staff(beat, middle, texts=[(1, 0, "instrument", text)])[1] == [sound] * 4


def test_a_cymbal_that_is_named_is_the_groove_s_cymbal_from_there():
    groove = KICK + HAT + SNARE + CRASH
    assert staff(groove, groove, groove, texts=[(1, 3, "expression", "China cym. if poss."), (2, 0, "instrument", "Snare")])         == [["kick", "hat", "kitsnare", "crash"]] + [["kick", "hat", "kitsnare", "china"]] * 2


def test_to_an_instrument_that_is_named_again_where_it_begins_only_says_what_comes():
    groove, after = KICK + HAT + SNARE + HAT, SNARE * 4
    assert staff(groove, after, texts=[(0, 2, "instrument", "To Tamb."), (1, 0, "instrument", "Tambourine")]) == [["kick", "hat", "kitsnare", "hat"], ["tambourine"] * 4]


def repeat_sign(tree, first, stop, count):
    for at, kind in ((first, "start"), (stop, "stop")):
        measures = tree.getroot().findall("part/measure")
        if at < len(measures):
            attributes = measures[at].find("attributes")
            if attributes is None:
                attributes = ET.Element("attributes")
                measures[at].insert(0, attributes)
            node = ET.SubElement(ET.SubElement(attributes, "measure-style"), "measure-repeat", type=kind)
            node.text = str(count) if kind == "start" else None


def test_the_bars_under_a_repeat_sign_are_the_bars_before_again():
    """A sign that repeats four bars was four silent ones."""
    one, two, silent = FOUR, note("G4", "whole", 16), note("bar", ticks=16)
    tree = score(one, two, silent, silent, silent, silent, one)
    repeat_sign(tree, 2, 6, 2)
    made = sounding.sound(tree)
    bars = [[n[2] for n in made["notes"] if b[1] <= n[0] < b[2]] for b in made["bars"]]
    assert bars[0] != bars[1] and bars == [bars[0], bars[1]] * 3 + [bars[0]]
    assert [b[0] for b in made["bars"]] == list(range(7))           # and it is those bars the player shows


def test_what_an_engine_made_of_a_repeat_sign_is_not_played_and_its_loudness_is():
    tree = score(FOUR, note("G4", "whole", 16), note("G4", "whole", 16), WHOLE)
    repeat_sign(tree, 1, 3, 1)
    do(tree, "dynamic", measure=0, onset="0", value="p")
    do(tree, "dynamic", measure=2, onset="0", value="ff")
    notes = heard(tree)
    assert [n[2] for n in notes[:4]] == [n[2] for n in notes[4:8]] == [n[2] for n in notes[8:12]]
    assert [notes[k][3] for k in (0, 4, 8)] == [50, 50, 106]


def test_a_repeat_sign_with_nothing_before_it_is_left_alone():
    tree = score(FOUR, FOUR)
    repeat_sign(tree, 0, 1, 1)
    assert len(heard(tree)) == 8


def listed(tree, name, *plays):
    part = tree.getroot().find("part-list/score-part")
    part.find("part-name").text = name
    front_matter.set_plays(part, plays)
    return tree


def test_with_nothing_over_the_staff_the_first_instrument_the_page_lists_is_played():
    """Measured on a real part: 938 notes of a percussionist's were a piano's."""
    tree = listed(score(FOUR), "Percussion 1", "Tubular Bells", "Marimba", "Glockenspiel", "Bass Drum")
    made = sounding.sound(tree)
    assert {n[5] for n in made["notes"]} == {"chimes"} and made["notes"][0][2] == 60
    assert made["parts"][0]["name"] == "Percussion 1"
    tree = listed(score(FOUR), "Part 1", "Glockenspiel", "Percussion", "Temple Blocks")
    assert [(n[5], n[2]) for n in heard(tree)][:1] == [("glockenspiel", 84)]        # two octaves over what is written


def test_a_name_over_the_staff_goes_before_the_list_also_in_bold_type():
    tree = listed(score(FOUR, FOUR, FOUR), "Percussion 1", "Tubular Bells", "Xylophone", "Glockenspiel")
    do(tree, "text", measure=1, kind="tempo", text="Glockensp.")
    do(tree, "text", measure=2, kind="tempo", text="Xyloph.")
    assert [n[5] for n in heard(tree)][::4] == ["chimes", "glockenspiel", "xylophone"]


def test_mallets_after_a_bow_is_the_same_instrument_struck():
    tree = listed(score(FOUR, FOUR), "Percussion 1", "Glockenspiel", "Marimba")
    do(tree, "text", measure=0, kind="expression", text="con arco")
    do(tree, "text", measure=1, kind="instrument", text="mallets")
    assert [n[5] for n in heard(tree)][::4] == ["glockenspielbow", "glockenspiel"]


def cue(*notes):
    return "".join(n.replace("<note>", "<note><cue/>") for n in notes)


def test_a_drum_named_over_a_treble_clef_is_that_drum():
    """"W. Bl.", "Bongos" and "Tamb." of a real part stand in the staff of the
    mallet instrument before them, and sounded as it."""
    tree = score(note("C5", "whole", 16), note("E5", "half", 8) + note("C5", "half", 8))
    tree.getroot().find("part-list/score-part/part-name").text = "Marimba"
    do(tree, "text", measure=1, kind="instrument", text="Bongos")
    assert [n[5] for n in heard(tree)] == ["marimba"]
    assert [s[1] for s in heard(tree, "strokes")] == ["bongohigh", "bongolow"]


def test_a_mallet_part_that_goes_on_after_a_drum_s_name_is_not_played_on_it():
    tree = score(note("C5", "whole", 16), "".join(note(f"{p}5", "quarter", 4) for p in "CDEF"), clef="G")
    tree.getroot().find("part-list/score-part/part-name").text = "Marimba"
    do(tree, "text", measure=1, kind="instrument", text="Tamb.")
    assert {n[5] for n in heard(tree)} == {"marimba"} and not heard(tree, "strokes")


def test_a_name_over_a_cue_is_the_other_player_s():
    tree = score(note("C5", "whole", 16), cue(note("C5", "whole", 16)), note("C5", "whole", 16))
    tree.getroot().find("part-list/score-part/part-name").text = "Marimba"
    do(tree, "text", measure=1, kind="instrument", text="Tamb.")
    # The cue is heard as the tambourine named over it: the owner asked to hear
    # the cues of their part (saucer, wood block, bongos, tambourine).
    assert [s[1] for s in heard(tree, "strokes")] == ["tambourine"]
    assert [n[5] for n in heard(tree)] == ["marimba", "marimba"]


def test_words_that_say_where_the_speed_is_going_are_no_speed():
    """"rall. poco a poco al lento" was played at once as a lento."""
    assert sounding._speed("rall. poco a poco al lento") is None and sounding._speed("poco rit.") is None
    assert sounding._speed("Lento") == 54


def test_after_a_note_equals_note_mark_the_beat_shown_follows_the_time_signature():
    """A real part: Presto, quarter = 180, then "eighth = eighth" over a bar of
    3/8 and 3/4 again after it.  The speed stayed right, but the player showed
    360 a minute in eighths from there to the next mark, over bars of 3/4."""
    tree = score(note("C4") * 3, note("C4", "eighth", 2) * 3, note("C4") * 3, time=(3, 4))
    do(tree, "text", kind="tempo", text="1/4 = 180")
    do(tree, "time", measure=1, beats=3, beat_type=8)
    do(tree, "text", measure=1, kind="tempo", text="1/8 = 1/8")
    do(tree, "time", measure=2, beats=3, beat_type=4)
    made = sounding.sound(tree)
    assert [t[1:] for t in made["tempos"]][-1] == [180.0, "quarter"]
    assert made["seconds"] == pytest.approx(2.5)            # the speed was never wrong
    assert all(t[1] == 180.0 for t in made["tempos"])
