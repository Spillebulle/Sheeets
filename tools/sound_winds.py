"""Wind recordings that come bundled, or as runs of notes, made into one file a
note for `make_sounds.py` (2026-12-22).

    python tools/sound_winds.py <cache folder> [--only Gs,Ts,Iw] [--say]

finds and measures every note and writes `tools/sounds.winds.json`: for each
note, the file it is in, where it lies there and the pitch it was heard at.
`make_sounds.py` reads that through `libraries()`: each note is handed to it
as a file of its own, cut out and put exactly in tune by resampling (a player
is some cents off from note to note, and good-sounds was tuned to A = 442,
8 cents high), so that a note's name is its pitch (`pitch="named"`).  A note
heard more than 40 cents from its name is left out and said.

Three sources, each with its own cache folder and key:

- `Gs`, good-sounds (Music Technology Group, Universitat Pompeu Fabra; CORA,
  doi:10.34810/DATA2314, CC BY 4.0): one file a note and take, 48 kHz 24 bit,
  three microphones, of which the Neumann is used (never two microphones in
  one sound).  Only the notes the dataset itself calls "good-sound".  CORA's
  zip is cut off: 2.17 GB of 13.9, no central directory, no piccolo, oboe,
  flute or soprano saxophone (its listed MD5 is of the cut file).  The
  members are read by range from the whole zip on Zenodo (record 4588740):
  where CORA's holds a member it is the same byte for byte (2,728 of 2,728,
  by CRC and size), and the metadata files are the same (MD5).  Zenodo's
  page text says CC BY-NC 4.0 (its licence field CC BY 4.0); the terms used
  are CORA's, the group's own later publication of the same dataset.  Each
  member is held to its CRC and its SHA-256 written to `tools/sounds.sums.json`.
- `Ts`, TinySOL (IRCAM Studio On Line; Zenodo 3685367, CC BY 4.0): one file a
  note and strength (pp, mf, ff), 44.1 kHz 16 bit mono.  The tar.gz is held
  to Zenodo's MD5 and only its winds are kept.
- `Iw`, Iowa's woodwinds before 2012 (`IowaWinds`): one file to a strength and
  an octave, 44.1 kHz 16 bit mono, recorded in an anechoic room, the notes
  between stretches of digital silence.  Each note is found where it sounds
  and its pitch measured: the range in a file's name is checked, not trusted.
  (The 2012 pages hold the same takes at ff only, in a stereo 24-bit box.)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_sounds as ms  # noqa: E402

# run as `python tools/make_sounds.py`, make_sounds is __main__: its sums are the ones written
if hasattr(sys.modules.get("__main__"), "SOUNDS") and hasattr(sys.modules["__main__"], "Pages"):
    ms = sys.modules["__main__"]

HERE = Path(__file__).resolve().parent
LISTED = HERE / "sounds.winds.json"
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
FAR = 0.5               # half tones a note may be heard from its name and still be that note (Iowa's flute, ff, is 42 cents sharp at E6)


def note_name(pitch: int) -> str:
    return f"{NAMES[pitch % 12]}{pitch // 12 - 1}"


def named(word: str) -> int:
    """MIDI number of "Bb3", "C#4", "Db7"."""
    step = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[word[0]]
    return 12 * (int(word[-1]) + 1) + step + {"#": 1, "b": -1}.get(word[1:-1], 0)


def _get(url: str, headers: dict | None = None) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "python", **(headers or {})})
    for wait in (5, 15, 30, 60, 120, 0):
        try:
            with urllib.request.urlopen(request, timeout=600) as got:
                return got.read()
        except urllib.error.HTTPError as why:       # Zenodo answers 429 to many ranges at once
            if why.code != 429 or not wait:
                raise
            time.sleep(wait)


def _held_to(path: Path, key: str) -> Path:
    """`path`, its SHA-256 written down the first time and held to after."""
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if ms.Pages.sums.setdefault(key, got) != got:
        raise SystemExit(f"{key} is not the file it was")
    return path


# ------------------------------------------------------------------ good-sounds


class GoodSounds:
    """The good-sounds dataset on CORA, by the members' own paths."""

    URL = "https://dataverse.csuc.cat/api/access/datafile/"
    ZIP, SIZE = "https://zenodo.org/api/records/4588740/files/good-sounds.zip/content", 13906331564
    META = {"sounds": (280588, "a60d90a964fd567ebc2e4b4e3f2990f2"), "takes": (280584, "318e840031397314907e7f9420f2abeb"),
            "packs": (280586, "3b512c280f8be64ccb59b0b294e84610")}
    # the packs used, by the name a sound gives them (the players are one each; "saxo_raul" is the alto).  Not
    # the baritone: of its five passes over the notes only one is heard at the notes its files are listed as
    # (the others 1 to 24 half tones off, a different note each time)
    PACKS = {"saxophonesoprano": "saxo_soprane_raul_recordings", "saxophonealto": "saxo_raul_recordings",
             "saxophonetenor": "saxo_tenor_raul_recordings",
             "piccolo": "piccolo_irene_recordings", "oboe": "oboe_marta_recordings", "clarinet": "clarinet_pablo_reference",
             "flute": "flute_almudena_reference"}
    MIC = "neumann"

    def __init__(self, cache: Path):
        self.cache = cache / "Gs"
        self.cache.mkdir(parents=True, exist_ok=True)

    def meta(self, what: str):
        here = self.cache / f"{what}.json"
        if not here.exists():
            number, md5 = self.META[what]
            data = _get(self.URL + str(number))
            if hashlib.md5(data).hexdigest() != md5:
                raise SystemExit(f"good-sounds {what}.json is not the file CORA lists")
            here.write_bytes(data)
        return json.loads(here.read_text(encoding="utf8"))

    def notes(self, sound: str) -> list[dict]:
        """The good-sound notes of a pack, with the Neumann file of each."""
        sounds, takes, packs = self.meta("sounds"), self.meta("takes"), self.meta("packs")
        pack = next(int(k) for k, p in packs.items() if p["name"] == self.PACKS[sound])
        files = {t["sound_id"]: t["filename"] for t in takes.values() if t["microphone"] == self.MIC}
        found = [{**s, "file": files[s["id"]]} for s in sounds.values() if s["pack_id"] == pack and s["klass"] == "good-sound" and s["id"] in files]
        # one session: the flute's pack holds 16 notes from three months later
        day = max({s["recorded_at"][:10] for s in found}, key=lambda d: sum(s["recorded_at"][:10] == d for s in found))
        return sorted((s for s in found if s["recorded_at"][:10] == day), key=lambda s: (s["semitone"], s["id"]))

    def _directory(self) -> dict:
        """Each member's place in the zip: Zenodo's copy, whose central directory is there to read."""
        here = self.cache / "directory.json"
        if here.exists():
            return json.loads(here.read_text(encoding="utf8"))
        tail = _get(self.ZIP, {"Range": f"bytes={self.SIZE - 70000}-{self.SIZE - 1}"})
        z = tail.rfind(b"PK\x06\x06")                 # the zip64 end record
        count, size, start = struct.unpack("<QQQ", tail[z + 32:z + 56])
        cd, found, k = _get(self.ZIP, {"Range": f"bytes={start}-{start + size - 1}"}), {}, 0
        while k < len(cd) and len(found) < count:
            (_, _, _, _, method, _, _, crc, packed, length, name_length, extra_length, comment_length, _, _, _, at) = struct.unpack("<IHHHHHHIIIHHHHHII", cd[k:k + 46])
            name = cd[k + 46:k + 46 + name_length].decode("utf8")
            extra, j = cd[k + 46 + name_length:k + 46 + name_length + extra_length], 0
            while j < len(extra):
                tag, n = struct.unpack("<HH", extra[j:j + 4])
                if tag == 1:                            # the sizes and place that do not fit in 32 bits
                    big = list(struct.unpack("<" + "Q" * (n // 8), extra[j + 4:j + 4 + n]))
                    length = big.pop(0) if length == 0xFFFFFFFF else length
                    packed = big.pop(0) if packed == 0xFFFFFFFF else packed
                    at = big.pop(0) if at == 0xFFFFFFFF else at
                j += 4 + n
            found[name] = [at, packed, length, method, crc]
            k += 46 + name_length + extra_length + comment_length
        here.write_text(json.dumps(found), encoding="utf8")
        return found

    def member(self, path: str) -> Path:
        here = self.cache / "files" / path
        if not here.exists():
            at, packed, size, method, crc = self._directory()[f"good-sounds/{path}"]
            # the local header, its name and extra field (no longer than 512 bytes here) and the data, in one range
            got = _get(self.ZIP, {"Range": f"bytes={at}-{at + 30 + 512 + packed}"})
            start = 30 + sum(struct.unpack("<HH", got[26:30]))
            data = got[start:start + packed]
            data = zlib.decompress(data, -15) if method == 8 else data
            if len(data) != size or zlib.crc32(data) != crc:
                raise SystemExit(f"good-sounds {path} does not match its CRC")
            here.parent.mkdir(parents=True, exist_ok=True)
            here.write_bytes(data)
        return _held_to(here, f"Gs:{path}")


# ---------------------------------------------------------------------- TinySOL


class TinySol:
    """TinySOL's winds, by their paths in the archive ("Winds/Flute/ordinario/Fl-ord-A4-mf-N-N.wav")."""

    URL = "https://zenodo.org/api/records/3685367/files/"
    MD5 = "36030a7fe389da86c3419e5ee48e3b7f"
    META_MD5 = "a86c9bb115f69e61f2f25872e397fc4a"

    def __init__(self, cache: Path):
        self.cache = cache / "Ts"
        self.cache.mkdir(parents=True, exist_ok=True)

    def rows(self) -> list[dict]:
        here = self.cache / "TinySOL_metadata.csv"
        if not here.exists():
            data = _get(self.URL + "TinySOL_metadata.csv/content")
            if hashlib.md5(data).hexdigest() != self.META_MD5:
                raise SystemExit("TinySOL_metadata.csv is not the file Zenodo lists")
            here.write_bytes(data)
        return list(csv.DictReader(io.StringIO(here.read_text(encoding="utf8"))))

    def _unpacked(self) -> None:
        if (self.cache / "Winds").exists():
            return
        md5 = hashlib.md5()

        class Hashed(io.RawIOBase):
            def __init__(self, source):
                self.source = source

            def readable(self):
                return True

            def readinto(self, b):
                data = self.source.read(len(b))
                md5.update(data)
                b[:len(data)] = data
                return len(data)

        local = self.cache / "TinySOL.tar.gz"
        source = open(local, "rb") if local.exists() else urllib.request.urlopen(urllib.request.Request(self.URL + "TinySOL.tar.gz/content", headers={"User-Agent": "python"}), timeout=600)
        with source, tarfile.open(fileobj=io.BufferedReader(Hashed(source), 1 << 20), mode="r|gz") as tar:
            for one in tar:
                if one.isfile() and one.name.split("/", 1)[-1].startswith("Winds/"):
                    out = self.cache / "unpacking" / one.name.split("/", 1)[-1]
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(tar.extractfile(one).read())
            while source.read(1 << 20):
                pass
        if md5.hexdigest() != self.MD5:
            raise SystemExit("TinySOL.tar.gz is not the file Zenodo lists")
        (self.cache / "unpacking" / "Winds").rename(self.cache / "Winds")
        if local.exists():
            local.unlink()

    def member(self, path: str) -> Path:
        self._unpacked()
        return _held_to(self.cache / path, f"Ts:{path}")


# ------------------------------------------------------------------------- Iowa


class IowaWinds(ms.Iowa):
    """Iowa's woodwinds as they were first put up: chromatic runs at pp, mf and ff."""
    PAGES = ("MISflute", "MISaltoflute", "MISbassflute", "MISoboe", "MISEbclarinet", "MISBbclarinet", "MISbassclarinet", "MISbassoon",
             "MISsopranosaxophone", "MISaltosaxophone")


def runs(x: np.ndarray, rate: int) -> list[tuple[int, int]]:
    """Where each note of a run lies, in samples.  Iowa left the room's hiss
    between most notes (a flute at -21 dBFS, the room at -68) and edited some
    gaps to digital silence, and played a few runs with no gaps, so a note is
    where the level (20 ms) stands more than 15 dB over the file's quiet (its
    10th percentile, digital silence left out) and less than 20 dB under its
    loud (90th), from 60 ms under that line before it to where it next falls
    under the line for 60 ms, cut where it dips (`_parted`); shorter than
    0.3 s is a click or a breath."""
    w = int(0.02 * rate)
    level = 10 * np.log10(np.array([np.mean(x[k:k + w] ** 2) for k in range(0, len(x) - w, w)]) + 1e-24)
    heard = level[level > -200]
    # 20 dB under the notes where a run has no gaps at all (an oboe's ff: its quiet is its notes)
    on = level > min(np.percentile(heard, 10) + 15, np.percentile(heard, 90) - 20)
    found, start, off = [], None, 0
    for k, o in enumerate(list(on) + [False] * 3):
        if o:
            start = k if start is None else start
            off = 0
        elif start is not None:
            off += 1
            if off >= 3:
                end = k - off + 1
                if end - start >= 15:
                    found += [(max(0, a - 3) * w, min(len(x), (b + 3) * w)) for a, b in _parted(level, start, end)]
                start, off = None, 0
    return found


def _parted(level: np.ndarray, start: int, end: int) -> list[tuple[int, int]]:
    """A stretch of 20 ms levels cut where it dips 8 dB under the half second
    either side of it, as two notes played with no gap between them do (an
    oboe's E4 and F4, -26 dB with -37 between); each part 0.5 s at least."""
    for k in range(start + 25, end - 25):
        before, after = np.median(level[k - 25:k - 2]), np.median(level[k + 3:k + 26])
        if level[k] == level[k - 2:k + 3].min() and level[k] < min(before, after) - 8:
            return _parted(level, start, k) + _parted(level, k + 1, end)
    return [(start, end)]


def yin(x: np.ndarray, rate: int) -> float | None:
    """A note's pitch (MIDI) by YIN, the median of 80 ms windows over its
    steady middle: for where nothing says which note it is."""
    seg, size, found = steady(x, rate), int(0.08 * rate), []
    shortest, longest = int(rate / 2500), int(rate / 45)
    for at in range(0, len(seg) - size - longest, size // 2):
        frame = seg[at:at + size + longest]
        a = frame[:size]
        power = np.cumsum(frame ** 2)
        whole = np.fft.irfft(np.fft.rfft(frame, 2 * len(frame)) * np.conj(np.fft.rfft(a, 2 * len(frame))))[:longest + 1]
        d = power[size - 1] + (power[size - 1 + np.arange(longest + 1)] - np.concatenate([[0], power[:longest]])) - 2 * whole
        d[0] = 1
        mean = d * np.arange(len(d)) / np.maximum(np.cumsum(d), 1e-12)
        below = np.nonzero(mean[shortest:] < 0.15)[0]
        if not len(below):
            continue
        k = shortest + below[0]
        while k + 1 < len(mean) and mean[k + 1] < mean[k]:
            k += 1
        found.append(rate / k)
    return float(ms.midi(np.median(found))) if found else None


# ------------------------------------------------------------------- measuring


def _most(f: np.ndarray, m: np.ndarray, at: float, room: float) -> float:
    step = f[1]
    a, b = int((at - room) / step), int((at + room) / step) + 1
    return float(m[max(a, 0):max(b, a + 1)].max(initial=0))


def _comb(f: np.ndarray, m: np.ndarray, base: float) -> float:
    """How much a spectrum looks like a note on `base`: its harmonics against what lies halfway between them."""
    got = [_most(f, m, base * n, max(1.5, base * n * 0.012)) for n in range(1, 13) if base * n < 9000]
    between = [_most(f, m, base * (n + 0.5), max(1.5, base * 0.05)) for n in range(1, 12) if base * n < 8500]
    return sum(np.sqrt(got)) / np.sqrt(len(got)) - 0.9 * sum(np.sqrt(between)) / np.sqrt(max(1, len(between)))


def steady(x: np.ndarray, rate: int) -> np.ndarray:
    """The steady middle of a note: where it is within 10 dB of its loudest, its middle 60%, at most 1.5 s."""
    w = int(0.02 * rate)
    level = np.array([np.sqrt(np.mean(x[k:k + w] ** 2)) for k in range(0, max(1, len(x) - w), w)])
    on = np.nonzero(level > level.max() * 10 ** (-10 / 20))[0]
    a, b = on[0] * w, (on[-1] + 1) * w
    a, b = a + int(0.2 * (b - a)), b - int(0.2 * (b - a))
    middle = (a + b) // 2
    half = min((b - a) // 2, int(0.75 * rate))
    return x[middle - half:middle + half]


def heard_at(x: np.ndarray, rate: int, near: float, reach: int = 12) -> float:
    """The pitch of a note (MIDI, with cents): the half tone within `reach` of
    `near` whose harmonics stand out best, then refined on its first eight
    harmonics' peaks."""
    seg = steady(x, rate)
    size = 1 << 20
    f = np.fft.rfftfreq(size, 1 / rate)
    m = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), size))
    candidates = [p for p in range(int(round(near)) - reach, int(round(near)) + reach + 1) if 25 < ms.hz(p) < 4500]
    best = max(candidates, key=lambda p: _comb(f, m, ms.hz(p)))
    f0 = ms.hz(best)
    for _ in range(3):
        guesses, weights = [], []
        for n in range(1, 9):
            if f0 * n > 9000:
                break
            near_ = np.arange(int(f0 * n * 0.97 / f[1]), int(f0 * n * 1.03 / f[1]) + 1)
            if len(near_) < 3:
                continue
            k = near_[np.argmax(m[near_])]
            if 0 < k < len(m) - 1:
                a, b, c = np.log(m[k - 1:k + 2] + 1e-12)
                k = k + 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c < 0 else k
            guesses.append(k * rate / size / n)
            weights.append(m[int(round(k))])
        if not guesses:
            break
        f0 = float(np.average(guesses, weights=weights))
    return float(ms.midi(f0))


def confirmed(x: np.ndarray, rate: int, pitch: float) -> bool:
    """Whether a note measured on its harmonics is that note: YIN hears it or
    one of its harmonics (it takes the third or fourth now and then, an
    oboe's Bb4 as F6), or, where YIN hears nothing or something else (a pp
    note in its hiss), the harmonics still say this half tone of the three
    either side."""
    guess = yin(x, rate)
    if guess is not None and guess < 99 and any(abs(guess - pitch - 12 * np.log2(n)) < 0.5 for n in (1, 2, 3, 4, 5, 6)):
        return True
    return round(heard_at(x, rate, pitch, reach=3)) == round(pitch)


def read(path: Path) -> tuple[np.ndarray, int]:
    """A file as mono samples at its own rate."""
    rate = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(path)],
                              capture_output=True, text=True, check=True).stdout.strip())
    made = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f64le", "-ac", "1", "-"], capture_output=True, check=True)
    return np.frombuffer(made.stdout, dtype="<f8"), rate


