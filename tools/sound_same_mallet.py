"""Are two sets of recordings of one instrument the same mallet and strength?

    python tools/sound_same_mallet.py <cache> <main sound> <candidate sound>...

The owner (2026-12-23) allows another set's notes into a sound's gaps only "if
the recordings are reliable, so same strength, same mallets, just played lower
or higher on the instrument".  This holds the main sound's recordings against
each candidate's at the same keys (or the nearest within 1.3 half tones), both
made as `make_sounds.make` makes them but before the colour is evened across the
keys (`coloured`), and measures as `sound_alternation.py` hears two clips one
after the other, the candidate shifted to the main recording's pitch:

- colour: the mean dB apart of the third-octave balance (takes of one stroke
  1.1-3.3, two mallets 6.4-15.9);
- brightness: the spectral centroid, in half tones;
- decay: how long until 30 dB under the peak, in octaves.

Each is set beside the candidate's own neighbouring keys (a key against the
one a half tone up, both heard at the upper): what a step of the keyboard
costs inside one set.  A key passes where colour is within 3.3 dB, brightness
within the set's own step (90th percentile, at least 2 half tones) and decay
within 1 octave.  A candidate is "same" only where every compared key passes.

Iowa's octave files (`IO:`) are cut on first use and the cuts are written to
`<cache>/IO/cuts.json`: give it a cache of your own.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_sounds as ms  # noqa: E402
import sound_alternation as sa  # noqa: E402

COLOUR = 3.3        # the most two takes of one stroke lie apart (references: NOTES.md, 2026-12-21)
DECAY = 1.0         # sound_alternation.ALIKE


def raw_clips(name: str, libraries: dict) -> list[dict]:
    """A sound's struck pitched clips as `make` makes them, colour not evened."""
    got: dict = {}

    def keep(clips, pile, _name=""):
        got["clips"], got["pile"] = [list(c) for c in clips], [p.copy() for p in pile[::2]]
        return set()
    coloured, written = ms.coloured, ms.written
    ms.coloured, ms.written = keep, (lambda _name, _data: b"")
    try:
        ms.make(name, ms.SOUNDS[name], libraries, False)
    finally:
        ms.coloured, ms.written = coloured, written
    out = []
    for c, x in zip(got["clips"], got["pile"]):
        if c[3] or c[4] is None:
            continue
        clip = [0.0, len(x) / ms.RATE, c[2], 0, c[4], 1.0]
        out.append({"p": c[4], "f": sa.features(x, clip), "clip": clip})
    return sorted(out, key=lambda t: t["p"])


def heard(a: dict, key: float) -> dict:
    return sa.heard_as(a["f"], a["clip"], key)


def compare(main: list[dict], cand: list[dict]) -> dict:
    steps = [sa.differ(heard(a, b["p"]), heard(b, b["p"])) for a, b in zip(cand, cand[1:]) if b["p"] - a["p"] < 1.5]
    own = {k: float(np.percentile([abs(s[k]) for s in steps], 90)) if steps else float("nan") for k in ("colour", "bright", "decay")}
    rows = []
    for m in main:
        near = min(cand, key=lambda t: abs(t["p"] - m["p"]))
        if abs(near["p"] - m["p"]) > 1.3:
            rows.append({"key": m["p"], "none": True})
            continue
        d = sa.differ(heard(near, m["p"]), heard(m, m["p"]))
        ok = d["colour"] <= COLOUR and abs(d["bright"]) <= max(own["bright"], 2.0) and abs(d["decay"]) <= DECAY
        rows.append({"key": m["p"], "at": near["p"], **d, "ok": ok})
    compared = [r for r in rows if "none" not in r]
    return {"own": own, "rows": rows, "same": bool(compared) and all(r["ok"] for r in compared)}


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("main")
    ask.add_argument("candidates", nargs="+")
    asked = ask.parse_args()
    libraries = ms.libraries_at(asked.cache)
    main_ = raw_clips(asked.main, libraries)
    for name in asked.candidates:
        got = compare(main_, raw_clips(name, libraries))
        own = got["own"]
        print(f"\n{asked.main} against {name}: {'SAME' if got['same'] else 'not the same'} mallet and strength "
              f"(its own key-to-key step, p90: colour {own['colour']:.1f} dB, brightness {own['bright']:.1f} st, decay {own['decay']:.2f} oct)")
        for r in got["rows"]:
            if "none" in r:
                print(f"  {r['key']:6.2f}: no recording within a half tone")
            else:
                print(f"  {r['key']:6.2f} ~ {r['at']:6.2f}: colour {r['colour']:5.1f} dB  brightness {r['bright']:+5.1f} st  "
                      f"decay {r['decay']:+5.2f} oct  {'ok' if r['ok'] else 'apart'}")


if __name__ == "__main__":
    main()
