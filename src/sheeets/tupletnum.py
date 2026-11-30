"""The number printed on a tuplet figure, read off the picture.

Copisteria's detector boxes a tuplet's figure as `tupletNum` and does not say
which number it is.  Without the number, the count of a group the page marks
whole comes only from the note values read, and one value misread inside a
triplet or a sextuplet makes a five (`NOTES.md`, "Percussion: where the wrong
notes are" and "Snare parts, tuplet numbers and rolls (2026-11-14)").  This
reads the number, so that it can be held against the count.

The question asked is "which of 3, 5, 6 and 7?", not "what is written here?"
(the lesson of `marks.py` and `barnum.py`): tesseract is given the crop of
the box with every piece of ink that runs off its edge taken out, any staff
line through it taken out, at black and white, enlarged to about 80 px tall,
in single-character mode with only those four digits allowed, and an answer
of more than one character is no answer.

Measured on the figures of the 43 engraved percussion pieces whose number the
key tells (one number for every printed tuplet of the bar, or as many figures
as tuplets): 267 of 270 right and none wrong clean, 256 of 271 right and 2
wrong photocopied (a 3 read as 5 under the grain), the rest no answer.  Psm 8
and 13, and 27 or 150 px, were each worse; asking for all ten digits read
131 of 270 wrong at the box's own size.  A staff line through the figure made
a 3 a 5 before it was taken out.

Pure apart from tesseract, which is called directly as elsewhere here.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

import numpy as np

NUMBERS = "3567"
INK = 160           # darker than this is ink
HEIGHT = 80         # tesseract is handed the figure about this tall


def _prepared(gray: np.ndarray, box: Sequence[float], pad: int = 4) -> np.ndarray | None:
    from scipy import ndimage

    x1, y1, x2, y2 = (int(round(v)) for v in box)
    w = x2 - x1
    if w <= 0 or y2 <= y1:
        return None
    left = max(0, x1 - 2 * w)
    wide = gray[max(0, y1 - pad):y2 + pad, left:x2 + 2 * w].copy()
    if wide.size == 0:
        return None
    ink = wide < INK
    edge = max(2, w // 2)
    # A staff or ledger line: dark at both ends of a crop five figures wide.
    # Its thin ink goes; where the figure's own stroke crosses it, it stays.
    lines = {y for y in range(ink.shape[0])
             if ink[y, :edge].mean() > 0.8 and ink[y, -edge:].mean() > 0.8}
    for y in lines:
        above = [yy for yy in range(max(0, y - 3), y) if yy not in lines]
        below = [yy for yy in range(y + 1, min(ink.shape[0], y + 4)) if yy not in lines]
        for x in range(ink.shape[1]):
            if not (any(ink[yy, x] for yy in above) and any(ink[yy, x] for yy in below)):
                wide[y, x] = 255
    at = x1 - left
    crop = wide[:, max(0, at - pad):at + w + pad]
    labels, _count = ndimage.label(crop < INK, structure=np.ones((3, 3), dtype=int))
    touching = set(np.unique(np.concatenate(
        [labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    out = np.where(crop < INK, 0, 255).astype(np.uint8)
    if touching:
        out[np.isin(labels, list(touching))] = 255
    return out if (out < INK).any() else None


def read(gray: np.ndarray, box: Sequence[float], head: float | None = None) -> int | None:
    """The number (3, 5, 6 or 7) printed in `box` (x1, y1, x2, y2) of the
    grey page `gray`, or None.  `head`, a notehead's width, rules out a box
    that is no figure: one taller than 1.4 heads or wider than 1.1 (a box
    twice a figure's height stood on a roll and an arpeggio, timpani-06)."""
    if head and (box[3] - box[1] > 1.4 * head or box[2] - box[0] > 1.1 * head):
        return None
    if not shutil.which("tesseract"):
        return None
    crop = _prepared(gray, box)
    if crop is None:
        return None
    from PIL import Image

    picture = Image.fromarray(crop)
    scale = max(1, round(HEIGHT / picture.height))
    picture = picture.resize((picture.width * scale, picture.height * scale), Image.LANCZOS)
    canvas = Image.new("L", (picture.width + 60, picture.height + 60), 255)
    canvas.paste(picture, (30, 30))
    with tempfile.TemporaryDirectory(prefix="sheeets-tuplet-") as tmp:
        path = Path(tmp) / "figure.png"
        canvas.save(path)
        result = subprocess.run(
            ["tesseract", str(path), "stdout", "--psm", "10",
             "-c", f"tessedit_char_whitelist={NUMBERS}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    answer = "".join(c for c in result.stdout if c.isdigit()) if result.returncode == 0 else ""
    return int(answer) if len(answer) == 1 and answer in NUMBERS else None
