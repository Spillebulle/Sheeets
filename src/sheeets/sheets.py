"""The printed pages on one sheet.

A sheet of paper is not always one page of music.  Parts for marching are sold
as two cards on a sheet, one above the other, each with its own title, part
name and final barline, and often the same card twice so that it can be cut
and shared.  And a scanner that takes A3 puts two facing pages on one sheet.
Read as one page, the first plays every bar twice and the second weaves two
players' music together line by line.

`cut` says where a sheet has to be cut and which of the pieces is a copy of
one before it; it looks at a picture of the sheet and knows nothing about
notes.  `write` makes the PDF of the printed pages, each a page of its own
with its drawing and its text still in it, so everything after reads it as it
reads any other file.

Only two layouts are cut, both of which show themselves without being read:

* **cards**: two or more frames, each round staves of its own, and no staff
  outside them.  The box a system makes with its first and last barline is not
  a frame: its staff lines run to its sides, and a card's stand clear;
* **facing pages**: a sheet wider than it is high, with staves on both sides
  of a line down its middle and not one staff line across it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

DPI = 150.0            # enough to see a frame and a staff line, 0.1 s a page
INK = 170              # a scan's grey frame is ink too

Box = tuple[float, float, float, float]     # x0, y0, x1, y1, fractions of the sheet

WHOLE: Box = (0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True)
class Printed:
    """One printed page: the sheet it is on, and where."""

    sheet: int                      # 0-based page of the file
    box: Box = WHOLE
    copy_of: int | None = None      # 0-based place on the sheet of the page it repeats

    @property
    def whole(self) -> bool:
        return self.box == WHOLE

    def on_sheet(self, box) -> Box:
        """A box given in fractions of this printed page, in the sheet's."""
        x0, y0, x1, y1 = self.box
        w, h = x1 - x0, y1 - y0
        return (x0 + box[0] * w, y0 + box[1] * h, x0 + box[2] * w, y0 + box[3] * h)


