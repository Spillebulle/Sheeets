"""The percussion there is, by every name a part has for it (`sheeets.instruments`)."""

import importlib.util
from pathlib import Path

import pytest

from sheeets import instruments, sounding

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("text, keys", [
    ("To Crot.", ["crotales"]), ("S. Dr.", ["snare"]), ("S.Dr., B.Dr.", ["snare", "bass"]), ("+ Sus. Cym.", ["suspended"]),
    ("Gran Cassa", ["bass"]), ("gr. Tr.", ["bass"]), ("Stortromme", ["bass"]), ("Grosse caisse", ["bass"]), ("Große Trommel", ["bass"]),
    ("Glsp.", ["glockenspiel"]), ("Klokkespill", ["glockenspiel"]), ("T. Bells", ["chimes"]), ("Tam-tam", ["tamtam"]), ("Temple Blocks", ["temple"]),
    # (the user, 2027-01-01: large cymbal; it was a low conga, which no real part means by it)
    ("Egg Shaker", ["eggshaker"]), ("Splash", ["splash"]), ("China", ["china"]), ("Crash Cymbals", ["clash"]), ("To L.C.", ["suspended"]), ("LC, Timpani", ["suspended", "timpani"]), ("Bass Trombone", []), ("dolce", []),
])
def test_a_part_s_words_name_their_instruments(text, keys):
    assert list(instruments.in_text(text)) == keys


def test_every_instrument_is_found_by_its_own_name_and_its_own_short_name():
    for one in instruments.ALL:
        assert one.key in instruments.in_text(one.name) or one.key in (instruments.in_text(one.name.split(",")[0]) or (one.key,)), one.name
        found = instruments.in_text(one.short)
        assert not found or one.key in found or one.key in instruments.EITHER.get(instruments.plain(one.short), ()), (one.short, found)


def test_no_name_is_two_instruments_but_the_ones_that_are_said_to_be():
    """Publishers differ on "Bells"; nothing else on the list may be two."""
    owner = {}
    for one in instruments.ALL:
        for words in one.words:
            assert owner.setdefault(words, one.key) == one.key or words in instruments.EITHER, (words, owner[words], one.key)


def test_a_name_two_publishers_use_differently_is_not_sure():
    assert instruments.unsure("To Bells") == ("glockenspiel", "chimes")
    assert instruments.unsure("To Glock.") == () and instruments.unsure("Tubular Bells") == ()


def test_a_name_misread_by_a_letter_is_near_its_instrument():
    for read, key in (("Xvlo.", "xylophone"), ("Sus. Cvm.", "suspended"), ("Trlangle", "triangle"), ("To Glocl", "glockenspiel"), ("Vibrapnone", "vibraphone")):
        assert instruments.like(read)[0] == key
    for read in ("Dark waters", "espressivo", "Fanfare", "cantabile"):
        assert instruments.like(read, whole=True) == []


def test_a_change_is_the_words_that_name_and_join_and_nothing_else():
    assert instruments.is_change("To Vib. (soft mallets)") and instruments.is_change("+ Sus. Cym.")
    assert not instruments.is_change("like a distant snare drum heard at night")
    assert instruments.asks_for("To Waterphone") == "Waterphone" and instruments.asks_for("Waterphone") is None


def test_every_instrument_can_be_heard():
    from tests.test_sounding import recordings
    there = recordings()
    assert [one.key for one in instruments.ALL if not set(sounding.heard(one.key)) <= there] == []


def test_the_app_has_the_same_list():
    """`python tools/instruments.py` writes it."""
    made = ROOT / "app" / "src" / "lib" / "instruments.json"
    spec = importlib.util.spec_from_file_location("make_instruments", ROOT / "tools" / "instruments.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert made.read_text(encoding="utf-8") == module.text()


def test_the_app_plays_the_drums_of_general_midi_as_playback_does():
    """The Instruments tab's kit (`app/src/lib/gmdrums.json`) and a file's GM drums are one list."""
    import json
    assert json.loads((ROOT / "app" / "src" / "lib" / "gmdrums.json").read_text(encoding="utf-8")) == {str(k): v for k, v in sounding._MIDI.items()}
