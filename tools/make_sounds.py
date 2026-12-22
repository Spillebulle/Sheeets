"""The recordings the app plays a piece with, one lossless file a sound.

    python tools/make_sounds.py <cache folder> [--out <folder>] [--only snare,gong] [--list]

Libraries given to the public domain or to anybody's use (`TERMS`), each read
at the commit named in `SOURCES` or held to the hashes in
`tools/sounds.sums.json`.  For every sound below, recordings are fetched,
trimmed to where they begin, faded out, evened out in loudness and laid end to
end in one FLAC file (48 kHz, 24 bits, mono or stereo as the sound is made);
`app/src/lib/sounds.json` says where each lies and holds each file's sha256.
It needs ffmpeg and numpy.  The index is checked in, the files are not (1-2 GB):
they go to `--out` (or `SHEEETS_SOUND_FILES`, else `~/sheeets-sounds`), and
from there to the server with `sheeets sounds-upload <folder>`, which serves
them to the app by their sha256; a device fetches a sound the first time it is
played and keeps it (the owner, 2026-12-22: lossless, "On demand, kept").

Nothing is taken on trust: a file has to be the one the commit lists (its git
hash), and the pitch of everything that has one is measured, as the octaves in
the files' names are counted in three different ways.

The owner's rules for a sound (0.8.0), held by tests/test_sound_sessions.py:

- One recording session to a sound: one library, folder, instrument, mallet,
  way of playing and set of microphones.  Its files' names may differ only in
  the note, the strength and the take (`session`, `TAKES`).  Another
  instrument, mallet, stroke or registration is a sound of its own.
- Velocity layers only for the same sound at other strengths, and a mallet
  instrument has one layer: touch is how loud and nothing else.
- Only takes of the same note take turns; gaps are filled by pitch-shifting
  the sound's own recordings.
- The hiss is turned down and a stroke ends where it falls into it (`cleaned`).
- After a make, run `tools/sound_alternation.py <cache> --write`: the test
  holds every sound to what it measured (`tools/sounds.check.json`), and to
  each clip's files (`tools/sounds.from.json`, written here).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
APP, SUMS = HERE.parent / "app", HERE / "sounds.sums.json"
LISTED = APP / "src" / "lib" / "sounds.json"
# where the made files are: outside the repository (`--out` sets it)
OUT = Path(os.environ.get("SHEEETS_SOUND_FILES") or Path.home() / "sheeets-sounds")
FROM = HERE / "sounds.from.json"     # each clip's file(s), in the order of sounds.json; read by tests/test_sound_sessions.py
RATE = 48000
EVEN_ROOM = 0.5        # dB a clip may stand off the line across the keys (`evened_across`)
SOURCES = {
    "V": ("sgossner/VCSL", "c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e"),
    "O": ("sgossner/VSCO-2-CE", "440300901dfe9275fd84e0b7763af1f8443ae62e"),
    "D": ("sfzinstruments/virtuosity_drums", "9f04cf9a734527edfbb0a4eee1f674e45bbf71bc"),
    "R": ("sfzinstruments/karoryfer.big-rusty-drums", "f07ce00df34a46b6b08375be56fe116cf15782bc"),
    "S": ("sfzinstruments/karoryfer.swirly-drums", "c40dafe0011cb2e54c0c220ff0fa308a11fc60f5"),
    "P": ("freepats/world-percussion", "e54eb2912a0d6d4444ab205d52f778e27da0fc96"),
    "B": ("sfzinstruments/body_percussion", "4ac9d8966679c648b62fa10a188179e186b97f24"),
    "E": ("sfzinstruments/EthanWiner.Soundfonts", "173e3f897a922dc9fb9b96ae743f82c9d5ad1e19"),
    "T": ("sfzinstruments/jlearman.SteelDrum", "dc15a36ad69a43b0d240fcbd0cc78fbc61b2b47e"),
    "A": ("freepats/button-accordion-HN", "d70d16456fd99305d1c24c612b205ab38846eb0f"),
    "X": ("sfzinstruments/karoryfer.bear-sax", "7abb3c652525a15dfac80e1b5dfbba9964ee568f"),
    "W": ("sfzinstruments/karoryfer.weresax", "a4d756b21d2a573aca0d840cce7e71ba5effd4c6"),
    "L": ("sfzinstruments/karoryfer-bigcat.cello", "6fd75fbfc1dbb3109bf26220ba1adea46188a18b"),
    # ---- keyboards (2026-12-22)
    "Salamander": ("sfzinstruments/SalamanderGrandPiano", "3382bf9496bba2486f5ab0de55a264d1dfc38404"),
    "Headroom": ("sfzinstruments/BengtNilsson.HeadroomPiano", "2a7df3f7252227a3484202c1d61bc1bfe352a971"),
    "Osiris": ("sfzinstruments/Osiris_Piano", "18c6afccb60cff458edbf7c394571783e074e1e9"),
    "UprightKW": ("freepats/upright-piano-KW", "570f6c60ed2eff67accad3b85d5b452e57a3ad28"),
    "PianoFB": ("freepats/old-piano-FB", "9707673c65d8a52d7b374af807384005564a89f2"),
    "jRhodes": ("sfzinstruments/jlearman.jRhodes3d", "4508215a0ec6613a2af19d6f4dc7b329e0e7bba0"),
    "EPianos": ("sfzinstruments/GregSullivan.E-Pianos", "8c3e581acda3594b553948ff0222d4f84a698376"),
    # ---- 2026-12-22, strings and guitars (two letters, so as not to meet another's new one-letter key)
    "Mb": ("sfzinstruments/karoryfer.meatbass", "ac9e859564bda286ab5ec672d00ff1aa2fef2895"),
    "Sb": ("sfzinstruments/karoryfer.sneakybass", "cc1a67e5c913678b85eaad1a3b5cb180d3be3e2d"),
    "Eg": ("freepats/electric-guitar-FSBS-clean", "192cf0d9bf2c4ba6ead8e3524ba3f78818e4fe91"),
    "Sg": ("sfzinstruments/karoryfer.shinyguitar", "57243cca85277dbcc120ce17c6178032f93c80f3"),
    "Gb": ("sfzinstruments/karoryfer.growlybass", "4f483268fc66b5a6d5781d421c0d11b8d08d3fc6"),
    "Bj": ("sfzinstruments/ganjo", "ccff5cd5cd3b513873a48994c07724d9d3c39e1c"),
    "Uk": ("freepats/ukulele1", "86d345f6f7b79a106ace98eca0da19b087786dba"),
    # ---- brass (2026-12-22)
    "Wt": ("sfzinstruments/karoryfer.war-tuba", "5b62dd6ef6b00281bb734769e44a63f5e013018a"),
    # the drum kits of 2026-12-22 (`drs`, `unruly`, `naked`)
    "DG": ("sfzinstruments/DrumGizmo.DRSKit", "b01448990a31f722542f1812e56159a97a6a2a82"),
    "UD": ("sfzinstruments/karoryfer.unruly-drums", "9bf75c2a1392f190cd1c264645653629f0b3a097"),
    "NK": ("sfzinstruments/WilkinsonAudio.NakedDrums", "407732a548606ac715ad8f3fbac63d9f4df77c0d"),
    "K": ("sfzinstruments/kinwie.dim-cabasa", "016457e51a3e6558ab49676789260b54ff52ff1b"),
}
# Who recorded them, where, and on what terms; shown in the app's settings.
TERMS = {
    "V": ("Versilian Community Sample Library", "Versilian Studios", "https://github.com/sgossner/VCSL", "CC0 1.0"),
    "O": ("VSCO 2 Community Edition", "Versilian Studios", "https://github.com/sgossner/VSCO-2-CE", "CC0 1.0"),
    "D": ("Virtuosity Drums", "Versilian Studios and Karoryfer Samples", "https://github.com/sfzinstruments/virtuosity_drums", "CC0 1.0"),
    "R": ("Big Rusty Drums", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.big-rusty-drums", "CC0 1.0"),
    "S": ("Swirly Drums", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.swirly-drums", "CC0 1.0"),
    "P": ("World Percussion", "FreePats: Xavimart, Gonzalo and Roberto", "https://github.com/freepats/world-percussion", "CC0 1.0"),
    "B": ("Body Percussion", "sfzinstruments", "https://github.com/sfzinstruments/body_percussion", "CC0 1.0"),
    "E": ("Ethan's Original SoundFonts", "Ethan Winer", "https://ethanwiner.com/ewsf2.html", "free for any use"),
    "T": ("jSteelDrum", "Jeff Learman", "https://github.com/sfzinstruments/jlearman.SteelDrum", "Unlicense (public domain)"),
    "A": ("Button Accordion HN", "FreePats", "https://github.com/freepats/button-accordion-HN", "CC0 1.0"),
    "X": ("Bear Sax", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.bear-sax", "CC0 1.0"),
    "W": ("Weresax", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.weresax", "CC0 1.0"),
    "L": ("Big Cat Cello", "Karoryfer Samples and bigcat", "https://github.com/sfzinstruments/karoryfer-bigcat.cello", "CC0 1.0"),
    "I": ("Musical Instrument Samples", "University of Iowa Electronic Music Studios", "https://theremin.music.uiowa.edu/MIS.html", "free for any use"),
    "F": ("Single recordings on Freesound", "cmorris035, jfmcrae, Solar01, cabled_mess and spt3125", "https://freesound.org", "CC0 1.0"),
    # the one that asks to be named: cut to length and evened out in loudness
    "Mb": ("Meatbass", "Karoryfer Samples (a 1958 Otto Rubner double bass, played by D. Smolken)", "https://github.com/sfzinstruments/karoryfer.meatbass", "CC0 1.0"),
    "Sb": ("Sneakybass", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.sneakybass", "CC0 1.0"),
    "Eg": ("Electric Guitar FSBS (clean)", "FreePats", "https://github.com/freepats/electric-guitar-FSBS-clean", "CC0 1.0"),
    "Sg": ("Shinyguitar", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.shinyguitar", "CC0 1.0"),
    "Gb": ("Growlybass", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.growlybass", "CC0 1.0"),
    "Bj": ("ganjo (a six-string banjo)", "itsclipping", "https://github.com/sfzinstruments/ganjo", "CC0 1.0"),
    "Uk": ("Ukulele", "FreePats: Mateusz Dąbrowski", "https://github.com/freepats/ukulele1", "CC0 1.0"),
    "wind machine": ("Wind machine", "YleArkisto (Yleisradio), on Freesound; shortened and evened out here", "https://freesound.org/people/YleArkisto/sounds/455592/", "CC BY 4.0"),
    # ---- keyboards (2026-12-22); the CC BY ones are cut, evened out and cleaned of hiss here
    "Salamander": ("Salamander Grand Piano V3", "Alexander Holm; FLAC mapping by kinwie (sfzinstruments)", "https://github.com/sfzinstruments/SalamanderGrandPiano", "CC BY 3.0"),
    "Headroom": ("Headroom Piano", "Bengt Nilsson; mapping by sfzinstruments", "https://github.com/sfzinstruments/BengtNilsson.HeadroomPiano", "CC BY 4.0"),
    "Osiris": ("Osiris Piano", "Versilian Studios and Karoryfer Samples", "https://github.com/sfzinstruments/Osiris_Piano", "CC0 1.0"),
    "UprightKW": ("Upright Piano KW", "FreePats", "https://github.com/freepats/upright-piano-KW", "CC0 1.0"),
    "PianoFB": ("Old Piano FB", "Piotr Barcz, FreePats", "https://github.com/freepats/old-piano-FB", "CC0 1.0"),
    "jRhodes": ("jRhodes3d", "Jeff Learman", "https://github.com/sfzinstruments/jlearman.jRhodes3d", "CC BY 4.0"),
    "EPianos": ("Greg Sullivan's E-Pianos", "Greg Sullivan; FLAC mapping by kinwie (sfzinstruments)", "https://github.com/sfzinstruments/GregSullivan.E-Pianos", "CC BY 3.0"),
    "TinySOL": ("TinySOL (IRCAM Studio On Line)", "Carmine Emanuele Cella, Daniele Ghisi, Vincent Lostanlen, Fabien Lévy, Joshua Fineberg and Yan Maresz; recorded at IRCAM", "https://zenodo.org/records/3685367", "CC BY 4.0"),
    # ---- brass (2026-12-22)
    "Wt": ("War Tuba", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.war-tuba", "CC0 1.0"),
    # good-sounds (MTG): the winds read from the dataset's zip (CORA's terms; Zenodo's copy for the members CORA's
    # cut-off zip lacks), the trumpet from MTG's own originals on Freesound (CC BY 3.0 on each sound)
    "Gs": ("good-sounds", "Music Technology Group, Universitat Pompeu Fabra (Romaní Picas, Parra Rodriguez, Dabiri, Tokuda, Hariya, Oishi, Serra); notes cut, put in tune and evened out here",
           "https://doi.org/10.34810/DATA2314", "CC BY 4.0"),
    "DS": ("The Dunleavy Double Seconds", "bitKlavier: recorded by Andrés Villalta, played by Josh Quillen, edited and denoised by Josh Quillen and Dan Trueman; "
           "trimmed, evened out in loudness and colour here", "https://bitklavier.com/the-dunleavy-double-seconds/", "CC BY 4.0"),
    "DG": ("DRSKit", "Drum samples provided by DrumGizmo.org (Lars Muldjord, Bent Bisballe Nyeng; drums by Jes Eiler, DRSDrums); SFZ by kinwie; "
           "microphones mixed and evened out here", "https://drumgizmo.org/wiki/doku.php?id=kits:drskit", "CC BY 4.0"),
    "UD": ("Unruly Drums", "Karoryfer Samples", "https://github.com/sfzinstruments/karoryfer.unruly-drums", "CC0 1.0"),
    "NK": ("Naked Drums", "Wilkinson Audio; SFZ by kinwie; microphones mixed and evened out here", "https://github.com/sfzinstruments/WilkinsonAudio.NakedDrums", "CC BY 4.0"),
    # 2026-12-22, the originals through Freesound's API: each pack by its author, cut, cleaned of hiss and evened out here
    "chimes": ("Orchestral Chimes Samples", "sgossner (Versilian Studios), on Freesound", "https://freesound.org/people/sgossner/packs/12231/", "CC BY 4.0"),
    "snare 14x8": ("Snaredrum 14x08 inch Tama, medium-high and low pitch", "quartertone, on Freesound", "https://freesound.org/people/quartertone/packs/8843/", "CC BY 4.0"),
    "snare 13x3": ("Snaredrum 13x03 inch Pearl, high pitch", "quartertone, on Freesound", "https://freesound.org/people/quartertone/packs/9034/", "CC BY 4.0"),
    "pjcohen": ("Concert Bass Drum, Orchestral Tam-Tam, Marching Hand Cymbals and Middle-East Udu Hand Drum", "pjcohen, on Freesound", "https://freesound.org/people/pjcohen/packs/", "CC BY 4.0"),
    "handbells": ("Chromatic handbells 12 tones", "radwoc, on Freesound", "https://freesound.org/people/radwoc/packs/20825/", "CC0 1.0"),
    "toy glockenspiel": ("Toy glockenspiel", "kilo one nine, on Freesound", "https://freesound.org/people/kilo%20one%20nine/packs/18254/", "CC BY 4.0"),
    "good-sounds on Freesound": ("good-sounds: trumpet, piccolo, soprano saxophone and oboe single notes", "Music Technology Group, Universitat Pompeu Fabra "
                                 "(good-sounds.org), on Freesound; notes put in tune and evened out here", "https://freesound.org/people/MTG/packs/", "CC BY 3.0"),
    "K": ("Dim Cabasa", "kinwie", "https://github.com/sfzinstruments/kinwie.dim-cabasa", "CC BY 4.0"),
    "Cs": ("A Sampled Celesta", "Neil Bickford", "https://gitlab.com/echoparallax/a-sampled-celesta", "CC0 1.0"),
}
GAP = 0.1
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class Is:
    """One sound.  `hits`: its layers from soft to loud, each a pattern of
    files (the first `each` of them are used in turn); "a + b" is two
    microphones of one stroke, added.  `rolls`: the same for recordings of a
    roll, and for a note that is held.  `long`: how many seconds are kept.
    `release`: how long it takes to die when it is stopped.  `ring`: how
    much longer than written a note may go on.  `loud`: against the others; `roll`: its rolls against its strokes.
    `thin`: kept at this many samples a second by the player, for a sound with
    nothing high in it.  `pitch`: "bar", "drum", "note" or "chime", how the pitch is
    found; "named" is as the file says, `up` half tones off; none for what has
    none.

    `swells`: what goes on is left as it was played, not made even (a bow).

    In a pattern "a | b" is the files of both, and "a@12.5=84" the recording
    from 12.5 seconds on, at pitch 84.

    `leave`: file names (patterns) left out, each a take measured as another
    stroke than the others (`tools/sound_alternation.py`): the app chooses a
    take at random, so every take of a note must be one stroke."""

    def __init__(self, *hits, rolls=(), each=2, long=2.0, held=4.0, release=0.1, loud=1.0, pitch=None, stereo=None, rate=0, ring=0.0, thin=0, up=0, swells=False, roll=1.0,
                 octaves=None, mic=None, leave=()):
        self.octaves = octaves      # half tones the names are off, where the vote of a few files cannot be trusted
        self.mic = mic              # one channel of the files only (0 left, 1 right), where that is wanted
        self.leave = leave          # file names (patterns) that are not takes of their note: another stroke
        self.hits, self.rolls, self.each, self.long, self.held = hits, rolls, each, long, held
        self.roll = roll
        self.release, self.loud, self.pitch, self.stereo, self.ring, self.thin = release, loud, pitch, stereo, ring, thin
        self.rate, self.up = rate or (96 if stereo else 64), up
        # a roll is made as loud all the way: the player does the swelling
        self.even = not swells and pitch in (None, "drum")


def kit(piece: str, stroke: str, levels, close: str | None = None, **more) -> Is:
    """A piece of the kit, from over it and from its own microphone."""
    def of(level) -> str:
        over = f"D:Samples/oh/{piece}/oh_{piece}_{stroke}_{level}.*"
        return over if close is None else f"D:Samples/{close}/{piece}/{close}_{piece}_{stroke}_{level}.* + {over}"
    return Is(*[of(level) for level in levels], **more)


def rusty(piece: str, stroke: str, levels, **more) -> Is:
    """The other kit, made for louder music: over it and close to it, added."""
    return Is(*[f"R:Samples/{piece}/cl/{stroke}_vl{k}_rr[12].* + R:Samples/{piece}/oh/{stroke}_vl{k}_rr[12].*" for k in levels], **more)


def tinysol(folder: str, short: str, level: str) -> str:
    """One strength of one of IRCAM's instruments (TinySOL): a file to a note, as played or retuned
    by IRCAM ("T23u", 23 cents up); not those it made from the next note alone ("N-R100u")."""
    return f"TinySOL:Brass/{folder}/ordinario/{short}-ord-*-{level}-N-[NT]*.wav"


VI, VM = "V:Idiophones/Struck Idiophones", "V:Membranophones/Struck Membranophones"
OP, EW = "O:VSCO 1 Percussion", "E:Ethan Winer Collection/Samples"
DP = "D:Samples/perc/mid"

SOUNDS: dict[str, Is] = {
    # ---- drums
    "snare": Is(*[f"{VM}/Snare Drum, Modern 1/Snare2_HitSN_v{k}_*" for k in (3, 5, 6, 7, 9)],
                rolls=[f"{VM}/Snare Drum, Modern 1/Snare2_rollSN_v{k}_*" for k in (2, 4, 5)], long=1.0, held=3.5, release=0.06, loud=1.0),
    "snareoff": Is(*[f"{VM}/Snare Drum, Modern 1/Snare2_HitNS_v{k}_*" for k in (2, 4, 5, 6)],
                   rolls=[f"{VM}/Snare Drum, Modern 1/Snare2_rollNS_v{k}_*" for k in (2, 4, 5)], long=1.0, held=3.5, release=0.1, loud=1.0),
    "cross": Is(f"{VM}/Snare Drum, Modern 2/Snare3M_Xstick_v2_*", long=0.6, loud=0.8),
    "rim": Is(f"{VM}/Snare Drum, Modern 3/Snare4_rimshot_v2_*", f"{VM}/Snare Drum, Modern 3/Snare4_rimshot_v4_*", long=0.9),
    "sticks": Is(f"{VM}/Snare Drum, Modern 2/Snare3M_stick_v3_*", long=0.4, loud=0.7),
    "field": Is(*[f"{VM}/Snare Drum, Rope Tension/Low/RopeSnare_low_sn_Main_vl{k}_*" for k in (1, 2, 3)], long=1.1, release=0.1),
    # (mf's second take ends while it still sounds, 28.6 dB under its peak)
    "tenor": Is(*[f"{VM}/Legacy Toms/tenor_lower/tenor_{k}_rr*" for k in ("pp", "mf", "f", "fff")], leave=("tenor_mf_rr2.*",), long=1.6, release=0.2),
    "bass": Is(*[f"{VM}/Bass Drum 2/bassdrum_hit_{k}[0-9.]*" for k in ("pp", "mp", "mf", "f", "ff")],
               rolls=[f"{VM}/Bass Drum 2/bassdrum_roll_fast_{k}.*" for k in ("pp", "mp", "mf", "f")], long=3.2, held=4.0, release=0.5, loud=1.15, thin=24000),
    "tomlow": Is(*[f"{VM}/Tom 2/Stick/TomL_HitS_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 2/Stick/TomL_RollS_v{k}_*" for k in (1, 2)],
                 long=1.8, held=3.0, release=0.2),
    "tomhigh": Is(*[f"{VM}/Tom 1/Stick/TomH_HitS_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 1/Stick/TomH_RollS_v{k}_*" for k in (1, 2)],
                  long=1.6, held=3.0, release=0.2),
    # VCSL's Timpani 1, strokes and rolls of one session (five drums, 42-54).  Until 2026-12-22 the strokes were
    # Timpani 2's and the rolls Timpani 1's: two sessions in one sound (at one pitch 3.6-5.5 dB apart in colour,
    # takes of one drum 1.7-2.7).  Timpani 2's strokes, more tunings and no rolls, are `timpanisecond`.
    "timpani": Is(*[f"{VM}/Timpani 1/Hit/Timpani?_Hit_v{k}_rr*" for k in (2, 3, 4)],
                  rolls=[f"{VM}/Timpani 1/Roll/Timpani[1-4]_Roll_v3_*", f"{VM}/Timpani 1/Roll/Timpani[1-4]_Roll_v5_* | {VM}/Timpani 1/Roll/Timpani5_Roll_v4_*"],
                  each=2, long=3.0, held=4.0, release=0.45, loud=1.1, ring=0.2, thin=24000, pitch="drum"),
    # (Timpani3A is left out of KETTLES: at 46.2 it took turns with Timpani7A at 45.9, another drum every other stroke)
    # (3B's second v3 take dies in half the time of its first, 0.81 against 1.73 s, and 7A's second v2 take
    # 1.1 octaves sooner than its first, taken from one side: other strokes)
    "timpanisecond": Is(*[f"{VM}/Timpani 2/Hit/Timpani[1-57][ABC]_hit_v{k}_rr?_main.*" for k in (2, 3, 5)], leave=("Timpani3B_hit_v3_rr2_*", "Timpani7A_hit_v2_rr2_*"),
                        each=2, long=3.0, release=0.45, loud=1.1, ring=0.2, thin=24000, pitch="drum"),
    # ---- the kit
    "kick": kit("kick", "snon", [f"vl{k}_rr[123]" for k in (1, 2, 3, 4)], "kickmic", long=0.8, loud=1.0, each=3),
    "kitsnare": kit("snare", "center", [f"vl{k}" for k in (3, 7, 12, 17, 22, 27, 32, 36)], "snaremic", long=0.9, each=1, loud=0.95),
    "kitcross": kit("snare", "crossstick", [f"vl{k}" for k in (3, 7, 11, 15)], "snaremic", long=0.6, each=1, loud=0.7),
    "kitrim": kit("snare", "rimshot", [f"vl{k}" for k in (3, 7, 11)], "snaremic", long=0.9, each=1),
    "kitlow": kit("ltom", "center", [f"vl{k}" for k in (3, 6, 9, 12, 16)], long=1.6, each=1, stereo=True),
    "kithigh": kit("htom", "center", [f"vl{k}" for k in (3, 6, 9, 12, 16)], long=1.4, each=1, stereo=True),
    "hat": kit("hh", "closed", [f"vl{k}_rr[123]" for k in (1, 2, 3, 4)], long=0.5, each=3, loud=0.55),
    "halfhat": kit("hh", "half", [f"vl{k}_rr[12]" for k in (1, 2, 3, 4)], long=1.2, loud=0.6),
    "openhat": kit("hh", "open", [f"vl{k}_rr[12]" for k in (1, 2, 3, 4)], long=2.4, loud=0.65, stereo=True),
    "pedal": kit("hh", "pedal", [f"vl{k}_rr[12]" for k in (1, 2, 3)], long=0.4, loud=0.45),
    "ride": kit("ride", "ride", [f"vl{k}_rr[123]" for k in (1, 2, 3)], long=3.5, each=3, loud=0.6, stereo=True, release=0.3),
    "ridebell": kit("ride", "bell", [f"vl{k}_rr[12]" for k in (1, 2, 3)], long=3.0, loud=0.65, stereo=True, release=0.3),
    "crash": kit("crash", "crash", [f"vl{k}_rr[12]" for k in (1, 2, 3)], long=4.5, loud=0.85, stereo=True, release=0.3),
    # ---- cymbals and gongs
    "suspended": Is(*[f"{VI}/Suspended Cymbal 1/susCymb1_hit_{k}1.*" for k in ("pp", "mp", "f", "fff")],
                    # (layers of one cymbal only: another's soft roll as a layer made touch change the cymbal)
                    rolls=[f"{VI}/Suspended Cymbal 1/susCymb1_roll_mp1_nloop.*",
                           f"{VI}/Suspended Cymbal 1/susCymb1_roll_f1_nloop.*", f"{VI}/Suspended Cymbal 1/susCymb1_roll_ff2_nloop.*"],
                    each=1, long=6.0, held=6.0, release=0.9, loud=0.85, stereo=True),
    "cymbalstick": Is(*[f"{VI}/Suspended Cymbal 1/susCymb1_hit_stick_{k}1.*" for k in ("pp", "mp", "f")],
                      each=1, long=4.5, release=0.5, loud=0.75, stereo=True),
    # Iowa's 18" crash with sticks, struck and rolled (2012, one session): the roll was `cymbalstick`'s, under VCSL's strokes
    "crashstick": Is("I:18crash.stick.normal.ff.stereo.aif", rolls=["I:18crash.stick.roll.stereo.aif"], each=1, held=5.0, long=4.5, release=0.5, loud=0.75, stereo=True),
    "clash": Is(*[f"{VI}/Clash Cymbals 1/cymbal_crash1_{k}?.*" for k in ("pp", "mp", "mf", "ff")], long=4.5, release=0.25, loud=0.95, stereo=True),
    "tamtam": Is(*[f"{OP}/varMetal/Gong/gong_hit_{k}.*" for k in ("ppp", "p", "mp", "mf", "f", "ff", "fff")],
                 rolls=[f"{OP}/varMetal/Gong/gong_roll_long_f.*", f"{OP}/varMetal/Gong/gong_roll_long_ff.*"],
                 each=1, long=9.0, held=8.0, release=1.2, loud=1.0, stereo=True),
    "gong": Is(*[f"{VI}/Gong 1/gong_{k}.*" for k in ("p", "mf", "f", "fff")], each=1, long=7.0, release=1.2, loud=1.0, stereo=True),
    "fingercymbal": Is(f"{VI}/Finger Cymbals/Fing_Cymb.*", long=3.0, release=0.4, loud=0.5),
    # ---- small things of metal
    # Takes are chosen at random (2026-12-22): every two takes of a note within 2 dB, 6 dB of colour and an octave
    # of decay (`tools/sound_alternation.py`), and those that were not are left out, here and below.  v1's second
    # take lay 6.4 dB from its first (struck elsewhere on the bar); the damped stroke's two 9.9 dB apart.
    "triangle": Is(f"{VI}/Triangles/Triangle1_Hit_v1_*", f"{VI}/Triangles/Triangle1_Hit_v2_*", rolls=[f"{VI}/Triangles/Triangle1_Roll_rr1_*"], leave=("Triangle1_Hit_v1_rr2_*",),
                   long=4.0, held=4.0, release=0.5, loud=0.6),
    "triangleshut": Is(f"{VI}/Triangles/Triangle1_HitM_v1_*", each=1, long=0.8, loud=0.55),
    "cowbell": Is(*[f"{DP}/cowbell/Cowbell1_Normal_v{k}_rr[123]_*" for k in (1, 2, 3)], each=3, long=0.8, loud=0.7),
    "agogohigh": Is(*[f"{DP}/agogo/Agogo_High_v{k}_rr[12]_*" for k in (1, 2, 3)], long=1.0, loud=0.7),
    "agogolow": Is(*[f"{DP}/agogo/Agogo_Low_v{k}_rr[12]_*" for k in (1, 2)], long=1.0, loud=0.7),
    "anvil": Is(*[f"{VI}/Anvil/Anvil_Hit1_v{k}_*" for k in (1, 2, 3)], each=1, long=1.6, release=0.3, loud=0.8),
    "brake": Is(*[f"{VI}/Brake Drum/BrakeDrum1_Hammer_v{k}_*" for k in (1, 2, 3)], each=1, long=1.8, release=0.3, loud=0.8),
    "belltree": Is(f"{VI}/Bell Tree/Stroke/BellTree_Stroke_[134]_*", long=4.0, release=0.4, loud=0.6, stereo=True),
    # down and up are two strokes, not two strengths
    "marktree": Is(f"{VI}/Mark Trees/Legacy/windchimes_desc1.*", each=1, long=5.0, release=0.5, loud=0.6, stereo=True),
    "marktreeup": Is(f"{VI}/Mark Trees/Legacy/windchimes_asc1.*", each=1, long=5.0, release=0.5, loud=0.6, stereo=True),
    # the shake was VCSL's older set "sleighbell1", other bells (its set 2 lies 8-9 dB from these in colour)
    "sleigh": Is(f"{DP}/sleighbells/Sleighbells_Hit_rr[1-4]_*", each=4, long=0.9, loud=0.6),
    "sleighsecond": Is(f"{VI}/Sleigh Bells/sleighbell2_hit_2.*", f"{VI}/Sleigh Bells/sleighbell2_hit_loud.*", rolls=[f"{VI}/Sleigh Bells/sleighbell2_shake1.*"],
                       each=1, long=0.9, held=2.5, loud=0.6),
    "flexatone": Is(f"{VI}/Flexatone/flexatone[12].*", rolls=[f"{VI}/Flexatone/flexatone_long.*"], each=2, long=2.0, held=2.5, loud=0.6, swells=True),
    "tambourine": Is(f"{VI}/Tambourine 1/Tamb1_Hit_v1_*", f"{VI}/Tambourine 1/Tamb1_Hit_v2_*",
                     rolls=[f"{VI}/Tambourine 1/Tamb1_Roll_v{k}_*" for k in (1, 2, 3)], long=0.8, held=2.5, loud=0.75),
    # ---- small things of wood, and what is shaken
    "wood": Is(*[f"D:Samples/perc/oh/woodblock/woodblock_hi_vl{k}_rr[12].*" for k in (1, 3, 5, 6)], long=0.4, loud=0.75),
    "woodlow": Is(*[f"D:Samples/perc/oh/woodblock/woodblock_lo_vl{k}_rr[12].*" for k in (1, 3, 5, 6)], long=0.5, loud=0.75),
    "logdrum": Is(*[f"{VI}/Slit Drum/LogDrumHi_MedM_v{k}_*" for k in (1, 2, 3)], each=1, long=1.0, loud=0.85),
    # (v3's first take: 6.1 dB from its second, 4.6 half tones brighter)
    "claves": Is(*[f"{DP}/claves/Claves1_Hit_v{k}_rr[12]_*" for k in (1, 2, 3)], leave=("Claves1_Hit_v3_rr1_*",), long=0.5, loud=0.65),
    "whip": Is(f"{VI}/Slapstick/slapstick_quiet_rr?.*", f"{VI}/Slapstick/slapstick_rr?.*", long=0.6, loud=1.0),
    "ratchet": Is(f"{VI}/Ratchet/Ratchet1_Crank_rr?_*", rolls=[f"{VI}/Ratchet/Ratchet1_Fast_rr1_*"], long=1.0, held=3.0, release=0.03, loud=0.8),
    "guiro": Is(f"{DP}/guiro/Guiro_Fast_rr[1-3]_*", rolls=[f"{DP}/guiro/Guiro_Med_rr[12]_*"], each=3, long=0.7, held=1.2, loud=0.7, swells=True),
    "vibraslap": Is(f"{DP}/vibraslap/Vibraslap1_1_Hit_1_70_rr[12]_*", f"{DP}/vibraslap/Vibraslap1_1_Hit_71_127_rr[12]_*", long=2.2, loud=0.7),
    # down and up are two strokes: in turn they made every other stroke the other one, and at random it is no pattern
    "shaker": Is(f"{DP}/shaker/LShaker_Shake1D_rr[1-4]_*", each=4, long=0.35, loud=0.5),
    "shakerup": Is(f"{DP}/shaker/LShaker_Shake1U_rr[1-4]_*", each=4, long=0.35, loud=0.5),
    # kinwie's Dim Cabasa turned forwards, five takes of each strength (`cabasaback` the other way)
    "cabasa": Is(*[f"K:Dim Cabasa Samples/fw_rr[1-5]_{k:02}.flac" for k in (2, 23)], each=5, long=0.4, loud=0.55),
    "maracas": Is(f"{OP}/varWood/maraca[1-5].*", rolls=[f"{OP}/varWood/maraca_shake.*"], each=5, long=0.3, held=2.0, loud=0.5),
    # ---- played with the hands
    "bongohigh": Is(*[f"{DP}/bongoh/BongoH_Hit1_v{k}_rr[123]_*" for k in (1, 2, 3)], rolls=[f"{VM}/Bongos/BongoH_Roll_v{k}_*" for k in (2, 3)], each=3, long=0.6, held=2.5, loud=0.85),
    "bongolow": Is(*[f"{DP}/bongol/BongoL_Hit1_v{k}_rr[123]_*" for k in (1, 2, 3)], rolls=[f"{VM}/Bongos/BongoL_Roll_v{k}_*" for k in (2, 3)], each=3, long=0.7, held=2.5, loud=0.85),
    "congahigh": Is(*[f"{DP}/conga/Conga_22_HitN_{k}_rr[123]_*" for k in ("1_50", "51_100", "101_127")], each=3, long=0.9, loud=0.9),
    "congalow": Is(*[f"{DP}/tumba/Tumba_24_HitN_{k}_rr[123]_*" for k in ("1_40", "41_70", "71_100", "101_127")], each=3, long=1.0, loud=0.9),
    "congashut": Is(*[f"{DP}/conga/Conga_17_HitHM1_{k}_rr[12]_*" for k in ("1_70", "71_127")], long=0.5, loud=0.8),
    "timbalehigh": Is(*[f"D:Samples/perc/oh/timbales/timb13_vl{k}_rr[12].*" for k in (1, 2, 4, 5)], long=1.3, loud=0.9),
    "timbalelow": Is(*[f"D:Samples/perc/oh/timbales/timb14_vl{k}_rr[12].*" for k in (1, 2, 3, 4)], long=1.4, loud=0.9),
    "cajon": Is(f"{VI}/Cajon/Cajon_hit1_mp_*", f"{VI}/Cajon/Cajon_hit1_f_*", f"{VI}/Cajon/Cajon_hit1_fff_*", long=0.6, loud=0.9),
    "clap": Is(f"{VI}/Claps/Clap_rr[1-4].*", each=4, long=0.5, loud=0.8),
    # ---- blown by a percussionist
    "whistle": Is(f"{DP}/whistle/Main_BallWhistle_Short-00[1-3].*", rolls=[f"{DP}/whistle/Main_BallWhistle_Long-001.*"], each=3, long=0.5, held=1.5, loud=0.6, swells=True),
    "siren": Is(f"V:Aerophones/Free Aerophones/Siren/Main_SirenWhistle-002.*", rolls=["V:Aerophones/Free Aerophones/Siren/Main_SirenWhistle-009.*"], each=1, long=2.5, held=6.0, loud=0.6, swells=True),
    # ---- mallets
    # One recording session and one mallet to a sound: Iowa's notes between these
    # ones' (0.8.0 round 2) made every other key another instrument; they are
    # sounds of their own (`glockenspielhard`, `xylophonesecond`, `marimbasoft`...).
    # One recording to a mallet sound, and touch is only how loud (the owner,
    # 0.8.0: "should be two different instruments and just be volume
    # difference"): the layer a written mf chose before (level 74: the middle
    # of three, the upper of two) is the sound; the library's other strokes are
    # sounds of their own, and a roll recorded by another library is the
    # sound of that library's mallet (`xylophonehardrubber`, `marimbasoft`).
    # Their gaps (a recording every 5-7 half tones) are not filled from Iowa's every-note sets: measured at the same
    # keys (`tools/sound_same_mallet.py`, 2026-12-23) no Iowa set is the same mallet and strength (glockenspiel colour
    # 4-13 dB, xylophone 10-30 half tones brighter under 96, marimba decaying 0.9-3 octaves sooner; NOTES.md, "Filling the main
    # mallets' gaps").
    "glockenspiel": Is(f"{VI}/Glockenspiel/glock_medium_*", each=1, long=3.5, release=0.6, loud=0.72, ring=2.5, pitch="bar"),
    "glockenspielsoftstroke": Is(f"{VI}/Glockenspiel/glock_soft_*", each=1, long=3.5, release=0.6, loud=0.72, ring=2.5, pitch="bar"),
    "glockenspielloudstroke": Is(f"{VI}/Glockenspiel/glock_loud_*", each=1, long=3.5, release=0.6, loud=0.72, ring=2.5, pitch="bar"),
    "xylophone": Is(f"{VI}/Xylophone/Hard Mallets/Xylo_Hard_*_ff_01_far.*", each=1, long=1.0, release=0.15, loud=0.95, ring=9, pitch="bar"),
    # Iowa's octave files at ff: its 2012 singles were cut from them, and cut short (0.35 s at the middle); their mf
    # is another colour than ff at 20 keys of 49 on one microphone, so not a layer (`NOTES.md`, "Mallets and percussion")
    "xylophonehardrubber": Is("IO:xylophone.hardrubber.ff.*",
                              rolls=["I:Xylophone.hardrubber.roll.ff.*.stereo.aif"],   # in stereo: the pair summed lost 0.1-4.3 dB, key to key
                              each=1, long=1.0, held=3.0, release=0.15, loud=0.95, ring=9, pitch="bar"),
    "marimba": Is(f"{VI}/Marimba/Marimba_hit_Outrigger_*_med_01.*", each=1, long=2.4, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    "marimbasoftstroke": Is(f"{VI}/Marimba/Marimba_hit_Outrigger_*_soft_01.*", each=1, long=2.4, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    "marimbaloudstroke": Is(f"{VI}/Marimba/Marimba_hit_Outrigger_*_loud_01.*", each=1, long=2.4, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    # soft mallets only: the hard ones are `vibraphonehard`
    "vibraphone": Is(f"{VI}/Vibraphone/Soft Mallets/Vibes_soft_*_v2_*", each=1, long=5.0, release=0.35, loud=0.8, ring=0.5, thin=32000, pitch="bar"),
    "vibraphonesoftstroke": Is(f"{VI}/Vibraphone/Soft Mallets/Vibes_soft_*_v1_*", each=1, long=5.0, release=0.35, loud=0.8, ring=0.5, thin=32000, pitch="bar"),
    # (its nine loud files alone vote 5 to 4 for an octave above what the eighteen of both layers said, C4-E5: kept)
    # sgossner's whole session (Freesound pack 12231), every half tone C3-F4 as named; VCSL's Tubular Bells 1 is 9 notes of it
    "chimes": Is(" | ".join(f"F:12231/chimes_{n}{3 + k // 12}_f*_1.wav@0={48 + k}" for k, n in enumerate("c c# d d# e f f# g g# a a# b c c# d d# e f".split())),
                 each=1, long=6.0, release=0.9, loud=0.8, ring=1.5, pitch="chime", octaves=24),
    # ---- more drums
    "tabor": Is(*[f"{VM}/Snare Drum, Rope Tension/Low/RopeSnare_low_ns_Main_vl{k}_*" for k in (1, 2, 3)], long=1.1, release=0.1),
    "fieldhigh": Is(*[f"{VM}/Snare Drum, Rope Tension/Hi/RopeSnare_hi_sn_Main_vl{k}_*" for k in (1, 2, 3)], long=1.0, release=0.1),
    # (p's first take ends 40 dB under its peak, still sounding)
    "marching": Is(*[f"{VM}/Legacy Snares/drum3_marching/snare3_{k}_*" for k in ("pp", "p", "mp", "f", "fff")], leave=("snare3_p_rr1.*",), long=0.8, release=0.06),
    "tenorhigh": Is(*[f"{VM}/Legacy Toms/tenor_higher/tenorH_{k}_*" for k in ("pp", "mf", "f", "fff")], long=1.4, release=0.2),
    "brush": Is(*[f"R:Samples/snare_14/brush/top/sn_b_vl{k}_rr[12].* + R:Samples/snare_14/brush/oh/sn_b_vl{k}_rr[12].*" for k in (2, 4, 6, 8)],
                rolls=["R:Samples/snare_14/bstir/top/sn_stir_dl2_rr1.*", "R:Samples/snare_14/bstir/top/sn_stir_dl4_rr1.*"], long=0.8, held=4.0, release=0.08, loud=0.8, swells=True, roll=0.55),
    "softsnare": Is(*[f"R:Samples/snare_14/mallet/top/sn_m_vl{k}_rr[12].* + R:Samples/snare_14/mallet/oh/sn_m_vl{k}_rr[12].*" for k in (2, 5, 8)], long=0.9, loud=0.9),
    "softtomlow": Is(*[f"{VM}/Tom 2/Mallet/TomL_HitM_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 2/Mallet/TomL_RollM_v{k}_*" for k in (1, 2)], long=1.9, held=3.0, release=0.2),
    "softtomhigh": Is(*[f"{VM}/Tom 1/Mallet/TomH_HitM_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 1/Mallet/TomH_RollM_v{k}_*" for k in (1, 2)], long=1.7, held=3.0, release=0.2),
    "framedrum": Is(*[f"{VM}/Frame Drum/HDrumL_Hit_v{k}_*" for k in (2, 3)], long=1.8, release=0.2),
    "framesmall": Is(*[f"{VM}/Frame Drum/HDrumS_Hit_v{k}_*" for k in (2, 3)], long=1.4, release=0.2),
    "frameshut": Is(*[f"{VM}/Frame Drum/HDrumL_HitMuted_v{k}_*" for k in (2, 3)], long=0.8, release=0.1),
    "bigdrum": Is(*[f"{OP}/drums/other/ethnic/giant/sticks/EthnicLargeSticks_hit_{k}_*" for k in ("pp", "mp", "mf", "f", "fff")], long=2.4, release=0.4, loud=1.1),
    "bassshut": Is(*[f"{VM}/Bass Drum 1/BDrumNew_hit_v{k}_*" for k in (2, 3, 5, 7)], long=0.6, release=0.08, loud=1.1, thin=24000),
    "darbukalow": Is("P:samples/Darbuka/doom_*", each=4, long=0.9, loud=0.9),
    "darbukahigh": Is("P:samples/Darbuka/tak_*", each=3, long=0.6, loud=0.85),
    "darbukapa": Is("P:samples/Darbuka/pa_*", each=3, long=0.6, loud=0.85),
    "djembe": Is(*[f"S:Samples/djembe/djembe_vl{k}_rr[12].*" for k in (2, 5, 8, 12)], long=1.0, loud=0.9),
    "bongoshut": Is(f"{VM}/Bongos/BongoH_HitMuted1_v1_*", f"{VM}/Bongos/BongoH_HitMuted1_v2_*", long=0.4, loud=0.8),
    "cuica": Is("D:Samples/perc/oh/cuica/Long_p7_Main_*", rolls=["D:Samples/perc/oh/cuica/Long_p2_Main_*"], long=1.0, held=2.0, loud=0.7, swells=True),
    # one sweep: the first died 2.4 octaves sooner than the second
    "ocean": Is(rolls=["V:Membranophones/Other Membranophones/Ocean Drum/OceanDrum_Sus_2_*"], each=1, held=7.0, release=0.8, loud=0.7, stereo=True, swells=True),
    # ---- more of the kit
    "splash": Is(*[f"S:Samples/splash/splash_vl{k}_rr[12].*" for k in (2, 5, 8, 12)], long=2.2, release=0.2, loud=0.75),
    "china": rusty("china_18/cn", "cn", (1, 3, 5), long=3.5, release=0.3, loud=0.85, stereo=True),
    "stack": rusty("stack_3_layer/ed", "st_ed", (1, 2, 4, 6), long=0.9, release=0.1, loud=0.8, stereo=True),
    "stackmid": rusty("stack_3_layer/mid", "st_mid", (1, 3, 6), long=0.8, release=0.1, loud=0.75, stereo=True),
    "sizzle": rusty("crash_sizzle_17/cr", "crs", (1, 3, 6), long=4.5, release=0.3, loud=0.8, stereo=True),
    "softcrash": rusty("crash_17/mallet", "cr_m", (1, 2, 4), long=4.5, release=0.4, loud=0.8, stereo=True),
    "brushcrash": rusty("crash_17/brush", "cr_b", (1, 2, 4), long=3.5, release=0.3, loud=0.65, stereo=True),
    "hatsplash": Is(*[f"S:Samples/hat_footsplash/hh_footsplash_vl{k}_rr[12].*" for k in (2, 4, 7)], long=1.6, loud=0.5),
    # ---- more cymbals and gongs
    "cymbalbell": Is(*[f"{VI}/Suspended Cymbal 1/susCymb1_hit_bell_{k}1.*" for k in ("pp", "mf", "fff")], each=1, long=4.0, release=0.5, loud=0.65, stereo=True),
    # one scrape: the first two lay 6.3 dB apart
    "cymbalscrape": Is(f"{OP}/varMetal/Cymbals/susp/susp_FX_scrape_1.*", each=1, long=3.0, release=0.4, loud=0.55, stereo=True),
    "cymbalbow": Is(rolls=["I:20crash.bow.stereo.aif"], each=1, held=9.0, release=1.2, loud=0.36, stereo=True, swells=True),
    "cymbalshut": Is("I:18crash.chokecrash.stereo.aif", each=1, long=1.2, release=0.06, loud=0.6, stereo=True),
    "clashshut": Is(f"{VI}/Clash Cymbals 1/cymbal_crash1_short*", each=2, long=1.2, release=0.06, loud=0.65, stereo=True),
    "tamtambow": Is(rolls=["I:28tamtam.bow.stereo.aif"], each=1, held=12.0, release=1.5, loud=0.36, stereo=True, swells=True),
    "tamtamscrape": Is(f"{VI}/Gong 1/gong_scrape_mf.*", each=1, long=5.0, release=1.0, loud=0.7, stereo=True),
    "windgong": Is("I:20windgong.ff.stereo.aif", each=1, long=6.0, release=1.0, loud=0.75, stereo=True),
    "tunedgong": Is("I:thaigong.ff.*.stereo.aif", each=1, long=5.0, release=1.0, loud=0.9, ring=3, pitch="named"),
    "thunder": Is("F:512925", rolls=["F:512925"], each=1, long=9.0, held=12.0, release=1.5, loud=0.9, swells=True),
    "trianglehigh": Is("I:6triangle.ff.stereo.aif", rolls=["I:6triangle.roll.ff.stereo.aif"], each=1, long=5.0, held=6.0, release=0.5, loud=0.5, stereo=True),
    # ---- tambourines: the head struck, the edge, a thumb along it, none at all
    # one tambourine of Iowa's three: in turn they were three instruments
    "tambourineedge": Is("I:tambourine1.fingerroll.ff.stereo.aif", each=1, long=0.35, loud=0.6),
    # (its roll was Iowa's tambourine, under VCSL's shakes: rolled now from its own shakes)
    "tambourineshake": Is(f"{VI}/Tambourine 1/Tamb1_Shake_*", long=0.6, loud=0.7),
    "tambourinethumb": Is("I:tambourine1.normal.ff.stereo.aif", rolls=["I:tambourine1.thumbroll.ff.stereo.aif"], each=1, long=0.7, held=2.3, loud=0.7),
    # five single recordings from Freesound, rolled from its own strokes (its roll was FreePats' tambourine, a fast
    # pattern of another instrument, until 2026-12-22)
    "tambourinebare": Is("F:352294 | F:352293 | F:352292 | F:352296 | F:352285", each=5, long=0.7, loud=0.7),
    # ---- more of wood, stone and seeds
    # (blocks 1-4's p strokes end 26-37 dB under their peak, cut while they still sound: left out)
    **{f"temple{n}": Is(*[f"{EW}/temple_blocks/Temple Block {n} {k}.*" for k in (("p",) if n == 5 else ()) + ("mp", "mf", "f")], each=1, long=0.7, loud=0.8) for n in (1, 2, 3, 4, 5)},
    # VSCO's four slit drums, 44.1 kHz/24 bit; until 2026-12-22 Ethan Winer's, out of a SoundFont at 32 kHz
    **{f"slit{n}": Is(*[f"{OP}/varWood/log_drum/slitdrum{k}_{v}_*" for v in ("p" if k == 3 else "ppp", "mp", "ff")], long=0.9, loud=0.85)
       for n, k in ((1, 0), (3, 1), (5, 2), (7, 3))},
    **{f"block{n}": Is(f"I:{size}wb.ff.stereo.aif", each=1, long=0.5, loud=0.75) for n, size in enumerate(("10", "8.5", "7", "6.5", "5.5"), 1)},
    **{f"stone{n}": Is(f"I:graniteblock{n}.ff.stereo.aif", each=1, long=0.5, loud=0.7) for n in (1, 2, 3, 4, 5)},
    "castanets": Is("P:samples/Castanets/*", each=8, long=0.35, loud=0.65),
    # soft, slow and fast are three ways of shaking it, not three strengths
    "eggshaker": Is("P:samples/EggShaker/slow_*", each=4, long=0.3, loud=0.6),
    "eggshakersoft": Is("P:samples/EggShaker/soft_*", each=4, long=0.3, loud=0.6),
    # (fast_02 rang twice as long as fast_04)
    "eggshakerfast": Is("P:samples/EggShaker/fast_0[134].*", each=3, long=0.3, loud=0.6),
    "shakersmall": Is("V:Idiophones/Struck Idiophones/Shaker, Small/Mid_ShakerDouble_Down_rr[12]*", rolls=["V:Idiophones/Struck Idiophones/Shaker, Small/Mid_Shaker_Roll_Fast_rr2*"],
                      each=4, long=0.35, held=2.0, loud=0.45),
    "shakersmallup": Is("V:Idiophones/Struck Idiophones/Shaker, Small/Mid_ShakerDouble_Up_rr[12]*", each=4, long=0.35, loud=0.45),
    "cabasahit": Is(f"{VI}/Cabasa/Cabasa1_Hit_*", each=3, long=0.4, loud=0.55),
    "rainstick": Is(rolls=["F:671913@4.2"], each=1, held=7.6, release=0.6, loud=0.5, swells=True),
    "windmachine": Is(rolls=["F:455592@6"], each=1, held=12.0, release=0.8, loud=0.7, thin=32000, swells=True),
    "windchimes": Is(f"{EW}/wind_chimes/Wind Chime 1.*", each=1, long=4.0, release=0.5, loud=0.55, stereo=True),
    "sleighlarge": Is(f"{EW}/sleigh_bells/SBO Hit mp.*", f"{EW}/sleigh_bells/SBO Hit f.*", rolls=[f"{EW}/sleigh_bells/SBO Shake fast.*"], each=1, long=1.2, held=2.0, loud=0.6),
    "slidewhistle": Is(f"{EW}/slide_whistle/Up fast.*", rolls=[f"{EW}/slide_whistle/Up slow.*"], each=1, long=1.0, held=1.5, loud=0.6, swells=True),
    # ---- the body
    # the left hand's snaps but rr2 and rr5 (8.3-9.5 dB from the others), the left foot's stamps but vl2 rr2 (6.6)
    "fingersnap": Is("B:Samples/body/snap_l_rr[1346].*", each=4, long=0.4, loud=0.7),
    "stomp": Is("B:Samples/body/stomp_l_vl1_rr[1-4].*", "B:Samples/body/stomp_l_vl2_rr[134].*", each=4, long=0.6, loud=0.95),
    "thigh": Is("B:Samples/body/bellyside_[lr]_vl1_*", "B:Samples/body/bellyside_[lr]_vl2_*", each=4, long=0.5, loud=0.8),
    "soloclap": Is(*[f"{VI}/Claps/SoloClap_vl{k}.*" for k in (1, 2, 3, 4)], each=1, long=0.5, loud=0.8),
    # ---- more mallets, and other ways of playing them
    # Iowa's 2012 set only: the pp layer was the 2008 set, another session, with its hiss 50 dB higher
    "crotales": Is("I:Crotale.ff.*.stereo.aif", each=1, long=5.0, release=0.8, loud=0.68, ring=4, pitch="named"),
    "crotalesbow": Is(rolls=[" | ".join(f"F:254346@{at}={pitch}" for at, pitch in zip(
        (0, 14.5, 32, 56, 77, 92.5, 108, 125.5, 143, 153, 166, 180, 190), range(84, 97)))], each=1, held=8.0, release=1.2, loud=0.5, ring=3, pitch="named"),
    "vibraphonebow": Is(rolls=["I:Vibraphone.bow.*.stereo.aif"], each=1, held=7.0, release=1.0, loud=0.6, ring=1, thin=32000, pitch="named"),
    "vibraphonehard": Is(f"{VI}/Vibraphone/Hard Mallets/Vibes_hard_*_v3_*", each=1, long=5.0, release=0.35, loud=0.8, ring=0.5, thin=32000, pitch="bar"),
    "vibraphoneshut": Is("I:Vibraphone.dampen.ff.*.stereo.aif", each=1, long=1.0, release=0.15, loud=0.8, pitch="named"),
    "marimbasoft": Is("I:Marimba.yarn.ff.*.stereo.aif",
                      rolls=["I:Marimba.roll.ff.*.stereo.aif"], held=3.0, each=1, long=2.4, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    "marimbahard": Is("I:Marimba.rubber.ff.*.stereo.aif", each=1, long=2.0, release=0.2, loud=0.9, ring=9, thin=32000, pitch="bar"),
    "marimbadead": Is("I:Marimba.deadstroke.ff.*.stereo.aif", each=1, long=0.7, release=0.1, loud=0.9, thin=32000, pitch="named"),   # a dead stroke has too little pitch to measure: two keys came out one
    "xylophonesoft": Is(f"{VI}/Xylophone/Soft Mallets/Xylo_Soft_*_ff_01_far.*", each=1, long=1.0, release=0.15, loud=0.9, ring=9, pitch="bar"),
    "xylophonemedium": Is(f"{VI}/Xylophone/Medium Mallets/Xylo_Medium_*_ff_01_far.*", each=1, long=1.0, release=0.15, loud=0.95, ring=9, pitch="bar"),
    # Iowa's bells, every note it recorded inside a glockenspiel's G5-C8 (its files go C5-E8, named as they sound,
    # measured 2026-12-21); until then only C, E, G and Bb, so most keys were a recording stretched 1-2 half tones
    "glockenspielbrass": Is("I:bells.brass.ff.G5.stereo.aif | I:bells.brass.ff.[AB]5.stereo.aif | I:bells.brass.ff.[AB]b5.stereo.aif | I:bells.brass.ff.*[67].stereo.aif | I:bells.brass.ff.C8.stereo.aif", each=1, long=3.5, release=0.6, loud=0.7, ring=2.5, pitch="bar"),
    # (A#3 left out: its hiss 49 dB under its peak, -64 dBFS; its neighbours lie 2 half tones off)
    "handchimes": Is(f"{VI}/Hand Chimes/sus_*_r01_main.*", leave=("sus_A#3_*",), each=1, long=5.0, release=0.5, loud=0.75, ring=0.5, thin=32000, pitch="bar"),
    "balafon": Is(f"{VI}/Balafon/Traditional Mallet/EthnicXylo_tradM_*_vl2_rr1_*", each=1, long=1.2, release=0.15, loud=0.85, ring=9, pitch="bar"),
    "steelpantenor": Is("T:flac/jsdb_*_3.*", each=1, long=2.0, release=0.25, loud=0.8, ring=0.5, thin=32000, pitch="named"),
    "kalimba": Is("V:Idiophones/Plucked Idiophones/Kalimba, Tanzania/MBira3_pluck_Main_*", each=1, long=1.8, release=0.25, loud=0.75, ring=2, pitch="named"),
    "glasses": Is(rolls=["V:Idiophones/Friction Idiophones/Wine Glasses/Sustains/Slow/*"], each=1, held=5.0, release=0.5, loud=0.55, pitch="note"),
    # ---- the others, for hearing a whole score
    "piano": Is(*[" | ".join(f"V:Chordophones/Zithers/Grand Piano, Steinway B/Sus/JHPiano_Sus_Close_{n}_vl{k}_rr1.*" for n in ("[CE][1-7]", "G#[1-7]")) for k in (2, 4)],
                each=1, long=4.5, release=0.15, loud=0.85, thin=32000, pitch="note"),
    # f: the one strength every note has (mf, mp and p took turns across the keys)
    "harp": Is("V:Chordophones/Composite Chordophones/Concert Harp/KSHarp_*_f?.*", each=1, long=3.5, release=0.4, loud=0.75, ring=2, thin=32000, pitch="note"),
    # IRCAM's (TinySOL): every half tone at pp, mf and ff, one studio (2026-12-22, NOTES.md "Brass").  Until then
    # VSCO's, recorded every three to seven half tones, the horn's and the tuba's layers at different notes.
    "trumpet": Is(rolls=[tinysol("Trumpet_C", "TpC", k) for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.1, loud=0.8, pitch="note"),
    "horn": Is(rolls=[tinysol("Horn", "Hn", k) for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.14, loud=0.8, pitch="note"),
    "trombone": Is(rolls=[tinysol("Trombone", "Tbn", k) for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.12, loud=0.8, pitch="note"),
    "tuba": Is(rolls=[tinysol("Bass_Tuba", "BTb", k) for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.14, loud=0.9, pitch="note"),
    # TinySOL's every note at pp, mf and ff, and good-sounds' tenor saxophone, two takes a note (2026-12-22, `tools/sound_winds.py`);
    # until then VSCO's flute, oboe, clarinet and bassoon, a recording every three to five half tones at one strength,
    # and VCSL's tenor saxophone (now `saxophonetenorsecond`)
    "flute": Is(rolls=[f"Ts:Flute/Flute_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "oboe": Is(rolls=[f"Ts:Oboe/Oboe_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "clarinet": Is(rolls=[f"Ts:Clarinet/Clarinet_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    "bassoon": Is(rolls=[f"Ts:Bassoon/Bassoon_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.75, thin=24000, pitch="named"),
    "saxophone": Is(rolls=["Gs:saxophonetenor/saxophonetenor_*_rr[12].wav"], each=2, held=2.6, release=0.1, loud=0.75, pitch="named"),
    "violins": Is(rolls=["O:Strings/Violin Section/susVib/*_v2.*"], held=3.5, release=0.25, loud=0.7, pitch="note"),
    "cellos": Is(rolls=["O:Strings/Cello Section/susvib/*_v3_1.*"], held=3.5, release=0.25, loud=0.75, thin=32000, pitch="note"),
    "contrabass": Is(rolls=["O:Strings/Solo Contrabass/SusNV/*_v3_rr1.*"], held=3.5, release=0.25, loud=0.8, thin=24000, pitch="note"),
    # ---- 2026-12-19: what the libraries above held and were not taken from
    "glockenspielhard": Is("I:bells.plastic.ff.G5.stereo.aif | I:bells.plastic.ff.[AB]5.stereo.aif | I:bells.plastic.ff.[AB]b5.stereo.aif | I:bells.plastic.ff.*[67].stereo.aif | I:bells.plastic.ff.C8.stereo.aif", each=1, long=3.5, release=0.6, loud=0.7, ring=2.5, pitch="bar"),
    "marimbamedium": Is("I:Marimba.cord.ff.*.stereo.aif", each=1, long=2.2, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    "windgongbow": Is(rolls=["I:20windgong.bow.stereo.aif"], each=1, held=10.0, release=1.5, loud=0.36, stereo=True, swells=True),
    "brakebow": Is(rolls=[f"{VI}/Brake Drum/BrakeDrum1_Bowed_rr?_*"], each=2, held=5.0, release=0.8, loud=0.45, swells=True),
    "brakesoft": Is(*[f"{VI}/Brake Drum/BrakeDrum1_YarnM_v{k}_*" for k in (1, 2, 3)], each=1, long=1.8, release=0.3, loud=0.8),
    "cowbellshut": Is(*[f"{VI}/Cowbells/Cowbell1_Muted_v{k}_*" for k in (2, 3)], each=2, long=0.4, loud=0.7),
    "kitbuzz": kit("snare", "buzz", [f"vl{k}" for k in (2, 5, 8, 11)], "snaremic", long=0.9, each=1, loud=0.9),
    "bassrub": Is(rolls=[f"{VM}/Bass Drum 2/bassdrum_rub{k}.*" for k in (2, 7, 12)], each=1, held=4.0, release=0.5, loud=0.8, thin=24000, swells=True),
    # Two registrations of one organ, each a sound: as layers of one, how hard a
    # key was pressed changed the stop (an organ has no touch, the owner, 0.8.0).
    "organ": Is(rolls=["V:Aerophones/Edge-blown Aerophones/Pipe Organ/Loud/Rode_Man3Open_*"], each=1, held=3.5, release=0.3, loud=0.65, pitch="note"),
    "organquiet": Is(rolls=["V:Aerophones/Edge-blown Aerophones/Pipe Organ/Quiet/NT5_Man3Quiet_*_rr1.*"], each=1, held=3.5, release=0.3, loud=0.65, pitch="note"),
    "harpsichord": Is("V:Chordophones/Zithers/Harpsichord, French/Sustains/Harpsi2_Normal_*_rr1_Main.*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, thin=32000, pitch="note"),
    "violas": Is(rolls=[f"O:Strings/Viola Section/susvib/*_v{k}_1.*" for k in (1, 2)], held=3.5, release=0.25, loud=0.7, pitch="note"),
    "violinspizz": Is(*[f"O:Strings/Violin Section/Pizz/*_v{k}_rr1.*" for k in (1, 2)], each=1, long=1.2, release=0.15, loud=0.8, pitch="note"),
    "violaspizz": Is(*[f"O:Strings/Viola Section/pizz/*_v{k}_rr1.*" for k in (1, 2)], each=1, long=1.2, release=0.15, loud=0.8, pitch="note"),
    "cellospizz": Is(*[f"O:Strings/Cello Section/pizzT/*_v{k}_RR1.*" for k in (1, 2)], each=1, long=1.6, release=0.15, loud=0.85, thin=32000, pitch="note"),
    "contrabasspizz": Is(*[f"O:Strings/Solo Contrabass/Pizz/*_v{k}_rr1.*" for k in (1, 3)], each=1, long=1.8, release=0.15, loud=0.9, thin=24000, pitch="note"),
    "violinstrem": Is(rolls=[f"O:Strings/Violin Section/Trem/*_v{k}.*" for k in (1, 2)], held=3.0, release=0.2, loud=0.7, pitch="note"),
    "violastrem": Is(rolls=[f"O:Strings/Viola Section/trem/*_v{k}_*" for k in (1, 2)], held=3.0, release=0.2, loud=0.7, pitch="note"),
    # (trem_D2_v2_1 is clipped: four runs at full scale)
    "cellostrem": Is(rolls=[f"O:Strings/Cello Section/trem/*_v{k}_1.*" for k in (1, 2)], leave=("trem_D2_v2_1.*",), held=3.0, release=0.2, loud=0.75, thin=32000, pitch="note"),
    "contrabasstrem": Is(rolls=[f"O:Strings/Solo Contrabass/Trem/*_v{k}_rr1.*" for k in (1, 2)], held=3.0, release=0.2, loud=0.8, thin=24000, pitch="note"),
    "trumpetmute": Is(rolls=[f"O:Brass/Trumpet/straightM-sus/*_v{k}_rr1.*" for k in (1, 3)], held=2.6, release=0.1, loud=0.75, pitch="note"),
    "hornmute": Is(rolls=[f"O:Brass/F Horn/mute/*_v{k}_1.*" for k in (1, 2)], held=2.6, release=0.14, loud=0.75, thin=24000, pitch="note"),
    # good-sounds' piccolo (MTG, 2016), MTG's own originals on Freesound (CC BY 3.0 each): every note D5-A7, three takes
    # (two at G#7, one at A7), one player, session and microphone; played at the pitch measured in each (`TUNED`).  It
    # replaced VSCO's five notes (a recording every five to seven half tones; 2026-12-23, NOTES.md "Freesound originals, the second day")
    "piccolo": Is(rolls=["Fo:goodsounds-piccolo_*"], each=3, held=2.6, release=0.1, loud=0.6, pitch="note", octaves=0),
    # Iowa's bass clarinet at pp, mf and ff from its first runs (its 2012 files are the ff takes alone)
    "clarinetbass": Is(rolls=[f"Iw:BassClarinet/BassClarinet_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.12, loud=0.75, thin=24000, pitch="named"),
    # Iowa's classical guitar (2026-12-22), cut out of its runs, pp, mf and ff, a note on one string (`IowaRuns`);
    # until then FreePats' Spanish guitar, 16-bit mono, filtered because "recording conditions were far from ideal"
    "guitar": Is(*[f"IR:Guitar.{k}.*" for k in ("pp", "mf", "ff")], each=1, long=4.0, release=0.2, loud=0.75, ring=1.5, pitch="note"),
    "accordion": Is(rolls=["A:Button Accordion HN *"], each=1, held=3.0, release=0.12, loud=0.65, pitch="note"),
    # every note Bear Sax recorded (until 2026-12-22 one in three or four, stretched between)
    "saxophonebaritone": Is(rolls=[f"X:Samples/*_looped_{k}.wav" for k in ("p", "f")], each=1, held=2.6, release=0.12, loud=0.75, thin=24000, pitch="note"),
    "cellosolo": Is(rolls=[f"L:Samples/sus/*_{k}_d.wav" for k in ("p", "f")], each=1, held=3.5, release=0.25, loud=0.75, thin=32000, pitch="note"),
    "chinastick": Is(*[f"I:19chinese.stick.normal.{k}.aif" for k in ("pp", "mf", "ff")], each=1, long=3.0, release=0.3, loud=0.75),
    # its full stop, every note: the 8' stop's files stop short at 11-19 kHz (all 7 used)
    "organrenaissance": Is(rolls=["V:Aerophones/Edge-blown Aerophones/Renaissance Organ/Full/*_rr1.*"], each=1, held=3.5, release=0.3, loud=0.6, pitch="note"),
    "glockenspielglissup": Is("O:Miscellania Raw/Misc 2/glock_glisses/glock_fx_up_chromatic_fast_*", each=3, long=4.0, release=0.5, loud=0.7),
    # one glissando down: its three lay 6.5-8.6 dB apart
    "glockenspielglissdown": Is("O:Miscellania Raw/Misc 2/glock_glisses/glock_fx_down_chromatic_fast_01.*", each=1, long=4.0, release=0.5, loud=0.7),
    # Neil Bickford's A Sampled Celesta itself (CC0, 2026-12-22): every key in stereo, each note as long as it
    # rings.  Until then Digital Defiance's copy of it: whole tones, the two sides added, every note cut at 2.2 s
    "celesta": Is("Cs:*.wav", each=1, long=6.0, release=0.3, loud=0.7, ring=1.5, pitch="note"),
    "timpanisuperball": Is(rolls=["F:24798"], each=1, held=5.0, release=0.6, loud=0.6, thin=24000, swells=True),
    # ---- the second sets: Iowa's notes that were put between the sounds above (only ff was recorded)
    "xylophonesecond": Is("IO:xylophone.rosewood.ff.*",
                          rolls=["I:Xylophone.rosewood.roll.ff.*.stereo.aif"],   # in stereo: the pair summed lost 0.1-4.6 dB, key to key
                          each=1, long=1.0, held=3.0, release=0.15, loud=0.95, ring=9, pitch="bar"),
    "hornsecond": Is(rolls=["I:Horn.ff.*.stereo.aif"], each=1, held=2.6, release=0.14, loud=0.8, thin=24000, pitch="note"),
    # the same takes, at pp and mf as well: cut out of Iowa's older files (`IowaScales`)
    "trombonesecond": Is(rolls=[f"IS:TenorTrombone.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.12, loud=0.8, pitch="note"),
    # Iowa's bassoon at pp, mf and ff from its first runs (2026-12-22; its 2012 files are the ff takes alone)
    "bassoonsecond": Is(rolls=[f"Iw:Bassoon/Bassoon_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.75, thin=24000, pitch="named"),
    # TinySOL's alto saxophone, every note at pp, mf and ff (2026-12-22; Weresax's is `saxophonealtosecond`)
    "saxophonealto": Is(rolls=[f"Ts:AltoSax/AltoSax_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    # ---- keyboards (2026-12-22, NOTES.md "Keyboards"): one piano, one stop, one pedal state to a sound.
    # In stereo, as recorded (a spaced pair was one microphone until the merge of 2026-12-22, `two_sides`).
    # The player has no release samples and no string resonance: the libraries' are left out.
    # Salamander's 16 layers measured 20 dB apart (K-weighted, A1, C4, A6); these six lie 3.7-4.4 dB apart.
    "pianogrand": Is(*[f"Salamander:Samples/*v{k}.flac" for k in (1, 2, 4, 8, 12, 16)], each=1, long=5.0, release=0.15, loud=0.85, pitch="note"),
    "pianobright": Is(*[f"Headroom:Samples/HEADROOM PIANO LEVEL{k} CLOSE *.flac" for k in (1, 2, 3, 4, 5)], each=1, long=5.0, release=0.15, loud=0.85, pitch="note"),
    # white keys only: no key is more than a half tone from a recording (B3 of the soft layer: two)
    "pianosoft": Is(*[f"Osiris:UC/A/Piano_UC_MicA_*_vl{k}.flac" for k in (1, 2)], each=1, long=5.0, release=0.2, loud=0.85, pitch="note"),
    "pianoupright": Is(*[f"V:Chordophones/Zithers/Upright Piano, Knight/Sustains/Player_vl{k}_rr1_*" for k in (1, 2)], each=1, long=4.5, release=0.15, loud=0.85, pitch="note"),
    "pianouprighthome": Is(*[f"UprightKW:samples/*v{k}.flac" for k in ("L", "H")], each=1, long=4.5, release=0.15, loud=0.85, pitch="note"),
    "pianohonkytonk": Is("PianoFB:samples/[A-G]*.flac", each=1, long=4.5, release=0.15, loud=0.85, pitch="note"),
    # layers 5, 4 and 2 are the soft, middle and loud ones every key has (1 and 3 stop at E5)
    "pianorhodes": Is(*[f"jRhodes:jRhodes3d-mono/A_*_{k}.flac" for k in (5, 4, 2)], each=1, long=5.0, release=0.2, loud=0.85, pitch="note"),
    "pianopianet": Is(*[f"EPianos:Pianet T/Samples/*_{k}.flac" for k in ("P", "FF")], each=1, long=4.0, release=0.12, loud=0.85, pitch="note"),
    # harpsichords: every stop and manual its own sound, one level (no touch)
    "harpsichordflemish": Is("V:Chordophones/Zithers/Harpsichord, Flemish/Sustains/Low/HarpsiRH_Low_Far_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    "harpsichordflemishhigh": Is("V:Chordophones/Zithers/Harpsichord, Flemish/Sustains/High/HarpsiRH_High_Far_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    "harpsichordenglish": Is("V:Chordophones/Zithers/Harpsichord, English/Sustains/Normal/ZuckermannKitHarpsi_Normal_Sus_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    "harpsichordlute": Is("V:Chordophones/Zithers/Harpsichord, English/Sustains/Lute/ZuckermannKitHarpsi_Lute_Sus_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    "harpsichordchromatic": Is("V:Chordophones/Zithers/Harpsichord, Unk/Sustains/Harpsi4_Sus_Main_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    "harpsichorditalian": Is("V:Chordophones/Zithers/Harpsichord, Italian/Sustains/stop1/Harpsichord_stop1_*", each=1, long=3.0, release=0.15, loud=0.75, ring=1, pitch="note"),
    # the Renaissance organ's 4' registration, every note recorded (whole tones); its full one is `organrenaissance`
    # since its 8' fell under the floor (walls at 11-19 kHz, sound-takes)
    # a 4' stop sounds an octave over the key, as on the organ: measured 24 half tones over its names, 12 over the 8''s
    "organrenaissance4": Is(rolls=["V:Aerophones/Edge-blown Aerophones/Renaissance Organ/4'/RenOrgan_4foot_Room_*_rr1.*"], each=1, held=3.5, release=0.3, loud=0.6, pitch="note", octaves=12),
    # IRCAM's concert accordion, mf, its first recording of each note: its others lie 2.9-8.2 dB of colour from it, not takes
    "accordionconcert": Is(rolls=["TinySOL:Keyboards/Accordion/ordinario/Acc-ord-*-mf-N-*.wav"], each=1, held=3.0, release=0.12, loud=0.65, pitch="note"),
    # ---- 2026-12-22: solo strings and guitars.  One way of playing, pickup, mute or string to a sound; the up and
    # down bows of one stroke and a library's numbered takes are takes of one note, chosen at random.
    # Iowa's solo violin and viola, cut out of its runs (`IowaRuns`): pp, mf and ff, each note on one string
    "violinsolo": Is(rolls=[f"IR:Violin.arco.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.5, release=0.25, loud=0.7, pitch="note"),
    "violinsolopizz": Is(*[f"IR:Violin.pizz.{k}.*" for k in ("pp", "mf", "ff")], each=1, long=1.5, release=0.15, loud=0.8, pitch="note"),
    "violasolo": Is(rolls=[f"IR:Viola.arco.*.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.5, release=0.25, loud=0.7, pitch="note"),
    # ff only: its pp and mf pizzicato lie so near the room (70 to 75 dB under full scale) that 6 and 17 notes of 46
    # could be told from it and measured
    "violasolopizz": Is("IR:Viola.pizz.*.ff.*", each=1, long=1.5, release=0.15, loud=0.8, pitch="note"),
    # VSCO's solo violin (16 bit): what Iowa did not record, and its pizzicato with two takes a note
    "violinsolotrem": Is(rolls=[f"O:Strings/Solo Violin/Trem/LLVln_trem_*_v{k}_rr1.*" for k in (1, 2)], held=3.0, release=0.2, loud=0.7, pitch="note"),
    "violinsolospiccato": Is(*[f"O:Strings/Solo Violin/spic/LLVln_spic_*_v{k}_rr[12].*" for k in (1, 2)], each=2, long=0.8, release=0.1, loud=0.8, pitch="note"),
    "violinsolopizzsecond": Is(*[f"O:Strings/Solo Violin/Pizz/LLVln_Pizz_*_{k}_RR[12].*" for k in ("p", "f")], each=2, long=1.5, release=0.15, loud=0.8, pitch="note"),
    # the cello of `cellosolo`, played short and plucked
    # (its p and mp name the takes of some notes "_p1" and the rest "_p_1")
    "cellosolostaccato": Is(*[f"L:Samples/staccato/*_{k}_[1-4].wav" + (f" | L:Samples/staccato/*_{k}[1-4].wav" if k in ("p", "mp") else "") for k in ("p", "mp", "mf", "f")],
                            each=4, long=1.0, release=0.1, loud=0.8, pitch="note",
                            leave=("Eb1_mp_2.wav",)),    # 6.4 to 6.8 dB of colour from both its neighbours: not a take
    "cellosolopizz": Is("L:Samples/pizzcato/*_[1-4].wav", each=4, long=2.0, release=0.15, loud=0.85, pitch="note"),
    # one double bass, bowed (five strengths, up and down bow) and plucked (four strengths, four takes)
    "contrabasssolo": Is(rolls=[f"Mb:Samples/arco/*_vl{k}_*.wav" for k in (1, 2, 3, 4, 5)], each=2, held=3.5, release=0.25, loud=0.8, pitch="note"),
    "contrabasssolopizz": Is(*[f"Mb:Samples/pizz/*_vl{k}_rr[1-4].wav" for k in (1, 2, 3, 4)], each=4, long=2.5, release=0.15, loud=0.9, pitch="note"),
    # the same bass, played quietly: with a finger, plucked, and damped by the hand.  Named an octave over
    # where it sounds ("e2" is E1 at 41 Hz; e2, f2 and a2 measured 28.1, 29.0, 33.1), and so quiet that the
    # room's rumble under 35 Hz outweighs the higher notes (`LOW_CUT`), so the vote of its files is no witness
    **{f"contrabass{way}": Is(f"Sb:Samples/{way}/sneakybass_*_{way}_rr[1-4].wav", each=4, long=2.5 if way != "mute" else 0.8, release=0.15, loud=0.9, pitch="note",
                              octaves=-12) for way in ("finger", "pluck", "mute")},
    # a Fender through an amplifier, clean: picked and picked softly; four takes a note
    "guitarelectric": Is(*[f"Eg:samples/bridge/[A-G]*_s?_{k}0[1-4].flac" for k in ("soft_", "")], each=4, long=4.0, release=0.2, loud=0.75, ring=1.5, pitch="note",
                         leave=("G#5_s6_02.flac",)),      # 8.0 and 8.3 dB of colour from its takes either side
    # an archtop, from a microphone and from its pickup: two sounds
    "guitararchtop": Is(*[f"Sg:Samples/acoustic/*_vl{k}_rr[1-4]_1.wav" for k in (1, 2, 3, 4)], each=4, long=4.0, release=0.2, loud=0.75, ring=1.5, pitch="note",
                        leave=("eb5_vl2_rr1_1.wav",)),     # 6.1 to 7.2 dB of colour from two of its three takes
    "guitararchtoppickup": Is(*[f"Sg:Samples/electric/*_vl{k}_rr[1-4]_2.wav" for k in (1, 2, 3, 4)], each=4, long=4.0, release=0.2, loud=0.75, ring=1.5, pitch="note"),
    "guitarbass": Is(*[f"Gb:sustain/*_{k}_rr[1-4].wav" for k in ("pp", "p", "f", "ff")], each=4, long=3.5, release=0.15, loud=0.9, pitch="note"),
    # one take a note: its numbered takes lie 6 to 9 dB apart in colour (another string, or another place on it)
    "guitarbanjo": Is("Bj:Common/Banjo_Common - *.wav", each=1, long=3.0, release=0.2, loud=0.75, ring=1.0, pitch="note"),
    "ukulele": Is("Uk:samples/[A-G]*.flac", each=1, long=3.0, release=0.2, loud=0.75, ring=1.0, pitch="note"),
    # ---- brass (2026-12-22, NOTES.md "Brass").  One instrument, one way of playing and one room to a sound.
    # Iowa's, cut out of its older files at pp, mf and ff (`IowaScales`): an anechoic room, 16-bit mono
    "trumpetsecond": Is(rolls=[f"IS:Trumpet.novib.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.1, loud=0.8, pitch="note"),
    "trumpetvibrato": Is(rolls=[f"IS:Trumpet.vib.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.1, loud=0.8, pitch="note"),
    "trombonebass": Is(rolls=[f"IS:BassTrombone.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.12, loud=0.85, pitch="note"),
    "tubasecond": Is(rolls=[f"IS:Tuba.{k}.*" for k in ("pp", "mf", "ff")], each=1, held=3.0, release=0.14, loud=0.9, pitch="note"),
    # VSCO's harmon mute (named an octave low, as all its brass), and its old trombone: five strengths of which three,
    # each at the 15 notes all five have, its takes chosen at random; its falls and its buzz, each a sound
    "trumpetharmon": Is(rolls=[f"O:Brass/Trumpet/harmonM-sus/*_v{k}_rr1.*" for k in (1, 3)], held=2.6, release=0.1, loud=0.75, pitch="note"),
    "tromboneold": Is(rolls=[f"O:Brass/OldTrombone/Sustain/Trombone_Sustain_[A-F]*_v{k}_* | O:Brass/OldTrombone/Sustain/Trombone_Sustain_G[12]_v{k}_*" for k in (1, 3, 5)],
                      each=3, held=3.0, release=0.12, loud=0.8, pitch="note"),
    "trombonefall": Is("O:Brass/OldTrombone/Fall/*", each=3, long=3.0, release=0.2, loud=0.8, pitch="named", up=12),
    "trombonebuzz": Is(rolls=["O:Brass/OldTrombone/Buzz/*_v2_*"], each=1, held=3.0, release=0.12, loud=0.8, pitch="note", octaves=12),
    # Karoryfer's War Tuba: a street tuba's held notes, one microphone (`cnd`); named an octave low
    # good-sounds' trumpet (MTG, Barcelona): p, mf and f, 48 kHz 24-bit, a studio
    "trumpetthird": Is(rolls=[f"Fo:goodsounds-trumpet_{k}_*" for k in ("p", "mf", "f")], each=1, held=3.0, release=0.1, loud=0.8, pitch="note"),
    "tubastreet": Is(rolls=["Wt:Samples/*_sus_cnd.wav"], each=1, held=3.0, release=0.14, loud=0.9, pitch="note"),
    # ---- 2026-12-22: more winds (`tools/sound_winds.py`).  Every note a source recorded, each cut out and put exactly in
    # tune; one source, player and microphone to a sound, and a note's takes all of one session, chosen at random.
    # Iowa's runs (anechoic, pp, mf and ff): what only Iowa has, and a second set of the others
    "flutealto": Is(rolls=[f"Iw:AltoFlute/AltoFlute_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "flutebass": Is(rolls=[f"Iw:BassFlute/BassFlute_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    "clarineteb": Is(rolls=[f"Iw:EbClarinet/EbClarinet_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "saxophonesoprano": Is(rolls=[f"Iw:SopSaxNoVib/SopSaxNoVib_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    "saxophonesopranovib": Is(rolls=[f"Iw:SopSaxVib/SopSaxVib_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    "flutesecond": Is(rolls=[f"Iw:Flute/Flute_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "oboesecond": Is(rolls=[f"Iw:Oboe/Oboe_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.65, pitch="named"),
    "clarinetsecond": Is(rolls=[f"Iw:Clarinet/Clarinet_*_{k}.wav" for k in ("pp", "mf", "ff")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    # good-sounds (a studio at UPF, a Neumann close by): one strength, two or three takes of every note.  Its soprano
    # saxophone and oboe (and piccolo) are MTG's originals on Freesound (CC BY 3.0 each; Zenodo 4588740's page text says
    # NC), played at the pitch measured in each (`TUNED`).  Their names are their notes (`tools/sound_winds.py` measured
    # each file), and the octave is pinned: the vote put a piccolo's C7, F#6 and G#6 and an oboe's E5 an octave off
    "saxophonesopranosecond": Is(rolls=["Fo:goodsounds-saxophonesoprano_*"], each=2, held=2.6, release=0.1, loud=0.7, pitch="note", octaves=0),
    "oboethird": Is(rolls=["Fo:goodsounds-oboe_*"], each=2, held=2.6, release=0.1, loud=0.65, pitch="note", octaves=0),
    "saxophonealtothird": Is(rolls=["Gs:saxophonealto/saxophonealto_*_rr[123].wav"], each=3, held=2.6, release=0.1, loud=0.7, pitch="named"),
    "clarinetthird": Is(rolls=[f"Gs:clarinet/clarinet_*_{k}_rr1.wav" for k in ("p", "mf", "f")], each=1, held=2.6, release=0.1, loud=0.7, pitch="named"),
    # Weresax (an alto, its condenser microphone; the other is never put between), every note, its two takes; and
    # VCSL's tenor, the main tenor until good-sounds'
    "saxophonealtosecond": Is(rolls=[f"W:Samples/alto/*_{k}_rr[12]_cnd.wav" for k in ("p", "f")], each=2, held=2.6, release=0.1, loud=0.7, pitch="note"),
    "saxophonetenorsecond": Is(rolls=[f"V:Aerophones/Reed Aerophones/Tenor Saxophone/Non-Vibrato/BrettTenor_NV_Main_*_vl{k}_rr1.*" for k in (2, 3)], each=1, held=2.6, release=0.1, loud=0.75, pitch="note"),
    # VCSL's baroque recorders, held without vibrato, a recording every whole tone
    **{f"recorder{size}": Is(rolls=[f"V:Aerophones/Edge-blown Aerophones/Baroque {name} Recorder/Sustain/*"], each=1, held=2.6, release=0.1, loud=0.6, pitch="note")
       for size, name in (("soprano", "Soprano"), ("", "Alto"), ("tenor", "Tenor"), ("bass", "Bass"))},
    # ---- 2026-12-22, mallets and percussion: real recordings in full quality (`NOTES.md`, "Mallets and percussion, 2026-12-22")
    # Dunleavy Double Seconds (bitKlavier): E3-C#6, every note, at seven strengths of one mallet and session (the
    # Neumann pair); the softest left out, its colour 6.8 dB from the next at one key and its hiss 75 dB under it
    "steelpan": Is(*[f"DS:DunleavyDoubleSeconds_Neumann/*v{k}.wav" for k in range(2, 8)], each=1, long=2.5, release=0.25, loud=0.8, ring=0.5, pitch="bar",
                    ),   # in stereo: the pair summed lost up to 13 dB at some keys and 0.3 at others (2026-12-22)
    # another suspended cymbal, with soft mallets and with sticks
    "suspended2": Is(*[f"{VI}/Suspended Cymbal 2/susCymb2_hit_{k}1.*" for k in ("pp", "mp", "mf", "f", "fff")],
                     rolls=[f"{VI}/Suspended Cymbal 2/susCymb2_roll_{k}1_nloop.*" for k in ("pp", "f", "fff")], each=1, long=6.0, held=6.0, release=0.9, loud=0.85, stereo=True),
    "cymbal2stick": Is(*[f"{VI}/Suspended Cymbal 2/susCymb2_hit_stick_{k}1.*" for k in ("pp", "mp", "mf")], each=1, long=4.5, release=0.5, loud=0.75, stereo=True),
    # crash cymbals: VCSL's second pair, and Iowa's five orchestral pairs (15" Band-Turka, 17" medium heavy, 18" French, German, Viennese)
    "clash2": Is(*[f"{VI}/Clash Cymbals 2/cymbal_crash2_{k}?.*" for k in ("mp", "f", "fff")], long=4.5, release=0.25, loud=0.95, stereo=True),
    **{f"clash{name}": Is(*[f"I:{size}orchcrash.{kind}.{k}.aif" for k in ("pp", "mf", "ff")], each=1, long=5.0, release=0.25, loud=0.95, stereo=True)
       for name, size, kind in (("turkish", 15, "bandaturka"), ("mediumheavy", 17, "medheavy"), ("french", 18, "french"), ("german", 18, "germanic"), ("viennese", 18, "viennese"))},
    # triangles of other sizes
    "triangle3": Is(f"{VI}/Triangles/Triangle3_Hit_v1_*", f"{VI}/Triangles/Triangle3_Hit_v2_*", rolls=[f"{VI}/Triangles/Triangle3_Roll_v2_*"], long=4.0, held=4.0, release=0.5, loud=0.6),
    "triangle6": Is(f"{VI}/Triangles/Triangle6_Hit_v1_*", f"{VI}/Triangles/Triangle6_Hit_v2_*", rolls=[f"{VI}/Triangles/Triangle6_Roll_v2_*"], long=4.0, held=4.0, release=0.5, loud=0.6),
    "triangle8": Is(*[f"I:8triangle.{k}.aif" for k in ("pp", "mf", "ff")], rolls=[f"I:8triangle.roll.{k}.aif" for k in ("mf", "ff")], each=1, long=5.0, held=6.0, release=0.5, loud=0.55),
    "tambourine2": Is(f"{VI}/Tambourine 2/Tamb2_Hit_v1_*", f"{VI}/Tambourine 2/Tamb2_Hit_v2_*", rolls=[f"{VI}/Tambourine 2/Tamb2_Roll_v{k}_*" for k in (1, 2, 3)], long=0.8, held=2.5, loud=0.75),
    # another concert bass drum, open and damped, and another concert snare, with snares and without
    "bass2": Is(*[f"{VM}/Bass Drum 3 - Legacy/bdrum_{k}_rr*" for k in ("ppp", "pp", "mp", "f", "ff", "fff")], rolls=[f"{VM}/Bass Drum 3 - Legacy/bdrum_roll_long1.*"],
                long=3.2, held=4.0, release=0.5, loud=1.15),
    "bass2shut": Is(*[f"{VM}/Bass Drum 3 - Legacy/bdrum_muted_{k}_rr*" for k in ("ppp", "pp", "mp", "mf", "ff", "fff")], long=0.7, release=0.08, loud=1.1),
    "snare2": Is(*[f"{VM}/Legacy Snares/drum1/snare1_{k}_rr*" for k in ("ppp", "pp", "p", "mp", "f", "ff", "fff")], long=1.0, release=0.06),
    "snare2off": Is(*[f"{VM}/Legacy Snares/drum1/snare1_nosnare_{k}_rr*" for k in ("ppp", "pp", "mp", "mf", "f", "ff", "fff")], long=1.0, release=0.1),
    # VSCO's log drum: four tongues, three strengths, three or four takes of each
    **{f"logdrum{n + 1}": Is(*[f"{OP}/varWood/log_drum/slitdrum{n}_{k}_?.*" for k in ("p*", "mp", "ff")], each=4, long=1.2, loud=0.85) for n in range(4)},
    "trombonesecond": Is(rolls=["I:TenorTrombone.ff.*.stereo.aif"], each=1, held=2.6, release=0.12, loud=0.8, thin=32000, pitch="note"),
    "bassoonsecond": Is(rolls=["I:Bassoon.ff.*.stereo.aif"], each=1, held=2.6, release=0.1, loud=0.75, thin=24000, pitch="note"),
    "saxophonealto": Is(rolls=[f"W:Samples/alto/[ceg][2-4]_{k}_rr1_cnd.wav | W:Samples/alto/bb[2-3]_{k}_rr1_cnd.wav" for k in ("p", "f")], each=1, held=2.6, release=0.1, loud=0.7, pitch="note"),
    # ---- 2026-12-22: Freesound originals (`Freesound`, credited in `TERMS`); NOTES.md, "Freesound originals"
    # quartertone's snares are each file normalised to its peak, so strengths cannot be heard apart by
    # loudness: six of the sixteen, evenly by their numbers (v01 the softest, as the uploader numbers them)
    **{f"snaredeep{way}": Is(*[f"F:8843/SD14x08Tama-MHP,{state}-{stroke}-v{k:02}.wav" for k in (1, 4, 7, 10, 13, 16)], long=long, release=0.06, loud=loud)
       for way, state, stroke, long, loud in (("", "TSn", "HdC", 1.0, 1.0), ("edge", "TSn", "HdE", 1.0, 1.0), ("rimshot", "TSn", "RS", 1.0, 1.0),
                                              ("rim", "TSn", "Rm", 0.6, 0.8), ("cross", "TSn", "CS", 0.6, 0.8), ("off", "0Sn", "HdC", 1.0, 1.0),
                                              ("loose", "LSn", "HdC", 1.0, 1.0))},
    "snaredeeplow": Is(*[f"F:8866/SD14x08Tama-LP,TSn-HdC-v{k:02}.wav" for k in (1, 4, 7, 10, 13, 16)], long=1.0, release=0.06, loud=1.0),
    **{f"snarepiccolo{way}": Is(*[f"F:9034/SD13x03-Pearl-HP,{state}-{stroke}-v{k:02}.wav" for k in (1, 4, 7, 10, 13, 16)], long=1.0, release=0.06, loud=loud)
       for way, state, stroke, loud in (("", "TSn", "HdC", 1.0), ("rimshot", "TSn", "RS", 1.0))},
    # a Ludwig 40" by pjcohen: eight of its 42 levels, about 4 dB apart as measured (Vel07 and 08, 33 and 35
    # are one stroke at two gains); VCSL's `bass` stays the bass drum, with its takes and its rolls
    "bassconcert": Is(*[f"F:23109/Symphonic_Concert_Bass_Drum_Vel{k:02}.wav" for k in (1, 2, 3, 7, 11, 20, 26, 30)], long=3.2, release=0.5, loud=1.15),
    # pjcohen's 28" tam-tam: its fifteen levels are four strengths as measured (01-03 are one stroke at three gains)
    "tamtam28": Is(*[" | ".join(f"F:23301/Orchestral_Concert_TamTam_Gong_{k:02}.wav" for k in ks) for ks in ((1, 4, 5, 6, 7), (8, 9, 10), (11, 12, 13), (14, 15))],
                   each=5, long=9.0, release=1.2, loud=1.0, stereo=True),
    # pjcohen's marching hand cymbals: one recording of each loudness (many of its 25 are one crash at several gains)
    "clashmarching": Is(*[f"F:27665/Marching_Hand_Cymbal_Pair_Volume_{k:02}.wav" for k in (1, 3, 5, 8, 12, 16, 20, 24)], each=1, long=4.5, release=0.25, loud=0.95, stereo=True),
    # radwoc's 13 bells, measured C6-C7 (named c1-c2)
    "handbells": Is(" | ".join(f"F:20825/chromatic handbells 12 tones {n}{1 + k // 12}.wav@0={84 + k}" for k, n in enumerate("c c# d d# e f f# g g# a a# b c".split())),
                    each=1, long=5.0, release=0.5, loud=0.75, ring=0.5, pitch="bar"),
    # kilo one nine's toy glockenspiel, its 25 files measured G5-G7, a half tone apart
    "glockenspieltoy": Is(" | ".join(f"F:18254/TOY_GLOCK-{n:02}.wav@0={78 + n}" for n in range(1, 26)), each=1, long=3.5, release=0.6, loud=0.7, ring=2.5, pitch="bar"),
    "chimessoftstroke": Is(" | ".join(f"F:12231/chimes_{n}{3 + k // 12}_p*_1.wav@0={48 + k}" for k, n in enumerate("c c# d d# e f f# g g# a a# b c c# d d# e f".split()) if k),
                           each=1, long=6.0, release=0.9, loud=0.8, ring=1.5, pitch="chime", octaves=24),   # its C3 is near silence (-68 dB)
    "cabasaback": Is(*[f"K:Dim Cabasa Samples/bw_rr[1-5]_{k:02}.flac" for k in (2, 23)], each=5, long=0.4, loud=0.55),
}

# Written and named, waiting for their files (Freesound's 500 downloads a day ran out on 2026-12-22; 14 files).
# To finish: move these into SOUNDS, build them with --only, run sound_alternation --only ... --write, the tests,
# and check whether each udu pair is two strokes or one stroke at two gains (pjcohen's often correlate > 0.98).
PENDING = {
    # pjcohen's udu: its four strokes (low, high, bent, on the shell), two takes of each, each a sound
    **{f"udu{way}": Is(f"F:23375/Udu{file}[12].wav", each=2, long=long, release=0.1, loud=0.85)
       for way, file, long in (("low", "Low", 2.0), ("high", "High", 0.6), ("bend", "Bend", 0.8), ("shell", "Shell", 0.7))},
    # quartertone's Pearl 13x3 piccolo snare, snares off
    "snarepiccolooff": Is(*[f"F:9034/SD13x03-Pearl-HP,0Sn-HdC-v{k:02}.wav" for k in (1, 4, 7, 10, 13, 16)], long=1.0, release=0.06, loud=1.0),
}

# Hz under which a sound's recordings are cut away before anything is measured: rumble under the lowest
# note.  Sneakybass's quiet strokes have more power under 35 Hz than over it (finger C4: all but 0.3 dB of
# it, pluck C4 12 dB under it; Meatbass and Growlybass 33 to 35 dB under), and its lowest note is E1, 41 Hz.
LOW_CUT = {"contrabassfinger": 35, "contrabasspluck": 35, "contrabassmute": 35}


def low_cut(clip: np.ndarray, hz_: float) -> np.ndarray:
    """`clip` with what lies under `hz_` taken away (to nothing at 0.85 of it, a raised cosine between)."""
    f = np.fft.rfftfreq(len(clip), 1 / RATE)
    gain = np.clip((f - 0.85 * hz_) / (0.15 * hz_), 0, 1)
    gain = 0.5 - 0.5 * np.cos(np.pi * gain)
    return np.fft.irfft(np.fft.rfft(clip, axis=0) * gain[:, None], len(clip), axis=0)


# A sound that is another at a different pitch.
LIKE = {
    "piccolosnare": ("snare", 3), "turtle": ("slit3", 0),
    "floor": ("tomlow", -5), "tom": ("tomlow", 0), "midtom": ("tomhigh", 0), "hightom": ("tomhigh", 4),
    "softfloor": ("softtomlow", -5), "softtom": ("softtomlow", 0), "softmidtom": ("softtomhigh", 0), "softhightom": ("softtomhigh", 4),
    "kitfloor": ("kitlow", -3), "kittom": ("kitlow", 2), "kitmidtom": ("kithigh", 0), "kithightom": ("kithigh", 4),
    # no recording of china struck with a stick was found: a small triangle, damped, rings about as short
    "saucer": ("triangleshut", 5),
    # no recording of a bow on a glockenspiel was found: the same on crotales
    "glockenspielbow": ("crotalesbow", 0),
}


# ------------------------------------------------------------- the drum kits
# Whole kits, each played as one instrument by its own General MIDI map
# (`app/src/lib/kits.json`).  One mix of microphones to a kit, the same for
# every piece of it: each drum or cymbal's own microphones where it has them,
# and both overheads (left and right, or the kit's one stereo pair).  Every
# take of a stroke is one hit of that piece at about that strength, so the
# player may choose among them at random.

DG = "DG:DrumGizmo/DRSKit/Samples"


def drs(piece: str, layers, close=(), most: int = 4, **more) -> Is:
    """A piece of DrumGizmo's DRSKit.  `layers`: the strokes the kit's own map
    (the SFZ port's `Data/region`) gives each velocity layer, numbered from
    soft to loud; at most `most` from the middle of each are kept."""
    def middle(first: int, last: int) -> list[int]:
        n = list(range(first, last + 1))
        return n[max(0, (len(n) - most) // 2):][:most]

    def mic(name: str, strokes, side: str = "") -> str:
        return " | ".join(f"{side}{DG}/{piece}/{k}-{piece}-{name}.flac" for k in strokes)
    return Is(*[" + ".join([mic(m, middle(*one)) for m in close] + [mic("OHL", middle(*one), "<"), mic("OHR", middle(*one), ">")]) for one in layers],
              each=most, stereo=True, **more)


def unruly(folder: str, stroke: str, layers, close, **more) -> Is:
    """A piece of Karoryfer's Unruly Drums: its own microphones (`close`) and
    the overheads (a stereo pair "oh", or "ohl" and "ohr"), four takes a layer."""
    def at(mic: str, k: int, side: str = "") -> str:
        return f"{side}UD:Samples/{folder}/{mic}/rr?/{stroke}_vl{k}_rr?.flac"
    pair = ["oh"] if folder[0] in "kcrw" else ["<ohl", ">ohr"]
    return Is(*[" + ".join([at(m, k) for m in close] + [at(m.lstrip("<>"), k, m[0] if m[0] in "<>" else "") for m in pair]) for k in layers],
              each=4, stereo=True, **more)


NAKED = json.loads((HERE / "sounds.naked.json").read_text(encoding="utf8"))


def naked(drum: str, close=(), takes: int = 5, **more) -> Is:
    """A piece of Wilkinson Audio's Naked Drums ("snare 38": the drum and the
    key the port plays it on; `tools/naked_map.py` says which file is which):
    its direct microphones (`close`) and the stereo overheads, the first
    `takes` of its ten round robins in every layer."""
    mics = NAKED[drum]
    return Is(*[" + ".join(" | ".join(f"NK:Wilkinson Audio/Naked Drums/Samples/{n}" for n in mics[m][k][:takes]) for m in (*close, "oh"))
                for k in range(len(mics["oh"]))], each=takes, stereo=True, **more)


SOUNDS.update({
    # ---- DrumGizmo's DRSKit, with sticks (its strokes by its own map)
    "drskick": drs("Kdrum_with_contact", [(1, 3), (4, 6), (7, 10), (11, 14), (15, 18), (19, 22)], ("Kdrum_back", "Kdrum_front"), long=0.8),
    "drssnare": drs("Snare", [(1, 6), (7, 13), (14, 22), (23, 25), (26, 29), (30, 36), (37, 42), (43, 49)], ("Snare_top", "Snare_bottom"), long=0.9, loud=0.95),
    "drsrim": drs("Snare_rim", [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)], ("Snare_top", "Snare_bottom"), long=0.6, loud=0.7),     # a click on the rim alone
    "drscross": drs("Snare_rest", [(1, 2), (3, 4), (5, 6), (7, 9)], ("Snare_top", "Snare_bottom"), long=0.9, loud=0.7),       # the stick resting on the head: rings 0.45 s, the click 0.17
    "drstom1": drs("Tom1", [(1, 4), (5, 8), (9, 12), (13, 16), (17, 20), (21, 24)], ("Tom1",), long=1.4),
    "drstom2": drs("Tom2", [(1, 3), (4, 6), (7, 9), (10, 12), (13, 15), (16, 18)], ("Tom2",), long=1.6),
    "drstom3": drs("Tom3", [(1, 3), (4, 6), (7, 9), (10, 12), (13, 15), (16, 18)], ("Tom3",), long=1.8),
    "drshat": drs("Hihat_closed", [(1, 3), (4, 6), (7, 9), (10, 12), (13, 15), (16, 18)], ("Hihat",), long=0.5, loud=0.55),
    "drshalfhat": drs("Hihat_semi_open", [(1, 2), (3, 5), (6, 7), (8, 10), (11, 13)], ("Hihat",), long=1.2, loud=0.6),
    "drsopenhat": drs("Hihat_open", [(1, 2), (3, 5), (6, 8), (9, 11), (12, 14)], ("Hihat",), long=2.4, loud=0.65, release=0.2),
    "drspedal": drs("Hihat_foot", [(1, 2), (3, 3), (4, 5), (6, 7), (8, 8)], ("Hihat",), long=0.4, loud=0.45),
    "drsride": drs("Ride_tip", [(1, 1), (2, 3), (4, 5), (6, 8), (9, 11)], ("Ride",), long=3.5, loud=0.6, release=0.3),
    "drsridebell": drs("Ride_shank_bell", [(1, 2), (3, 4), (5, 6), (8, 8), (9, 10)], ("Ride",), long=3.0, loud=0.65, release=0.3),      # (its stroke 7 dies 1.2 octaves sooner than the rest: left out)
    "drscrash": drs("Crash_left_shank", [(1, 3), (4, 6), (7, 8), (9, 11)], long=4.5, loud=0.85, release=0.3),
    "drscrash2": drs("Crash_right_shank", [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)], long=4.5, loud=0.85, release=0.3),
    # ---- the same kit with brushes ("whisker"); its kick and pedal are the sticks kit's
    "drsbrush": drs("Snare_whisker", [(1, 4), (5, 9), (10, 12), (13, 14), (15, 15)], ("Snare_top", "Snare_bottom"), long=0.8, loud=0.8),
    "drsbrushswirl": drs("Snare_circle_whisker", [(1, 2)], ("Snare_top", "Snare_bottom"), long=4.5, loud=0.7, release=0.2),
    "drsbrushtom1": drs("Tom1_whisker", [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)], ("Tom1",), long=1.2, loud=0.9),
    "drsbrushtom2": drs("Tom2_whisker", [(1, 2), (3, 5), (6, 8), (9, 10), (11, 12)], ("Tom2",), long=1.4, loud=0.9),
    "drsbrushtom3": drs("Tom3_whisker", [(1, 3), (4, 6), (7, 9), (10, 12), (13, 14)], ("Tom3",), long=1.6, loud=0.9),
    "drsbrushhat": drs("Hihat_closed_whisker", [(1, 3), (4, 6), (7, 8), (9, 10), (11, 11)], ("Hihat",), long=0.5, loud=0.5),
    "drsbrushopenhat": drs("Hihat_open_whisker", [(1, 2), (3, 5), (6, 8), (9, 10), (11, 12)], ("Hihat",), long=2.0, loud=0.6, release=0.2),
    "drsbrushride": drs("Ride_whisker", [(1, 2), (3, 5), (6, 7), (8, 9)], ("Ride",), long=3.0, loud=0.55, release=0.3),
    "drsbrushcrash": drs("Crash_left_whisker", [(1, 2), (3, 4), (5, 7), (8, 9)], long=3.5, loud=0.7, release=0.3),
    "drsbrushcrash2": drs("Crash_right_whisker", [(1, 2), (3, 4), (5, 6), (7, 7), (8, 9)], long=3.5, loud=0.7, release=0.3),
    # ---- Karoryfer's Unruly Drums: a 20" kick and three snare drums as snare and toms, every drum with its snares on
    "unrulykick": unruly("k20", "kick_clean", range(1, 9), ("in", "out"), long=0.9),
    "unrulysnare": unruly("s14", "s14_center", range(1, 9), ("top", "btm"), long=0.9, loud=0.95),
    "unrulyrim": unruly("s14", "s14_rimshot", range(1, 7), ("top", "btm"), long=0.9),
    "unrulycross": unruly("s14", "s14_sstick", range(1, 7), ("top", "btm"), long=0.6, loud=0.7),
    "unrulytomlow": unruly("s22", "s22_tom_clean", range(1, 8), ("top",), long=1.6),
    "unrulytom": unruly("s14", "s14_tom_clean", range(1, 7), ("top",), long=1.4),
    "unrulytomhigh": unruly("s13", "s13_tom_clean", range(1, 8), ("top",), long=1.3),
    "unrulyhat": unruly("h14", "hh_closed_tip", range(1, 8), ("cl",), long=0.5, loud=0.55),
    "unrulyhalfhat": unruly("h14", "hh_half_tip", range(1, 7), ("cl",), long=1.2, loud=0.6),
    "unrulyopenhat": unruly("h14", "hh_open_tip", range(1, 8), ("cl",), long=2.4, loud=0.65, release=0.2),
    "unrulypedal": unruly("h14", "hh_footchik", range(1, 7), ("cl",), long=0.4, loud=0.45),
    "unrulyhatsplash": unruly("h14", "hh_footspl", range(1, 5), ("cl",), long=1.6, loud=0.5),
    "unrulyride": unruly("r20", "ride_bow", range(1, 9), ("cl",), long=3.5, loud=0.6, release=0.3),
    "unrulyridebell": unruly("r20", "ride_bell", range(1, 7), ("cl",), long=3.0, loud=0.65, release=0.3),
    "unrulycrash": unruly("c16", "cr_edge", range(1, 6), ("cl",), long=4.5, loud=0.85, release=0.3),
    "unrulywood": unruly("wb", "woodblock_hi", range(1, 7), ("cl",), long=0.4, loud=0.75),
    "unrulywoodlow": unruly("wb", "woodblock_lo", range(1, 7), ("cl",), long=0.5, loud=0.75),
    # ---- Wilkinson Audio's Naked Drums: a studio rock kit (Yamaha Recording Custom)
    "nakedkick": naked("kick 36", ("in", "sub"), long=0.8),
    "nakedsnare": naked("snare 38", ("top1", "top2", "bot"), long=0.9, loud=0.95),
    "nakedsnare2": naked("snare 40", ("top1", "top2", "bot"), long=0.9, loud=0.95),
    "nakedcross": naked("snare 37", ("top1", "top2", "bot"), long=0.6, loud=0.7),
    "nakedtom1": naked("tom1 48", ("di",), long=1.3),
    "nakedtom2": naked("tom2 47", ("di",), long=1.4),
    "nakedtom3": naked("tom3 45", ("di",), long=1.5),
    "nakedtom4": naked("tom4 43", ("di",), long=1.7),
    "nakedtom5": naked("tom5 41", ("di",), long=1.9),
    "nakedhat": naked("hats 42", ("di",), long=0.5, loud=0.55),
    "nakedhattight": naked("hats 39", ("di",), long=0.4, loud=0.55),
    "nakedhalfhat": naked("hats 46", ("di",), long=1.2, loud=0.6),
    "nakedopenhat": naked("hats 49", ("di",), long=2.4, loud=0.65, release=0.2),
    "nakedpedal": naked("hats 44", ("di",), long=0.4, loud=0.45),
    "nakedride": naked("ride 51", ("di",), long=3.5, loud=0.6, release=0.3),
    "nakedridebell": naked("ride 53", ("di",), long=3.0, loud=0.65, release=0.3),
    "nakedcrash": naked("crash1 55", long=4.5, loud=0.85, release=0.3),
    "nakedcrash2": naked("crash2 57", long=4.5, loud=0.85, release=0.3),
    "nakedsplash": naked("splash1 54", long=2.2, loud=0.75, release=0.2),
    "nakedsplash2": naked("splash2 56", long=2.2, loud=0.75, release=0.2),
    "nakedchina": naked("china1 50", long=3.5, loud=0.85, release=0.3),
    "nakedchina2": naked("china2 52", long=3.5, loud=0.85, release=0.3),
})


# ------------------------------------------------------------------- fetching


def _in_order(paths) -> list[str]:
    return sorted(paths, key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])


class Pages:
    """Files on a web server, which says nothing of what is in them: the hash of
    each is written down the first time it is fetched, and held to after that."""

    sums: dict[str, str] = json.loads(SUMS.read_text(encoding="utf8")) if SUMS.exists() else {}

    def __init__(self, key: str, cache: Path):
        self.key, self.cache = key, cache / key
        self.cache.mkdir(parents=True, exist_ok=True)

    def url(self, path: str) -> str:
        return path

    def find(self, pattern: str) -> list[str]:
        return _in_order(p for p in self.listed() if fnmatch.fnmatchcase(p, pattern))

    def get(self, path: str) -> Path:
        here = self.cache / (hashlib.sha256(path.encode()).hexdigest()[:20] + Path(path).suffix)
        if not here.exists():
            here.write_bytes(_get(self.url(path)))
        got = hashlib.sha256(here.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:{path}", got) != got:
            raise SystemExit(f"{path} is not the file it was")
        return here


class Iowa(Pages):
    """The University of Iowa's recordings, by the names on its pages."""
    HOME = "https://theremin.music.uiowa.edu/"
    PAGES = ("MISbells", "MIScrotales", "MIScymbals", "MISgongtamtams", "MIShandpercussion", "MIStambourines",
             *(f"MIS-Pitches-2012/MIS{n}2012" for n in ("Marimba", "Vibraphone", "Bells", "Crotales", "Cymbals", "GongsTamTams", "HandPercussion", "Tambourines",
                                                         "xylophone", "BbBassClarinet", "EbAltoSaxophone",
                                                         "Horn", "TenorTrombone", "Bassoon", "Violin")),
             # the chromatic runs, one file to a string, strength and stretch of notes, that `IowaRuns` cuts up
             "MISguitar", "MISviolin2012", "MISviola2012")

    def __init__(self, key: str, cache: Path):
        super().__init__(key, cache)
        listed = self.cache / "pages.json"
        if not listed.exists():
            at = {}
            for page in self.PAGES:
                base = self.HOME + page + ".html"
                for link in re.findall(r'href="([^"]+\.aiff?)"', _get(base).decode("utf8", "replace"), re.IGNORECASE):
                    url = urllib.parse.urljoin(base, urllib.parse.quote(urllib.parse.unquote(html.unescape(link))))
                    at.setdefault(urllib.parse.unquote(url.rsplit("/", 1)[1]), url)
            listed.write_text(json.dumps(at, indent=1), encoding="utf8")
        self.at = json.loads(listed.read_text(encoding="utf8"))

    def listed(self):
        return self.at

    def url(self, path: str) -> str:
        return self.at[path]


