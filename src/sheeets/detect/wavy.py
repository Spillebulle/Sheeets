"""The wavy lines of a page: a roll or a trill drawn as a level wave over its notes.

    A roll is written with strokes across the stem or, as often on a timpani
    part, as "tr" with a wave after it, or in a hand as a wave alone.  Neither
    engine reads the wave: the first one's detector has no class for it, and
    on a part with eleven it boxed none of their "tr" either (one came back as
    an octave line).

Nothing else on a page looks like one: one piece of ink, thin, level, many
times as long as it is high, that goes up and down at one steady pace.
Letters are apart, or where a print runs them together stand two strokes over
one another, as a hairpin's sides do; beams and slurs do not waver, and a
staff's ink is taller.

Pure over a grey page; knows nothing of notes.  The figures are in `NOTES.md`,
"Rolls written as a wave".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

LEAST = 3.0           # spaces long; shorter ones are letters and worn lines
TALL = 1.8            # its ink is no taller, but for a tilt
THICK = 0.8           # nor the stroke thicker, in spaces
DEEP = 0.04           # it leaves its own middle by this much of a space at least
PACE = (0.45, 2.2)    # the length of one wave, in spaces
STEADY = 0.7          # of its half waves are as long as the middle one, within a third
COVER = 0.8           # of its length it waves
SINGLE = 0.9          # of its columns hold one run of ink: a hairpin's hold two, letters more


@dataclass(frozen=True)
class Wave:
    """One wavy line, in the page's pixels."""

    x0: float
    x1: float
    y: float                  # its middle, half way along
    period: float
    steady: float


def find(gray: np.ndarray, space: float, threshold: int = 160) -> list[Wave]:
    """Every wavy line of a grey page whose staves have `space` pixels between
    their lines, top to bottom."""
    from scipy import ndimage

    labels, _count = ndimage.label(np.asarray(gray) < threshold, structure=np.ones((3, 3), dtype=int))
    out = []
    for k, where in enumerate(ndimage.find_objects(labels), 1):
        height = where[0].stop - where[0].start
        width = where[1].stop - where[1].start
        if width < LEAST * space or height < 0.2 * space or height > TALL * space + 0.05 * width:
            continue
        wave = _wave(labels[where] == k, space)
        if wave is not None:
            period, steady = wave
            out.append(Wave(float(where[1].start), float(where[1].stop),
                            (where[0].start + where[0].stop) / 2, period, steady))
    return sorted(out, key=lambda wave: (wave.y, wave.x0))


def _wave(ink: np.ndarray, space: float) -> tuple[float, float] | None:
    """(the length of one wave, how much of it is steady) of one piece of ink,
    None where it is no wave."""
    from scipy import ndimage

    column = ink.sum(axis=0)
    if (column == 0).any() or np.median(column) > THICK * space:
        return None
    runs = (np.diff(ink.astype(np.int8), axis=0, prepend=0) == 1).sum(axis=0)
    if (runs == 1).mean() < SINGLE:
        return None
    middle = (ink * np.arange(ink.shape[0])[:, None]).sum(axis=0) / column
    x = np.arange(middle.size)
    slope, foot = np.polyfit(x, middle, 1)
    off = ndimage.uniform_filter1d(middle - (slope * x + foot), max(3, int(0.12 * space)))
    deep = float(np.percentile(np.abs(off), 90))
    if deep < DEEP * space:
        return None
    side, turns = 0, []
    for at, value in enumerate(off):            # over the middle, then under it, ...
        now = 1 if value > 0.35 * deep else -1 if value < -0.35 * deep else 0
        if now and now != side:
            if side:
                turns.append(at)
            side = now
    if len(turns) < 5 or (turns[-1] - turns[0]) < COVER * middle.size:
        return None
    halves = np.diff(turns)
    half = float(np.median(halves))
    steady = float(np.mean(np.abs(halves - half) <= 0.35 * half))
    if steady < STEADY or not PACE[0] * space <= 2 * half <= PACE[1] * space:
        return None
    return 2 * half, steady