def _longest(ink: np.ndarray, axis: int, gap: int = 2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The longest run of ink in every line of the picture along `axis` (0: down
    each column), `gap` pixels of white allowed inside it: (length, start, end)."""
    lines = ink.T if axis == 0 else ink
    n, size = lines.shape
    best = np.zeros(n, int)
    start, end = np.zeros(n, int), np.zeros(n, int)
    enough = np.flatnonzero(lines.sum(axis=1) >= size // 8)
    for k in enough:
        at = np.flatnonzero(lines[k])
        breaks = np.flatnonzero(np.diff(at) > gap + 1)
        firsts = np.concatenate(([0], breaks + 1))
        lasts = np.concatenate((breaks, [len(at) - 1]))
        lengths = at[lasts] - at[firsts] + 1
        i = int(np.argmax(lengths))
        best[k], start[k], end[k] = lengths[i], at[firsts[i]], at[lasts[i]] + 1
    return best, start, end


def _runs_in(line: np.ndarray, least: int, gap: int = 2) -> list[tuple[int, int]]:
    at = np.flatnonzero(line)
    if not len(at):
        return []
    breaks = np.flatnonzero(np.diff(at) > gap + 1)
    firsts = np.concatenate(([0], breaks + 1))
    lasts = np.concatenate((breaks, [len(at) - 1]))
    return [(int(at[a]), int(at[b]) + 1) for a, b in zip(firsts, lasts) if at[b] - at[a] + 1 >= least]


def _sides(ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Upright lines a fifth of the sheet high or more: (x0, x1, top, bottom)."""
    height = ink.shape[0]
    least = int(0.2 * height)
    out: list[list[int]] = []
    for x in np.flatnonzero(ink.sum(axis=0) >= least):
        for top, bottom in _runs_in(ink[:, x], least):
            for side in out:
                if x - side[1] <= 1 and abs(top - side[2]) <= 0.01 * height \
                        and abs(bottom - side[3]) <= 0.01 * height:
                    side[1] = int(x) + 1
                    break
            else:
                out.append([int(x), int(x) + 1, top, bottom])
    return [tuple(side) for side in out]


def frames(ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Boxes ruled round part of the sheet, clear of what is inside them."""
    height, width = ink.shape
    near = max(3, int(0.006 * height))
    sides = _sides(ink)
    out: list[tuple[int, int, int, int]] = []
    for a in sides:
        for b in sides:
            x0, x1 = a[1], b[0]
            if x1 - x0 < 0.35 * width or abs(a[2] - b[2]) > near or abs(a[3] - b[3]) > near:
                continue
            top, bottom = min(a[2], b[2]), max(a[3], b[3])
            if any(ink[max(0, y - near):y + near, x0:x1].any(axis=0).mean() < 0.97
                   for y in (top, bottom)):
                continue
            # Just inside each side, away from the corners: a staff that made
            # the box would run to it.
            strip = max(2, int(0.006 * width))
            inside = slice(top + 2 * near, bottom - 2 * near)
            if ink[inside, x0 + 2:x0 + 2 + strip].mean() > 0.01 \
                    or ink[inside, x1 - 2 - strip:x1 - 2].mean() > 0.01:
                continue
            out.append((a[0], top, b[1], bottom))
    # Of a double rule, the outer one; of boxes in boxes, the smallest that are apart.
    kept: list[tuple[int, int, int, int]] = []
    for box in sorted(out, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        if not any(k[0] <= box[0] and k[1] <= box[1] and k[2] >= box[2] and k[3] >= box[3]
                   for k in kept):
            kept.append(box)
    return kept


def _staff_rows(ink: np.ndarray, least: int) -> list[tuple[int, int, int]]:
    """(row, x0, x1) of every level line of ink at least so long: the staff
    lines, and any other ruled line."""
    out = []
    for y in np.flatnonzero(ink.sum(axis=1) >= least):
        out += [(int(y), a, b) for a, b in _runs_in(ink[y], least)]
    return out


def cards(ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """The frames of a sheet of cards, top to bottom; none if it is not one."""
    height, width = ink.shape
    found = frames(ink)
    if len(found) < 2:
        return []
    rows = _staff_rows(ink, int(0.25 * width))
    edge = max(4, int(0.01 * height))
    held = [0] * len(found)
    for y, a, b in rows:
        if any(abs(y - side) <= edge for box in found for side in (box[1], box[3])):
            continue                                # a frame's own edge
        inside = [k for k, (x0, y0, x1, y1) in enumerate(found)
                  if y0 < y < y1 and a >= x0 - 2 and b <= x1 + 2]
        if not inside:
            return []                               # music that is on no card
        held[inside[0]] += 1
    if any(n == 0 for n in held):
        return []
    return sorted(found, key=lambda box: (box[1], box[0]))


def facing(ink: np.ndarray) -> int | None:
    """The column between two facing pages on one sheet, or None."""
    height, width = ink.shape
    if width < 1.15 * height:
        return None
    rows = _staff_rows(ink, int(0.2 * width))
    if not rows:
        return None
    middle = [x for x in range(int(0.4 * width), int(0.6 * width))]
    crossed = np.zeros(width + 1, int)
    for _y, a, b in rows:
        crossed[a] += 1
        crossed[b] -= 1
    free = np.flatnonzero(np.cumsum(crossed)[middle[0]:middle[-1] + 1] == 0) + middle[0]
    if not len(free):
        return None
    left = {y for y, _a, b in rows if b <= free[0]}
    right = {y for y, a, _b in rows if a >= free[-1]}
    # Three staves a side, of one line each at the least; and no staff that
    # begins or ends inside the free band, which must be one band.
    if len(left) < 3 or len(right) < 3 or free[-1] - free[0] + 1 != len(free):
        return None
    if len({y // max(1, height // 40) for y in left}) < 3 \
            or len({y // max(1, height // 40) for y in right}) < 3:
        return None
    # The emptiest column of the band: words may stand in from either page.
    share = ink[:, free[0]:free[-1] + 1].mean(axis=0)
    smooth = np.convolve(share, np.ones(5) / 5, mode="same")
    least = np.flatnonzero(smooth <= smooth.min() + 1e-9)
    return int(free[0] + least[len(least) // 2])


# The most ink a window half a staff high may hold on one picture and not on the
# other, and the pictures still be copies: a dot is about 9 pixels at this size
# and a small notehead 40.
SPOT = 12
STRAY = 14


def same_page(a: np.ndarray, b: np.ndarray, reach: int = 3) -> bool:
    """Whether two pictures of one size are the same page, mark for mark.

    Not how much of the ink agrees: a frame and the staff lines are most of
    it, and two parts that differ by a few notes agree on nearly all.  One
    spot with ink the other lacks makes them two pages.  To take a copy for
    another part writes it twice; to take another part for a copy loses it."""
    from scipy.ndimage import maximum_filter, uniform_filter

    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    if abs(a.shape[0] - b.shape[0]) > 0.02 * h or abs(a.shape[1] - b.shape[1]) > 0.02 * w:
        return False
    a, b = a[:h, :w], b[:h, :w]
    if not a.any() or not b.any():
        return False

    def moved(m: np.ndarray, dy: int, dx: int) -> np.ndarray:
        out = np.zeros_like(m)
        out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = \
            m[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
        return out

    wide = maximum_filter(a, size=3)
    dy, dx = max(((dy, dx) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1)),
                 key=lambda by: int((moved(b, *by) & wide).sum()))
    laid = moved(b, dy, dx)
    inner = slice(reach + 1, -(reach + 1))      # what the shift pushed over the edge
    for one, other in ((a, laid), (laid, a)):
        lone = (one & ~maximum_filter(other, size=3))[inner, inner].astype(float)
        if uniform_filter(lone, size=SPOT).max() * SPOT * SPOT > STRAY:
            return False
    return True


def cut(page: np.ndarray, sheet: int = 0) -> list[Printed]:
    """The printed pages on this sheet, in the order they are read; one, the
    whole of it, for any sheet that need not be cut."""
    ink = page < INK
    height, width = ink.shape
    boxes = cards(ink)
    if not boxes:
        at = facing(ink)
        if at is None:
            return [Printed(sheet)]
        boxes = [(0, 0, at, height), (at, 0, width, height)]
    out: list[Printed] = []
    seen: list[np.ndarray] = []
    for x0, y0, x1, y1 in boxes:
        mine = ink[y0:y1, x0:x1]
        same = next((k for k, one in enumerate(seen)
                     if out[k].copy_of is None and same_page(one, mine)), None)
        seen.append(mine)
        out.append(Printed(sheet, (x0 / width, y0 / height, x1 / width, y1 / height), same))
    return out


def _at_reading_size(page: np.ndarray, most: int = 2000) -> np.ndarray:
    """A picture given as it is (a photograph, a scan as an image file) made
    about as large as a page is at `DPI`, which every size here is for."""
    longest = max(page.shape[:2])
    if longest <= most:
        return page
    from PIL import Image

    scale = 1754 / longest
    return np.asarray(Image.fromarray(page).resize(
        (max(1, round(page.shape[1] * scale)), max(1, round(page.shape[0] * scale))),
        Image.Resampling.BOX))


def of(source, indices) -> list[Printed]:
    """Every printed page of these sheets of an open source, copies too."""
    out: list[Printed] = []
    for index in indices:
        try:
            out += cut(_at_reading_size(source.load(index, DPI).array), index)
        except Exception:       # a sheet that cannot be looked at is read as it is
            out.append(Printed(index))
    return out


def write(path: str | Path, pages: list[Printed], out: str | Path) -> Path:
    """These printed pages of a PDF, or of a folder of images, as the pages of
    a PDF of their own.

    A PDF's page itself is cropped, not a picture of it: what is drawn stays
    drawn and the words stay words.  An image's pixels are kept as they are."""
    import pymupdf

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if Path(path).is_dir():
        return _write_images(path, pages, out)
    with pymupdf.open(path) as document:
        made = pymupdf.open()
        for printed in pages:
            if printed.whole:
                made.insert_pdf(document, from_page=printed.sheet, to_page=printed.sheet)
                continue
            made.insert_pdf(document, from_page=printed.sheet, to_page=printed.sheet)
            page = made[-1]
            full = page.rect
            x0, y0, x1, y1 = printed.box
            clip = pymupdf.Rect(full.x0 + x0 * full.width, full.y0 + y0 * full.height,
                                full.x0 + x1 * full.width, full.y0 + y1 * full.height)
            # What stands beside it is taken out, not only out of sight: a page
            # cropped lists every stroke of the whole sheet still.
            for beside in (pymupdf.Rect(full.x0, full.y0, full.x1, clip.y0),
                           pymupdf.Rect(full.x0, clip.y1, full.x1, full.y1),
                           pymupdf.Rect(full.x0, full.y0, clip.x0, full.y1),
                           pymupdf.Rect(clip.x1, full.y0, full.x1, full.y1)):
                if not beside.is_empty:
                    page.add_redact_annot(beside, fill=False, cross_out=False)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            page.set_mediabox(clip * page.transformation_matrix)
        made.save(out, garbage=3, deflate=True)
        made.close()
    return out


def _write_images(path: str | Path, pages: list[Printed], out: Path, dpi: float = 300.0) -> Path:
    import io

    import pymupdf
    from PIL import Image

    from .sources import open_source

    source = open_source(path)
    made = pymupdf.open()
    for printed in pages:
        picture = source.load(printed.sheet, dpi).array
        height, width = picture.shape[:2]
        x0, y0, x1, y1 = printed.box
        picture = picture[round(y0 * height):round(y1 * height), round(x0 * width):round(x1 * width)]
        held = io.BytesIO()
        Image.fromarray(picture).save(held, "PNG")
        page = made.new_page(width=picture.shape[1] * 72 / dpi, height=picture.shape[0] * 72 / dpi)
        page.insert_image(page.rect, stream=held.getvalue())
    made.save(out)
    made.close()
    return out
