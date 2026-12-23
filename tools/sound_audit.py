"""How alike a pitched sound's notes are, as the Instruments screen plays them.

Reads what `app/tools/sound-check.mjs <out> 48000 <sounds> audit` rendered
(`<sound>-audit.wav` and its plan `<sound>-audit.json`: every key struck at 90
and struck again, each recording's own key at 30, 70 and 120) and measures
each hit:

Each key is struck alone (4 s after anything else), so that what was
measured is that key, and struck again 0.6 s later, as a player would.

- colour: the energy in four bands of harmonic number (the fundamental, 2-3,
  4-8, 9 and up) in dB of the whole, over its first 0.35 s, so that a note
  and the note above it compare though their pitch differs;
- decay: how many dB it falls from 0.03-0.13 s to 0.33-0.43 s.

Then compares (the owner: "each hit should sound like the last", 2026-12-21):

- hit to hit: a key and the same key struck again;
- key to key: neighbouring keys, split into those played from one recording
  (one semitone of playback rate apart: the calibration, what a step of the
  keyboard costs anyway) and those across a boundary between recordings;
- touch: a recording's own key at 30 against 120, loudness taken out.

A sound is flagged where a boundary step is more than twice the within-one-
recording step (90th percentile) and over 3 dB of colour or decay, where a
hit differs from the hit before by over 1.5 dB, or where touch moves the
colour by over 3 dB.

    python tools/sound_audit.py <dir with the renders> [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile

BANDS = [(0.7, 1.4), (1.4, 3.5), (3.5, 8.5), (8.5, 1e9)]


def hz(pitch: float) -> float:
    return 440.0 * 2 ** ((pitch - 69) / 12)


def features(x: np.ndarray, rate: int, at: float, pitch: float) -> dict:
    a = int(at * rate)
    seg = x[a:a + int(0.35 * rate)]
    # each side by its power, the two added (a spaced pair added cancels by key: 2026-12-22)
    spec = np.sum(np.abs(np.fft.rfft(seg * np.hanning(len(seg))[:, None], axis=0)) ** 2, axis=1)
    f = np.fft.rfftfreq(len(seg), 1 / rate)
    f0 = hz(pitch)
    e = np.array([spec[(f >= lo * f0) & (f < min(hi * f0, 20000))].sum() for lo, hi in BANDS]) + 1e-20
    colour = 10 * np.log10(e / e.sum())

    def rms(t0: float, t1: float) -> float:
        s = x[a + int(t0 * rate):a + int(t1 * rate)]
        return 10 * np.log10(np.mean(np.sum(s ** 2, axis=1)) + 1e-24)
    return {"colour": colour, "decay": rms(0.03, 0.13) - rms(0.33, 0.43), "loud": rms(0.0, 0.2)}


def apart(a: dict, b: dict) -> tuple[float, float]:
    """(colour, decay) differences in dB; a band more than 30 dB under the
    strongest counts as 30 under (what is that far down is not what is heard)."""
    ca, cb = np.maximum(a["colour"], a["colour"].max() - 30), np.maximum(b["colour"], b["colour"].max() - 30)
    return float(np.abs(ca - cb).max()), float(abs(a["decay"] - b["decay"]))


def nearest(clips: list[int], pitch: int) -> int:
    return min(clips, key=lambda c: (abs(c - pitch), c))


def audit(wav: Path, plan: dict) -> dict:
    rate, x = wavfile.read(wav)
    x = x.astype(float) if x.ndim == 2 else x.astype(float)[:, None]
    clips = sorted(set(plan["clips"]))
    hits = [{**h, **features(x, rate, h["at"], h["pitch"])} for h in plan["hits"]]
    keys = [h for h in hits if h["kind"] == "key"]
    again = {h["pitch"]: h for h in hits if h["kind"] == "again"}
    within, across = [], []
    for a, b in zip(keys, keys[1:]):
        d = apart(a, b)
        (within if nearest(clips, a["pitch"]) == nearest(clips, b["pitch"]) else across).append((a["pitch"], b["pitch"], *d))
    repeat = [(h["pitch"], *apart(h, again[h["pitch"]]), abs(h["loud"] - again[h["pitch"]]["loud"])) for h in keys if h["pitch"] in again]
    touch = []
    for c in clips:
        at = {h["level"]: h for h in hits if h["kind"] == "touch" and h["pitch"] == c}
        if 30 in at and 120 in at:
            touch.append((c, *apart(at[30], at[120])))
    p90 = lambda v: float(np.percentile(v, 90)) if v else 0.0
    base_c, base_d = p90([w[2] for w in within]), p90([w[3] for w in within])
    worst_across = max(across, key=lambda w: max(w[2] / max(base_c, 1.0), w[3] / max(base_d, 1.0)), default=None)
    worst_repeat = max(repeat, key=lambda r: max(r[1], r[2], r[3]), default=None)
    worst_touch = max(touch, key=lambda t: t[1], default=None)
    why = []
    if worst_across and ((worst_across[2] > 2 * base_c and worst_across[2] > 3) or (worst_across[3] > 2 * base_d and worst_across[3] > 3)):
        why.append(f"keys {worst_across[0]}-{worst_across[1]} across recordings: colour {worst_across[2]:.1f} dB, decay {worst_across[3]:.1f} dB "
                   f"(one recording's step: {base_c:.1f}, {base_d:.1f})")
    if worst_repeat and max(worst_repeat[1:]) > 1.5:
        why.append(f"key {worst_repeat[0]} struck again: colour {worst_repeat[1]:.1f}, decay {worst_repeat[2]:.1f}, level {worst_repeat[3]:.1f} dB")
    if worst_touch and worst_touch[1] > 3:
        why.append(f"key {worst_touch[0]} at 30 against 120: colour {worst_touch[1]:.1f} dB")
    return {"what": plan["what"], "recordings": len(clips), "within": [round(base_c, 1), round(base_d, 1)],
            "across": None if not worst_across else [worst_across[0], worst_across[1], round(worst_across[2], 1), round(worst_across[3], 1)],
            "again": None if not worst_repeat else [worst_repeat[0], *[round(float(v), 1) for v in worst_repeat[1:]]],
            "touch": None if not worst_touch else [worst_touch[0], round(worst_touch[1], 1), round(worst_touch[2], 1)],
            "flagged": why}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("dir", type=Path)
    ask.add_argument("--json", type=Path)
    asked = ask.parse_args()
    rows = []
    for plan_path in sorted(asked.dir.glob("*-audit.json")):
        wav = plan_path.with_suffix(".wav")
        if wav.exists():
            rows.append(audit(wav, json.loads(plan_path.read_text(encoding="utf8"))))
    print(f"{'sound':24} rec  within(c,d)  worst across (keys c d)   worst again (key c d lvl)   touch (key c d)")
    for r in rows:
        print(f"{r['what']:24} {r['recordings']:3}  {r['within'][0]:4.1f} {r['within'][1]:4.1f}   {str(r['across']):26} {str(r['again']):28} {str(r['touch'])}")
        for why in r["flagged"]:
            print("    !", why)
    if asked.json:
        asked.json.write_text(json.dumps(rows, indent=1), encoding="utf8")
    sys.exit(0)


if __name__ == "__main__":
    main()
