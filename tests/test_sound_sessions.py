"""Every sound is one instrument (`tools/make_sounds.py`, the owner's rules of 0.8.0).

The owner heard it at once: a glockenspiel whose every other stroke was
another library's bar, a celesta whose every other stroke was the next note's
recording, a glockenspiel, vibraphone and marimba whose touch changed the
mallet.  These hold every sound in `app/src/lib/sounds.json` to:

1. one recording session to a sound: the strokes (and, apart, the rolls) of a
   sound come from one library, one folder, one way of playing, one set of
   microphones; only the note, the strength and the take may differ in their
   files' names (`make_sounds.session`);
2. velocity layers of the same sound only, and a mallet instrument with one
   layer at all: touch is how loud, nothing else;
3. what the live engine plays in turn sounds alike, and no sound's hiss lies
   close under it, as `tools/sound_alternation.py --write` measured the files
   as they are (`tools/sounds.check.json`, held to each file's sum);
4. loudness even from one key to the next.

Each exception is listed below with why it was let stand.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from make_sounds import SOUNDS, session  # noqa: E402

MADE = json.loads((ROOT / "app" / "src" / "lib" / "sounds.json").read_text(encoding="utf8"))["sounds"]
FROM = json.loads((ROOT / "tools" / "sounds.from.json").read_text(encoding="utf8"))
CHECK = json.loads((ROOT / "tools" / "sounds.check.json").read_text(encoding="utf8"))

# A roll from another recording than the strokes: a roll is another way of
# playing, chosen only when a roll is played or a key held as one.
ROLL_ELSEWHERE = {
    # Virtuosity's perc/mid bongo files are VCSL's own, sample for sample (rr1 and rr2 of v2 measured 0.0 dB
    # apart in loudness and colour, 2026-12-22), with more takes: one session, in two libraries' folders
    "bongohigh": "VCSL's rolls; its strokes, as Virtuosity holds them",
    "bongolow": "VCSL's rolls; its strokes, as Virtuosity holds them",
    "maracas": "the same library and folder, its long shake",
    "flexatone": "its long take",
    "whistle": "its long blow",
    "ratchet": "its fast turn",
    "guiro": "its slower scrape",
    "cuica": "its other pitch, held",
    "sleighlarge": "its fast shake",
    "slidewhistle": "its slow slide",
    "triangle": "its own roll",
    "siren": "its long take",
    "shakersmall": "its fast roll",
    "tambourine": "its own rolls",
    "tambourinethumb": "its own thumb roll",
    "trianglehigh": "its own roll",
    "thunder": "the same recording",
    "brush": "a stir of the brushes, from the same snare and microphones",
    "xylophonesecond": "Iowa's 2012 rolls; the strokes are cut from the octave files those singles were cut from",
    "xylophonehardrubber": "Iowa's 2012 rolls; the strokes are cut from the octave files those singles were cut from",
    "timpani": "VCSL's Timpani 1: its Hit and Roll folders, one session",
}
# Mallet instruments: touch is only how loud (the owner, 0.8.0).
MALLETS = re.compile(r"^(glockenspiel|crotales|xylophone|marimba|vibraphone|chimes|celesta|balafon|steelpan|handchimes|kalimba|tunedgong)")
# ...unless the other strengths are the same session and mallet and sound like it: the colour of one layer
# against the next at the same key within that of two takes (6 dB, `sound_alternation.ALIKE`) at nine
# keys in ten (the owner, 2026-12-22; measured with `tools/sound_alternation.py --json`, its "layers").  Iowa's
# xylophone mf against its ff, of one session, was not: over 6 dB at 12 and 20 keys of 49.
LAYERS_LET = {
    "steelpan": "Dunleavy's own strengths v2-v7 of one mallet, session and microphone: next layer 1.9-3.1 dB apart at "
                "the middle, over 6 at 2 keys of 200 (6.4)",
}
# What the live engine plays in turn and the check flags, let stand.  Takes are chosen at random since 2026-12-22,
# so every two takes of a note are compared; the 23 let stand before (hands and feet, scrapes, glissandi, a
# shaker's down and up, a triangle struck in two places, one timpani tuning) were measured again (sound-takes):
# down and up are sounds of their own (`shakerup`, `shakersmallup`), and a take another stroke is left out.
# Those below were measured by the branches that added them, every two takes compared.
TURNS_LET: dict[str, str] = {
    # 2026-12-22, solo strings and guitars: takes of one note whose decay differs by 1.0 to 1.5 octaves (a string
    # damped sooner or later by the player), colour within 6 dB but where said
    "contrabasssolo": "down and up bow of one stroke (the owner counts them as takes); a held bow's 'decay' is where the stroke ended",
    "cellosolopizz": "four takes of one pluck, decay 1.0 octave apart",
    "cellosolostaccato": "four takes of one stroke, decay up to 1.3 octaves apart",
    "contrabassfinger": "four takes of one stroke, decay 1.1 to 1.3 octaves apart",
    "contrabasspluck": "four takes of one pluck, decay 1.2 octaves apart",
    "contrabassmute": "four takes of one damped stroke, decay 1.1 to 1.3 octaves apart",
    "guitarelectric": "four takes of one stroke; C#4's soft takes 3 and 4 lie 6.1 dB apart in colour",
    "guitararchtop": "four takes of one stroke",
    "guitarbass": "four takes of one stroke; Gb3's f takes 3 and 4 lie 6.7 to 7.3 dB apart in colour, each within 6 of the other two",
    "tromboneold": "takes of one held note at one strength, held for different lengths: loudness within 1 dB and colour 2.4 dB, "
                   "only the decay differs (VSCO's old trombone, 2026-12-22)",
    "trombonefall": "two or three falls from one note, each a gesture (6.2-7.5 dB apart in colour, loudness within 0.7 dB)",
    # winds of 2026-12-22: takes of one held note, one player, session and microphone, as loud as each other
    # (median 0-1 dB apart).  Flagged on decay, which on a held note is how long it was held before the file
    # ends; an oboe's reed also moves its colour up to 7 dB from take to take
    "saxophonealtosecond": "Weresax's two takes of one held note, one microphone: decay is how long it was held",
    # good-sounds' originals on Freesound (2026-12-23): takes of one held note, one player and microphone, loudness
    # within 1.0 dB; flagged on decay (how long it was held)
    "piccolo": "three takes of one held note: decay is how long it was held; F#6's first two lie 6.8 dB apart in colour, "
               "each within 4.7 of the third",
    "saxophonesopranosecond": "two takes of one held note: decay is how long it was held (colour within 5.7 dB)",
    "oboethird": "two takes of one held note: decay is how long it was held, and the reed moves the colour 7.1-7.6 dB "
                 "at four keys of 31 (E4, F5, A5, Bb5), as the winds branch measured on the same files",
    "snare2off": "takes of one fff stroke with the snares off, 6.4 dB apart in colour",
    # the drum kits of 2026-12-22: each layer is the kit's own strokes at about one strength
    "drspedal": "takes of one pedal chick; the first rings 0.22 s against 0.10-0.15",
    "drsbrushswirl": "two swirls of the brush, each a gesture",
    "drsbrushtom1": "brush strokes on a tom, softest layer: the wires land differently each time (colour 6.3 dB, loudness 0.1)",
    "drsbrushtom2": "brush strokes on a tom, soft layers: colour 6.0-6.9 dB, loudness within 0.6",
    "drsbrushtom3": "brush strokes on a tom, softest layer: colour 6.4 dB, loudness 0.1",
    "unrulytom": "a snare drum played as a tom, its snares on: their buzz rings 0.17 to 0.38 s from stroke to stroke",
    "nakedsnare2": "takes of one snare stroke: the snares ring 0.15 to 0.6 s, colour within 4.7 dB, loudness 0.3",
    "drsbrushcrash": "two brush strokes on a crash, softest layer, loudness 0.3 dB apart: one rings 1.0 octave longer",
    # flagged only once the merge kept stereo and measured each side (2026-12-22): as one summed side the branch
    # measured these under the limit
    "logdrum2": "VSCO's takes of one stroke on a slit drum (mp), loudness within 0.1 dB: one pair 7.2 dB apart in colour",
    "logdrum4": "VSCO's takes of one stroke on a slit drum (mp), loudness within 0.1 dB: one pair 6.6 dB apart in colour",
}
HISS_ROOM = -60.0       # dB under a clip's peak its hiss must lie
JUMP = 3.0              # dB from one key to the next in a layer
JUMP_LET: dict[str, str] = {}


def _of(name: str, src: str) -> str:
    library, path = src.split(" + ")[0].split(":", 1)
    rooms = [tuple(one.split(":", 1)) for one in src.split(" + ")[1:]]
    return session((0, 0, 0, library, path, rooms), name)


def _folder(src: str) -> str:
    library, path = src.split(" + ")[0].split(":", 1)
    return f"{library}:{path.rsplit('/', 1)[0] if '/' in path else ''}"


def test_every_sound_says_where_each_clip_came_from():
    for name, made in MADE.items():
        assert name in FROM, name
        assert len(FROM[name]) == len(made["clips"]), name


def test_a_sounds_strokes_are_one_recording_session_and_its_rolls_another_at_most():
    wrong = []
    for name, made in MADE.items():
        for held in (0, 1):
            found = {_of(name, src) for c, src in zip(made["clips"], FROM[name]) if c[3] == held}
            if len(found) > 1:
                wrong.append((name, "rolls" if held else "strokes", sorted(found)))
    assert not wrong, wrong


def test_a_roll_from_another_folder_is_listed():
    wrong = []
    for name, made in MADE.items():
        folders = {held: {_folder(src) for c, src in zip(made["clips"], FROM[name]) if c[3] == held} for held in (0, 1)}
        if folders[0] and folders[1] and folders[0] != folders[1] and name not in ROLL_ELSEWHERE:
            wrong.append((name, folders))
    assert not wrong, wrong


def test_a_mallet_instrument_has_one_layer_so_touch_is_only_how_loud():
    wrong = [name for name, made in MADE.items() if MALLETS.match(name) and name not in LAYERS_LET and len({c[2] for c in made["clips"] if not c[3]}) > 1]
    assert not wrong, wrong


def test_the_check_is_of_the_files_as_they_are():
    assert set(CHECK) == set(MADE)
    stale = [name for name, made in MADE.items() if CHECK[name]["sum"] != made["sum"]]
    assert not stale, f"run tools/sound_alternation.py --write: {stale}"


def test_what_is_played_in_turn_sounds_alike():
    wrong = {name: c["flagged"][:3] for name, c in CHECK.items() if c["flagged"] and name not in TURNS_LET}
    assert not wrong, wrong


def test_no_clips_hiss_lies_close_under_it():
    # strokes only: a held note or a roll is its own sound in every bin
    struck = {name: [h for h, clip in zip(c["hiss"], MADE[name]["clips"]) if h is not None and not clip[3]] for name, c in CHECK.items()}
    wrong = {name: max(hs) for name, hs in struck.items() if hs and max(hs) > HISS_ROOM and not _noisy_by_nature(name)}
    assert not wrong, wrong


def _noisy_by_nature(name: str) -> bool:
    """Sounds that are noise, or held and blown or bowed: the median-bin hiss
    measure reads their own sound, not a hiss."""
    sound = SOUNDS[name]
    return sound.pitch in (None, "drum", "note") or bool(sound.rolls and not sound.hits)


def test_loudness_runs_evenly_from_key_to_key():
    wrong = {name: c["jump"] for name, c in CHECK.items() if c["jump"] > JUMP and name not in JUMP_LET}
    assert not wrong, wrong


# How hard, as the libraries write it in a file's name (`pp`, `mf`, `f2`, `v3`, `vl12`, `soft`);
# a take (`rr2`) is not a strength.
_STRENGTH = re.compile(r"(?<![a-z0-9])((p{1,4}|mp|mf|f{1,4})(?=\d*(?![a-z0-9]))|soft|med|medium|loud|quiet|v\d+|vl\d+|dl\d+)(?![a-z])", re.IGNORECASE)
_NOTE_NAME = re.compile(r"(?<![a-z0-9])[a-g](#|b|s)?-?\d(?![a-z0-9])", re.IGNORECASE)


def _strength(name: str, src: str) -> str:
    path = src.split(" + ")[0].split(":", 1)[1].split("@")[0]
    # Naked Drums ends each file in a code of four ("HatMic_G2_10_two-V853"), which can look like a layer
    file = re.sub(r"-[A-Z0-9]{4}(?=\.\w+$)", "", path.rsplit("/", 1)[-1])
    file = (file.rsplit(".", 1)[0] if "." in file[-6:] else file).replace("_", " ").replace(".", " ").replace("-", " ")
    if SOUNDS[name].pitch and SOUNDS[name].pitch != "drum":
        file = _NOTE_NAME.sub("", file)
    return " ".join(sorted(m[0].lower() for m in _STRENGTH.finditer(file)))


def test_the_takes_of_a_note_are_one_strength():
    """Takes chosen at random must be one stroke at one strength: patterns
    like "bassdrum_hit_f*" took f and ff as takes of the f layer, "hit_pp*"
    pp and ppp, "SoloClap_*" its four strengths (2026-12-22)."""
    wrong = {}
    for name, made in MADE.items():
        takes: dict = {}
        for c, src in zip(made["clips"], FROM[name]):
            takes.setdefault((c[3], c[2], c[4]), set()).add(_strength(name, src))
        mixed = [sorted(found) for found in takes.values() if len(found) > 1]
        if mixed:
            wrong[name] = mixed[:2]
    assert not wrong, wrong
