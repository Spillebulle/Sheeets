"""Draw a score that looks enough like a scan to test against.

Real scores cannot go in the repository — they are somebody's copyright and they
are megabytes — so the tests draw their own: a page of evenly spaced staves with
barlines and note-shaped ink, optionally tilted by a known angle so the deskew
can be checked against a number rather than an impression.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw


def draw_page(
    staves: int = 8,
    space: int = 11,
    width: int = 3500,
    height: int = 2480,
    top: int = 200,
    left: int = 300,
    right_margin: int = 120,
    bars: int = 8,
    skew_deg: float = 0.0,
    note_rows: tuple[int, ...] = (1, 3),
    line_width: int = 2,
    joined: bool = True,
    lines: int = 5,
    hollow: bool = False,
) -> Image.Image:
    """Draw a page of staves.

    `joined=True` draws the barline that runs down the left edge through every
    staff, which is what makes a set of staves a *system* — a score.  With
    `joined=False` each staff stands alone, which is what a part looks like:
    many one-staff systems down the page.

    `lines=1` draws a one-line staff, as snare and other unpitched parts are
    printed: only the middle line, the barlines a space either side of it and
    every head on the line.  `hollow` draws the heads as outlines, as half
    notes are.
    """
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    x0, x1 = left, width - right_margin
    staff_height = 4 * space
    gap = (height - 2 * top - staves * staff_height) / max(staves - 1, 1)

    if joined:
        first = top
        last = top + (staves - 1) * (staff_height + gap) + staff_height
        draw.line([(x0, first), (x0, last)], fill=0, width=4)

    for s in range(staves):
        y_top = top + s * (staff_height + gap)
        drawn = range(5) if lines == 5 else [2]
        for k in drawn:
            y = y_top + k * space
            draw.line([(x0, y), (x1, y)], fill=0, width=line_width)
        low, high = ((y_top, y_top + staff_height) if lines == 5
                     else (y_top + space, y_top + 3 * space))
        for b in range(bars + 1):
            x = x0 + (x1 - x0) * b / bars
            draw.line([(x, low), (x, high)], fill=0, width=3)
        rows = note_rows if lines == 5 else (2, 2)
        for b in range(bars):
            for n, row in enumerate(rows):
                x = x0 + (x1 - x0) * (b + 0.3 + 0.3 * n) / bars
                y = y_top + row * space
                box = [x - space * 0.6, y - space * 0.5, x + space * 0.6, y + space * 0.5]
                if hollow:
                    draw.ellipse(box, outline=0, width=2)
                else:
                    draw.ellipse(box, fill=0)
                draw.line([(x + space * 0.6, y), (x + space * 0.6, y - 3.5 * space)],
                          fill=0, width=2)

    if skew_deg:
        image = image.rotate(-skew_deg, resample=Image.BICUBIC, fillcolor=255)
    return image


def one_line_stretch(image: Image.Image, y_top: float, space: int, x0: int, x1: int,
                     clef_at: int | None = None, bars: int = 3, heads: bool = True,
                     line_width: int = 2) -> Image.Image:
    """Make part of a drawn five-line staff a one-line staff, in place.

    Between `x0` and `x1` the staff whose top line is at `y_top` is rubbed out
    and drawn again as a real part prints it where it changes to one line
    inside a system: the middle line only, barlines a space above and a space
    below it, heads on the line with their stems up.  `clef_at` draws a
    percussion clef there, on the middle line: two bars as tall as those
    barlines and three times as thick.
    """
    draw = ImageDraw.Draw(image)
    middle = y_top + 2 * space
    draw.rectangle([x0, y_top - 3.6 * space, x1, y_top + 4 * space + line_width], fill=255)
    draw.line([(x0, middle), (x1, middle)], fill=0, width=line_width)
    for b in range(1, bars + 1):
        x = x0 + (x1 - x0) * b / bars - 2
        draw.line([(x, middle - space), (x, middle + space)], fill=0, width=3)
    if heads:
        for b in range(bars):
            for n in range(2):
                x = x0 + (x1 - x0) * (b + 0.35 + 0.3 * n) / bars
                draw.ellipse([x - space * 0.6, middle - space * 0.5,
                              x + space * 0.6, middle + space * 0.5], fill=0)
                draw.line([(x + space * 0.6, middle), (x + space * 0.6, middle - 3.5 * space)],
                          fill=0, width=2)
    if clef_at is not None:
        thick = max(4, int(round(0.45 * space)))
        for k in range(2):
            left = clef_at + k * int(round(0.9 * space))
            draw.rectangle([left, middle - space, left + thick - 1, middle + space], fill=0)
    return image


def staff_tops(staves: int, space: int, height: int, top: int) -> list[float]:
    staff_height = 4 * space
    gap = (height - 2 * top - staves * staff_height) / max(staves - 1, 1)
    return [top + s * (staff_height + gap) for s in range(staves)]


def write_pdf(path: Path, pages: int = 2, dpi: int = 300, **kwargs) -> Path:
    images = [draw_page(**kwargs).convert("L") for _ in range(pages)]
    images[0].save(path, save_all=True, append_images=images[1:], resolution=dpi)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--staves", type=int, default=8)
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--skew", type=float, default=0.0)
    args = ap.parse_args()
    path = Path(args.out)
    if path.suffix.lower() == ".pdf":
        write_pdf(path, pages=args.pages, staves=args.staves, skew_deg=args.skew)
    else:
        draw_page(staves=args.staves, skew_deg=args.skew).save(path)
    print(path)
