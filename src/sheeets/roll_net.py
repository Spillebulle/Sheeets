"""The strokes of a roll on a note, read from the whole window round its head.

`strokes` follows a stem and counts what crosses it, by rules.  Thick ink, grey
scans, strokes drawn by hand, a stem through two heads and a whole note's
strokes on the staff lines each defeat one of them, and nothing said so: on 56
real scans 341 open notes were given their roll and some 170 more were not
(2027-01-02).  This reader is shown the window as it is -- the note in its
middle, the other voice, the staff, a tie -- and says how many strokes *that*
note has, a z (a buzz roll) among the answers, and how sure it is.  A small
network, taught only on drawn notes (`tools/roll_net.py`), in numpy.

Figures: `NOTES.md`, "A reader for rolls".
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Sequence

import numpy as np

W, H = 64, 112           # the window, in pixels
UNIT = 12.0              # of them to a staff space
BUZZ = 4                 # the class of a z across the stem
SURE = {3: 0.90, 2: 0.95, BUZZ: 0.97}       # from how sure it is believed
NONE = 0.95              # and that a stroke the rules saw is none


@lru_cache(maxsize=1)
def _weights() -> dict[str, np.ndarray]:
    with np.load(Path(__file__).with_name("roll_net.npz")) as kept:
        return {name: kept[name].astype(np.float32) for name in kept.files}


def window(gray: np.ndarray, x: float, y: float, space: float) -> np.ndarray:
    """The picture round a head whose middle is at x, y: W x H grey values,
    white off the page's edge."""
    from PIL import Image

    k = space / UNIT
    x0, y0 = x - W / 2 * k, y - H / 2 * k
    a, b = int(np.floor(y0)) - 4, int(np.ceil(y0 + H * k)) + 4
    c, d = int(np.floor(x0)) - 4, int(np.ceil(x0 + W * k)) + 4
    cut = np.full((b - a, d - c), 255, dtype=np.uint8)
    part = np.asarray(gray)[max(0, a):max(0, b), max(0, c):max(0, d)]
    cut[max(0, -a):max(0, -a) + part.shape[0], max(0, -c):max(0, -c) + part.shape[1]] = part
    return np.asarray(Image.fromarray(cut).resize((W, H), Image.BILINEAR, box=(x0 - c, y0 - a, x0 - c + W * k, y0 - a + H * k)))


def _layer(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    """`count_net._layer`, several times as fast: the nine places of the
    3 x 3 window side by side and one product of matrices.  A page has
    hundreds of heads."""
    n, h, w = x.shape
    wide = np.zeros((n, h + 2, w + 2), dtype=np.float32)
    wide[:, 1:-1, 1:-1] = x
    near = np.empty((9, n, h, w), dtype=np.float32)
    for k in range(9):
        near[k] = wide[:, k // 3:k // 3 + h, k % 3:k % 3 + w]
    out = weight.transpose(0, 2, 3, 1).reshape(len(weight), 9 * n) @ near.reshape(9 * n, h * w)
    out = out.reshape(-1, h, w)[:, :h // 2 * 2, :w // 2 * 2]
    out = np.maximum(out[:, ::2], out[:, 1::2])
    return np.maximum(np.maximum(out[:, :, ::2], out[:, :, 1::2]) + bias[:, None, None], 0)


def each(picture: np.ndarray) -> np.ndarray:
    """How likely the note in the middle of a `window` has none, one, two or
    three strokes, or a z."""
    weights = _weights()
    ink = 1 - picture.astype(np.float32) / 255
    low, high = float(ink.min()), float(ink.max())
    x = ((ink - low) / max(high - low, 0.2))[None]
    for k in range(4):
        x = _layer(x, weights[f"c{k}"], weights[f"b{k}"])
    flat = np.maximum(weights["h0"] @ x.ravel() + weights["g0"], 0)
    out = weights["h1"] @ flat + weights["g1"]
    out = np.exp(out - out.max())
    return out / out.sum()


@lru_cache(maxsize=60000)
def _said(digest: bytes) -> list:
    """What was answered for a picture, kept by its digest: a piece's pages are
    gone through a dozen times in one reading."""
    return []


def read(gray: np.ndarray, box: Sequence[float], space: float) -> tuple[int, float]:
    """(strokes 0 to 3 or BUZZ, how sure) of the head in `box`."""
    picture = window(gray, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, space)
    kept = _said(hashlib.blake2b(picture.tobytes(), digest_size=16).digest())
    if not kept:
        said = each(picture)
        kept.append((int(said.argmax()), float(said.max())))
    return kept[0]


def settled(strokes: int, gray: np.ndarray, box: Sequence[float], space: float) -> int | None:
    """What the note in `box` has, where this reader is sure enough to overrule
    the `strokes` the rules counted (0 for none): 2, 3, `BUZZ`, or 0 for a
    stroke that is none; None where the rules' count stands.

    The limits are those at which every one of some 400 notes of 56 real scans
    was as said, looked at one by one.  One stroke is never put in: a slash of
    a rhythm part looks like one.  Four it was not taught, so a four stands."""
    if strokes >= 4:
        return None
    said, sure = read(gray, box, space)
    if said == 0:
        return 0 if strokes == 1 and sure >= NONE else None
    return said if said in SURE and sure >= SURE[said] and said != strokes else None