# ------------------------------------------------------------------ the notes


# What is taken from each source: (key, a name of its own for the instrument,
# where in the source, how a file's strength is said).
TINY = {"Flute": "Winds/Flute", "Oboe": "Winds/Oboe", "Clarinet": "Winds/Clarinet_Bb", "Bassoon": "Winds/Bassoon", "AltoSax": "Winds/Sax_Alto"}
IOWA = {"AltoFlute": r"AltoFlute\.", "BassFlute": r"BassFlute\.", "EbClarinet": r"EbClar\.(pp|mf|ff)", "BassClarinet": r"BassClarinet\.",
        "Bassoon": r"Bassoon\.(pp|mf|ff)\.", "SopSaxNoVib": r"SopSax\.NoVib\.", "SopSaxVib": r"SopSax\.Vib\.", "Flute": r"Flute\.nonvib\.",
        "Oboe": r"Oboe\.", "Clarinet": r"BbClar\.(pp|mf|ff)"}


def measure_good_sounds(cache: Path, say) -> dict:
    gs, out = GoodSounds(cache), {}
    wanted = [s["file"] for sound in gs.PACKS for s in gs.notes(sound)]
    with ThreadPoolExecutor(3) as pool:                 # a range a member; Zenodo refuses more at once
        list(pool.map(gs.member, wanted))
    for sound in gs.PACKS:
        takes: dict = {}
        for s in gs.notes(sound):
            x, rate = read(gs.member(s["file"]))
            label = 12 * (s["octave"] + 1) + NAMES.index({"C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb"}.get(s["note"], s["note"]))
            pitch = heard_at(x, rate, label, reach=1)
            if not confirmed(x, rate, pitch):
                say(f"!! {sound} {s['file']}: {pitch:.2f} not confirmed: left out")
                continue
            strength = s["dynamics"] or ""
            k = takes[(label, strength)] = takes.get((label, strength), 0) + 1
            name = f"{sound}/{sound}_{note_name(label)}{'_' + strength if strength else ''}_rr{k}.wav"
            out[name] = [s["file"], 0, None, round(pitch, 3), label]
            say(name, s["file"], f"{(pitch - label) * 100:+.0f} cents")
    return out


