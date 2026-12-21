"""Colour evened across the keys, and the hiss cleaned from the first moments
(`tools/make_sounds.coloured`, `cleaned`; the owner, 2026-12-21: glockenspiel,
kalimba, hand bells, marimbas and harpsichord "every hit sounds different", and
the hiss piling up on three keys struck five times a second)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_sounds as m  # noqa: E402

T = np.arange(int(0.8 * m.RATE)) / m.RATE


def _note(pitch: float, bright: float) -> np.ndarray:
    f = m.hz(pitch)
    x = sum((bright if h > 3 else 1) * np.sin(2 * np.pi * f * h * T) / h for h in range(1, 12) if f * h < 20000) * np.exp(-3 * T)
    return np.stack([x, x], axis=1) * 0.5


def _set(brights):
    pitches = [60, 64, 67, 72, 76, 79, 84]
    clips = [[0, 0.8, 64, 0, p, 1.0] for p in pitches]
    pile = []
    for p, b in zip(pitches, brights):
        pile += [_note(p, b), np.zeros((10, 2))]
    return pitches, clips, pile


def test_a_recording_brighter_than_its_neighbours_is_brought_near_them():
    # one recording four times as strong over its fourth harmonic: 5 to 7 dB off the others' bands
    pitches, clips, pile = _set([1, 1, 4, 1, 0.3, 1, 1])
    m.coloured(clips, pile)
    colours = [m.colour_of(pile[2 * k], pitches[k]) for k in range(len(pitches))]
    plain = colours[0]
    assert np.nanmax(np.abs(colours[2] - plain)) < 3
    assert np.nanmax(np.abs(colours[4] - plain)) < 3


def test_recordings_alike_are_not_touched():
    pitches, clips, pile = _set([1] * 7)
    before = [p.copy() for p in pile]
    m.coloured(clips, pile)
    assert all(np.array_equal(a, b) for a, b in zip(before, pile))


def test_the_hiss_is_turned_down_from_the_first_moments_not_only_after_them():
    rng = np.random.default_rng(1)
    hiss = rng.normal(0, 1e-3, (int(0.5 * m.RATE), 2))
    tone = np.sin(2 * np.pi * 1000 * T) * np.exp(-2 * T) * 0.5
    clip = np.stack([tone, tone], axis=1) + rng.normal(0, 1e-3, (len(T), 2))
    out = m.cleaned(clip, m.hiss_of(np.concatenate([hiss, clip])))
    # 50-150 ms in, inside what was kept as it was until 2026-12-21 (0 dB then): above 8 kHz is only hiss,
    # turned down as much as later in the clip (about 5 dB with this cleaner)
    seg = slice(int(0.05 * m.RATE), int(0.15 * m.RATE))
    high = lambda x: np.sqrt((np.abs(np.fft.rfft(x[seg, 0]))[int(8000 * 0.1):] ** 2).mean())
    assert high(out) < high(clip) * 10 ** (-3 / 20)