class Freesound(Pages):
    """Recordings on freesound.org as they were uploaded (the originals, WAV,
    FLAC or AIFF where the uploader gave one), through its API with the
    owner's OAuth2 login: an API key alone gets only the lossy previews.

    A path is a sound's id ("512925"), or a pack's id and a sound's name in it
    ("12231/chimes_c3_f_1.wav"); a pattern may use wildcards in the name.
    Every sound used is held to its licence, read from the API one by one
    (`ALLOWED`: CC0 and CC BY, whose authors `TERMS` names), and to the hash
    written down the first time it was fetched (`Pages`).

    The login is read at run time from `~/.secrets/freesound.env` (client id
    and secret) and `~/.secrets/freesound.token.json` (refreshed here when it
    has run out); see the `freesound-api` skill for logging in again.
    Freesound answers 429 to fast requests: `_open` keeps 2 s between calls."""

    API = "https://freesound.org/apiv2"
    FIELDS = "id,name,license,type,samplerate,bitdepth,channels,duration,filesize,username,pack"
    ALLOWED = ("creativecommons.org/publicdomain/zero/1.0/", "creativecommons.org/licenses/by/3.0/", "creativecommons.org/licenses/by/4.0/")
    SECRETS = Path.home() / ".secrets"
    _last = 0.0

    def find(self, pattern: str) -> list[str]:
        pattern, at = (pattern.split("@", 1) + [""])[:2]
        at = "@" + at if at else ""             # "@0=60": from 0 s, at pitch 60 (a name in small letters says no note)
        if "/" not in pattern:
            return [pattern + at]
        pack, name = pattern.split("/", 1)
        return _in_order(f"{pack}/{s['name']}{at}" for s in self.pack(pack) if fnmatch.fnmatchcase(s["name"], name))

    def about(self, path: str) -> dict:
        """What the API says of a path's sound: id, licence, format, author."""
        if "/" in path:
            pack, name = path.split("/", 1)
            return next(s for s in self.pack(pack) if s["name"] == name)
        listed = self.cache / f"sound{path}.json"
        if not listed.exists():
            listed.write_text(json.dumps(json.load(self._open(f"{self.API}/sounds/{path}/?fields={self.FIELDS}")), indent=1), encoding="utf8")
        return json.loads(listed.read_text(encoding="utf8"))

    def pack(self, pack: str) -> list[dict]:
        listed = self.cache / f"pack{pack}.json"
        if not listed.exists():
            found, url = [], f"{self.API}/packs/{pack}/sounds/?fields={self.FIELDS}&page_size=150"
            while url:
                page = json.load(self._open(url))
                found += page["results"]
                url = page.get("next")
            listed.write_text(json.dumps(found, indent=1), encoding="utf8")
        return json.loads(listed.read_text(encoding="utf8"))

    def get(self, path: str) -> Path:
        sound = self.about(path)
        if not any(sound["license"].split("://", 1)[-1].startswith(ok) for ok in self.ALLOWED):
            raise SystemExit(f"F:{path} is under {sound['license']}: only CC0 and CC BY may be used")
        here = self.cache / f"{sound['id']}.{sound['type']}"
        if not here.exists():
            data = self._open(f"{self.API}/sounds/{sound['id']}/download/").read()
            if sound.get("filesize") and len(data) != sound["filesize"]:
                raise SystemExit(f"F:{path}: {len(data)} bytes came, the API said {sound['filesize']}")
            here.write_bytes(data)
        got = hashlib.sha256(here.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:{path}", got) != got:
            raise SystemExit(f"F:{path} is not the file it was")
        return here

    def _token(self) -> str:
        path = self.SECRETS / "freesound.token.json"
        if not path.exists():
            raise SystemExit("no Freesound login here (~/.secrets/freesound.token.json): its originals need one")
        held = json.loads(path.read_text())
        if time.time() > held["obtained"] + held["expires_in"] - 600:
            env = dict(line.strip().split("=", 1) for line in (self.SECRETS / "freesound.env").read_text().splitlines() if "=" in line)
            data = dict(client_id=env["FREESOUND_CLIENT_ID"], client_secret=env.get("FREESOUND_CLIENT_SECRET", ""),
                        grant_type="refresh_token", refresh_token=held["refresh_token"])
            req = urllib.request.Request(f"{self.API}/oauth2/access_token/", urllib.parse.urlencode(data).encode())
            held = json.load(urllib.request.urlopen(req, timeout=60))
            held["obtained"] = int(time.time())
            path.write_text(json.dumps(held))
        return held["access_token"]

    def _open(self, url: str):
        for attempt in range(5):
            wait = 2.0 - (time.time() - Freesound._last)
            if wait > 0:
                time.sleep(wait)
            try:
                Freesound._last = time.time()
                return urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + self._token()}), timeout=300)
            except urllib.error.HTTPError as e:
                said = e.read().decode("utf8", "replace") if e.code == 429 else ""
                if "/day" in said:          # 500 downloads a day an account (2026-12-22): wait for tomorrow
                    raise SystemExit(f"Freesound: {said}")
                if e.code != 429 or attempt == 4:
                    raise
                time.sleep(10 * (attempt + 1))