def measure_tiny(cache: Path, say) -> dict:
    ts, out = TinySol(cache), {}
    for sound, folder in TINY.items():
        for row in ts.rows():
            if not row["Path"].startswith(folder + "/") or row["Technique (abbr.)"] != "ord":
                continue
            x, rate = read(ts.member(row["Path"]))
            label = named(row["Pitch"])
            pitch = heard_at(x, rate, label, reach=1)
            if not confirmed(x, rate, pitch):
                say(f"!! {row['Path']}: {pitch:.2f} not confirmed: left out")
                continue
            name = f"{sound}/{sound}_{note_name(label)}_{row['Dynamics']}.wav"
            out[name] = [row["Path"], 0, None, round(pitch, 3), label]
            say(name, row["Path"], f"{(pitch - label) * 100:+.0f} cents")
    return out


def measure_iowa(cache: Path, say) -> dict:
    """Every note of Iowa's runs, by what it sounds: each one is found
    (`runs`) and its pitch measured on its harmonics, as the next note of the
    run or one or two past it (the first after the name's first note), and
    held to what YIN hears (`confirmed`).  A note heard again straight after itself (a retake) is the
    later one."""
    iowa, out = IowaWinds("Iw", cache), {}
    for sound, pattern in IOWA.items():
        for file in sorted(f for f in iowa.listed() if re.match(pattern, f) and "ambient" not in f):
            strength = re.search(r"\.(pp|mf|ff)\.", file)[1]
            words = re.findall(r"([A-G]b?\d)", file.rsplit(".", 2)[-2])
            first, last = named(words[0]), named(words[-1])
            x, rate = read(iowa.get(file))
            notes, before = [], first - 1
            for a, b in runs(x, rate):
                # the next note of the run, or one or two further on, or this one again; YIN must agree but for octaves
                pitch = heard_at(x[a:b], rate, before + 1, reach=2)
                if not confirmed(x[a:b], rate, pitch):
                    say(f"!! {file} {a / rate:.2f}-{b / rate:.2f} s: {pitch:.2f} by its harmonics, not confirmed: left out")
                    continue
                before = round(pitch)
                if notes and round(notes[-1][3]) == round(pitch):
                    say(f"   {file}: {note_name(round(pitch))} twice, the later kept")
                    notes.pop()
                notes.append([file, round(a / rate, 4), round(b / rate, 4), round(pitch, 3), round(pitch)])
            heard = [n[4] for n in notes]
            if heard != list(range(heard[0], heard[0] + len(heard))) if heard else True:
                say(f"!! {file}: named {words[0]}-{words[-1]}, heard {[note_name(p) for p in heard]}")
            for n in notes:
                name = f"{sound}/{sound}_{note_name(n[4])}_{strength}.wav"
                if name in out:
                    say(f"!! {name} is in two files, {out[name][0]} kept")
                    continue
                out[name] = n
    return out


