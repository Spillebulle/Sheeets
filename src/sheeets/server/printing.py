"""A piece as Play shows it, as a PDF: the pages a player reads, on the paper
chosen, with their markings.

The owner, 2026-12-20: "I want the PDF export to look as close to what I see
in the app in play mode as possible."  So nothing here draws music or
markings of its own:

- the reading's pages are the ones Play is sent for the player's settings
  (`viewer.Print`, from the same print string the device asks with), and an
  original is its own pages, the PDF's untouched where the paper is white;
- the markings are drawn by the device, by the code that paints them in Play
  (`app/src/lib/marksvg.ts` over `markcanvas.paintMarks`), and come here as
  SVG in the page's own units: `K` across, as Play's overlay;
- the paper is Play's: white for printing unless the player asks for theirs,
  and on night paper the music is white, as Play inverts it.

What comes from the device is a drawing, so only what that code writes is
kept (`clean_marks`): groups, paths and text with their paint, nothing that
could point MuPDF at a file.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from xml.etree import ElementTree as ET

PAPERS = {"white": "#FFFFFF", "warm": "#F4ECD8", "night": "#0E0F12"}
NIGHT_INK = "#FFFFFF"
# The width of an A4 sheet in points: a page of the reading is printed this
# wide, as tall as its own shape.
SHEET_WIDTH = 595.0
# How fine an original is pictured where its paper is changed (warm, night).
TINTED_DPI = 200
MAX_MARKS = 4 * 2**20         # the most SVG one page's markings may be

_SVG = "{http://www.w3.org/2000/svg}"
_TAGS = {"g", "path", "text", "tspan"}
_ATTRS = {"d", "transform", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
          "stroke-dasharray", "opacity", "fill-opacity", "stroke-opacity", "fill-rule",
          "font-family", "font-size", "font-weight", "font-style", "text-anchor", "x", "y"}
_SIZE = re.compile(r'<svg\b[^>]*?\swidth="([\d.]+)px"[^>]*?\sheight="([\d.]+)px"')


class Unprintable(ValueError):
    """The request cannot be printed; the message is a sentence to show."""


def clean_marks(inner: str) -> str:
    """A page's markings as the device drew them, with nothing kept but the
    elements and attributes its drawing code writes."""
    if not inner:
        return ""
    if len(inner) > MAX_MARKS:
        raise Unprintable("The markings of a page are too large to print.")
    try:
        root = ET.fromstring(f'<g xmlns="http://www.w3.org/2000/svg">{inner}</g>')
    except ET.ParseError:
        raise Unprintable("The markings could not be read.") from None

    def kept(node: ET.Element) -> ET.Element | None:
        tag = node.tag.removeprefix(_SVG)
        if tag not in _TAGS:
            return None
        out = ET.Element(tag, {k: v for k, v in node.attrib.items() if k in _ATTRS})
        out.text = node.text if tag in ("text", "tspan") else None
        for child in node:
            got = kept(child)
            if got is not None:
                out.append(got)
                got.tail = child.tail if tag in ("text", "tspan") else None
        return out

    cleaned = kept(root)
    return "".join(ET.tostring(child, encoding="unicode") for child in cleaned)


def _overlay(width: float, height: float, inner: str, k: float):
    """A page's markings as a PDF page of the sheet's size, to lay over it."""
    import pymupdf

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}">'
           f'<g transform="scale({width / k:g})" stroke="none">{inner}</g></svg>')
    return pymupdf.open("pdf", pymupdf.open(stream=svg.encode("utf-8"), filetype="svg").convert_to_pdf())


def _music(svg: str, ink: str):
    import pymupdf

    from ..formats.builtin import _flat

    return pymupdf.open("pdf", pymupdf.open(stream=_flat(svg, ink).encode("utf-8"), filetype="svg").convert_to_pdf())


def score_pdf(pages: list[str], paper: str, marks: dict[int, str], k: float = 1000.0,
              under: dict[int, str] | None = None) -> bytes:
    """The reading's pages as Play draws them: each `SHEET_WIDTH` wide and as
    tall as its own shape (an upright sheet is A4), the paper, the
    highlighter's strokes (`under`: Play multiplies them with the page, so
    the music stays black through them), the music (white on night paper)
    and the page's other markings over it."""
    import pymupdf

    colour = PAPERS[paper]
    out = pymupdf.open()
    for number, svg in enumerate(pages, start=1):
        found = _SIZE.search(svg)
        w, h = (float(found.group(1)), float(found.group(2))) if found else (2100.0, 2970.0)
        sheet = out.new_page(width=SHEET_WIDTH, height=SHEET_WIDTH * h / w)
        if paper != "white":
            sheet.draw_rect(sheet.rect, color=None, fill=_rgb(colour), width=0)
        glow = clean_marks((under or {}).get(number, ""))
        if glow:
            sheet.show_pdf_page(sheet.rect, _overlay(sheet.rect.width, sheet.rect.height, glow, k), 0)
        sheet.show_pdf_page(sheet.rect, _music(svg, NIGHT_INK if paper == "night" else "black"), 0)
        inner = clean_marks(marks.get(number, ""))
        if inner:
            sheet.show_pdf_page(sheet.rect, _overlay(sheet.rect.width, sheet.rect.height, inner, k), 0)
    return out.tobytes(garbage=3, deflate=True)


def _rgb(colour: str) -> tuple[float, float, float]:
    return tuple(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _tinted(page, paper: str):
    """An original's page on warm or night paper, as Play shows it: its
    picture multiplied with the paper (warm), or turned over and laid on the
    paper as light (night: `invert` and `screen` in Play's page)."""
    import numpy as np
    import pymupdf

    pix = page.get_pixmap(dpi=TINTED_DPI, alpha=False, colorspace=pymupdf.csRGB)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).astype(np.float32) / 255
    tone = np.array(_rgb(PAPERS[paper]), dtype=np.float32)
    img = 1 - img * (1 - tone) if paper == "night" else img * tone      # screen(1 - img, paper), multiply
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)).save(out, "PNG")
    return out.getvalue()


def scan_pdf(source: Path, media_type: str, pages: list[Path] | None, paper: str,
             marks: dict[int, str], k: float = 1000.0, under: dict[int, str] | None = None) -> bytes:
    """An original as Play shows it: a PDF's own pages, or each picture on a
    page of its own, at the original's size; on warm or night paper as Play
    tints them; with each page's markings over it.  `pages`: the pictures of
    an original sent as several images (`source` is then the first).  The
    highlighter's strokes go over the page at their own opacity: an
    original's page is often a picture, which would hide them under it."""
    import pymupdf

    out = pymupdf.open()
    if media_type == "application/pdf":
        whole = pymupdf.open(source)
        originals = [(whole, n) for n in range(whole.page_count)]
    else:
        originals = [(pymupdf.open("pdf", pymupdf.open(path).convert_to_pdf()), 0) for path in (pages or [source])]
    for number, (doc, at) in enumerate(originals, start=1):
        page = doc[at]
        sheet = out.new_page(width=page.rect.width, height=page.rect.height)
        if paper == "white":
            sheet.show_pdf_page(sheet.rect, doc, at)
        else:
            sheet.insert_image(sheet.rect, stream=_tinted(page, paper))
        inner = clean_marks((under or {}).get(number, "")) + clean_marks(marks.get(number, ""))
        if inner:
            sheet.show_pdf_page(sheet.rect, _overlay(sheet.rect.width, sheet.rect.height, inner, k), 0)
    return out.tobytes(garbage=3, deflate=True)
