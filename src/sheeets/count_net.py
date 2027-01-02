"""The number over a long rest, read from the whole window over it.

`tesseract` reads text and `digits` the shapes of known fonts.  Neither knows
a copyist's hand, and both want each digit cut out first, which a staff line
through the number spoils.  This reader is shown the window as it is -- the
staff's top lines, the words over it -- and gives the number in its middle and
how sure it is, or that none stands there.  A small network of four layers,
taught only on drawn numbers (`tools/count_net.py`), in numpy.

Figures: `NOTES.md`, "A reader for the number over a rest".
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

W, H = 96, 72            # the window, in pixels
UNIT = 15.0              # of them to a staff space
UP = 3.6                 # spaces from the window's top to the staff's top line
SURE = 0.8               # how sure a number is used from: it never comes much over 0.97
LIKE = 0.5               # and from where it bears out the same number read another way


@lru_cache(maxsize=1)
def _weights() -> dict[str, np.ndarray]:
    with np.load(Path(__file__).with_name("count_net.npz")) as kept:
        return {name: kept[name].astype(np.float32) for name in kept.files}


def window(gray: np.ndarray, centre: float, top: float, space: float) -> np.ndarray:
    """The picture over a rest whose middle is at `centre`, on the staff whose
    top line is at `top`: W x H grey values, white off the page's edge."""
    from PIL import Image

    k = space / UNIT
    x0, y0 = centre - W / 2 * k, top - UP * space
    a, b = int(np.floor(y0)) - 4, int(np.ceil(y0 + H * k)) + 4
    c, d = int(np.floor(x0)) - 4, int(np.ceil(x0 + W * k)) + 4
    cut = np.full((b - a, d - c), 255, dtype=np.uint8)
    part = np.asarray(gray)[max(0, a):max(0, b), max(0, c):max(0, d)]
    cut[max(0, -a):max(0, -a) + part.shape[0], max(0, -c):max(0, -c) + part.shape[1]] = part
    return np.asarray(Image.fromarray(cut).resize((W, H), Image.BILINEAR, box=(x0 - c, y0 - a, x0 - c + W * k, y0 - a + H * k)))


def _layer(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    """A 3 x 3 convolution, what is under 0 cut off, and the largest of each 2 x 2."""
    n, h, w = x.shape
    wide = np.pad(x, ((0, 0), (1, 1), (1, 1)))
    seen = np.lib.stride_tricks.sliding_window_view(wide, (3, 3), axis=(1, 2))     # n, h, w, 3, 3
    out = np.tensordot(weight, seen, axes=([1, 2, 3], [0, 3, 4])) + bias[:, None, None]
    out = np.maximum(out, 0)[:, :h // 2 * 2, :w // 2 * 2]
    return out.reshape(out.shape[0], h // 2, 2, w // 2, 2).max(axis=(2, 4))


def read(picture: np.ndarray) -> tuple[int | None, float]:
    """(number, how sure from 0 to 1) in the middle of a `window`; None for no number."""
    weights = _weights()
    ink = 1 - picture.astype(np.float32) / 255
    low, high = float(ink.min()), float(ink.max())
    x = ((ink - low) / max(high - low, 0.2))[None]
    for k in range(4):
        x = _layer(x, weights[f"c{k}"], weights[f"b{k}"])
    flat = np.maximum(weights["h0"] @ x.ravel() + weights["g0"], 0)
    each = (weights["h1"] @ flat + weights["g1"]).reshape(3, 11)
    each = np.exp(each - each.max(axis=1, keepdims=True))
    each /= each.sum(axis=1, keepdims=True)
    digits = each.argmax(axis=1)
    sure = float(each.max(axis=1).prod())
    text = ""
    for digit in digits:
        if digit == 10:
            break
        text += str(digit)
    if not text or text[0] == "0" or any(d != 10 for d in digits[len(text):]):
        return None, sure if not text and (digits == 10).all() else 0.0
    return int(text), sure
