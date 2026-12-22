"""Which recordings the live engine alternates, and whether they sound alike.

    python tools/sound_alternation.py <cache folder> [--only celesta,snare] [--json out.json]

For every sound in `app/src/lib/sounds.json`, every layer and every key it can
be played on, this follows the app's own choice rules (`samples.ts` `choose`;
`voices.ts` `take`, any take at random) and lists which clips a run of repeated
strokes can go through (every two of the takes, either way round), which clip each neighbouring key uses, and which clip each
velocity layer uses at a key.  For two clips heard one after the other it
measures, as heard (pitch shift and gain applied):

- loudness of the first 300 ms (K-weighted, dB),
- spectral centroid of the first 300 ms (half tones apart),
- decay: how long until 30 dB under the peak (octaves apart),
- the source of each (`make_sounds.planned`, `make_sounds.session`): library,
  folder and the file's name with note, strength and take taken out.

and the noise floor of every clip (the quietest 50 ms before its end, dB
under its peak, and how flat its spectrum is there: hiss is flat, a ring is
not).

The cache is `make_sounds.py`'s; only the libraries' listings are read.
Thresholds are `ALIKE`; NOTES.md, "Every other stroke another instrument,
checked for every sound (2026-12-21)", says where they come from.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_sounds as ms  # noqa: E402

RATE = ms.RATE
# Two clips one after the other sound alike when none of these is passed.
# Set from takes of one stroke (snare, hi-hats, kick, ride, claves: loudness
# within 1.1 dB, colour within 3.7 dB but for hands and feet, decay within
# 0.55) against strokes heard as two instruments (VCSL's glockenspiel against
# Iowa's plastic mallets at the same key: colour 8.8 to 15.9 dB; Iowa's 2008
# against its 2012 crotales: 6.4).
ALIKE = {"loud": 2.0, "colour": 6.0, "decay": 1.0}


def decoded(name: str) -> np.ndarray:
    """A made sound as it is played, (samples, 2): a mono file on both sides.
    Until the merge of 2026-12-22 this was one side, made by adding the two:
    a spaced pair cancelled differently on each key (8 to 14 dB from key to
    key on Salamander's piano, Dunleavy's pan), which the sounds were then
    made mono to pass.  Everything below is measured on each side by its power,
    the two added, which no pair can cancel; a mono file measures as before."""
    made = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ms.built(name)), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"],
                          capture_output=True, check=True)
    return np.frombuffer(made.stdout, dtype="<f4").reshape(-1, 2).astype(np.float64)


def _power(x: np.ndarray) -> np.ndarray:
    """Power at each sample, the mean of the two sides' (one side's, for a mono sound)."""
    return np.mean(x ** 2, axis=1)


def _spectrum(x: np.ndarray) -> np.ndarray:
    """Power spectrum of a stretch, the mean of the two sides'."""
    w = np.hanning(len(x))[:, None]
    return np.mean(np.abs(np.fft.rfft(x * w, axis=0)) ** 2, axis=1)