# --------------------------------------------------------- for make_sounds.py


class Notes:
    """Notes of `sounds.winds.json` as files: "Flute/Flute_A4_mf.wav" is the
    note cut from its source and put exactly at A4."""

    def __init__(self, key: str, source, cache: Path):
        self.key, self.source = key, source
        self.cache = cache / key / "notes"
        self.at = json.loads(LISTED.read_text(encoding="utf8")).get(key, {}) if LISTED.exists() else {}

    def find(self, pattern: str) -> list[str]:
        import fnmatch
        return ms._in_order(p for p in self.at if fnmatch.fnmatchcase(p, pattern))

    def get(self, path: str) -> Path:
        file, a, b, pitch, label = self.at[path]
        here = self.cache / (hashlib.sha256(json.dumps([path, *self.at[path]]).encode()).hexdigest()[:20] + ".wav")
        if not here.exists():
            source = self.source.get(file) if isinstance(self.source, ms.Iowa) else self.source.member(file)
            rate = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(source)],
                                      capture_output=True, text=True, check=True).stdout.strip())
            # a note's own lead-in (Iowa's runs: 0.15 s of what came before it, which is silence) is kept for the hiss
            cut = ["-ss", f"{max(0.0, a - 0.15):.4f}"] + (["-to", f"{b:.4f}"] if b is not None else [])     # `runs` gave it 60 ms of its own
            ratio = 2 ** ((label - pitch) / 12)
            here.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, "-i", str(source), "-ac", "1",
                            "-af", f"asetrate={rate * ratio:.6f},aresample={ms.RATE}:resampler=soxr:precision=28",
                            "-c:a", "pcm_f32le", str(here)], check=True)
        return here


