"""Cut Iowa's older brass recordings into notes, and measure each: `tools/sounds.scales.json`.

    python tools/sound_scales.py <cache folder> [--only BassTrombone,Trumpet.novib]

Iowa recorded its trumpet, trombones, tuba and horn (1997-2003, 16-bit mono,
an anechoic room) as one file to a strength and an octave, each note held
and the next played after a stretch of digital silence.  Its "2012" files of
the same instruments are those takes cut up at ff only (left and right equal
sample for sample), so the pp and mf layers are here and nowhere else.

A note is what lies between two stretches of 40 ms or more 70 dB under the
file's loudest (or 12 dB over its quietest, where the hiss was not gated); it begins where it first comes within 30 dB of its own
loudest.  It is cut from a little before that (its own quiet in front, which
`make_sounds.hiss_of` measures the hiss from) to just before the next one.
Its pitch is measured from where its partials lie, so a note played a little
sharp or flat is played back in tune.  The range in a file's name is only
checked against what was heard ("Trumpet.novib.mf.C4B4" holds C4 to Bb4).
`make_sounds.IowaScales` reads the result: [from, to (seconds), pitch heard].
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
SCALE = re.compile(r"^(\w+)\.(?:\w+\.)*?(pp|mf|ff)\. ?([A-G]b?\d)([A-G]b?\d)?\.aiff$")
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def named(word: str) -> int:
    return 12 * (int(word[-1]) + 1) + NAMES[word[0]] - (1 if "b" in word[1:-1] else 0)


def notes(x: np.ndarray) -> list[tuple[int, int]]:
    """Where each note sounds, in samples."""
    w = int(0.02 * RATE)
    level = 10 * np.log10(np.array([np.mean(x[k:k + w] ** 2) for k in range(0, len(x) - w, w)]) + 1e-20)
    # most files are silent between notes; some (the bass trombone's) keep their room's hiss there, 50 dB under
    on = level > max(level.max() - 70, np.percentile(level, 5) + 12)
    found, start, off = [], None, 0
    for k, o in enumerate(list(on) + [False] * 3):
        if o:
            if start is None:
                start = k
            off = 0
        elif start is not None:
            off += 1
            if off >= 2 or k >= len(on):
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
    high exactly, from where its strong partials lie (the middle of the first
    eight within 30 dB of the strongest)."""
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

    note = max(range(max(low, 20), min(high, 110) + 1), key=score)
    base, found = ms.hz(note), []
    for n in range(1, 9):
        near = np.abs(f - base * n) < base * n * 0.03
        if base * n < 12000 and near.any():
            found.append((m[near].max(), ms.midi(f[near][np.argmax(m[near])] / n)))
    top = max(v for v, _ in found)
    return float(np.median([p for v, p in found if v > top * 10 ** (-30 / 20)]))


def cut(x: np.ndarray, first: int) -> tuple[list, list[str]]:
    """The notes of a scale, [from, to, pitch heard], and what is odd in it.
    A stretch shorter than 0.4 s or 30 dB under the loudest note is a noise
    between notes (a breath, a valve), not a note."""
    found = notes(x)
    tops = [np.abs(x[a:b]).max() for a, b in found]
    found = [(a, b) for (a, b), t in zip(found, tops) if b - a >= int(0.4 * RATE) and t > max(tops) * 10 ** (-30 / 20)]
    out, said = [], []
    for k, (a, b) in enumerate(found):
        begin = max(found[k - 1][1] + int(0.05 * RATE) if k else 0, a - int(0.4 * RATE))
        end = min(found[k + 1][0] - int(0.05 * RATE) if k + 1 < len(found) else len(x), b + int(0.5 * RATE))
        seg = x[a + int(0.15 * RATE):a + int(min(1.5, (b - a) / RATE) * RATE)]
        out.append([round(begin / RATE, 3), round(end / RATE, 3), round(pitch_of(seg, first - 3, first + 24), 2)])
    # a scale goes up a half tone at a time: a note heard out of its place is left out, and said
    kept, last = [], first - 1
    for one in out:
        if last < round(one[2]) <= last + 3 and abs(one[2] - round(one[2])) < 0.45:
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
    asked = ask.parse_args()
    iowa = ms.IowaScales("IS", asked.cache)
    done = json.loads(ms.IowaScales.CUTS.read_text(encoding="utf8")) if ms.IowaScales.CUTS.exists() else {}
    for name in sorted(iowa.at):
        if asked.only and not any(name.startswith(o) for o in asked.only.split(",")) or name in done or not SCALE.match(name):
            continue
        for attempt in range(4):         # Iowa's server lets a fetch time out now and then
            try:
                x = ms.heard(iowa.get(name)).mean(axis=1)
                break
            except OSError as why:
                print("  again:", why, flush=True)
        else:
            raise SystemExit(f"{name} could not be fetched")
        done[name], said = cut(x, named(SCALE.match(name)[3]))
        print(name, len(done[name]), "notes", f"{done[name][0][2]:.2f}-{done[name][-1][2]:.2f}" if done[name] else "", "; ".join(said), flush=True)
        ms.IowaScales.CUTS.write_text(json.dumps(dict(sorted(done.items())), indent=0) + "\n", encoding="utf8", newline="\n")
        ms.SUMS.write_text(json.dumps(ms.Pages.sums, indent=0, sort_keys=True) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