def features(audio: np.ndarray, clip: list) -> dict:
    at, length, _, held, _, gain = clip
    x = audio[int(round(at * RATE)):int(round((at + length) * RATE))] * gain
    first = x[int(0.1 * RATE):int(0.6 * RATE)] if held else x[:int(0.3 * RATE)]
    if len(first) < 256:
        first = x
    loud = ms.first_loudness(x, bool(held))
    power_ = _spectrum(first)
    spec = np.sqrt(power_)
    f = np.fft.rfftfreq(len(first), 1 / RATE)
    band = (f > 50) & (f < 16000)
    centroid = float((spec[band] * f[band]).sum() / max(spec[band].sum(), 1e-12))
    size = int(0.02 * RATE)
    env = np.sqrt(np.convolve(_power(x), np.ones(size) / size, mode="valid")[::size // 2] + 1e-20)
    top = int(np.argmax(env))
    under = np.nonzero(env[top:] < env[top] * 10 ** (-30 / 20))[0]
    decay = (under[0] if len(under) else len(env) - top) * (size // 2) / RATE
    floor, floor_abs, flat = 0.0, -120.0, 0.0
    w = int(0.05 * RATE)
    # the quietest 50 ms after the first 0.1 s, before the last 0.1 s
    body = x[:max(len(x) - int(0.1 * RATE), 0)]
    if len(body) > int(0.1 * RATE) + 2 * w:
        starts = np.arange(int(0.1 * RATE), len(body) - w, w // 2)
        rms = np.array([np.sqrt(np.mean(_power(body[s:s + w]))) for s in starts])
        k = int(np.argmin(rms))
        sp = _spectrum(body[starts[k]:starts[k] + w]) + 1e-24
        flat = float(np.exp(np.mean(np.log(sp))) / np.mean(sp))
        floor = 20 * np.log10(max(rms[k], 1e-9) / max(np.abs(x).max(), 1e-9))
        floor_abs = 20 * np.log10(max(rms[k], 1e-9))
    return {"spectrum": (f, power_), "hiss": hiss(x), "peak": float(20 * np.log10(np.abs(x).max() + 1e-12)), "loud": loud, "centroid": centroid, "decay": decay, "floor": floor, "floor_abs": floor_abs, "flat": flat}


def hiss(x: np.ndarray) -> float | None:
    """dBFS of the hiss under a clip: in 85 ms windows after its first 0.2 s,
    the median power of the bins between 2 and 10 kHz (a tone's partials are
    few, hiss is in every bin), as a broadband level; the quietest window.
    Both sides by their powers (`_spectrum`)."""
    w, best = 4096, None
    if len(x) < int(1.5 * RATE):         # a short stroke: its windows would be the stroke itself
        return None
    f = np.fft.rfftfreq(w, 1 / RATE)
    band = (f > 2000) & (f < 10000)
    for s in range(int(0.2 * RATE), len(x) - w - int(0.2 * RATE), w):
        level = float(np.median(_spectrum(x[s:s + w])[band]))
        best = level if best is None else min(best, level)
    return None if best is None else float(10 * np.log10(best / (0.69 * np.sum(np.hanning(w) ** 2)) + 1e-30))


# ------------------------------------------------------------ the app's rules


def choose(clips, held, level, pitch):
    of = [c for c in clips if bool(c[3]) == held]
    if not of:
        return []
    layer = of[0][2]
    for c in of:
        if abs(c[2] - level) < abs(layer - level):
            layer = c[2]
    there = [c for c in of if c[2] == layer]
    if pitch is None:
        return there
    near = there[0][4]
    for c in there:
        if abs(c[4] - pitch) < abs(near - pitch):
            near = c[4]
    return [c for c in there if abs(c[4] - near) < 0.5]


def beside(clips, one, pitch, near):
    best = None
    for c in clips:
        if c[3] != one[3] or c[2] != one[2] or abs(c[4] - one[4]) < 0.5 or abs(c[4] - pitch) > near:
            continue
        if best is None or abs(c[4] - pitch) < abs(best[4] - pitch):
            best = c
    return best


def played(clips, held, level, pitch, near=0):
    """The clips a run of strokes at one key goes through, in any order (`take`)."""
    hit = choose(clips, False, level, pitch) if not held else []
    if hit:
        if pitch is not None and len(hit) < 2 and near:
            also = beside(clips, hit[0], pitch, near)
            return [hit[0], also] if also else hit
        return hit
    return choose(clips, True, level, pitch)


# ------------------------------------------------------------------- checking


BANDS = 80 * 2 ** (np.arange(0, 22) / 3)          # third octaves, 80 Hz to 10 kHz


def heard_as(f: dict, clip: list, key: float | None) -> dict:
    speed = 1.0 if key is None or clip[4] is None else 2 ** ((key - clip[4]) / 12)
    hz, p = f["spectrum"]
    edges = np.concatenate([BANDS * 2 ** (-1 / 6), [BANDS[-1] * 2 ** (1 / 6)]])
    bands = np.array([p[(hz * speed >= lo) & (hz * speed < hi)].sum() for lo, hi in zip(edges[:-1], edges[1:])]) + 1e-20
    return {**f, "centroid": f["centroid"] * speed, "decay": f["decay"] / speed, "bands": 10 * np.log10(bands / bands.sum())}


def colour(a: np.ndarray, b: np.ndarray) -> float:
    """How far apart two sounds' third-octave balance is: the mean dB between
    them over the bands either has within 30 dB of its loudest."""
    there = (a > a.max() - 30) | (b > b.max() - 30)
    return float(np.mean(np.abs(np.maximum(a, a.max() - 30)[there] - np.maximum(b, b.max() - 30)[there])))


def differ(a: dict, b: dict) -> dict:
    return {"loud": round(b["loud"] - a["loud"], 2), "bright": round(12 * float(np.log2(max(b["centroid"], 1) / max(a["centroid"], 1))), 2),
            "colour": round(colour(a["bands"], b["bands"]), 2),
            "decay": round(float(np.log2(max(b["decay"], 0.01) / max(a["decay"], 0.01))), 2)}


def audible(d: dict) -> list[str]:
    return [k for k, room in ALIKE.items() if abs(d[k]) > room]


def check(name: str, made: dict, plan: list | None, near: int = 0) -> dict:
    clips = made["clips"]
    audio = decoded(name)
    feats = [features(audio, c) for c in clips]
    where = {id(c): k for k, c in enumerate(clips)}
    src = [ms.session(p, name) for p in plan] if plan is not None and len(plan) == len(clips) else None
    out = {"name": name, "clips": len(clips), "planned": None if plan is None else len(plan), "turns": [], "keys": [], "layers": [],
           "sources": None if plan is None else [f"{p[3]}:{p[4]}" for p in plan], "session": src,
           "feats": [{k: v for k, v in f.items() if k != "spectrum"} for f in feats]}
    pitched = any(c[4] is not None for c in clips)
    for held in (False, True):
        levels = sorted({c[2] for c in clips if bool(c[3]) == held})
        if not levels:
            continue
        pitches = sorted({c[4] for c in clips if bool(c[3]) == held and c[4] is not None})
        keys = list(range(int(np.floor(pitches[0])) - 2, int(np.ceil(pitches[-1])) + 3)) if pitched else [None]
        for level in levels:
            before = None
            for key in keys:
                run = played(clips, held, level, key, near)
                ids = [where[id(c)] for c in run]
                # every two takes: the app picks a take at random (2026-12-22), so any one can follow any other
                pairs = [(i, j) for i in range(len(run)) for j in range(i + 1, len(run))]
                for i, j in pairs:
                    a, b = run[i], run[j]
                    d = differ(heard_as(feats[ids[i]], a, key), heard_as(feats[ids[j]], b, key))
                    out["turns"].append({"held": held, "level": level, "key": key, "a": ids[i], "b": ids[j], **d,
                                         "beside": bool(pitched and abs(a[4] - b[4]) >= 0.5),
                                         "audible": audible(d), "other": src is not None and src[ids[i]] != src[ids[j]]})
                if before is not None and key is not None and ids[0] != before:
                    d = differ(heard_as(feats[before], clips[before], key - 1), heard_as(feats[ids[0]], clips[ids[0]], key))
                    out["keys"].append({"held": held, "level": level, "key": key, "a": before, "b": ids[0], **d,
                                        "other": src is not None and src[before] != src[ids[0]]})
                before = ids[0]
        if len(levels) > 1:
            for key in keys:
                firsts = [where[id(played(clips, held, level, key, 0)[0])] for level in levels]
                for (la, a), (lb, b) in zip(list(zip(levels, firsts)), list(zip(levels, firsts))[1:]):
                    d = differ(heard_as(feats[a], clips[a], key), heard_as(feats[b], clips[b], key))
                    out["layers"].append({"held": held, "key": key, "levels": [la, lb], "a": a, "b": b, **d,
                                          "other": src is not None and src[a] != src[b]})
    return out


CHECKED = Path(__file__).resolve().parent / "sounds.check.json"


def summary(got: dict, made: dict) -> dict:
    """What the test needs of a check: the flagged turns, the biggest jump in
    loudness from one key to the next in a layer, and each clip's hiss."""
    flagged = [[t["key"], t["level"], int(t["held"]), t["a"], t["b"], t["loud"], t["colour"], t["decay"], t["audible"], t["other"]]
               for t in got["turns"] if t["audible"] or t["other"]]
    jumps = [abs(k["loud"]) for k in got["keys"]]
    return {"sum": made["sum"], "turns": len(got["turns"]), "flagged": flagged, "jump": round(max(jumps), 2) if jumps else 0.0,
            "hiss": [None if f["hiss"] is None else round(f["hiss"] - f["peak"], 1) for f in got["feats"]]}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="")
    ask.add_argument("--near", type=int, default=0, help="half tones the old `beside` reached (2 before 2026-12-21; the app now uses none)")
    ask.add_argument("--json", type=Path)
    ask.add_argument("--write", action="store_true", help="write tools/sounds.check.json, which tests/test_sound_sessions.py holds the sounds to")
    asked = ask.parse_args()
    libraries = ms.libraries_at(asked.cache)
    made = json.loads(ms.LISTED.read_text(encoding="utf8"))["sounds"]
    found = []
    for name in made:
        if asked.only and name not in asked.only.split(","):
            continue
        plan = ms.planned(name, ms.SOUNDS[name], libraries) if name in ms.SOUNDS else None
        got = check(name, made[name], plan, asked.near)
        found.append(got)
        bad = [t for t in got["turns"] if t["audible"] or t["other"]]
        print(f"{name}: {got['clips']} clips{'' if got['planned'] == got['clips'] else ' (planned ' + str(got['planned']) + ')'}, "
              f"{len(got['turns'])} turns, {len(bad)} flagged", flush=True)
    if asked.write:
        # with --only, the other sounds keep what was measured of them before
        kept = json.loads(CHECKED.read_text(encoding="utf8")) if asked.only and CHECKED.exists() else {}
        kept.update({one["name"]: summary(one, made[one["name"]]) for one in found})
        CHECKED.write_text(json.dumps({name: kept[name] for name in made if name in kept}, indent=0) + "\n", encoding="utf8", newline="\n")
    if asked.json:
        asked.json.write_text(json.dumps(found), encoding="utf8")


if __name__ == "__main__":
    main()
