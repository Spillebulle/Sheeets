"""A second engraver: MusicXML -> pages set by Verovio, not LilyPond.

    <sheeets-lab python> tools/verovio_pages.py piece.musicxml pages/ [--font Bravura]

Every engraved figure in `NOTES.md` is LilyPond's page of the file.  A reader
that has learnt LilyPond's page -- its font, its beams, where it puts a tuplet
figure -- can gain there and nowhere else.  This sets the same file with
Verovio (another program, another music font: Leipzig, or Bravura, Leland,
Gootville, Petaluma), so that a gain can be held to a page no rule or weight
here has seen the like of.

It needs `verovio` and `resvg-py`, which live in their own environment
(`C:/Users/spill/.venvs/sheeets-lab`), not in the project's.  `tools/percussion.py
--engraver verovio` calls this through `SHEEETS_LAB_PYTHON`.

Verovio's reading of a MusicXML file is not LilyPond's, and it is no more the
last word on what the file means: where its page is not the key (a tremolo it
draws as notes, a voice it drops) the score against that key is the page's
fault.  A figure from here is a second ceiling, not a truer one.

It draws the file as it is, so what Verovio drops is missing: everything over
the first bar of a multi-bar rest, for one.  To see what the server draws, use
`sheeets.server.render.draw_pages`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def engrave(musicxml: Path, folder: Path, font: str = "Leipzig", scale: int = 100, width: int = 2481) -> int:
    """Pages as `folder/pageNNN.png`, an A4 page `width` pixels across (2481
    is 300 dpi).  Images, not a PDF: MuPDF draws Verovio's SVG blank (it does
    not follow its `<use>` glyphs), and a PDF made of pictures would be
    resampled when it is read."""
    import io

    import resvg_py
    import verovio
    from PIL import Image

    tk = verovio.toolkit()
    tk.setOptions({
        "pageWidth": 2100, "pageHeight": 2970, "scale": scale, "font": font,
        "adjustPageHeight": False, "footer": "none", "header": "none", "breaks": "auto",
        "svgViewBox": True,
    })
    if not tk.loadData(Path(musicxml).read_text(encoding="utf-8", errors="replace")):
        raise RuntimeError("verovio could not load the file")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("page*.png"):
        old.unlink()
    pages = tk.getPageCount()
    for n in range(1, pages + 1):
        png = resvg_py.svg_to_bytes(svg_string=tk.renderToSVG(n), width=width, background="white")
        Image.open(io.BytesIO(bytes(png))).convert("L").save(folder / f"page{n:03d}.png", dpi=(300, 300))
    return pages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("musicxml", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--font", default="Leipzig")
    ap.add_argument("--scale", type=int, default=100)
    args = ap.parse_args()
    print(engrave(args.musicxml, args.folder, args.font, args.scale), "pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