class Archive(Pages):
    """A library that is one archive on a web server (`ARCHIVES`).  A tar.gz
    is unpacked once as it streams by and held to the md5 its host states
    (TinySOL); a zip is kept whole, its sha256 written down the first time it
    is fetched and held to after that, and its recordings read out of it by
    name (the Dunleavy Double Seconds).  Each file is held to the sum written
    down the first time it is read (`Pages.get`)."""

    def __init__(self, key: str, cache: Path):
        super().__init__(key, cache)
        self.url, md5 = ARCHIVES[key]
        self.tar = ".tar.gz" in self.url
        if self.tar:
            self.root = self.cache / "files"
            if not (self.cache / "done").exists():
                import tarfile
                got = hashlib.md5()

                class Reading:              # the archive as it streams by, summed
                    def __init__(self, raw):
                        self.raw = raw

                    def read(self, n=-1):
                        data = self.raw.read(n)
                        got.update(data)
                        return data

                with urllib.request.urlopen(urllib.request.Request(self.url, headers={"User-Agent": "python"}), timeout=600) as raw:
                    with tarfile.open(fileobj=Reading(raw), mode="r|gz") as tar:
                        tar.extractall(self.root, filter="data")
                    while raw.read(1 << 20):
                        pass
                if got.hexdigest() != md5:
                    raise SystemExit(f"{self.url} is not the archive its host lists")
                (self.cache / "done").write_text(md5, encoding="utf8")
            self.files = [p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.suffix.lower() in (".wav", ".flac", ".aif", ".aiff")]
        else:
            self.whole = self.cache / "whole.zip"

    def _zip(self):
        import zipfile
        if hasattr(self, "opened"):
            return self.opened
        if not self.whole.exists():
            self.whole.write_bytes(_get(self.url))
        got = hashlib.sha256(self.whole.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:", got) != got:
            raise SystemExit(f"{self.url} is not the archive it was")
        self.opened = zipfile.ZipFile(self.whole)
        return self.opened

    def listed(self):
        if self.tar:
            return self.files
        if not hasattr(self, "names"):
            self.names = [n for n in self._zip().namelist() if n.lower().endswith((".wav", ".flac", ".aif", ".aiff")) and not n.startswith("__MACOSX")]
        return self.names

    def get(self, path: str) -> Path:
        if self.tar:
            here = self.root / path
        else:
            here = self.cache / (hashlib.sha256(path.encode()).hexdigest()[:20] + Path(path).suffix)
            if not here.exists():
                here.write_bytes(self._zip().read(path))
        got = hashlib.sha256(here.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:{path}", got) != got:
            raise SystemExit(f"{path} is not the file it was")
        return here


# Libraries that are one archive on a web server, by their keys in a sound's patterns: where, and the md5 the
# host gives (None: held to the sha256 written down when first fetched).
ARCHIVES = {
    "TinySOL": ("https://zenodo.org/records/3685367/files/TinySOL.tar.gz?download=1", "36030a7fe389da86c3419e5ee48e3b7f"),
    # the Dunleavy Double Seconds: the Neumann TLM103 pair of its three sets of microphones
    "DS": ("https://drive.usercontent.google.com/download?id=1EkXTw9V9gdIn8TrIer90nbc1X93FS7Vs&export=download&confirm=t", None),
}


class SoundFont(Pages):
    """The notes of one SoundFont 2 file on a web server (`SOUNDFONTS`), held to
    the sha256 written down the first time it is fetched: "C4.wav" is the
    sample named "C4 rr1L" with its linked right side as one stereo file, as
    stored (16 bits, its own rate).  Release, pedal and creak samples are not
    notes and are not listed."""

    def __init__(self, key: str, cache: Path):
        super().__init__(key, cache)
        self.whole = self.cache / "whole.sf2"
        if not self.whole.exists():
            self.whole.write_bytes(_get(SOUNDFONTS[key]))
        got = hashlib.sha256(self.whole.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{key}:", got) != got:
            raise SystemExit(f"{SOUNDFONTS[key]} is not the file it was")
        import struct
        data = self.whole.read_bytes()
        smpl = data.find(b"smpl")
        self.smpl = smpl + 8
        at = data.find(b"shdr") + 8
        heads = [data[at + 46 * k:at + 46 * (k + 1)] for k in range(struct.unpack("<I", data[at - 4:at])[0] // 46)]
        self.samples = {h[:20].split(b"\0")[0].decode(): struct.unpack("<IIIIIBbHH", h[20:]) for h in heads}
        self.notes = {name.split()[0] + ".wav": name for name in self.samples if re.fullmatch(r"[A-G]#?\d rr1L", name)}

    def listed(self):
        return list(self.notes)

    def get(self, path: str) -> Path:
        here = self.cache / path
        if not here.exists():
            import wave
            data = self.whole.read_bytes()
            left = self.samples[self.notes[path]]
            right = self.samples[self.notes[path][:-1] + "R"]
            sides = [np.frombuffer(data[self.smpl + 2 * s[0]:self.smpl + 2 * s[1]], dtype="<i2") for s in (left, right)]
            n = min(len(x) for x in sides)
            with wave.open(str(here), "wb") as out:
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(left[4])
                out.writeframes(np.stack([x[:n] for x in sides], axis=1).astype("<i2").tobytes())
        got = hashlib.sha256(here.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:{path}", got) != got:
            raise SystemExit(f"{path} is not the file it was")
        return here


# SoundFonts on a web server, by their keys in a sound's patterns.
SOUNDFONTS = {
    # Neil Bickford's A Sampled Celesta (CC0), its "Tuned Denoised Mix": every key C4-C8 but F5, stereo, 48 kHz
    "Cs": "https://gitlab.com/api/v4/projects/echoparallax%2Fa-sampled-celesta/repository/files/Samples%2FCelesta%20Tuned%20Denoised%20Mix.sf2/raw"
          "?ref=934c7fd6ab414668dcb7acf391745337bc6c426a&lfs=true",
}


class IowaRuns(Pages):
    """Notes cut out of Iowa's chromatic runs (a file to a string, a strength
    and a stretch of notes: "Guitar.ff.sulE.E2B2.stereo.aif"), where
    `tools/sound_runs.py` found and measured them (`tools/sounds.cuts.json`):
    "Guitar.ff.sulE.E2B2.stereo.aif@1.234-5.678=40" is that file from 1.234 s
    to 5.678 s, at the pitch measured there.  A note is listed on one string
    only, the highest whose open string is at or under it, as it is played
    in the first position: never two strings taking turns at one note."""

    CUTS = HERE / "sounds.cuts.json"
    OPEN = {"Guitar": (40, 45, 50, 55, 59, 64), "Violin": (55, 62, 69, 76), "Viola": (48, 55, 62, 69)}

    def __init__(self, key: str, iowa: "Iowa"):
        self.key, self.iowa = key, iowa
        cuts = json.loads(self.CUTS.read_text(encoding="utf8")) if self.CUTS.exists() else {}
        # where the note was played, measured: the player bends it to the note asked for, so a note played
        # 0.3 sharp sounds in tune (Iowa's guitar is 0.06 to 0.36 flat, its violin -0.19 to +0.30, 5th to 95th
        # percentile).  Not a pizzicato: its first 0.4 s gave no better than 0.4 of a half tone either way, and it
        # keeps its whole note, as played
        self.at = [f"{file}@{a:.3f}-{b:.3f}={round(pitch) if '.pizz.' in file else f'{pitch:.2f}'}" for file, notes in cuts.items()
                   for a, b, pitch in notes if self.string(file) == self.played_on(file, round(pitch))]

    @staticmethod
    def string(file: str) -> int:
        """Which string a file is of, counted from the lowest (Iowa writes the guitar's top E "sul_E")."""
        word = re.search(r"\.sul(_?[A-G])\.", file)[1]
        return {"Guitar": ["E", "A", "D", "G", "B", "_E"], "Violin": ["G", "D", "A", "E"], "Viola": ["C", "G", "D", "A"]}[file.split(".")[0]].index(word)

    def played_on(self, file: str, pitch: int) -> int:
        opens = self.OPEN[file.split(".")[0]]
        return max(k for k, o in enumerate(opens) if o <= pitch) if pitch >= opens[0] else 0

    def listed(self):
        return self.at

    # Iowa's 2012 viola runs say 44.1 kHz in their headers and were recorded at 96: as the headers have it, every
    # note sounded 13.5 half tones low (C3 at 60 Hz), and every note was found where 96 kHz puts it (2026-12-22)
    RATE_IS = {"Viola.": 96000}

    def get(self, path: str) -> Path:
        file = path.split("@")[0]
        got = self.iowa.get(file)
        rate = next((r for start, r in self.RATE_IS.items() if file.startswith(start)), None)
        if rate is None:
            return got
        fixed = got.with_name(got.stem + f".at{rate}.wav")
        if not fixed.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(got), "-af", f"asetrate={rate}", "-c:a", "pcm_s24le", str(fixed)], check=True)
        return fixed


class IowaScales(Pages):
    """Notes cut out of Iowa's older brass recordings (1997-2003, 16-bit
    mono): a file to a strength and an octave, played up a half tone at a
    time with digital silence between the notes ("BassTrombone.mf.C2B2.aiff").
    Its "2012" brass files are the same takes at ff only, so these are the
    ones with pp and mf.  `tools/sound_scales.py` finds and measures every
    note (`tools/sounds.scales.json`): "Tuba.pp.C2B2.aiff@1.234-5.678=36.12"
    is that file from 1.234 s to 5.678 s, at the pitch measured there."""

    HOME = "https://theremin.music.uiowa.edu/"
    # (its horn is left out: pp and mf were not recorded from C2 or C3 to B3, and its scales do not begin where named)
    PAGES = ("MISBbtrumpet", "MIStenortrombone", "MISbasstrombone", "MIStuba")
    CUTS = HERE / "sounds.scales.json"

    def __init__(self, key: str, cache: Path):
        super().__init__(key, cache)
        listed = self.cache / "pages.json"
        if not listed.exists():
            at = {}
            for page in self.PAGES:
                base = self.HOME + page + ".html"
                for link in re.findall(r'href="([^"]+\.aiff?)"', _get(base).decode("utf8", "replace"), re.IGNORECASE):
                    url = urllib.parse.urljoin(base, urllib.parse.quote(urllib.parse.unquote(html.unescape(link))))
                    at.setdefault(urllib.parse.unquote(url.rsplit("/", 1)[1]), url)
            listed.write_text(json.dumps(at, indent=1), encoding="utf8")
        self.at = json.loads(listed.read_text(encoding="utf8"))
        cuts = json.loads(self.CUTS.read_text(encoding="utf8")) if self.CUTS.exists() else {}
        # at most a fifth of a half tone off its note: the bass trombone's pp F1 and F#1 were measured 29.25 and 29.70,
        # and a player then took them for takes of one note
        self.notes = [f"{file}@{a:.3f}-{b:.3f}={round(pitch) + min(max(pitch - round(pitch), -0.2), 0.2):.2f}" for file, notes in cuts.items() for a, b, pitch in notes]

    def listed(self):
        return self.notes

    def url(self, path: str) -> str:
        return self.at[path]


class FreesoundOriginals(Freesound):
    """Freesound originals listed under names of their own ("<set>_<strength>_<note>_<id>.wav",
    `ORIGINALS`) instead of by pack, where the uploader's names do not say the strength or the take:
    good-sounds' trumpet, piccolo, soprano saxophone and oboe.  Fetched as `Freesound` fetches (the owner's login, the licence held to CC0 and CC BY, 2 s
    between calls, the day's limit said); a file already here under its old name is held to its sum."""

    def find(self, pattern: str) -> list[str]:
        return _in_order(p for p in ORIGINALS if fnmatch.fnmatchcase(p, pattern))

    def get(self, path: str) -> Path:
        here = self.cache / (hashlib.sha256(path.encode()).hexdigest()[:20] + Path(path).suffix)
        if not here.exists():
            return super().get(path.rsplit("_", 1)[1].split(".")[0])
        got = hashlib.sha256(here.read_bytes()).hexdigest()
        if self.sums.setdefault(f"{self.key}:{path}", got) != got:
            raise SystemExit(f"{path} is not the file it was")
        return here


_LETTERS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Originals from freesound.org, by `FreesoundOriginals`' names.  good-sounds (Music Technology Group, Universitat
# Pompeu Fabra; CC BY 3.0 on each sound): its trumpet's reference notes, Neumann microphone, tuned to A = 440 (its
# `sounds.json`), mf, p and f of F#3 to A#5, numbered from 247056 down the notes, a strength at a time.
ORIGINALS = [f"goodsounds-trumpet_{level}_{_LETTERS[pitch % 12]}{pitch // 12 - 1}_{247056 + 29 * k + 82 - pitch}.wav"
             for k, level in enumerate(("mf", "p", "f")) for pitch in range(54, 83)]
# ...and its piccolo (pack 20220), soprano saxophone (20251) and oboe (20216): passes up the notes, takes of one strength
# (median 0.5, 0.5 and 1.3 dB apart), as (first id, first note, notes).  Left out, as `tools/sound_winds.py` measured
# the same files in the dataset: the piccolo's first A7 (not a steady pitch) and its third pass's "A7" and "A#7"
# (62 and 64 cents flat of their names), the oboe's first B5-E6 (no steady pitch)
ORIGINALS += [f"goodsounds-{name}_{_LETTERS[pitch % 12]}{pitch // 12 - 1}_{first + pitch - low}.wav"
              for name, passes in (("piccolo", ((355345, 74, 31), (355377, 74, 32), (355409, 74, 30))),
                                   ("saxophonesoprano", ((359630, 56, 33), (359663, 56, 33))),
                                   ("oboe", ((355076, 58, 25), (355107, 58, 31))))
              for first, low, count in passes for pitch in range(low, low + count)]


class IowaOctaves(Iowa):
    """Iowa's first recordings of its mallet instruments: one file to an octave
    (`xylophone.rosewood.mf.C6B6.aif`, C6 to B6 struck one after the other),
    at pp, mf and ff.  Its 2012 single notes, ff only, were cut from these
    files: each single's first 0.4 s lies in its octave file at a correlation
    of 0.97 to 0.995 (xylophone rosewood C6, marimba yarn C4, vibraphone C4,
    bells plastic C6, 2026-12-22), so a file's other strengths are the same
    session.  Each file is cut where its strokes begin (`struck`), and a cut
    is named "file@begin-end=pitch"."""
    PAGES = ("MISxylophone", "Mismarimba", "Misvibraphone", "MISbells")

    def __init__(self, key: str, cache: Path):
        super().__init__(key, cache)
        self.cuts_at = self.cache / "cuts.json"
        self.cuts = json.loads(self.cuts_at.read_text(encoding="utf8")) if self.cuts_at.exists() else {}

    def find(self, pattern: str) -> list[str]:
        out = []
        for path in _in_order(p for p in self.at if fnmatch.fnmatchcase(p, pattern)):
            if path not in self.cuts:
                clip = heard(self.get(path))
                cuts = struck(clip, octave_names(path))
                # each cut has to ring at its own note: the strongest of five half tones round it, any octave
                # (2026-12-22: 0 of 352 xylophone cuts off; 34 of 403 were off in the marimba's low octaves, unused)
                off = [pitch for begin, end, pitch in cuts if nearest_note(clip[int(begin * RATE):int(end * RATE)], pitch) != pitch]
                if off:
                    raise SystemExit(f"{path}: the strokes cut for {off} do not ring at their notes")
                self.cuts[path] = cuts
                self.cuts_at.write_text(json.dumps(self.cuts, indent=0), encoding="utf8")
            out += [f"{path}@{begin}-{end}={pitch}" for begin, end, pitch in self.cuts[path]]
        return out


def octave_names(path: str) -> list[int]:
    """The notes an octave file of Iowa's holds, by its name: "C6B6" is C6 to
    B6, "C8" is C8 alone, "C6F6" C6 to F6."""
    found = re.search(r"\.([A-G])(\d)(?:([A-G])(\d))?\.aif", path)
    first = 12 * (int(found[2]) + 1) + STEPS[found[1]]
    last = first if not found[3] else 12 * (int(found[4]) + 1) + STEPS[found[3]]
    return list(range(first, last + 1))


def nearest_note(clip: np.ndarray, pitch: int) -> int:
    """Which of the five half tones round `pitch` a stroke rings at most (its
    first 0.3 s after it begins, the strongest partial within 1.2% of each,
    in any of four octaves)."""
    mono = clip.mean(axis=1)
    mono = mono[begins(clip, 0.1) + int(0.01 * RATE):][:int(0.3 * RATE)]
    size = 1 << 17
    m = np.abs(np.fft.rfft(mono * np.hanning(len(mono)), size))
    f = np.fft.rfftfreq(size, 1 / RATE)
    def strength(p: int) -> float:
        return max((m[np.abs(f - hz(p + 12 * k)) < hz(p + 12 * k) * 0.012].max(initial=0) for k in range(-1, 3) if hz(p + 12 * k) < 18000), default=0.0)
    return max(range(pitch - 2, pitch + 3), key=strength)


def struck(clip: np.ndarray, pitches: list[int], before: float = 0.25) -> list[list]:
    """Where the strokes of a file of notes struck one after another begin: the
    `len(pitches)` strongest rises of more than 10 dB over the 0.15 s before,
    at least 0.7 s apart, in order of time, each as [begin, end, pitch] in
    seconds from `before` s ahead of it to 0.05 s ahead of the next.  Fewer
    than that many is an error, not a guess."""
    mono = clip.mean(axis=1)
    hop, size = int(0.005 * RATE), int(0.01 * RATE)
    level = 10 * np.log10(np.convolve(mono ** 2, np.ones(size) / size, mode="same")[::hop] + 1e-14)
    lag = 10
    low = np.array([level[max(0, k - 3 * lag):max(1, k - lag + 1)].min() for k in range(len(level))])
    rise = level - low
    top = np.array([level[max(0, k - 20):k + 20].max() for k in range(len(level))])
    found = sorted((k for k in range(lag, len(level)) if rise[k] > 10 and level[k] == top[k]), key=lambda k: -level[k])
    got: list[int] = []
    for k in found:
        if all(abs(k - g) * hop / RATE > 0.7 for g in got):
            got.append(k)
        if len(got) == len(pitches):
            break
    if len(got) < len(pitches):
        raise SystemExit(f"{len(got)} strokes found where {len(pitches)} notes are named")
    begins_ = [max(0, k - lag) * hop / RATE for k in sorted(got)]
    ends = [b - 0.05 for b in begins_[1:]] + [len(mono) / RATE]
    return [[round(max(0.0, b - before), 3), round(e, 3), p] for b, e, p in zip(begins_, ends, pitches)]



def libraries_at(cache: Path) -> dict:
    """Every library a sound's patterns can name, by its key, cached in `cache`:
    the one list `main` here and `tools/sound_alternation.py` both use."""
    import sound_winds      # it imports this module
    iowa = Iowa("I", cache)
    return {**{key: Library(key, cache) for key in SOURCES}, "I": iowa, "IR": IowaRuns("IR", iowa), "F": Freesound("F", cache),
            **{key: Archive(key, cache) for key in ARCHIVES}, "IS": IowaScales("IS", cache), "IO": IowaOctaves("IO", cache), "Fo": FreesoundOriginals("Fo", cache),
            **sound_winds.libraries(cache), **{key: SoundFont(key, cache) for key in SOUNDFONTS}}


class Library:
    def __init__(self, key: str, cache: Path):
        self.repo, self.commit = SOURCES[key]
        self.cache = cache / key
        self.cache.mkdir(parents=True, exist_ok=True)
        listed = self.cache / "tree.json"
        if not listed.exists():
            listed.write_bytes(_get(f"https://api.github.com/repos/{self.repo}/git/trees/{self.commit}?recursive=1"))
        self.files = {e["path"]: e["sha"] for e in json.loads(listed.read_text(encoding="utf8"))["tree"]
                      if e["path"].lower().endswith((".wav", ".flac"))}

    def find(self, pattern: str) -> list[str]:
        return _in_order(p for p in self.files if fnmatch.fnmatchcase(p, pattern))

    def get(self, path: str) -> Path:
        here = self.cache / (self.files[path] + Path(path).suffix)
        if not here.exists():
            data = _get(f"https://raw.githubusercontent.com/{self.repo}/{self.commit}/{urllib.parse.quote(path)}")
            if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != self.files[path]:
                raise SystemExit(f"{path} is not the file the commit lists")
            here.write_bytes(data)
        return here


def _get(url: str) -> bytes:
    for attempt in range(4):        # a whole fetch is thousands of files: one timed-out connection lost an hour (2026-12-22)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python"}), timeout=120) as got:
                return got.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 3:
                raise
    raise AssertionError


def heard(path: Path) -> np.ndarray:
    """A recording as (samples, 2) at `RATE`."""
    made = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"], capture_output=True, check=True)
    return np.frombuffer(made.stdout, dtype="<f4").reshape(-1, 2).astype(np.float64)


# ------------------------------------------------------------------ measuring


def weighed(clip: np.ndarray) -> np.ndarray:
    """As loud as it is to an ear, roughly (the K curve of ITU-R BS.1770)."""
    n = len(clip)
    f = np.fft.rfftfreq(n, 1 / RATE)
    high = 1 + (10 ** (4 / 20) - 1) / (1 + (1500 / np.maximum(f, 1)) ** 4)
    low = (f / 38) ** 2 / (1 + (f / 38) ** 2)
    return np.fft.irfft(np.fft.rfft(clip, axis=0) * (high * low)[:, None], n, axis=0)


def power(clip: np.ndarray, window: float) -> np.ndarray:
    """The power in windows half over each other."""
    size = max(1, int(window * RATE))
    run = np.concatenate([[0], np.cumsum((clip ** 2).mean(axis=1))])
    at = np.arange(0, max(1, len(clip) - size), size // 2 or 1)
    return (run[np.minimum(at + size, len(clip))] - run[at]) / size


def begins(clip: np.ndarray, share: float) -> int:
    loud = np.abs(clip).max(axis=1)
    return max(0, int(np.argmax(loud > share * loud.max())) - int(0.0015 * RATE))


def peaks(clip: np.ndarray, begin: float, end: float) -> tuple[np.ndarray, np.ndarray]:
    mono = clip.mean(axis=1)[int(begin * RATE):int(end * RATE)]
    mono = mono * np.hanning(len(mono))
    size = 1 << 19
    return np.fft.rfftfreq(size, 1 / RATE), np.abs(np.fft.rfft(mono, size))


def midi(hz: float) -> float:
    return 69 + 12 * np.log2(hz / 440)


def hz(pitch: float) -> float:
    return 440 * 2 ** ((pitch - 69) / 12)


def labelled(path: str) -> int | None:
    """The pitch in a file's name; its octave may be counted from anywhere."""
    told = re.search(r"@[\d.]+(?:-[\d.]+)?=([\d.]+)$", path)
    if told:
        return float(told[1]) if "." in told[1] else int(told[1])     # a pitch measured where the note was cut out
    told = re.match(r"(\d{2,3})_[A-G]s?\d\.", path.rsplit("/", 1)[-1])     # "070_As4.wav": its MIDI number
    if told:
        return int(told[1])
    told = re.match(r"([A-G])([#b])?(\d)v\d+\.", path.rsplit("/", 1)[-1])     # "A#4v1.wav": the note, then the strength
    if told:
        return 12 * (int(told[3]) + 1) + STEPS[told[1]] + {"#": 1, "b": -1, None: 0}[told[2]]
    told = re.match(r"([a-g])(b|#)?(\d)_", path.rsplit("/", 1)[-1])     # "ab2_looped_p.wav", in small letters
    if told:
        return 12 * (int(told[3]) + 1) + STEPS[told[1].upper()] + {"#": 1, "b": -1, None: 0}[told[2]]
    told = re.match(r"(\d{3})-[A-G]#?\d-|.* LEVEL\d \w+ (\d{2,3})\.", path.rsplit("/", 1)[-1])     # "027-D#1-F.flac", "... LEVEL3 CLOSE 60.flac": MIDI
    if told:
        return int(told[1] or told[2])
    told = re.match(r"([A-G])(#?)(\d)v\w+\.|\w+-\w+-([A-G])(#?)(\d)-", path.rsplit("/", 1)[-1])     # "D#1v8.flac", "Acc-ord-C#4-mf-N-N.wav"
    if told:
        letter, sharp, number = (told[1], told[2], told[3]) if told[1] else (told[4], told[5], told[6])
        return 12 * (int(number) + 1) + STEPS[letter] + (1 if sharp else 0)
    found = re.search(r"[_. ]([A-G])([#b]?)(-?\d)(?=[_.])", "_" + path.rsplit("/", 1)[-1])
    if not found:       # "sneakybass_ab2_finger_rr1.wav": in small letters, between other words
        told = re.search(r"_([a-g])(b|#)?(\d)_", path.rsplit("/", 1)[-1])
        if told:
            return 12 * (int(told[3]) + 1) + STEPS[told[1].upper()] + {"#": 1, "b": -1, None: 0}[told[2]]
    return None if not found else 12 * (int(found[3]) + 1) + STEPS[found[1]] + {"#": 1, "b": -1, "": 0}[found[2]]


def octave(clip: np.ndarray, label: int, how: str) -> tuple[int, float]:
    """How many half tones the name is off (whole octaves), and the pitch there."""
    best = None
    if how == "note":                       # every partial of it counts
        f, m = peaks(clip, 0.1, min(1.5, len(clip) / RATE))
        for k in range(-2, 4):
            base = hz(label + 12 * k)
            if not 24 < base < 4500:
                continue
            got = [m[np.abs(f - base * n) < max(1.5, base * n * 0.015)].max(initial=0) for n in range(1, 13) if base * n < 9000]
            between = [m[np.abs(f - base * (n + 0.5)) < max(1.5, base * 0.06)].max(initial=0) for n in range(1, 12) if base * n < 8500]
            score = sum(np.sqrt(got)) / np.sqrt(len(got)) - 0.9 * sum(np.sqrt(between)) / np.sqrt(max(1, len(between)))
            if best is None or score > best[0]:
                best = (score, k, base)
        f0 = best[2]
    else:
        f, m = peaks(clip, 0.03, min(1.0, len(clip) / RATE))
        for k in range(-1, 4):
            near = np.abs(f - hz(label + 12 * k)) < hz(label + 12 * k) * 0.03
            if best is None or m[near].max(initial=0) > best[0]:
                best = (m[near].max(initial=0), k, f[near][np.argmax(m[near])])
        f0 = best[2]
    return best[1], midi(f0)


def heard_pitch(seg: np.ndarray, low: int, high: int) -> float:
    """The note whose partials stand out most, with what lies between them held
    against it (an octave too high leaves the odd partials between); then how
    high exactly, from where its partials lie (the middle of the first eight,
    those within 30 dB of the strongest): Iowa's guitar is tuned 0.3 to 0.45
    of a half tone flat on its low string."""
    seg = seg * np.hanning(len(seg))
    size = 1 << 19
    f = np.fft.rfftfreq(size, 1 / RATE)
    m = np.abs(np.fft.rfft(seg, size))
    root = np.sqrt(m)

    def score(p: float) -> float:
        base = hz(p)
        got = [root[np.abs(f - base * n) < max(1.5, base * n * 0.025)].max(initial=0) for n in range(1, 11) if base * n < 9000]
        between = [root[np.abs(f - base * (n + 0.5)) < max(1.5, base * 0.05)].max(initial=0) for n in range(1, 10) if base * n < 8500]
        return sum(got) / np.sqrt(len(got)) - 0.9 * sum(between) / np.sqrt(max(1, len(between)))

    note = max(range(low, min(high, 110) + 1), key=score)
    base, found = hz(note), []
    for n in range(1, 9):
        near = np.abs(f - base * n) < base * n * 0.03
        if base * n < 12000 and near.any():
            found.append((m[near].max(), midi(f[near][np.argmax(m[near])] / n)))
    top = max(v for v, _ in found)
    return float(np.median([p for v, p in found if v > top * 10 ** (-30 / 20)]))


# Sounds whose every note is set to the pitch heard in its first half second (`heard_pitch`), not to its
# name: the six-string banjo is tuned 0.44 of a half tone over its names (35 of 48 notes more than 0.35 off).
# Not a low string: its partials lie sharp of whole multiples, and the bass guitar's E1 read 0.5 sharp.
HEARD = {"guitarbanjo"}


# A kettledrum rings as loud a fifth over its note as on it, so which is the
# note is taken from the library's own mapping (its branch `sfz`, "Timpani 2 -
# Scale" and "Timpani 1 - Roll"); how high exactly is measured there.
KETTLES = {"Timpani1B": 38.4, "Timpani1C": 41.1, "Timpani7B": 43.4, "Timpani7A": 45.9, "Timpani3B": 48.2, "Timpani3C": 49.4, "Timpani4A": 53.5,
           "Timpani5B": 57.4, "Timpani1_": 42.1, "Timpani2_": 46.0, "Timpani3_": 49.1, "Timpani4_": 52.0, "Timpani5_": 54.0}


def drum_pitch(clip: np.ndarray, named: float) -> float:
    f, m = peaks(clip, 0.15, 1.6)
    near = np.abs(midi(np.maximum(f, 1)) - named) < 0.8
    found = midi(f[near][np.argmax(m[near])])
    return found if abs(found - named) < 0.75 else named


# --------------------------------------------------------------------- making


def evened(clip: np.ndarray) -> np.ndarray:
    """A recorded roll as loud all the way.  It begins with an accent or grows
    out of nothing, and what the music says of that the player does: a snare's
    loud roll lay 9 dB under its own first stroke, so that a crescendo through
    the layers got softer."""
    loud = weighed(clip)
    size, hop = int(0.4 * RATE), int(0.1 * RATE)
    run = np.concatenate([[0], np.cumsum((loud ** 2).mean(axis=1))])
    at = np.arange(0, len(clip), hop)
    low, high = np.maximum(at - size // 2, 0), np.minimum(at + size // 2, len(clip))
    level = np.sqrt((run[high] - run[low]) / np.maximum(high - low, 1))
    whole = np.median(level[level > 0.1 * level.max()])
    # where it has not got going yet
    first = int(np.argmax(level > 0.4 * whole))
    clip, at, level = clip[at[first]:], at[first:] - at[first], level[first:]
    gain = np.clip(whole / np.maximum(level, 1e-9), 0.3, 3.0)
    return clip * np.interp(np.arange(len(clip)), at, gain)[:, None]


# ------------------------------------------------------------------ the noise
# Every recording carries its room's hiss, and every voice adds its own copy:
# three crotales struck at once had three times the hiss of one (the owner,
# 0.8.0).  So the hiss is measured in each file where nothing sounds (before
# the stroke, or after it has died away), a stroke ends where it has fallen
# into that hiss, and what is under the sound after its first moments is
# turned down where it is no louder than the hiss (`cleaned`).  Only the first
# 10 ms are left as they were: with the first 0.15 s kept, three keys struck
# five times a second (the owner's "123, 123, 123") never got past the kept
# part, so every stroke was heard with its whole hiss, three at a time, and
# the owner heard it pile up while a chord left to ring was clean (renders of
# `app/tools/sound-check.mjs ... repeat`, 2026-12-21: the room and the limiter
# added nothing).  In an attack nearly every bin is far over the hiss and is
# left alone anyway.
NOISE_KEEP = 0.01        # seconds of the attack never touched
NOISE_DEEPEST = 18       # dB the hiss is turned down at most
NOISE_ROOM = 72          # dB: hiss further under the peak than this is left alone
_W, _HOP = 2048, 512


def _frames(x: np.ndarray) -> np.ndarray:
    pad = np.concatenate([np.zeros(_W), x, np.zeros(_W)])
    n = 1 + (len(pad) - _W) // _HOP
    idx = np.arange(_W)[None, :] + _HOP * np.arange(n)[:, None]
    return np.fft.rfft(pad[idx] * np.hanning(_W), axis=1)


def _joined(spec: np.ndarray, length: int) -> np.ndarray:
    win = np.hanning(_W)
    frames = np.fft.irfft(spec, _W, axis=1) * win
    out = np.zeros(_HOP * (len(frames) - 1) + _W)
    norm = np.zeros_like(out)
    for k, f in enumerate(frames):
        out[k * _HOP:k * _HOP + _W] += f
        norm[k * _HOP:k * _HOP + _W] += win ** 2
    return (out / np.maximum(norm, 1e-9))[_W:_W + length]


def hiss_of(raw: np.ndarray) -> np.ndarray | None:
    """The hiss of a recording, as power per frequency bin of a `_W` frame:
    from before the stroke (at least 0.1 s of it) or from its last 0.4 s if
    the sound has died away there (45 dB under its peak), whichever is
    quieter.  None where there is neither."""
    mono = raw.mean(axis=1)
    peak = np.abs(mono).max()
    start = begins(raw, 0.02)
    places = []
    if start > int(0.12 * RATE):
        places.append(mono[:start - int(0.01 * RATE)])
    end = mono[-int(0.4 * RATE):]
    if len(mono) > int(1.0 * RATE) and np.sqrt(np.mean(end ** 2)) < peak * 10 ** (-45 / 20):
        places.append(end)
    if not places:
        return None
    quiet = min(places, key=lambda x: np.mean(x ** 2))
    if len(quiet) < _W:
        return None
    return np.mean(np.abs(_frames(quiet)[2:-2]) ** 2, axis=0) if len(quiet) > 2 * _W else np.mean(np.abs(_frames(quiet)) ** 2, axis=0)


def hiss_level(hiss: np.ndarray) -> float:
    """The hiss as the power of a signal (mean square), from its spectrum."""
    return float(2 * hiss.sum() / (_W * np.sum(np.hanning(_W) ** 2)))


def cleaned(clip: np.ndarray, hiss: np.ndarray | None) -> np.ndarray:
    """`clip` with what lies no higher than the hiss turned down, after its
    first `NOISE_KEEP` s, by at most `NOISE_DEEPEST` dB; bins well above the
    hiss are left as they are.  Nothing is done where the hiss is more than
    `NOISE_ROOM` dB under the peak."""
    if hiss is None:
        return clip
    peak = np.abs(clip).max()
    if 10 * np.log10(hiss_level(hiss) + 1e-30) < 20 * np.log10(peak + 1e-12) - NOISE_ROOM:
        return clip
    keep = int(NOISE_KEEP * RATE)
    out = clip.copy()
    floor = 10 ** (-NOISE_DEEPEST / 20)
    for ch in range(clip.shape[1]):
        spec = _frames(clip[:, ch])
        power = np.abs(spec) ** 2
        smooth = power.copy()
        for k in range(1, len(smooth)):          # what is heard, not one frame's luck
            smooth[k] = 0.6 * smooth[k - 1] + 0.4 * power[k]
        gain = np.sqrt(np.clip(1 - 2.0 * hiss[None, :] / np.maximum(smooth, 1e-30), floor ** 2, 1))
        for k in range(1, len(gain)):            # opens at once, closes slowly
            gain[k] = np.maximum(gain[k], gain[k - 1] * 0.85)
        # frames whose centre lies in the kept attack are not touched, and the change comes in over 0.1 s
        centre = (np.arange(len(gain)) * _HOP - _W + _W / 2) / RATE
        come = np.clip((centre - NOISE_KEEP) / 0.03, 0, 1)[:, None]
        gain = 1 - come * (1 - gain)
        out[:, ch] = _joined(spec * gain, len(clip))
    out[:keep] = clip[:keep]
    edge = min(int(0.02 * RATE), len(clip) - keep)
    if edge > 0:
        mix = np.linspace(0, 1, edge)[:, None]
        out[keep:keep + edge] = clip[keep:keep + edge] * (1 - mix) + out[keep:keep + edge] * mix
    return out


def trimmed(clip: np.ndarray, sound: Is, held: bool, hiss: np.ndarray | None = None) -> np.ndarray:
    clip = clip[begins(clip, 0.06 if held and sound.pitch else 0.02):]
    if held:
        # as far as it goes on sounding
        going = power(clip, 0.2)
        going = np.max([np.roll(going, n) for n in range(-3, 4)], axis=0)       # a ratchet is silent between its teeth
        over = np.nonzero(going > 0.2 * np.median(going[going > 0.05 * going.max()]))[0]
        clip = clip[:min(int((over[-1] * 0.1 + 0.1) * RATE), int((sound.held + sound.even) * RATE))]
        if sound.even:
            clip = evened(clip)[:int(sound.held * RATE)]
        tail = 0.03
    else:
        going = power(clip, 0.05)
        # where it has fallen to 6 dB over the hiss, if that comes before 55 dB under its loudest
        under = going.max() * 10 ** -5.5 if hiss is None else max(going.max() * 10 ** -5.5, hiss_level(hiss) * 10 ** 0.6)
        over = np.nonzero(going > under)[0]
        clip = clip[:min(int((over[-1] * 0.025 + 0.05) * RATE), int(sound.long * RATE))]
        tail = min(1.5, 0.3 * len(clip) / RATE)
    size = int(tail * RATE)
    clip = clip.copy()
    clip[-size:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, size)))[:, None]
    start = int(0.001 * RATE)
    clip[:start] *= np.linspace(0, 1, start)[:, None]
    return clip


def planned(name: str, sound: Is, libraries) -> list[tuple]:
    """Which files a sound is made of, in the order its clips lie in the file:
    (layer, of how many, held, library, path, [(library, path) of the other
    microphones added]).  Reads no audio; `make` and the session check
    (`sessions`) both go by it, so what is checked is what is made."""
    out = []
    layers = [(k, len(sound.hits), p, False) for k, p in enumerate(sound.hits)] + [(k, len(sound.rolls), p, True) for k, p in enumerate(sound.rolls)]
    for k, of, pattern, held in layers:
        close, *others = pattern.split(" + ")
        found = []
        for one in close.split(" | "):
            side = one[0] if one[0] in "<>" else ""
            library, rest = one.lstrip("<>").split(":", 1)
            files = [f for f in libraries[library].find(rest) if not any(fnmatch.fnmatchcase(f.rsplit("/", 1)[-1], x) for x in sound.leave)]
            if not files:
                raise SystemExit(f"{name}: nothing is called {one}")
            found += [(library, side + path) for path in files]
        # another microphone may be "a | b" as the first is, and "<" or ">" before it puts it on one side only
        rooms = [(alts[0].lstrip("<>").split(":", 1)[0], [(one[0] if one[0] in "<>" else "") + path for one in alts for path in
                  libraries[one.lstrip("<>").split(":", 1)[0]].find(one.lstrip("<>").split(":", 1)[1])])
                 for alts in (room.split(" | ") for room in others)]
        seen: dict = {}
        for n, (library, path) in enumerate(found):
            key = labelled(path) if sound.pitch and sound.pitch != "drum" else re.search(r"/(Timpani\w\w)", path)[1] if sound.pitch else 0
            if sound.pitch == "drum" and key not in KETTLES:
                continue
            if seen.setdefault(key, 0) >= sound.each:
                continue
            seen[key] += 1
            out.append((k, of, held, library, path, [(key_, room[n]) for key_, room in rooms]))
    return out


# Sounds whose notes are played back at the pitch measured in each (`tuning`), not the one named: good-sounds'
# trumpet lies -42 to +27 cents off its names, note by note (IRCAM's 13 at most, retuned by IRCAM).
TUNED = {"trumpetthird", "piccolo", "saxophonesopranosecond", "oboethird"}


def tuning(clip: np.ndarray, near: float) -> float:
    """How high a held note is, in half tones: where its strong partials lie
    (the middle of the first eight within 30 dB of the strongest), measured
    from 0.3 s to 1.3 s, past the attack."""
    seg = clip.mean(axis=1)[int(0.3 * RATE):int(1.3 * RATE)]
    seg = seg * np.hanning(len(seg))
    size = 1 << 19
    f, m = np.fft.rfftfreq(size, 1 / RATE), np.abs(np.fft.rfft(seg, size))
    base, found = hz(near), []
    for n in range(1, 9):
        close = np.abs(f - base * n) < base * n * 0.03
        if base * n < 12000 and close.any():
            found.append((m[close].max(), midi(f[close][np.argmax(m[close])] / n)))
    top = max(v for v, _ in found)
    return float(np.median([p for v, p in found if v > top * 10 ** (-30 / 20)]))


# What in a file's name says which note, how hard and which take: taken out,
# what is left says which recording session (instrument, mallet, way of
# playing, microphones) it is.  Digits joined to a word stay ("Cowbell1",
# "Timpani7A", "17crash": which instrument), standalone numbers go (takes,
# MIDI numbers, velocity ranges).
_NOTE = re.compile(r"(?<![a-z0-9])([a-g](#|b|s)?-?\d([a-g](#|b|s)?-?\d)?|\d+)(?![a-z0-9])", re.IGNORECASE)     # "C6B6": an octave of notes
_HOW_HARD = re.compile(r"(?<![a-z0-9])((p{1,4}|mp|mf|f{1,4}|soft|med|medium|loud|quiet)\d*|v\d*|vl\d*|rr\d*|r\d+|dl\d*)(?![a-z0-9])", re.IGNORECASE)
# What else in a file's name is which note or which take, for the sounds whose
# libraries name it their own way: these differ from file to file of one session.
TAKES = {
    "timpani": r"timpani\d\w?",        # the drum and its tuning: a set of timpani is several drums
    "timpanisecond": r"timpani\d\w?",
    "kalimba": r"k\d+(alt)?",          # the tine ("k9alt": another take of tine 9)
    "glasses": r"glass\d",             # each glass its own notes
    "maracas": r"maraca\d",            # takes, numbered
    "clashshut": r"short\d",           # takes, numbered
    "bassrub": r"rub\d+",              # VCSL numbers its three rubs; used as three strengths
    "flexatone": r"flexatone\d",       # two takes
    "pianogrand": r"[a-g]?#?\d+v\d+",  # "D#1v8": note and layer joined
    "pianouprighthome": r"[a-g]?#?\d+v[hl]",
    "pianobright": r"level\d",         # its five strengths
    "pianosoft": r" [a-g]$",           # "A-1": what is left of a note in the octave under 0
    "pianoupright": r" [a-g]$",
    "accordionconcert": r" (n|t\d+[ud])$",    # "T17u": IRCAM retuned it 17 cents up, "N": not retuned
    # Iowa's runs: a file to a string and stretch of notes, and a note taken from one string only (`IowaRuns`)
    **{name: r"sul ?[a-g](?: (?:[a-g]b?\d)+)?" for name in ("guitar", "violinsolo", "violinsolopizz", "violasolo", "violasolopizz")},
    "contrabasssolo": r"\b(down|up)\b",  # down and up bow: takes of one stroke
    "guitarelectric": r"\bs\d\b",        # the string: each note was recorded on one string only
    # brass (2026-12-22): IRCAM's retuning ("T23u", "N" for none); Iowa's octave to a file ("C4B4")
    **{name: r" (n|t\d+[ud])( r\d+[ud])?$" for name in ("trumpet", "horn", "trombone", "tuba")},
    **{name: r" (?:[a-g]b?\d){1,2}$" for name in ("trumpetsecond", "trumpetvibrato", "trombonesecond", "trombonebass", "tubasecond")},
    "steelpan": r"[a-g]?[#b]?\d+v\d",  # "A#4v1": note and strength in one word (what of the note is left)
    "bassconcert": r"vel\d+",           # pjcohen's levels
    **dict.fromkeys(("udulow", "uduhigh", "udubend", "udushell"), r"\d$"),     # pjcohen's takes ("UduLow1")
}
# Naked Drums names a take by a word and a code of its own ("_one-H2DR"; `naked`)
TAKES.update(dict.fromkeys([name for name in SOUNDS if name.startswith("naked")], r"\b(one|two|three|four|five|six|seven|eight|nine|ten)( [a-z0-9]{1,4})?\b"))


def session(step: tuple, name: str = "") -> str:
    """The recording session a planned clip (`planned`) comes from: library,
    folder and the file's name without note, strength or take, and the same of
    each microphone added to it."""
    def one(library: str, path: str) -> str:
        path = path.split("@")[0]
        folder, _, file = path.rpartition("/")
        folder = re.sub(r"/rr\d+$", "", folder)        # a folder of each take (Unruly Drums)
        stem = file.rsplit(".", 1)[0] if "." in file[-6:] else file
        stem = _HOW_HARD.sub("", _NOTE.sub("", stem.replace("_", " ").replace(".", " ").replace("-", " ")))
        return f"{library}:{folder}/{' '.join(stem.lower().split())}"
    found = " + ".join([one(step[3], step[4])] + [one(lib, path) for lib, path in step[5]])
    return " ".join(re.sub(TAKES[name], "", found, flags=re.IGNORECASE).split()) if name in TAKES else found


# Stereo and microphones (the owner, 2026-12-22: the best quality there is; merged that day).
#
# A sound is made in stereo when its recordings are: a file whose two sides differ (their difference more than
# 40 dB under their sum, `two_sides`) keeps both, and a sound with any such file is stereo throughout (`Is(stereo=)`
# says so outright: True, or False to make it mono).  A spaced pair is not summed into one any more, so its sides
# cannot cancel; the checks measure each side, or the two by their powers added, which cannot cancel either.
# Iowa's "stereo" files of 1997-2003 (brass, winds, marimba, crotales) hold one side twice: mono.
#
# Adding microphones can cancel: a piano's left and right summed lost 9 dB in all and 13.5 dB in one third of an
# octave, a saxophone 18.5 (2026-12-22, `summed_loss`).  Where a file of a sound loses more than `SUM_ROOM` dB in a
# third-octave band to the sum of its microphones (side by side, the worse side), against their powers added
# (unrelated parts lose nothing, alike ones gain 3 dB), a sound made mono takes its first microphone.  A sound made
# in stereo keeps all its microphones and is only told: every such sound is a drum kit's, close microphones and the
# pair over the kit, which its makers mix just so and every recorded kit sounds of.  Fifteen lose 6.4 to 14.1 dB in
# one third-octave (2026-12-22); the close microphone alone made them mono and dry, the overheads alone took 4.6 dB
# off one kick's 30-120 Hz against the whole.  Where a sound
# is made mono from two sides that lose as much, it takes the side louder over all its files.  `Is(mic=)` takes
# one side outright.  These replace the three ways the branches had of taking one microphone (keyboards'
# `one_mic`, strings' and Freesound's `ONE_MIC`, mallets' `mic=0`), all for spaced pairs now kept in stereo.
SUM_ROOM = 6.0
_THIRDS = 80 * 2 ** (np.arange(0, 24) / 3)


def _thirds(x: np.ndarray) -> np.ndarray:
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.array([spec[(f >= b * 2 ** (-1 / 6)) & (f < b * 2 ** (1 / 6))].sum() for b in _THIRDS]) + 1e-20


def sum_loss(parts: list[np.ndarray]) -> float:
    """dB the worst third-octave band of the parts' sum lies under their
    powers added (bands within 30 dB of the loudest), over the first 1.5 s."""
    n = min(len(x) for x in parts)
    parts = [x[:min(n, int(1.5 * RATE))] for x in parts]
    alone = np.sum([_thirds(x) for x in parts], axis=0)
    there = alone > alone.max() * 1e-3
    return float(np.min(10 * np.log10(_thirds(np.sum(parts, axis=0))[there] / alone[there])))


def two_sides(raw: np.ndarray) -> bool:
    """Whether a file's two sides are two (their difference more than 40 dB
    under their sum), not one side twice."""
    return float(np.sum((raw[:, 0] - raw[:, 1]) ** 2)) > 1e-4 * float(np.sum((raw[:, 0] + raw[:, 1]) ** 2))


def _source(step: tuple, sound: Is, libraries) -> tuple[np.ndarray, list[np.ndarray]]:
    """A step's recording as heard, cut where its name says, one side where it
    says (`<` left, `>` right: the other silenced; `Is(mic=)` the one side on
    both), its low rumble cut (`LOW_CUT`); and its other microphones."""
    library, path, rooms = step[3], step[4], step[5]

    def one(library: str, path: str) -> np.ndarray:
        raw = heard(libraries[library].get(path.split("@")[0].lstrip("<>")))
        if path[0] in "<>":
            raw[:, 1 if path[0] == "<" else 0] = 0
        return raw

    raw = one(library, path)
    if sound.mic is not None:
        raw = raw[:, [sound.mic, sound.mic]]
    if "@" in path:
        begin, _, end = path.split("@")[1].split("=")[0].partition("-")
        raw = raw[int(float(begin) * RATE):int(float(end) * RATE) if end else None]
    others = [one(key, room) for key, room in rooms]
    if sound.name in LOW_CUT:
        raw, others = low_cut(raw, LOW_CUT[sound.name]), [low_cut(o, LOW_CUT[sound.name]) for o in others]
    return raw, others


def summed_loss(sound: Is, plan: list, libraries) -> tuple[float, float, int, bool]:
    """The worst `sum_loss` over a sound's files: of its microphones added
    (each side on its own), and (a sound made mono) of its two sides; which
    side is the louder over them all; and whether any file has two sides."""
    mics = sides = 0.0
    side = np.zeros(2)
    stereo = False
    for step in plan:
        raw, others = _source(step, sound, libraries)
        start = begins(raw, 0.02)
        if others:
            for ch in (0, 1):
                parts = [x[start:, ch] for x in [raw, *others] if np.any(x[start:, ch])]
                if len(parts) > 1:
                    mics = min(mics, sum_loss(parts))
            n = min(len(raw), *(len(o) for o in others))
            raw = raw[:n] + sum(o[:n] for o in others)
        if two_sides(raw):
            stereo = True
            if sound.stereo is False:
                sides = min(sides, sum_loss([raw[start:, 0], raw[start:, 1]]))
            side += np.mean(raw[start:start + int(1.5 * RATE)] ** 2, axis=0)
    return mics, sides, int(np.argmax(side)), stereo


def make(name: str, sound: Is, libraries: dict[str, Library], say: bool) -> dict:
    clips, pile, at = [], [], 0.0
    off: list[int] = []
    sound.name = name
    plan = planned(name, sound, libraries)
    mics, sides, side, two = summed_loss(sound, plan, libraries)
    stereo = two if sound.stereo is None else sound.stereo
    first_mic, one_side = mics < -SUM_ROOM and not stereo, (side if sides < -SUM_ROOM else None)
    if mics < -SUM_ROOM and stereo:
        print(f"    {name}: its microphones mixed as its makers mix them (the sum lost {-mics:.1f} dB)")
    if first_mic or one_side is not None:
        print(f"    {name}: " + ", ".join((["its first microphone only (the sum lost %.1f dB)" % -mics] if first_mic else []) +
                                     (["its %s side only (the two lost %.1f dB)" % (("left", "right")[side], -sides)] if one_side is not None else [])))
    if first_mic:
        plan = [step[:5] + ([],) for step in plan]
    for k, of, held, library, path, rooms in plan:
        key = labelled(path) if sound.pitch and sound.pitch != "drum" else re.search(r"/(Timpani\w\w)", path)[1] if sound.pitch else 0
        raw, others = _source((k, of, held, library, path, rooms), sound, libraries)
        for n, over in enumerate(others):
            # each microphone at 0.7: two added are as they always were (until 2026-12-22 a third took the first
            # to 0.49)
            raw = raw[:min(len(raw), len(over))] * (0.7 if n == 0 else 1) + over[:min(len(raw), len(over))] * 0.7
        if one_side is not None:
            raw = np.repeat(raw[:, one_side:one_side + 1], 2, axis=1)
        pitch = None
        if sound.pitch == "drum":
            pitch = drum_pitch(raw[begins(raw, 0.05):], KETTLES[key])
        elif sound.pitch == "named":
            pitch = (labelled(path) + sound.up, 0)
        elif sound.pitch:
            octaves, pitch = octave(raw[begins(raw, 0.05):], labelled(path), sound.pitch)
            if name in TUNED:       # in the octave the sound is pinned to, where it is (a vote of one note can be wrong)
                pitch = tuning(raw[begins(raw, 0.05):], labelled(path) + (12 * octaves if sound.octaves is None else sound.octaves))
            off.append((f"{library}:{path.rsplit('/', 1)[0] if '/' in path else ''}", octaves))
            pitch = (labelled(path), pitch)
            if name in HEARD:
                start = begins(raw, 0.05)
                pitch = (labelled(path), heard_pitch(raw[start + int(0.02 * RATE):start + int(0.5 * RATE)].mean(axis=1), round(labelled(path)) - 2 + octaves * 12, round(labelled(path)) + 2 + octaves * 12))
        hiss = hiss_of(raw)
        clip = cleaned(trimmed(raw, sound, held, hiss), hiss)
        if not stereo:
            clip = np.repeat(clip.mean(axis=1, keepdims=True), 2, axis=1)
        peak = np.abs(clip).max()
        clip = clip * (0.8 / peak)
        # a stroke by its loudest moment, what goes on by how it goes on
        going = power(weighed(clip), 0.3) if held else power(weighed(clip), 0.08)
        loud = 1.5 * np.sqrt(np.median(going[going > 0.1 * going.max()])) if held else np.sqrt(going.max())
        clips.append([at, len(clip) / RATE, round(127 * (k + 0.5) / of), held, pitch, 0.18 / loud * sound.loud * (sound.roll if held else 1)])
        pile += [clip, np.zeros((int(GAP * RATE), 2))]
        at += len(clip) / RATE + GAP
        at = round(at * RATE) / RATE
        if say:
            print("   ", path.rsplit("/", 1)[-1], f"{len(clip) / RATE:.2f} s, gain {clips[-1][5]:.2f}", "" if pitch is None else pitch)
    if sound.pitch == "named":
        for c in clips:
            c[4] = c[4][0]
    if off:
        # each folder of each library counts its octaves its own way: two libraries, or two organs of one, do not agree
        whole = {key: 12 * max(set(of), key=of.count) for key in {k for k, _ in off} for of in [[o for k, o in off if k == key]]}
        if sound.octaves is not None:
            whole = {key: sound.octaves for key in whole}
        for c, (layer, _) in zip([c for c in clips if c[4] is not None], off):
            label, there = c[4]
            fine = there - (label + whole[layer])
            # a name is believed but for its octave; a bar is as high as it is
            if name in HEARD:       # what it was heard at, but for its octave (the vote above settles that)
                fine = (fine + 6) % 12 - 6
            c[4] = label + whole[layer] - (12 if sound.pitch == "chime" else 0) + (fine if (sound.pitch == "bar" or name in HEARD or name in TUNED) and abs(fine) < 0.6 else 0)
        wrong = sum(o * 12 != whole[k] for k, o in off)
        said = ", ".join(f"{folder.rsplit('/', 1)[-1]} {w:+d}" for folder, w in sorted(whole.items()))
        print(f"    {name}: named {said} half tones off" + (f", {wrong} of {len(off)} heard otherwise" if wrong else ""))
    if sound.pitch and sound.pitch != "drum":
        odd = coloured(clips, pile, name)
        if odd:
            keep = [k for k in range(len(clips)) if k not in odd]
            plan = [plan[k] for k in keep]
            clips, pile = [clips[k] for k in keep], [x for k in keep for x in (pile[2 * k], pile[2 * k + 1])]
            at = 0.0
            for c, clip in zip(clips, pile[::2]):
                c[0] = at
                at = round((at + len(clip) / RATE + GAP) * RATE) / RATE
    data = np.concatenate(pile)
    channels = 2 if stereo else 1
    whole = written(name, data if stereo else data[:, :1])
    parts = parted(name, data if stereo else data[:, :1], [(int(round(c[0] * RATE)), int(round(c[1] * RATE)), c[2], c[3], c[4]) for c in clips])
    print(f"{name}: {len(clips)} recordings, {at:.0f} s, {len(whole) / 1e6:.1f} MB, {len(parts)} parts")
    return {"from": [" + ".join(f"{lib}:{path}" for lib, path in [(one[3], one[4]), *one[5]]) for one in plan],
            "sum": hashlib.sha256(whole).hexdigest(), "bytes": len(whole), "channels": channels,
            "release": sound.release, **({"ring": sound.ring} if sound.ring else {}),
            "clips": [[round(a, 4), round(n, 3), level, int(held), round(p, 2) if p is not None else None, round(g, 3)] for a, n, level, held, p, g in clips],
            "parts": parts}


def built(name: str) -> Path:
    """Where a sound's file is, once made."""
    return OUT / f"{name}.flac"


def written(name: str, data: np.ndarray, path: Path | None = None) -> bytes:
    """A sound's samples (frames, channels; floats at `RATE`) written as FLAC,
    48 kHz and 24 bits, and its bytes.  The same samples give the same bytes
    (no metadata, `bitexact`), so a sound not made again keeps its sum.  24
    bits put the quantisation 144 dB under full scale, far under any
    recording's own noise floor.
    Lossless: what the device decodes is what was made, sample for sample, at
    the AudioContext's own rate (the owner, 2026-12-22: "real recordings in
    full lossless quality"; 0.8 sent Opus at 64-96 kbps, some decoded at 24
    or 32 kHz)."""
    path = path or built(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = np.clip(data, -1.0, 1.0).astype("<f4").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", str(data.shape[1]), "-i", "-", "-map_metadata", "-1",
                    "-fflags", "+bitexact", "-flags", "+bitexact", "-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24",
                    "-compression_level", "8", str(path)], input=raw, check=True)
    return path.read_bytes()


# ------------------------------------------------------------------ in parts

# What a device fetches, keeps and decodes is a sound's *parts*, not its
# whole file (2026-12-23): decoded (float32, every channel) the whole set is
# 8.2 GB and a dense orchestral piece's sounds 1.1 GB, which a tablet's
# WebView cannot hold, while the notes of that piece choose about 0.4 GB of
# recordings (`app/src/lib/samples.ts` keeps only those, and of each only as
# much as is played).  A part holds the takes of one or more neighbouring
# notes of one layer: the clips sorted by held, level and pitch, a note's
# takes never split (all of them are wanted: one is chosen at random each
# time), and notes added until the part is `PART_LEAST` bytes decoded (1 MB:
# about 5 s of mono, a grand piano's note in stereo).  A
# sound under twice that is one part.  The whole file is still written: the
# measuring tools read it, and its sum names the sound to `sounds.check.json`.
# Each part is the same samples (sample for sample: FLAC, 24 bits), each clip
# set at a whole millisecond (`PART_STEP` samples) with `GAP` of silence
# after it, so that where a clip lies in its part is exact in the index.
PART_LEAST = 1e6
PART_STEP = 48


def parts_of(clips: list, channels: int) -> list[list[int]]:
    """Which clips go into which part, in order: lists of clip numbers.
    `clips`: (start, length in samples, level, held, pitch)."""
    order = sorted(range(len(clips)), key=lambda k: (clips[k][3], clips[k][2], -1.0 if clips[k][4] is None else clips[k][4], k))
    notes: list[list[int]] = []
    for k in order:
        last = notes[-1][0] if notes else None
        if last is not None and clips[last][3] == clips[k][3] and clips[last][2] == clips[k][2] and \
                (clips[k][4] is None) == (clips[last][4] is None) and (clips[k][4] is None or abs(clips[k][4] - clips[last][4]) < 0.5):
            notes[-1].append(k)
        else:
            notes.append([k])
    size = lambda ks: sum(clips[k][1] + GAP * RATE for k in ks) * channels * 4
    if size(order) <= 2 * PART_LEAST:
        return [order]
    out: list[list[int]] = []
    layers: dict[tuple, list[list[int]]] = {}
    for note in notes:
        layers.setdefault((clips[note[0]][3], clips[note[0]][2]), []).append(note)
    for of in layers.values():
        mine, now = [], []
        for note in of:
            now += note
            if size(now) >= PART_LEAST:
                mine.append(now)
                now = []
        if now:
            # a short last part of a layer joins the one before
            if mine and size(now) < PART_LEAST / 2:
                mine[-1] += now
            else:
                mine.append(now)
        out += mine
    return out


def parts_again(name: str, one: dict, whole: Path) -> list:
    """A sound's parts cut from its whole file as made before, by the index's
    clips (`--parts-from`): the same samples, as FLAC holds them exactly."""
    if hashlib.sha256(whole.read_bytes()).hexdigest() != one["sum"]:
        raise SystemExit(f"{whole} is not the file the index names")
    got = subprocess.run(["ffmpeg", "-v", "error", "-i", str(whole), "-f", "f32le", "-"], capture_output=True, check=True)
    data = np.frombuffer(got.stdout, dtype="<f4").reshape(-1, one["channels"]).astype(np.float64)
    return parted(name, data, [(int(round(c[0] * RATE)), int(round(c[1] * RATE)), c[2], c[3], c[4]) for c in one["clips"]])


def part_path(name: str, n: int) -> Path:
    """Where a sound's part is, once made."""
    return OUT / "parts" / f"{name}.{n}.flac"


def parted(name: str, data: np.ndarray, clips: list) -> list:
    """A sound's parts written (`part_path`) and listed for the index: [sha256,
    bytes, [[clip, second it starts at in the part], ...]].  `data`: the
    whole sound's samples (frames, channels); `clips`: (start, length in
    samples, level, held, pitch)."""
    for old in (OUT / "parts").glob(f"{name}.*.flac") if (OUT / "parts").is_dir() else []:
        if re.fullmatch(re.escape(name) + r"\.\d+\.flac", old.name):
            old.unlink()
    out = []
    for n, ks in enumerate(parts_of(clips, data.shape[1])):
        pile, at, where = [], 0, []
        for k in ks:
            start, length = clips[k][0], clips[k][1]
            where.append([k, round(at / RATE, 3)])
            pile.append(data[start:start + length])
            step = length + int(GAP * RATE)
            step = -(-step // PART_STEP) * PART_STEP
            pile.append(np.zeros((step - length, data.shape[1])))
            at += step
        made = written(name, np.concatenate(pile), part_path(name, n))
        out.append([hashlib.sha256(made).hexdigest(), len(made), where])
    return out


# ------------------------------------------------------------ across the keys

# A pitched sound's notes were each recorded alone, and neighbouring
# recordings can differ in colour as two mallets do: the owner heard
# glockenspiel, kalimba, hand bells, marimbas and harpsichord change from
# key to key ("every hit sounds different"), and `tools/sound_audit.py`
# measured 8 to 27 dB between the harmonic bands of neighbouring keys played
# from two recordings against 1 to 3 dB between two keys of one recording.
# So each struck recording's balance of harmonic bands (the fundamental,
# 2-3, 4-8, 9 and up, in its first 0.35 s) is brought to within `COLOUR_ROOM`
# dB of the middle of its neighbours' (two recordings each side), by a gentle equaliser (straight
# in log frequency between the bands' middles), at most `COLOUR_MOST` dB a
# pass.  9 dB left 17 to 27 dB between some neighbours (a recording struck
# where a partial has a node), so 15.
COLOUR_BANDS = [(0.7, 1.4), (1.4, 3.5), (3.5, 8.5), (8.5, 1e9)]
COLOUR_ROOM = 1.5
COLOUR_MOST = 15.0
COLOUR_ODD = 8.0


def colour_of(clip: np.ndarray, pitch: float) -> np.ndarray:
    """dB of each harmonic band of the whole, over the first 0.35 s (nan where
    a band begins past 19 kHz)."""
    seg = clip[:int(0.35 * RATE)]
    # each side by its power, the two added: a spaced pair added cancels by key (2026-12-22)
    spec = np.sum(np.abs(np.fft.rfft(seg * np.hanning(len(seg))[:, None], axis=0)) ** 2, axis=1)
    f = np.fft.rfftfreq(len(seg), 1 / RATE)
    f0 = hz(pitch)
    e = np.array([spec[(f >= lo * f0) & (f < min(hi * f0, 20000))].sum() for lo, hi in COLOUR_BANDS]) + 1e-30
    db = 10 * np.log10(e / e.sum())
    # a band far under the strongest counts as 40 dB under it, so that a recording that has next to nothing
    # there is still held against its neighbours that do (a vibraphone's 60 and 64: -5 and -43 dB)
    db = np.maximum(db, db.max() - 40)
    db[np.array([lo * f0 for lo, _ in COLOUR_BANDS]) > 19000] = np.nan
    return db


def equalised(clip: np.ndarray, pitch: float, by: np.ndarray) -> np.ndarray:
    """`clip` with each harmonic band moved by `by` dB, straight in log
    frequency between the bands' middles and flat past the outer ones."""
    centres = np.log2([np.sqrt(lo * min(hi, 20)) * hz(pitch) for lo, hi in COLOUR_BANDS])
    n = len(clip)
    f = np.fft.rfftfreq(n, 1 / RATE)
    gain = 10 ** (np.interp(np.log2(np.maximum(f, 1.0)), centres, by) / 20)
    return np.stack([np.fft.irfft(np.fft.rfft(clip[:, ch]) * gain, n) for ch in range(clip.shape[1])], axis=1)


def coloured(clips: list, pile: list, name: str = "") -> set[int]:
    """Each layer's struck pitched recordings evened in colour across the
    keys, in place (`pile` holds clip, gap, clip, gap ...); three times, as moving
    one band moves the others' share of the whole.  Returns the clips still
    more than `COLOUR_ODD` dB off their neighbours where the keys either side
    are recorded within two half tones: those are better left out, a
    neighbour stretched a half tone or two, than heard as another mallet (the
    owner: "find out yourself if there are two samples in the same")."""
    for _ in range(3):
        _coloured(clips, pile, name)
    odd = set()
    for level in {c[2] for c in clips if not c[3]}:
        at = sorted((k for k, c in enumerate(clips) if not c[3] and c[2] == level and c[4] is not None), key=lambda k: clips[k][4])
        if len(at) < 5:
            continue
        off = _off(clips, pile, at)
        for j in range(1, len(at) - 1):
            if np.nanmax(np.abs(off[j])) > COLOUR_ODD and clips[at[j + 1]][4] - clips[at[j - 1]][4] <= 4.5 and j - 1 not in {at.index(o) for o in odd if o in at}:
                odd.add(at[j])
    if odd:
        print(f"    {name}: {len(odd)} recordings left out, unlike their neighbours: {sorted(round(clips[k][4]) for k in odd)}")
    return odd


def _off(clips: list, pile: list, at: list[int]) -> np.ndarray:
    """How far each recording's harmonic bands lie from the middle of its
    neighbours' (two each side, in order of pitch), in dB."""
    colours = np.array([colour_of(pile[2 * k], clips[k][4]) for k in at])
    off = np.full_like(colours, np.nan)
    for band in range(len(COLOUR_BANDS)):
        seen = ~np.isnan(colours[:, band])
        if seen.sum() < 3:
            continue
        y = colours[seen, band]
        off[seen, band] = np.array([np.median(y[max(0, j - 2):j + 3]) for j in range(len(y))]) - y
    return off


def _coloured(clips: list, pile: list, name: str) -> None:
    for level in {c[2] for c in clips if not c[3]}:
        # in order of pitch: Iowa's files come A5, A6, A7, Ab5 ..., and their neighbours in the file are octaves apart
        at = sorted((k for k, c in enumerate(clips) if not c[3] and c[2] == level and c[4] is not None), key=lambda k: clips[k][4])
        if len(at) < 3:
            continue
        colours = np.array([colour_of(pile[2 * k], clips[k][4]) for k in at])
        by = np.zeros_like(colours)
        for band in range(len(COLOUR_BANDS)):
            seen = ~np.isnan(colours[:, band])
            if seen.sum() < 3:
                continue
            y = colours[seen, band]
            # the middle of its neighbours (two each side), which one odd recording cannot pull
            line = np.array([np.median(y[max(0, j - 2):j + 3]) for j in range(len(y))])
            off = line - y
            by[seen, band] = np.clip(np.sign(off) * np.maximum(np.abs(off) - COLOUR_ROOM, 0), -COLOUR_MOST, COLOUR_MOST)
        moved = 0
        for j, k in enumerate(at):
            if np.abs(by[j]).max() > 0:
                # as loud as it was (the colour changes, not the loudness: kept to the peak instead, the
                # glockenspiel's top notes came out 8 dB quieter than the ones under them), and not past 0.95
                was = first_loudness(pile[2 * k], False)
                pile[2 * k] = equalised(pile[2 * k], clips[k][4], by[j])
                pile[2 * k] *= min(10 ** ((was - first_loudness(pile[2 * k], False)) / 20), 0.95 / max(np.abs(pile[2 * k]).max(), 1e-9))
                moved += 1
        if moved:
            print(f"    {name}: colour of {moved} of {len(at)} recordings evened (layer {level}), at most {np.abs(by).max():.1f} dB")



def first_loudness(clip: np.ndarray, held: bool) -> float:
    """dB of a clip as it is first heard, K-weighted: the first 300 ms of a
    stroke, of a held note the 0.5 s after its first 0.1 s (its attack)."""
    begin, end = (int(0.1 * RATE), int(0.6 * RATE)) if held else (0, int(0.3 * RATE))
    part = weighed(np.concatenate([clip[begin:end], np.zeros((int(0.05 * RATE), clip.shape[1]))]))[:end - begin]
    return 10 * np.log10(max(float(np.mean(part ** 2)), 1e-12))


def evened_across(pitches: list[float], loud: list[float], room: float | None = None) -> list[float]:
    """How many dB to move each clip of one layer by, so that the keyboard goes
    from one key to the next without a jump: each clip is brought to within
    `room` dB of a smooth line through all of them (a second-order fit of
    loudness on pitch, which keeps a register's own colour, louder low or
    high), never further than it was."""
    room = EVEN_ROOM if room is None else room
    if len(pitches) < 3:
        return [0.0] * len(pitches)
    x, y = np.array(pitches, dtype=float), np.array(loud, dtype=float)
    # a curve only where there are enough recordings to hold it: with six, a glockenspiel's top C bent it
    # 6 dB under the C below (2026-12-21)
    line = np.polyval(np.polyfit(x, y, 2 if len(x) >= 9 else 1), x)
    off = y - line
    return [float(v) for v in np.clip(off, -room, room) - off]


def even_keys(name: str, made: dict, audio: np.ndarray | None = None) -> dict:
    """`made` with each pitched clip's gain moved so that loudness runs evenly
    across the keyboard within each layer (`evened_across`).  The layers keep
    their difference: each is fitted on its own."""
    clips = made["clips"]
    audio = heard(built(name)) if audio is None else audio
    loud = [first_loudness(audio[int(round(c[0] * RATE)):int(round((c[0] + c[1]) * RATE))] * c[5], bool(c[3])) for c in clips]
    # takes of one stroke, played in turn, as loud as each other: a bell tree's
    # strokes lay 13 dB apart, every other stroke a jump (2026-12-21)
    for held in (0, 1):
        for level in {c[2] for c in clips if c[3] == held and c[4] is None}:
            at = [k for k, c in enumerate(clips) if c[3] == held and c[2] == level and c[4] is None]
            if len(at) > 1:
                middle = float(np.median([loud[k] for k in at]))
                for k in at:
                    by = float(np.clip(middle - loud[k], -12, 12)) if abs(middle - loud[k]) > EVEN_ROOM else 0.0
                    clips[k][5] = round(clips[k][5] * 10 ** (by / 20), 3)
    for held in (0, 1):
        for level in {c[2] for c in clips if c[3] == held}:
            at = [k for k, c in enumerate(clips) if c[3] == held and c[2] == level and c[4] is not None]
            for k, by in zip(at, evened_across([clips[k][4] for k in at], [loud[k] for k in at])):
                clips[k][5] = round(clips[k][5] * 10 ** (by / 20), 3)
    return made


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="")
    ask.add_argument("--out", type=Path, help="where the FLAC files go (default: SHEEETS_SOUND_FILES, else ~/sheeets-sounds); never inside the repository")
    ask.add_argument("--list", action="store_true", help="say every recording")
    ask.add_argument("--even", action="store_true", help="only even out the loudness across the keys of what is made (`--only`, or all)")
    ask.add_argument("--parts-from", type=Path, help="only cut the parts of what the index lists (`--only`, or all) from the whole files in this folder")
    asked = ask.parse_args()
    global OUT
    OUT = asked.out or OUT
    if asked.parts_from:
        index = json.loads(LISTED.read_text(encoding="utf8"))
        for name, one in index["sounds"].items():
            if not asked.only or name in asked.only.split(","):
                one["parts"] = parts_again(name, one, asked.parts_from / f"{name}.flac")
                print(f"{name}: {len(one['parts'])} parts")
        LISTED.write_text(json.dumps(index, separators=(",", ":")) + "\n", encoding="utf8", newline="\n")
        return
    libraries = {} if asked.even else libraries_at(asked.cache)
    made = json.loads(LISTED.read_text(encoding="utf8"))["sounds"] if (asked.only or asked.even) and LISTED.exists() else {}
    for name, sound in SOUNDS.items():
        if (not asked.only or name in asked.only.split(",")) and (not asked.even or name in made):
            try:
                made[name] = even_keys(name, made[name]) if asked.even else even_keys(name, make(name, sound, libraries, asked.list))
            except SystemExit as why:
                if not asked.only:
                    raise
                print("!!", why)
    SUMS.write_text(json.dumps(Pages.sums, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")
    came = json.loads(FROM.read_text(encoding="utf8")) if FROM.exists() else {}
    for name in made:
        if "from" in made[name]:
            came[name] = made[name].pop("from")
    FROM.write_text(json.dumps({name: came[name] for name in SOUNDS if name in came}, indent=0) + "\n", encoding="utf8", newline="\n")
    whole = {"sources": [dict(zip(("name", "by", "at", "terms"), one)) for one in TERMS.values()],
             "sounds": {name: made[name] for name in SOUNDS if name in made},
             "like": {name: list(of) for name, of in LIKE.items()}}
    LISTED.write_text(json.dumps(whole, separators=(",", ":")) + "\n", encoding="utf8", newline="\n")
    print(f"{sum(m.get('bytes', 0) for m in whole['sounds'].values()) / 1e6:.1f} MB in all, in {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
