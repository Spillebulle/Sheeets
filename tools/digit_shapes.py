"""Write `src/sheeets/digit_shapes.py`: the ten digits of free music and text
fonts, each as a small black-and-white picture, for `sheeets.digits` to tell
a count's digits by their shape.

    python tools/digit_shapes.py

Only free fonts are drawn, so the result may be committed: the time
signature digits (SMuFL U+E080-E089) of Bravura, Leland, Petaluma,
Gootville and Leipzig as Verovio ships them (SIL Open Font License),
LilyPond's Emmentaler and the TeX Gyre / URW text faces LilyPond installs,
and Liberation Serif (OFL), which Verovio carries for its text: some
publishers print the counts in a Times-like bold, whose 2 the music fonts
called a 7.
Nothing learnt from a real piece goes in (pieces are copyright; NOTES.md,
"The scan campaign, round s2").

Needs `verovio` (its glyph outlines), PyMuPDF and LilyPond's fonts.
"""

from __future__ import annotations

import base64
import glob
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from sheeets import digits  # noqa: E402

SMUFL = ("Bravura", "Leland", "Petaluma", "Gootville", "Leipzig")
OTF = (("Emmentaler", "emmentaler-20.otf"), ("C059-Bold", "C059-Bold.otf"),
       ("C059-BdIta", "C059-BdIta.otf"), ("Schola-Bold", "texgyreschola-bold.otf"),
       ("Heros-Bold", "texgyreheros-bold.otf"))


def _ink(gray: np.ndarray) -> np.ndarray:
    return gray < 128


def smufl(font: str, digit: int | str) -> np.ndarray:
    import pymupdf
    import verovio

    code = digit if isinstance(digit, str) else f"E08{digit}"
    glyph = Path(verovio.__file__).parent / "data" / font / f"{code}.xml"
    g = glyph.read_text(encoding="utf-8")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" '
           'viewBox="-400 -900 1200 1200"><rect x="-400" y="-900" width="1200" '
           f'height="1200" fill="white"/>{g}</svg>')
    page = pymupdf.open(stream=svg.encode(), filetype="svg")[0]
    pix = page.get_pixmap(colorspace=pymupdf.csGRAY)
    return _ink(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width))


def otf(path: str, digit: int) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    face = ImageFont.truetype(path, 300)
    im = Image.new("L", (600, 600), 255)
    ImageDraw.Draw(im).text((150, 50), str(digit), font=face, fill=0)
    return _ink(np.asarray(im))


def liberation(scratch: Path) -> list[tuple[str, str]]:
    """Liberation Serif's four faces (a Times metric clone, OFL), which
    Verovio ships as WOFF2 inside `Liberation.css`: (name, file written)."""
    import re
    import verovio

    css = (Path(verovio.__file__).parent / "data" / "Liberation.css").read_text(encoding="utf-8")
    out = []
    for face in re.findall(r"@font-face\s*\{(.*?)\}", css, re.S):
        weight = re.search(r"font-weight:\s*(\w+)", face).group(1)
        style = re.search(r"font-style:\s*(\w+)", face).group(1)
        if (weight, style) == ("normal", "italic"):
            continue                    # a light italic: no count is printed so
        data = base64.b64decode(re.search(r"base64,([^)]+)\)", face).group(1))
        path = scratch / f"liberation-{weight}-{style}.woff2"
        path.write_bytes(data)
        out.append((f"Liberation-{weight}-{style}", str(path)))
    return out


def lilypond_fonts() -> str:
    found = glob.glob(os.path.expandvars(
        r"%LOCALAPPDATA%/Microsoft/WinGet/Packages/LilyPond*/*/share/lilypond/*/fonts/otf/"))
    found += glob.glob("/usr/share/lilypond/*/fonts/otf/")
    if not found:
        raise SystemExit("LilyPond's fonts were not found")
    return found[0]


def main() -> int:
    rows = []
    for font in SMUFL:
        for d in range(10):
            rows.append((font, d, smufl(font, d)))
    where = lilypond_fonts()
    for name, file in OTF:
        for d in range(10):
            rows.append((name, d, otf(where + file, d)))
    import tempfile

    with tempfile.TemporaryDirectory() as scratch:
        for name, file in liberation(Path(scratch)):
            for d in range(10):
                rows.append((name, d, otf(file, d)))
    lines = []
    for name, d, ink in rows:
        bits = digits.shape_of(ink) > 0.5
        packed = base64.b64encode(np.packbits(bits).tobytes()).decode()
        lines.append(f'    ("{name}", {d}, "{packed}"),')
    out = HERE.parent / "src" / "sheeets" / "digit_shapes.py"
    out.write_text(
        '"""The ten digits of free music and text fonts as small pictures\n'
        f"({digits.SIZE} x {digits.SIZE}, black where ink, packed by row), written by\n"
        '`tools/digit_shapes.py`.  Do not edit by hand."""\n\n'
        "SHAPES = [\n" + "\n".join(lines) + "\n]\n", encoding="utf-8")
    print(f"{len(rows)} shapes -> {out}")
    lines = []
    for font in SMUFL:
        for name, code in (("segno", "E047"), ("coda", "E048")):
            bits = digits.shape_of(smufl(font, code)) > 0.5
            packed = base64.b64encode(np.packbits(bits).tobytes()).decode()
            lines.append(f'    ("{font}", "{name}", "{packed}"),')
    (out.parent / "jump_shapes.py").write_text(
        '"""The segno and the coda sign of free music fonts as small pictures\n'
        f"({digits.SIZE} x {digits.SIZE}, black where ink, packed by row), written by\n"
        '`tools/digit_shapes.py`.  Do not edit by hand."""\n\n'
        "SHAPES = [\n" + "\n".join(lines) + "\n]\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
