"""How good each recording the app's sounds are made of is, as a file.

    python tools/sound_quality.py <cache folder> [--only snare,gong] [--json out.json]

For every sound in `make_sounds.SOUNDS` it takes the files `make_sounds.planned`
says the sound is made of (every microphone of an "a + b" sum too), from
`make_sounds.py`'s cache, and measures each at its own rate:

- what it is: container, codec (lossless or not), sample rate, bits stored and
  bits used (a 24-bit file whose lowest 8 bits are always 0 is 16-bit), and
  channels (a stereo file whose two sides are the same is mono);
- bandwidth: where the long-term spectrum ends, and whether it ends in a wall
  (more than 25 dB down within 1 kHz and nothing after it up to the top: what
  an MP3 or Ogg encoder, or a low rate made higher, leaves; a real recording's
  hiss goes on to the top);
- noise floor: the hiss as `make_sounds.hiss_of` measures it, and the quietest
  50 ms before the stroke, in dB under the peak;
- clipping: runs of 3 samples or more at 0.999 of full scale (`clip`), and
  at the file's own peak (`flat`: a limiter's flat top); DC offset (dB of the
  mean under the peak);
- a cut tail: the last 50 ms still within 40 dB of the loudest 50 ms and
  still falling (3 dB over the last 0.3 s), in a file shorter than the
  sound keeps (`long`, or `held` for a roll): a ring cut after that is never
  heard;
- per sound: layers, files, and for a pitched sound the range and the largest
  gap between recorded notes, per layer, in half tones.

Nothing here changes a sound; `make_sounds.py` does.  The floor these numbers
were held to is written in NOTES.md (2026-12-22).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_sounds as ms  # noqa: E402

LOSSLESS = {"pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_s16be", "pcm_s24be", "pcm_s32be", "pcm_f32le", "pcm_f32be", "pcm_u8", "flac", "alac", "wavpack"}


def probe(path: Path) -> dict:
    got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                                    capture_output=True, check=True).stdout)
    s = got["streams"][0]
    bits = int(s.get("bits_per_raw_sample") or s.get("bits_per_sample") or 0)
    return {"container": got["format"]["format_name"], "codec": s["codec_name"], "rate": int(s["sample_rate"]),
            "channels": int(s["channels"]), "bits": bits, "lossless": s["codec_name"] in LOSSLESS}


def decoded(path: Path, rate: int, channels: int, fmt: str = "f32le") -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", fmt, "-ac", str(channels), "-ar", str(rate), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4" if fmt == "f32le" else "<i4").reshape(-1, channels)


def bits_used(path: Path, info: dict) -> int | None:
    """How many of the stored bits ever change: 32 less the trailing zeros all samples share."""
    if not info["lossless"] or info["codec"].startswith("pcm_f"):
        return None
    x = decoded(path, info["rate"], info["channels"], "s32le").ravel()
    x = x[x != 0]
    if not len(x):
        return None
    low = np.bitwise_or.reduce(x.astype(np.int64) & 0xFFFFFFFF)
    zeros = (int(low) & -int(low)).bit_length() - 1
    return 32 - zeros


def bandwidth(x: np.ndarray, rate: int) -> tuple[float, float | None]:
    """The attack's spectrum (the first 0.25 s from the stroke, smoothed over
    500 Hz, dB under its loudest): the highest frequency within 60 dB of the
    top, and the frequency of a wall if there is one: everything from there to
    the top more than 115 dB under, where a recording has at least its hiss and
    its stick's noise.  A Freesound -hq.ogg preview (Vorbis) of thunder: -102 dB
    at 15 kHz, -121 at 16, -141 above; VCSL's WAVs: -18 to -56 dB at 18 kHz."""
    mono = x.mean(axis=1)
    a = np.abs(mono)
    s = max(0, int(np.argmax(a > 0.05 * a.max())) - int(0.002 * rate))
    w = 4096
    seg = mono[s:s + int(0.25 * rate)]
    seg = np.concatenate([seg, np.zeros(max(0, w - len(seg)))])
    frames = np.lib.stride_tricks.sliding_window_view(seg, w)[::w // 4]
    p = np.mean(np.abs(np.fft.rfft(frames * np.hanning(w), axis=1)) ** 2, axis=0) + 1e-30
    f = np.fft.rfftfreq(w, 1 / rate)
    k = max(1, int(500 / (rate / w)))
    db = 10 * np.log10(np.convolve(p, np.ones(k) / k, mode="same"))
    db -= db[f > 50].max()
    use = (f > 100) & (f < rate / 2 - 500)
    within = f[use][db[use] > -60]
    band = float(within.max()) if len(within) else 0.0
    wall = None
    top = np.maximum.accumulate(db[use][::-1])[::-1]        # the loudest from each frequency up
    fu = f[use]
    for i in range(np.searchsorted(fu, 4000), np.searchsorted(fu, 0.9 * rate / 2)):       # not the converter's own edge
        if top[i] < -115 and db[use][max(0, i - int(1000 / (rate / w)))] > -110:
            wall = float(fu[i])
            break
    return band, wall


def one(library: str, path: str, libraries: dict, struck: bool, kept: float = 1e9) -> dict:
    src = libraries[library].get(path.split("@")[0])
    info = probe(src)
    x = decoded(src, info["rate"], info["channels"]).astype(np.float64)
    if "@" in path:
        x = x[int(float(path.split("@")[1].split("=")[0]) * info["rate"]):]
    peak = float(np.abs(x).max()) + 1e-12
    pdb = 20 * np.log10(peak)
    # clipping: runs of 3+ samples at 0.999 of full scale or at the file's own flat top
    full, flat = 0, 0
    for ch in range(x.shape[1]):
        a = np.abs(x[:, ch])
        for level, kind in ((0.999, "full"), (float(a.max()) * 0.99999, "flat")):
            at = a >= level
            if at.sum() >= 3:
                edges = np.diff(np.concatenate([[0], at.astype(np.int8), [0]]))
                runs = int(np.sum(np.nonzero(edges == -1)[0] - np.nonzero(edges == 1)[0] >= 3))
                full, flat = (max(full, runs), flat) if kind == "full" else (full, max(flat, runs))
    dc = 20 * np.log10(np.abs(x.mean(axis=0)).max() + 1e-12) - pdb
    mono = bool(x.shape[1] == 2 and np.abs(x[:, 0] - x[:, 1]).max() < peak * 1e-4)
    r = info["rate"]
    win = int(0.05 * r)
    env = np.sqrt(np.convolve((x ** 2).mean(axis=1), np.ones(win) / win, mode="valid")[::win // 2] + 1e-30) if len(x) > win else np.array([peak])
    tail = float(20 * np.log10(env[-1] / env.max())) if len(env) > 2 else 0.0
    # cut while still dying away: the last 50 ms within 40 dB of the loudest, and still falling
    # (more than 3 dB over the last 0.3 s), not lying on a floor of hiss
    back = int(0.3 / 0.025)
    falling = len(env) > back + 1 and 20 * np.log10(env[-back - 1] / env[-1]) > 3
    cut = bool(tail > -40 and falling and len(x) / r < kept)      # only where it ends before what the sound keeps
    start = ms.begins(x, 0.02)
    before = None
    if start > int(0.06 * r):
        pre = x[:start - int(0.005 * r)]
        pe = np.sqrt(np.convolve((pre ** 2).mean(axis=1), np.ones(min(win, len(pre))) / min(win, len(pre)), mode="valid") + 1e-30)
        before = float(20 * np.log10(pe.min()) - pdb)
    h = ms.hiss_of(ms.heard(src)[int(float(path.split("@")[1].split("=")[0]) * ms.RATE):] if "@" in path else ms.heard(src))
    hiss = None if h is None else float(10 * np.log10(ms.hiss_level(h) + 1e-30) - pdb)
    band, wall = bandwidth(x, r)
    return {"file": f"{library}:{path}", **info, "used": bits_used(src, info), "mono": mono, "len": round(len(x) / r, 2),
            "peak": round(pdb, 1), "clip": full, "flat": flat, "dc": round(dc, 1), "tail": round(tail, 1), "cut": cut, "struck": struck,
            "before": None if before is None else round(before, 1), "hiss": None if hiss is None else round(hiss, 1), "hissfs": None if hiss is None else round(hiss + pdb, 1),
            "band": round(band), "wall": None if wall is None else round(wall)}


def sound(name: str, libraries: dict, pool, s: "ms.Is | None" = None) -> dict:
    s = ms.SOUNDS[name] if s is None else s
    plan = ms.planned(name, s, libraries)
    jobs = []
    for k, of, held, library, path, rooms in plan:
        for lib, p in [(library, path), *rooms]:
            jobs.append((k, held, lib, p))
    files = list(pool.map(lambda j: {**one(j[2], j[3], libraries, not j[1], s.held if j[1] else s.long), "layer": j[0], "held": j[1]}, jobs))
    out = {"name": name, "hits": len(s.hits), "rolls": len(s.rolls), "files": files, "pitch": s.pitch}
    if s.pitch and s.pitch != "drum":
        gaps = {}
        for k, of, held, library, path, rooms in plan:
            gaps.setdefault((held, k), []).append(ms.labelled(path) + 0)
        out["range"] = {f"{'roll' if h else 'hit'}{k}": [min(v), max(v), int(max(np.diff(sorted(set(v))), default=0))] for (h, k), v in gaps.items()}
    elif s.pitch == "drum":
        keys = sorted({ms.KETTLES[__import__("re").search(r"/(Timpani\w\w)", p[4])[1]] for p in plan})
        out["range"] = {"kettles": [min(keys), max(keys), round(float(max(np.diff(keys), default=0)), 1)]}
    return out


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("cache", type=Path)
    ask.add_argument("--only", default="")
    ask.add_argument("--json", type=Path)
    asked = ask.parse_args()
    libraries = {**{key: ms.Library(key, asked.cache) for key in ms.SOURCES}, "I": ms.Iowa("I", asked.cache), "F": ms.Freesound("F", asked.cache)}
    found = []
    with ThreadPoolExecutor(8) as pool:
        for name in ms.SOUNDS:
            if asked.only and name not in asked.only.split(","):
                continue
            got = sound(name, libraries, pool)
            f = got["files"]
            print(f"{name}: {len(f)} files, {'lossy ' + str(sum(not x['lossless'] for x in f)) + ', ' if any(not x['lossless'] for x in f) else ''}"
                  f"{min(x['rate'] for x in f)} Hz, {min(x['used'] or x['bits'] for x in f)} bits, cut {sum(x['cut'] for x in f)}, "
                  f"hiss {max((x['hiss'] for x in f if x['hiss'] is not None), default=None)}, clip {max(x['clip'] for x in f)}, "
                  f"walls {sum(x['wall'] is not None for x in f)}, {got.get('range', '')}", flush=True)
            found.append(got)
    if asked.json:
        asked.json.write_text(json.dumps(found, indent=0), encoding="utf8")


if __name__ == "__main__":
    main()
