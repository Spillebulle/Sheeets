"""What the live instruments put out, measured: the WAV files that
`app/tools/sound-check.mjs` writes, and the recordings themselves.

    python tools/sound_check.py out <folder>            # clipping and clicks per file
    python tools/sound_check.py keys [names] [--gains]   # loudness of every key, layer by layer

`out`: the peak, how many samples reach full scale (a device clips them), and
how many sudden steps there are that the music around them does not explain
(a voice cut with no fade).  `keys`: each clip's loudness as it is first
heard (its gain applied; `make_sounds.first_loudness`), K-weighted as in ITU-R BS.1770, and
for every key of the keyboard what that key would sound at, as `samples.ts`
chooses its clip; then the biggest jumps from one key to the next.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_sounds import built, first_loudness  # noqa: E402  (as the gains are evened: a stroke's first 300 ms, a held note's 0.1-0.6 s)

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
# SHEEETS_SOUNDS: another copy of `app/` to measure (its src/lib/sounds.json); the files are
# `make_sounds.built` (SHEEETS_SOUND_FILES)
_AT = Path(os.environ.get("SHEEETS_SOUNDS", APP))
LISTED = _AT / "src" / "lib" / "sounds.json"
RATE = 48000


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    raw = path.read_bytes()
    rate = int.from_bytes(raw[24:28], "little")
    at = raw.index(b"data") + 8
    return np.frombuffer(raw[at:], dtype="<f4").reshape(-1, 2).astype(np.float64), rate


def clicks(x: np.ndarray, rate: int) -> int:
    """Steps: a second difference far over what the 20 ms around it hold."""
    d2 = np.abs(np.diff(x, 2, axis=0)).max(axis=1)
    size = int(0.02 * rate)
    local = np.sqrt(np.convolve(d2 ** 2, np.ones(size) / size, mode="same"))
    return int(np.sum((d2 > 0.02) & (d2 > 8 * local)))


def out(folder: Path) -> None:
    print(f"{'file':28} {'peak dBFS':>9} {'>=1':>7} {'>=-1dB':>7} {'steps':>6} {'rms dBFS':>8}")
    for path in sorted(folder.glob("*.wav")):
        x, rate = read_wav(path)
        a = np.abs(x)
        peak = a.max()
        print(f"{path.stem:28} {20 * np.log10(max(peak, 1e-9)):9.2f} {int(np.sum(a >= 1)):7d} {int(np.sum(a >= 10 ** (-1 / 20))):7d} "
              f"{clicks(x, rate):6d} {10 * np.log10(max(np.mean(x ** 2), 1e-12)):8.2f}")


def decoded(key: str, rate: int = RATE) -> np.ndarray:
    made = subprocess.run(["ffmpeg", "-v", "error", "-i", str(built(key)), "-f", "f32le", "-ac", "1", "-ar", str(rate), "-"],
                          capture_output=True, check=True)
    return np.frombuffer(made.stdout, dtype="<f4").astype(np.float64)


def k_weighted(x: np.ndarray, rate: int = RATE) -> np.ndarray:
    """The K curve of ITU-R BS.1770 (its two filters), as `make_sounds.weighed` draws it."""
    n = len(x)
    f = np.fft.rfftfreq(n, 1 / rate)
    high = 1 + (10 ** (4 / 20) - 1) / (1 + (1500 / np.maximum(f, 1)) ** 4)
    low = (f / 38) ** 2 / (1 + (f / 38) ** 2)
    return np.fft.irfft(np.fft.rfft(x) * high * low, n)


def loudness(x: np.ndarray, rate: int = RATE, window: float = 0.3) -> float:
    """dB of the K-weighted mean square over the first `window` seconds."""
    part = k_weighted(np.concatenate([x[:int(window * rate)], np.zeros(int(0.05 * rate))]), rate)[:int(window * rate)]
    return 10 * np.log10(max(np.mean(part ** 2), 1e-12))


def clip_levels(key: str, is_: dict, audio: np.ndarray | None = None) -> list[dict]:
    """Each clip's loudness as played at its own pitch, gain applied."""
    audio = decoded(key) if audio is None else audio
    out = []
    for at, length, level, held, pitch, gain in is_["clips"]:
        x = audio[int(round(at * RATE)):int(round((at + length) * RATE))] * gain
        out.append({"at": at, "level": level, "held": held, "pitch": pitch, "gain": gain, "db": first_loudness(np.stack([x, x], axis=1), bool(held))})
    return out


def chosen(clips: list[dict], held: bool, level: int, pitch: float) -> dict | None:
    """`samples.choose`: the layer nearest the level, of it the nearest pitch."""
    of = [c for c in clips if bool(c["held"]) == held]
    if not of:
        return None
    layer = min({c["level"] for c in of}, key=lambda l: (abs(l - level), l))
    there = [c for c in of if c["level"] == layer]
    return min(there, key=lambda c: abs(c["pitch"] - pitch))


def key_table(clips: list[dict]) -> dict[tuple[int, int], list[tuple[int, float]]]:
    """For each kind (struck/held) and layer: (key, dB) over the clips' range,
    a key's dB its nearest clip's (pitch shifting moves loudness little)."""
    table = {}
    for held in (0, 1):
        for layer in sorted({c["level"] for c in clips if c["held"] == held}):
            of = [c for c in clips if c["held"] == held and c["level"] == layer]
            low, high = round(min(c["pitch"] for c in of)), round(max(c["pitch"] for c in of))
            table[(held, layer)] = [(p, chosen(of, bool(held), layer, p)["db"]) for p in range(low, high + 1)]
    return table


def keys(names: list[str]) -> None:
    all_ = json.loads(LISTED.read_text(encoding="utf8"))["sounds"]
    names = names or [k for k, v in all_.items() if any(c[4] is not None for c in v["clips"])]
    worst = []
    for key in names:
        clips = clip_levels(key, all_[key])
        for (held, layer), row in key_table(clips).items():
            jumps = [(abs(b[1] - a[1]), a[0], b[0], b[1] - a[1]) for a, b in zip(row, row[1:])]
            big = max(jumps, default=(0, 0, 0, 0))
            spread = max(r[1] for r in row) - min(r[1] for r in row)
            worst.append((big[0], key, "held" if held else "struck", layer, big[1], big[2], big[3], spread, sum(j[0] > 2 for j in jumps)))
    worst.sort(reverse=True)
    print(f"{'instrument':20} {'kind':6} {'layer':>5} {'biggest jump':>22} {'over 2 dB':>9} {'spread dB':>9}")
    for size, key, kind, layer, a, b, by, spread, many in worst:
        print(f"{key:20} {kind:6} {layer:5d} {by:+7.1f} dB ({a:3d} -> {b:3d}) {many:9d} {spread:9.1f}")


if __name__ == "__main__":
    what, *rest = sys.argv[1:]
    if what == "out":
        out(Path(rest[0]))
    elif what == "keys":
        keys([r for r in rest[0].split(",")] if rest else [])