def libraries(cache: Path) -> dict:
    """The libraries `make_sounds.planned` and `make` read these notes from, by their keys."""
    return {"Gs": Notes("Gs", GoodSounds(cache), cache), "Ts": Notes("Ts", TinySol(cache), cache), "Iw": Notes("Iw", IowaWinds("Iw", cache), cache)}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="Gs,Ts,Iw")
    ask.add_argument("--say", action="store_true")
    asked = ask.parse_args()
    say = print if asked.say else (lambda *a: print(*a) if a and str(a[0]).startswith(("!!", "   ")) else None)
    made = {}
    for key, measure in (("Gs", measure_good_sounds), ("Ts", measure_tiny), ("Iw", measure_iowa)):
        if key in asked.only.split(","):
            found = measure(asked.cache, say)
            far = {n: v for n, v in found.items() if abs(v[3] - v[4]) > FAR}
            for n, v in far.items():
                print(f"!! {key}:{n} heard {(v[3] - v[4]) * 100:+.0f} cents from its name: left out")
            made[key] = {n: v for n, v in found.items() if n not in far}
            print(f"{key}: {len(made[key])} notes")
    # read again only now: two runs of different sources may go at once
    listed = {**(json.loads(LISTED.read_text(encoding="utf8")) if LISTED.exists() else {}), **made}
    LISTED.write_text(json.dumps(listed, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")
    ms.SUMS.write_text(json.dumps(ms.Pages.sums, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
