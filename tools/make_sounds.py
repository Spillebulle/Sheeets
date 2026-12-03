"""The recordings the app plays a piece with: `app/public/sounds/`.

    python tools/make_sounds.py <cache folder> [--only snare,gong] [--list]

Three libraries, all given to the public domain (CC0-1.0), each read at the
commit named in `SOURCES`.  For every sound below, recordings are fetched,
trimmed to where they begin, faded out, evened out in loudness and laid end to
end in one Opus file; `app/src/lib/sounds.json` says where each lies.  It needs ffmpeg and
numpy.  What it made is checked in; run it again only to change what is here.

Nothing is taken on trust: a file has to be the one the commit lists (its git
hash), and the pitch of everything that has one is measured, as the octaves in
the files' names are counted in three different ways.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

APP = Path(__file__).resolve().parents[1] / "app"
OUT, LISTED = APP / "public" / "sounds", APP / "src" / "lib" / "sounds.json"
RATE = 48000
SOURCES = {
    "V": ("sgossner/VCSL", "c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e"),
    "O": ("sgossner/VSCO-2-CE", "440300901dfe9275fd84e0b7763af1f8443ae62e"),
    "D": ("sfzinstruments/virtuosity_drums", "9f04cf9a734527edfbb0a4eee1f674e45bbf71bc"),
}
GAP = 0.1
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class Is:
    """One sound.  `hits`: its layers from soft to loud, each a pattern of
    files (the first `each` of them are used in turn); "a + b" is two
    microphones of one stroke, added.  `rolls`: the same for recordings of a
    roll, and for a note that is held.  `long`: how many seconds are kept.
    `release`: how long it takes to die when it is stopped.  `ring`: how
    much longer than written a note may go on.  `loud`: against the others.
    `thin`: kept at this many samples a second by the player, for a sound with
    nothing high in it.  `pitch`: "bar", "drum", "note" or "chime", how the pitch is
    found; none for what has none."""

    def __init__(self, *hits, rolls=(), each=2, long=2.0, held=4.0, release=0.1, loud=1.0, pitch=None, stereo=False, rate=0, ring=0.0, thin=0):
        self.hits, self.rolls, self.each, self.long, self.held = hits, rolls, each, long, held
        self.release, self.loud, self.pitch, self.stereo, self.ring, self.thin = release, loud, pitch, stereo, ring, thin
        self.rate = rate or (96 if stereo else 64)


def kit(piece: str, stroke: str, levels, close: str | None = None, **more) -> Is:
    """A piece of the kit, from over it and from its own microphone."""
    def of(level) -> str:
        over = f"D:Samples/oh/{piece}/oh_{piece}_{stroke}_{level}.*"
        return over if close is None else f"D:Samples/{close}/{piece}/{close}_{piece}_{stroke}_{level}.* + {over}"
    return Is(*[of(level) for level in levels], **more)


VI, VM = "V:Idiophones/Struck Idiophones", "V:Membranophones/Struck Membranophones"
OP = "O:VSCO 1 Percussion"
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
    "tenor": Is(*[f"{VM}/Legacy Toms/tenor_lower/tenor_{k}_rr*" for k in ("pp", "mf", "f", "fff")], long=1.6, release=0.2),
    "bass": Is(*[f"{VM}/Bass Drum 2/bassdrum_hit_{k}*" for k in ("pp", "mp", "mf", "f", "ff")],
               rolls=[f"{VM}/Bass Drum 2/bassdrum_roll_fast_{k}.*" for k in ("pp", "mp", "mf", "f")], long=3.2, held=4.0, release=0.5, loud=1.15, thin=24000),
    "tomlow": Is(*[f"{VM}/Tom 2/Stick/TomL_HitS_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 2/Stick/TomL_RollS_v{k}_*" for k in (1, 2)],
                 long=1.8, held=3.0, release=0.2),
    "tomhigh": Is(*[f"{VM}/Tom 1/Stick/TomH_HitS_v{k}_*" for k in (2, 3, 4)], rolls=[f"{VM}/Tom 1/Stick/TomH_RollS_v{k}_*" for k in (1, 2)],
                  long=1.6, held=3.0, release=0.2),
    "timpani": Is(*[f"{VM}/Timpani 2/Hit/Timpani[1-57][ABC]_hit_v{k}_rr?_main.*" for k in (2, 3, 5)],
                  rolls=[f"{VM}/Timpani 1/Roll/Timpani?_Roll_v3_*", f"{VM}/Timpani 1/Roll/Timpani?_Roll_v[45]_*"],
                  each=2, long=3.0, held=4.0, release=0.45, loud=1.1, ring=0.2, thin=24000, pitch="drum"),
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
                    rolls=[f"{VI}/Suspended Cymbal 2/susCymb2_roll_pp1_nloop.*", f"{VI}/Suspended Cymbal 1/susCymb1_roll_mp1_nloop.*",
                           f"{VI}/Suspended Cymbal 1/susCymb1_roll_f1_nloop.*", f"{VI}/Suspended Cymbal 1/susCymb1_roll_ff2_nloop.*"],
                    each=1, long=6.0, held=6.0, release=0.9, loud=0.85, stereo=True),
    "cymbalstick": Is(*[f"{VI}/Suspended Cymbal 1/susCymb1_hit_stick_{k}1.*" for k in ("pp", "mp", "f")], each=1, long=4.5, release=0.5, loud=0.75, stereo=True),
    "clash": Is(*[f"{VI}/Clash Cymbals 1/cymbal_crash1_{k}?.*" for k in ("pp", "mp", "mf", "ff")], long=4.5, release=0.25, loud=0.95, stereo=True),
    "tamtam": Is(*[f"{OP}/varMetal/Gong/gong_hit_{k}.*" for k in ("ppp", "p", "mp", "mf", "f", "ff", "fff")],
                 rolls=[f"{OP}/varMetal/Gong/gong_roll_long_f.*", f"{OP}/varMetal/Gong/gong_roll_long_ff.*"],
                 each=1, long=9.0, held=8.0, release=1.2, loud=1.0, stereo=True),
    "gong": Is(*[f"{VI}/Gong 1/gong_{k}.*" for k in ("p", "mf", "f", "fff")], each=1, long=7.0, release=1.2, loud=1.0, stereo=True),
    "fingercymbal": Is(f"{VI}/Finger Cymbals/Fing_Cymb.*", long=3.0, release=0.4, loud=0.5),
    # ---- small things of metal
    "triangle": Is(f"{VI}/Triangles/Triangle1_Hit_v1_*", f"{VI}/Triangles/Triangle1_Hit_v2_*", rolls=[f"{VI}/Triangles/Triangle1_Roll_rr1_*"],
                   long=4.0, held=4.0, release=0.5, loud=0.5),
    "triangleshut": Is(f"{VI}/Triangles/Triangle1_HitM_v1_*", long=0.8, loud=0.45),
    "cowbell": Is(*[f"{DP}/cowbell/Cowbell1_Normal_v{k}_rr[123]_*" for k in (1, 2, 3)], each=3, long=0.8, loud=0.7),
    "agogohigh": Is(*[f"{DP}/agogo/Agogo_High_v{k}_rr[12]_*" for k in (1, 2, 3)], long=1.0, loud=0.7),
    "agogolow": Is(*[f"{DP}/agogo/Agogo_Low_v{k}_rr[12]_*" for k in (1, 2)], long=1.0, loud=0.7),
    "anvil": Is(*[f"{VI}/Anvil/Anvil_Hit1_v{k}_*" for k in (1, 2, 3)], each=1, long=1.6, release=0.3, loud=0.8),
    "brake": Is(*[f"{VI}/Brake Drum/BrakeDrum1_Hammer_v{k}_*" for k in (1, 2, 3)], each=1, long=1.8, release=0.3, loud=0.8),
    "belltree": Is(f"{VI}/Bell Tree/Stroke/BellTree_Stroke_[134]_*", long=4.0, release=0.4, loud=0.6, stereo=True),
    "marktree": Is(f"{VI}/Mark Trees/Legacy/windchimes_desc1.*", f"{VI}/Mark Trees/Legacy/windchimes_asc1.*", each=1, long=5.0, release=0.5, loud=0.6, stereo=True),
    "sleigh": Is(f"{DP}/sleighbells/Sleighbells_Hit_rr[1-4]_*", rolls=[f"{VI}/Sleigh Bells/sleighbell1_shake1.*"], each=4, long=0.9, held=2.5, loud=0.6),
    "flexatone": Is(f"{VI}/Flexatone/flexatone1.*", f"{VI}/Flexatone/flexatone2.*", rolls=[f"{VI}/Flexatone/flexatone_long.*"], each=1, long=2.0, held=2.5, loud=0.6),
    "tambourine": Is(f"{VI}/Tambourine 1/Tamb1_Hit_v1_*", f"{VI}/Tambourine 2/Tamb2_Hit_v1_*", f"{VI}/Tambourine 1/Tamb1_Hit_v2_*",
                     rolls=[f"{VI}/Tambourine 1/Tamb1_Roll_v{k}_*" for k in (1, 2, 3)], long=0.8, held=2.5, loud=0.75),
    # ---- small things of wood, and what is shaken
    "wood": Is(*[f"D:Samples/perc/oh/woodblock/woodblock_hi_vl{k}_rr[12].*" for k in (1, 3, 5, 6)], long=0.4, loud=0.75),
    "woodlow": Is(*[f"D:Samples/perc/oh/woodblock/woodblock_lo_vl{k}_rr[12].*" for k in (1, 3, 5, 6)], long=0.5, loud=0.75),
    "logdrum": Is(*[f"{VI}/Slit Drum/LogDrumHi_MedM_v{k}_*" for k in (1, 2, 3)], each=1, long=1.0, loud=0.85),
    "claves": Is(*[f"{DP}/claves/Claves1_Hit_v{k}_rr[12]_*" for k in (1, 2, 3)], long=0.5, loud=0.65),
    "whip": Is(f"{VI}/Slapstick/slapstick_quiet_rr?.*", f"{VI}/Slapstick/slapstick_rr?.*", long=0.6, loud=1.0),
    "ratchet": Is(f"{VI}/Ratchet/Ratchet1_Crank_rr?_*", rolls=[f"{VI}/Ratchet/Ratchet1_Fast_rr1_*"], long=1.0, held=3.0, release=0.03, loud=0.8),
    "guiro": Is(f"{DP}/guiro/Guiro_Fast_rr[1-3]_*", rolls=[f"{DP}/guiro/Guiro_Med_rr[12]_*"], each=3, long=0.7, held=1.2, loud=0.7),
    "vibraslap": Is(f"{DP}/vibraslap/Vibraslap1_1_Hit_1_70_rr[12]_*", f"{DP}/vibraslap/Vibraslap1_1_Hit_71_127_rr[12]_*", long=2.2, loud=0.7),
    "shaker": Is(f"{DP}/shaker/LShaker_Shake1[DU]_rr[12]_*", each=4, long=0.35, loud=0.5),
    "cabasa": Is(f"{DP}/cabasa/Cabasa1_Rub_v1_rr[123]_*", f"{DP}/cabasa/Cabasa1_Rub_v2_rr[123]_*", each=3, long=0.4, loud=0.55),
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
    "whistle": Is(f"{DP}/whistle/Main_BallWhistle_Short-00[1-3].*", rolls=[f"{DP}/whistle/Main_BallWhistle_Long-001.*"], each=3, long=0.5, held=1.5, loud=0.6),
    "siren": Is(f"V:Aerophones/Free Aerophones/Siren/Main_SirenWhistle-002.*", rolls=["V:Aerophones/Free Aerophones/Siren/Main_SirenWhistle-009.*"], each=1, long=2.5, held=6.0, loud=0.6),
    # ---- mallets
    "glockenspiel": Is(*[f"{VI}/Glockenspiel/glock_{k}_*" for k in ("soft", "medium", "loud")], each=1, long=3.5, release=0.6, loud=0.55, ring=2.5, pitch="bar"),
    "xylophone": Is(*[f"{VI}/Xylophone/Hard Mallets/Xylo_Hard_*_{k}_01_far.*" for k in ("pp", "ff")], each=1, long=1.0, release=0.15, loud=0.75, ring=9, pitch="bar"),
    "marimba": Is(*[f"{VI}/Marimba/Marimba_hit_Outrigger_*_{k}_01.*" for k in ("soft", "med", "loud")], each=1, long=2.4, release=0.2, loud=0.95, ring=9, thin=32000, pitch="bar"),
    "vibraphone": Is(f"{VI}/Vibraphone/Soft Mallets/Vibes_soft_*_v1_*", f"{VI}/Vibraphone/Soft Mallets/Vibes_soft_*_v2_*", f"{VI}/Vibraphone/Hard Mallets/Vibes_hard_*_v3_*",
                     each=1, long=5.0, release=0.35, loud=0.8, ring=0.5, thin=32000, pitch="bar"),
    "chimes": Is(f"{VI}/Tubular Bells 1/chimes_*_p*_rr?.*", f"{VI}/Tubular Bells 1/chimes_*_f*_rr?.*", each=1, long=6.0, release=0.9, loud=0.8, ring=1.5, pitch="chime"),
    # ---- the others, for hearing a whole score
    "piano": Is(*[f"V:Chordophones/Zithers/Grand Piano, Steinway B/Sus/JHPiano_Sus_Close_{n}_vl{k}_rr1.*" for k in (2, 4) for n in ("[CE][1-7]", "G#[1-7]")],
                each=1, long=4.5, release=0.15, loud=0.85, thin=32000, pitch="note"),
    "harp": Is("V:Chordophones/Composite Chordophones/Concert Harp/KSHarp_*_m*.*", each=1, long=3.5, release=0.4, loud=0.75, ring=2, thin=32000, pitch="note"),
    "trumpet": Is(rolls=[f"O:Brass/Trumpet/sus/*_v{k}_rr1.*" for k in (1, 3)], held=2.6, release=0.1, loud=0.8, pitch="note"),
    "horn": Is(rolls=[f"O:Brass/F Horn/sus/*_v{k}_1.*" for k in (1, 3)], held=2.6, release=0.14, loud=0.8, thin=24000, pitch="note"),
    "trombone": Is(rolls=[f"O:Brass/Tenor Trombone/sus/*_v{k}_1.*" for k in (1, 3)], held=2.6, release=0.12, loud=0.8, thin=32000, pitch="note"),
    "tuba": Is(rolls=[f"O:Brass/Tuba/sus/*_v{k}_rr1_Mid.*" for k in (1, 3)], held=2.6, release=0.14, loud=0.9, thin=24000, pitch="note"),
    "flute": Is(rolls=[f"O:Woodwinds/Flute/susNV/*_v{k}_1.*" for k in (1,)], held=2.6, release=0.1, loud=0.65, pitch="note"),
    "oboe": Is(rolls=["O:Woodwinds/Oboe/Sus/*_v3_Main.*"], held=2.6, release=0.1, loud=0.65, pitch="note"),
    "clarinet": Is(rolls=["O:Woodwinds/Clarinet/susLong/*_v2_rr1_sum.*"], held=2.6, release=0.1, loud=0.7, pitch="note"),
    "bassoon": Is(rolls=["O:Woodwinds/Bassoon/sus/*_v2_1.*"], held=2.6, release=0.1, loud=0.75, thin=24000, pitch="note"),
    "saxophone": Is(rolls=["V:Aerophones/Reed Aerophones/Tenor Saxophone/Non-Vibrato/BrettTenor_NV_Main_[A-F]*_vl3_rr1.*"], held=2.6, release=0.1, loud=0.75, pitch="note"),
    "violins": Is(rolls=["O:Strings/Violin Section/susVib/*_v2.*"], held=3.5, release=0.25, loud=0.7, pitch="note"),
    "cellos": Is(rolls=["O:Strings/Cello Section/susvib/*_v3_1.*"], held=3.5, release=0.25, loud=0.75, thin=32000, pitch="note"),
    "contrabass": Is(rolls=["O:Strings/Solo Contrabass/SusNV/*_v3_rr1.*"], held=3.5, release=0.25, loud=0.8, thin=24000, pitch="note"),
}

# A sound that is another at a different pitch, or with another's roll.
LIKE = {
    "floor": ("tomlow", -5), "tom": ("tomlow", 0), "midtom": ("tomhigh", 0), "hightom": ("tomhigh", 4),
    "kitfloor": ("kitlow", -3), "kittom": ("kitlow", 2), "kitmidtom": ("kithigh", 0), "kithightom": ("kithigh", 4),
    # no recording of these under a free licence was found: the nearest there is
    "temple": ("logdrum", 5), "castanets": ("claves", -5), "crotales": ("glockenspiel", 0), "splash": ("crash", 6), "china": ("clash", -3),
}


# ------------------------------------------------------------------- fetching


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
        return sorted((p for p in self.files if fnmatch.fnmatchcase(p, pattern)), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])

    def get(self, path: str) -> Path:
        here = self.cache / (self.files[path] + Path(path).suffix)
        if not here.exists():
            data = _get(f"https://raw.githubusercontent.com/{self.repo}/{self.commit}/{urllib.parse.quote(path)}")
            if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != self.files[path]:
                raise SystemExit(f"{path} is not the file the commit lists")
            here.write_bytes(data)
        return here


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python"}), timeout=120) as got:
        return got.read()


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
    found = re.search(r"_([A-G])(#?)(-?\d)(?=[_.])", "_" + path.rsplit("/", 1)[1])
    return None if not found else 12 * (int(found[3]) + 1) + STEPS[found[1]] + (1 if found[2] else 0)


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


# A kettledrum rings as loud a fifth over its note as on it, so which is the
# note is taken from the library's own mapping (its branch `sfz`, "Timpani 2 -
# Scale" and "Timpani 1 - Roll"); how high exactly is measured there.
KETTLES = {"Timpani1B": 38.4, "Timpani1C": 41.1, "Timpani7B": 43.4, "Timpani7A": 45.9, "Timpani3A": 46.2, "Timpani3B": 48.2, "Timpani3C": 49.4, "Timpani4A": 53.5,
           "Timpani5B": 57.4, "Timpani1_": 42.1, "Timpani2_": 46.0, "Timpani3_": 49.1, "Timpani4_": 52.0, "Timpani5_": 54.0}


def drum_pitch(clip: np.ndarray, named: float) -> float:
    f, m = peaks(clip, 0.15, 1.6)
    near = np.abs(midi(np.maximum(f, 1)) - named) < 0.8
    found = midi(f[near][np.argmax(m[near])])
    return found if abs(found - named) < 0.75 else named


# --------------------------------------------------------------------- making


def trimmed(clip: np.ndarray, sound: Is, held: bool) -> np.ndarray:
    clip = clip[begins(clip, 0.06 if held and sound.pitch else 0.02):]
    if held:
        # as far as it goes on sounding
        going = power(clip, 0.2)
        going = np.max([np.roll(going, n) for n in range(-3, 4)], axis=0)       # a ratchet is silent between its teeth
        over = np.nonzero(going > 0.2 * np.median(going[going > 0.05 * going.max()]))[0]
        clip = clip[:min(int((over[-1] * 0.1 + 0.1) * RATE), int(sound.held * RATE))]
        tail = 0.03
    else:
        going = power(clip, 0.05)
        over = np.nonzero(going > going.max() * 10 ** -5.5)[0]
        clip = clip[:min(int((over[-1] * 0.025 + 0.05) * RATE), int(sound.long * RATE))]
        tail = min(1.5, 0.3 * len(clip) / RATE)
    size = int(tail * RATE)
    clip = clip.copy()
    clip[-size:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, size)))[:, None]
    start = int(0.001 * RATE)
    clip[:start] *= np.linspace(0, 1, start)[:, None]
    return clip


def make(name: str, sound: Is, libraries: dict[str, Library], say: bool) -> dict:
    clips, pile, at = [], [], 0.0
    layers = [(k, len(sound.hits), p, False) for k, p in enumerate(sound.hits)] + [(k, len(sound.rolls), p, True) for k, p in enumerate(sound.rolls)]
    if name == "piano":                     # three patterns a layer
        layers = [(k // 2, 2, p, False) for k, p in enumerate(sound.hits)]
    off: list[int] = []
    for k, of, pattern, held in layers:
        close, *others = [p.split(":", 1) for p in pattern.split(" + ")]
        found = libraries[close[0]].find(close[1])
        if not found:
            raise SystemExit(f"{name}: nothing is called {pattern}")
        rooms = [libraries[key].find(p) for key, p in others]
        seen: dict = {}
        for n, path in enumerate(found):
            key = labelled(path) if sound.pitch and sound.pitch != "drum" else re.search(r"/(Timpani\w\w)", path)[1] if sound.pitch else 0
            if sound.pitch == "drum" and key not in KETTLES:
                continue
            if seen.setdefault(key, 0) >= sound.each:
                continue
            seen[key] += 1
            raw = heard(libraries[close[0]].get(path))
            for (key_, _), room in zip(others, rooms):
                over = heard(libraries[key_].get(room[n]))
                raw = raw[:min(len(raw), len(over))] * 0.7 + over[:min(len(raw), len(over))] * 0.7
            pitch = None
            if sound.pitch == "drum":
                pitch = drum_pitch(raw[begins(raw, 0.05):], KETTLES[key])
            elif sound.pitch:
                octaves, pitch = octave(raw[begins(raw, 0.05):], labelled(path), sound.pitch)
                off.append(octaves)
                pitch = (labelled(path), pitch)
            clip = trimmed(raw, sound, held)
            if not sound.stereo:
                clip = np.repeat(clip.mean(axis=1, keepdims=True), 2, axis=1)
            peak = np.abs(clip).max()
            clip = clip * (0.8 / peak)
            loud = np.sqrt(power(weighed(clip), 0.08).max())
            clips.append([at, len(clip) / RATE, round(127 * (k + 0.5) / of), held, pitch, 0.18 / loud * sound.loud])
            pile += [clip, np.zeros((int(GAP * RATE), 2))]
            at += len(clip) / RATE + GAP
            at = round(at * RATE) / RATE
            if say:
                print("   ", path.rsplit("/", 1)[1], f"{len(clip) / RATE:.2f} s, gain {clips[-1][5]:.2f}", "" if pitch is None else pitch)
    if off:
        whole = max(set(off), key=off.count) * 12
        for c in clips:
            label, there = c[4]
            fine = there - (label + whole)
            # a name is believed but for its octave; a bar is as high as it is
            c[4] = label + whole - (12 if sound.pitch == "chime" else 0) + (fine if sound.pitch == "bar" and abs(fine) < 0.6 else 0)
        wrong = sum(o * 12 != whole for o in off)
        print(f"    {name}: named {whole:+d} half tones off" + (f", {wrong} of {len(off)} heard otherwise" if wrong else ""))
    data = np.concatenate(pile)
    OUT.mkdir(parents=True, exist_ok=True)
    channels = 2 if sound.stereo else 1
    raw = (data if sound.stereo else data[:, :1]).astype("<f4").tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", str(channels), "-i", "-", "-map_metadata", "-1", "-fflags", "+bitexact",
                    "-c:a", "libopus", "-b:a", f"{sound.rate}k", "-vbr", "on", "-compression_level", "10", str(OUT / f"{name}.ogg")], input=raw, check=True)
    whole = (OUT / f"{name}.ogg").read_bytes()
    size = len(whole)
    print(f"{name}: {len(clips)} recordings, {at:.0f} s, {size / 1000:.0f} kB")
    return {"sum": hashlib.sha256(whole).hexdigest()[:10], "release": sound.release, **({"ring": sound.ring} if sound.ring else {}),
            **({"thin": sound.thin} if sound.thin else {}),
            "clips": [[round(a, 4), round(n, 3), level, int(held), round(p, 2) if p is not None else None, round(g, 3)] for a, n, level, held, p, g in clips]}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="")
    ask.add_argument("--list", action="store_true", help="say every recording")
    asked = ask.parse_args()
    libraries = {key: Library(key, asked.cache) for key in SOURCES}
    made = json.loads(LISTED.read_text(encoding="utf8"))["sounds"] if asked.only and LISTED.exists() else {}
    for name, sound in SOUNDS.items():
        if not asked.only or name in asked.only.split(","):
            made[name] = make(name, sound, libraries, asked.list)
    whole = {"sources": [f"https://github.com/{repo}/tree/{commit}" for repo, commit in SOURCES.values()], "licence": "CC0-1.0",
             "sounds": {name: made[name] for name in SOUNDS if name in made},
             "like": {name: list(of) for name, of in LIKE.items()}}
    LISTED.write_text(json.dumps(whole, separators=(",", ":")) + "\n", encoding="utf8", newline="\n")
    print(f"{sum(f.stat().st_size for f in OUT.iterdir()) / 1e6:.1f} MB in all", file=sys.stderr)


if __name__ == "__main__":
    main()
