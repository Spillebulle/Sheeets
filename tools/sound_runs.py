"""Cut Iowa's chromatic runs into notes, and measure each: `tools/sounds.cuts.json`.

    python tools/sound_runs.py <cache folder> [--only Guitar,Violin.pizz]

Iowa recorded its guitar, and its 2012 violin and viola at pp and mf, as one
file to a string, a strength and a stretch of notes, each note let ring and
the next played after a silence.  The stretch in the name is not to be
trusted ("Violin.arco.mf.sulG.C4B5" holds C4 to B4), so every note is found
where it sounds and its pitch measured there; the name's first note is only
checked against what was heard.  `make_sounds.IowaRuns` reads the result.

A note is where the sound stands 20 dB over the file's quiet; it is cut from
just after the note before has died (keeping its own silence in front, which
`make_sounds.hiss_of` measures the hiss from) to just before the next note
begins.  Each line written is [from, to, the note heard, how far off it in
half tones].
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_sounds as ms  # noqa: E402

RATE = ms.RATE
RUN = re.compile(r"^(Guitar|Violin|Viola)\.[a-z_.A-Z]*?(sul_?[A-G])[a-z.]*\.([A-G]b?\d)([A-G]b?\d)?\.stereo\.aif$")
RUN_PAGES = ("/MIS/Piano_Other/guitar/", "/MIS/Strings/violin2012/", "/MIS/Strings/viola2012/")
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def named(word: str) -> int:
    return 12 * (int(word[-1]) + 1) + NAMES[word[0]] - (1 if "b" in word[1:-1] else 0)


def notes(x: np.ndarray) -> list[tuple[int, int]]:
    """Where each note sounds, in samples.  Iowa edited its guitar and violin
    runs to silence between the notes (a guitar's ring sits 40 dB under its
    attack for ten seconds, louder than a pp note's start), so there a note is
    what lies between two stretches of 40 ms or more 70 dB under the file's
    loudest.  Its viola runs were left as recorded, with the room 70 to 75 dB
    under full scale and bumps to -59: there a note is what stands 15 dB over
    the room (the 30th percentile), and two are apart after 0.25 s under it.
    A note begins where it first comes within 30 dB of its own loudest."""
    w = int(0.02 * RATE)
    level = 10 * np.log10(np.array([np.mean(x[k:k + w] ** 2) for k in range(0, len(x) - w, w)]) + 1e-20)
    edited = np.mean(level < -120) > 0.02
    if edited:
        on, apart = level > level.max() - 70, 2
    else:
        on, apart = level > max(np.percentile(level, 30) + 15, level.max() - 70), 13
    found, start, off = [], None, 0
    for k, o in enumerate(list(on) + [False] * apart):
        if o:
            if start is None:
                start = k
            off = 0
        elif start is not None:
            off += 1
            if off >= apart or k >= len(on):
                found.append((start, k - off + 1))
                start, off = None, 0
    out = []
    for a, b in found:
        if (b - a) * 0.02 < 0.15:
            continue
        top = level[a:b].max()
        a += int(np.argmax(level[a:b] > top - 30))
        out.append((a * w, b * w))
    return out


def pitch_of(seg: np.ndarray, low: int, high: int) -> float:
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
        base = ms.hz(p)
        got = [root[np.abs(f - base * n) < max(1.5, base * n * 0.025)].max(initial=0) for n in range(1, 11) if base * n < 9000]
        between = [root[np.abs(f - base * (n + 0.5)) < max(1.5, base * 0.05)].max(initial=0) for n in range(1, 10) if base * n < 8500]
        return sum(got) / np.sqrt(len(got)) - 0.9 * sum(between) / np.sqrt(max(1, len(between)))

    note = max(range(low, min(high, 110) + 1), key=score)
    base, found = ms.hz(note), []
    for n in range(1, 9):
        near = np.abs(f - base * n) < base * n * 0.03
        if base * n < 12000 and near.any():
            found.append((m[near].max(), ms.midi(f[near][np.argmax(m[near])] / n)))
    top = max(v for v, _ in found)
    return float(np.median([p for v, p in found if v > top * 10 ** (-30 / 20)]))


def cut(x: np.ndarray, first: int, held: bool, plucked: bool = False) -> tuple[list, list[str]]:
    """The notes of a run: [from, to (seconds), the pitch heard (half tones,
    to a hundredth)], and what is wrong with them.  A stretch shorter than
    0.4 s, or 30 dB under the loudest note's attack, is a noise between
    notes, not a note."""
    found = notes(x)
    tops = [np.abs(x[a:b]).max() for a, b in found]
    found = [(a, b) for (a, b), t in zip(found, tops) if b - a >= int(0.4 * RATE) and t > max(tops) * 10 ** (-30 / 20)]
    out, said = [], []
    for k, (a, b) in enumerate(found):
        begin = max(found[k - 1][1] + int(0.05 * RATE) if k else 0, a - int(0.4 * RATE))
        end = min(found[k + 1][0] - int(0.05 * RATE) if k + 1 < len(found) else len(x), b + int(1.0 * RATE))
        # a plucked string is heard in its first 0.4 s: later the open strings ringing with it are as loud
        # (a violin's G-string pizzicato was heard at 62.2, its open D, three times in one run)
        seg = x[a + int((0.15 if held else 0.02) * RATE):a + int(min(0.4 if plucked else 1.5, (b - a) / RATE) * RATE)]
        out.append([round(begin / RATE, 3), round(end / RATE, 3), round(pitch_of(seg, first - 2, first + 40), 2)])
    # a run goes up a half tone at a time: a note heard out of its place (the low E string's G#2 was heard at
    # 55.8, its partials an octave and more above where the run had got to) is left out, and said
    kept, last = [], first - 1
    for one in out:
        if last < round(one[2]) <= last + 3:
            kept.append(one)
            last = round(one[2])
        else:
            said.append(f"{one[2]} at {one[0]} s left out, after {last}")
    seq = [int(round(n)) for _, _, n in kept]
    if seq and seq[0] != first:
        said.append(f"begins at {seq[0]}, named {first}")
    if any(b - a != 1 for a, b in zip(seq, seq[1:])):
        said.append(f"a gap: {seq}")
    return kept, said


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="")
    ask.add_argument("--out", type=Path, default=ms.IowaRuns.CUTS, help="where to write (to run several at once, then joined by hand)")
    asked = ask.parse_args()
    iowa = ms.Iowa("I", asked.cache)
    runs = ms.IowaRuns("IR", iowa)        # as it reads them: the viola at the rate it was recorded at
    done = json.loads(asked.out.read_text(encoding="utf8")) if asked.out.exists() else {}
    files = sorted(n for n, url in iowa.at.items() if RUN.match(n) and any(p in urllib_unquote(url) for p in RUN_PAGES))
    for name in files:
        if asked.only and not any(name.startswith(o) for o in asked.only.split(",")) or name in done:
            continue
        for attempt in range(4):         # Iowa's server lets a fetch time out now and then
            try:
                x = ms.heard(runs.get(name)).mean(axis=1)
                break
            except OSError as why:
                print("  again:", why, flush=True)
        else:
            raise SystemExit(f"{name} could not be fetched")
        first = named(RUN.match(name)[3])
        done[name], said = cut(x, first, ".arco." in name, ".pizz." in name)
        print(name, len(done[name]), "notes", "; ".join(said), flush=True)
        asked.out.write_text(json.dumps(dict(sorted(done.items())), indent=0) + "\n", encoding="utf8", newline="\n")
        ms.SUMS.write_text(json.dumps(ms.Pages.sums, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")


def urllib_unquote(url: str) -> str:
    import urllib.parse
    return urllib.parse.unquote(url)


if __name__ == "__main__":
    main()
