"""The same page, prepared more than one way for the engine to read.

An OMR engine is a fixed program with its own thresholds, and what it makes of
a page depends on things that are not music: how many pixels tall a staff is,
how grey the paper came out, how much grain the scanner added.  Two consequences
follow, and this module exists for both.

*   A page can be made **easier to read** before the engine sees it.  A
    photocopy with grey paper and soft ink loses notes wholesale, and the
    same page with its paper put back to white does not — see NOTES.md,
    "Cleaning the page before it is read", for the numbers.
*   Reading the page under **several preparations** gives several answers, and
    where they differ at least one is wrong.  That is the only check in this
    project that can point at a wrong note rather than a wrong bar.

Each rendering is a name and a function from a grey page to a grey page.  They
are registered rather than chosen with an `if`, the same as detectors and
exporters, and `transcribe` asks for them by name.

Nothing here knows anything about music.  It is photography.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

Rendering = Callable[[np.ndarray], np.ndarray]

_REGISTRY: dict[str, Rendering] = {}


def register(name: str, function: Rendering) -> None:
    _REGISTRY[name] = function


def get(name: str) -> Rendering:
    """A rendering by name.

    Besides the registered names, a size can be asked for directly — `x1.5`,
    `clean-x0.8` — so that trying another one is a command-line argument and
    not an edit here.
    """
    if name in _REGISTRY:
        return _REGISTRY[name]
    steps: list[Rendering] = []
    for piece in name.split("-"):
        if piece in _REGISTRY:
            steps.append(_REGISTRY[piece])
            continue
        if piece.startswith("fit") and piece[3:].replace(".", "", 1).isdigit():
            steps.append(fitted(float(piece[3:])))
            continue
        try:
            if not piece.startswith("x"):
                raise ValueError(piece)
            factor = float(piece[1:])
        except ValueError:
            raise ValueError(f"no rendering called {name!r}; there are: "
                             f"{', '.join(sorted(_REGISTRY))}, sizes written x1.5, "
                             f"and staff sizes written fit26") from None
        if not 0.2 <= factor <= 4.0:
            raise ValueError(f"{name!r}: a size of {factor:g} is not a sensible reading")
        steps.append(scaled(factor))
    return then(*steps)


def names() -> list[str]:
    return sorted(_REGISTRY)


def plain(page: np.ndarray) -> np.ndarray:
    return page


def scaled(factor: float) -> Rendering:
    def function(page: np.ndarray) -> np.ndarray:
        from PIL import Image

        image = Image.fromarray(page)
        size = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
        return np.asarray(image.resize(size, Image.LANCZOS))
    return function


def staff_space(page: np.ndarray) -> float | None:
    """The distance between two staff lines, in pixels, or None if it cannot
    be told.  Measured from runs of ink and white down the page — see
    `detect.projection.space_from_runs` for why not from detected lines."""
    from .detect.projection import binarise, space_from_runs

    return space_from_runs(binarise(page))


def fitted(target: float, least: float = 0.4, most: float = 3.0) -> Rendering:
    """Resize the page so its staff lines are `target` pixels apart.

    A multiplier means something different on every page: x1.25 of a piano
    part and x1.25 of a nineteen-stave score are not the same reading.  What
    the engine actually responds to is how many pixels it has between two
    lines, so that is what is asked for.  A page whose staff size cannot be
    measured is left as it came.
    """
    def function(page: np.ndarray) -> np.ndarray:
        space = staff_space(page)
        if not space:
            return page
        factor = min(most, max(least, target / space))
        if abs(factor - 1.0) < 0.03:
            return page
        return scaled(factor)(page)
    return function


def paper_and_ink(page: np.ndarray) -> tuple[float, float, float]:
    """(ink level, paper level, grain) of a grey page.

    Paper is most of any page of music, so its level is the median.  The grain
    is how far paper pixels scatter around that, measured on the bright side
    only — the dark side of the distribution is where the ink is.  Ink is the
    darkest half-percent: a level, not a threshold.
    """
    sample = page[::4, ::4].astype(np.float32)
    paper = float(np.median(sample))
    bright = sample[sample >= paper]
    grain = float(np.sqrt(np.mean((bright - paper) ** 2))) if bright.size else 0.0
    ink = float(np.percentile(sample, 0.5))
    return ink, paper, grain


def flattened(page: np.ndarray, cell: int = 16, reach: int = 9) -> np.ndarray:
    """The page with uneven lighting divided out.

    A photograph of a page on a table is brighter on one side than the other
    and has a shadow where it curls; a single white point cannot serve both.
    The paper's brightness is estimated locally — the brightest thing in each
    small cell, smoothed over a neighbourhood large enough that no notehead,
    beam or title fills it — and every pixel is divided by it.
    """
    from scipy import ndimage

    height, width = page.shape
    rows, columns = max(1, height // cell), max(1, width // cell)
    trimmed = page[: rows * cell, : columns * cell].astype(np.float32)
    # 90th percentile, not the maximum: one hot pixel of grain is not paper.
    cells = np.percentile(
        trimmed.reshape(rows, cell, columns, cell).swapaxes(1, 2).reshape(rows, columns, -1),
        90, axis=2)
    cells = ndimage.grey_dilation(cells, size=(reach, reach))
    cells = ndimage.gaussian_filter(cells, sigma=reach / 2)
    background = ndimage.zoom(cells, (height / rows, width / columns), order=1)
    background = np.maximum(background[:height, :width], 1.0)
    if background.shape != page.shape:
        background = np.pad(background, ((0, height - background.shape[0]),
                                         (0, width - background.shape[1])), mode="edge")
    return np.clip(page.astype(np.float32) / background * 255.0, 0, 255).astype(np.uint8)


def cleaned(page: np.ndarray, soften: float = 0.7, margin: float = 3.0) -> np.ndarray:
    """Paper back to white, ink back to black, grain taken off.

    Three steps, each of which undoes one thing a copier does:

    1.  uneven lighting is divided out (`flattened`);
    2.  the grain is smoothed a little — less than a staff line is thick, so
        a line survives and a speck does not;
    3.  the grey range is stretched so that paper, and everything within
        `margin` grain-widths of paper, is white, and the ink level is black.

    It does not threshold.  The engine does its own binarisation and does it
    better given a clean grey page than it does given somebody else's hard
    edges.
    """
    from scipy import ndimage

    flat = flattened(page)
    if soften > 0:
        flat = ndimage.gaussian_filter(flat.astype(np.float32), sigma=soften)
    ink, paper, grain = paper_and_ink(flat)
    white = paper - margin * grain
    if white - ink < 20:  # nothing to stretch between: leave the page alone
        return page
    out = (np.asarray(flat, dtype=np.float32) - ink) / (white - ink) * 255.0
    return np.clip(out, 0, 255).astype(np.uint8)


def sharpened(page: np.ndarray, radius: float = 1.5, amount: float = 1.0) -> np.ndarray:
    """Unsharp mask: put back some of the edge a soft lens took off."""
    from scipy import ndimage

    grey = page.astype(np.float32)
    soft = ndimage.gaussian_filter(grey, sigma=radius)
    return np.clip(grey + amount * (grey - soft), 0, 255).astype(np.uint8)


def deskewed(page: np.ndarray) -> np.ndarray:
    """The page turned so its staff lines are level, by the slope the staff
    detector measures (`detect.projection`); the page itself when it is
    already level.

    For an engine that does not deskew.  Copisteria does not: on the
    roundtrip's small-print quartet, engraving turned 0.3 deg read 0.999 of
    notes, 0.6 deg 0.788 and 1.1 deg 0.023 (its line finder found no staff and
    its fallback made one system of 28 staves), and the same pages turned
    flat first read 0.999 on every input.  It did nothing for Audiveris, which
    deskews for itself (0.835 against 0.852 on one photocopy reading).
    One rotation flattens a tilt, not a bowed page.
    """
    from .detect.projection import ProjectionDetector

    turned, _lines, degrees = ProjectionDetector()._flatten(page)
    return page if degrees == 0.0 else np.ascontiguousarray(turned)


def staff_round_single_lines(page: np.ndarray, whole_pages: bool = True) -> np.ndarray:
    """Four lines drawn round each one-line staff, a head's height apart, the
    single line in the middle of five (`detect.single` says which lines are
    one-line staves); the page itself, the same array, when there is none.

    Two kinds of page.  One with no five-line staff at all (`single.find`),
    where the heads give the spacing; `whole_pages=False` leaves that one as
    it is.  And one that has five-line staves as well (`single.stretches`):
    a real part changes between the two inside a line, the middle line
    running on alone, so there the lines are drawn along each stretch a staff
    space apart and the barlines, printed a space each way, are drawn on to
    the outer lines (`_barlines_to_the_staff`).

    Neither engine reads a one-line staff.  Given the engraved one-line snare
    pages with four lines drawn round each, Copisteria read 618 of 664 notes
    it had read none of (NOTES.md, "Snare parts, tuplet numbers and rolls";
    the spacing there the median height of its detector's heads, here the
    median height of the heads on the lines, 21-22 px on every one of those
    pages).  The lines are drawn along the single line's own slope, as far as
    it runs, as thick as it is and in its own grey, so a photocopy's line is
    not joined by four blacker ones.
    """
    from .detect import single

    found = single.find(page)
    # told by its clefs, a page's lines are drawn round as a stretch's are:
    # the staff space is known, and with it what is a barline and what a count
    by_head = found.one_line_page and not found.clefs
    if found.one_line_page:
        drawn = [(line, found.head) for line in found.lines] if whole_pages or found.clefs else []
    else:
        drawn = [(stretch, stretch.space) for stretch in single.stretches(page)]
    if not drawn:
        return page
    out = page.copy()
    height = out.shape[0]
    for line, apart in drawn:
        xs = np.arange(line.x0, line.x1 + 1)
        thick = max(1, int(round(line.thickness)))
        rows = np.clip(np.round(line.y_at(xs)).astype(int), 0, height - 1)
        grey = int(np.median(page[rows, xs]))
        clear = (np.ones(xs.size, dtype=bool) if by_head
                 else ~_over_a_long_rest(page, line, apart))
        for step in (-2, -1, 1, 2):
            centre = line.y_at(xs) + step * apart
            first = np.round(centre - (thick - 1) / 2).astype(int)
            for k in range(thick):
                y = first + k
                keep = (y >= 0) & (y < height) & (clear | (step > 0))
                out[y[keep], xs[keep]] = np.minimum(out[y[keep], xs[keep]], grey)
        if not by_head:
            _barlines_to_the_staff(out, page, line, apart)
    return out


def _long_rests(page: np.ndarray, line, apart: float) -> list[tuple[int, int]]:
    """The thick bars of `line`'s rests of several bars, each from column to column.

    A bar of ink on the line at least three spaces long and between a third
    of a space and a space and a half thick.
    """
    height = page.shape[0]
    ink = page < 160
    xs = np.arange(int(line.x0), int(line.x1) + 1)
    thickness = np.zeros(xs.size)
    for i, x in enumerate(xs):
        y = int(round(line.y_at(x)))
        if not (0 <= y < height) or not ink[y, x]:
            continue
        top = y
        while top > 0 and ink[top - 1, x]:
            top -= 1
        bottom = y
        while bottom < height - 1 and ink[bottom + 1, x]:
            bottom += 1
        if abs((y - top) - (bottom - y)) <= 0.3 * apart:
            thickness[i] = bottom - top + 1
    bar = (thickness >= apart / 3) & (thickness <= 1.5 * apart)
    padded = np.concatenate(([False], bar, [False]))
    change = np.flatnonzero(padded[1:] != padded[:-1])
    return [(int(xs[lo]), int(xs[hi])) for lo, hi in zip(change[::2], change[1::2] - 1)
            if hi - lo + 1 >= 3 * apart]


def _over_a_long_rest(page: np.ndarray, line, apart: float) -> np.ndarray:
    """For each column of `line`, whether a number stands over it above the
    thick bar of a rest of several bars.

    On one line the count is printed close over the bar: on the first
    proofread part its foot is two spaces above the line, where the top line
    of the drawn staff goes.  Struck through, a 2 and a 3 were not read by the
    reader of rest counts and one came back from the first engine as a time
    signature.  So the two upper lines are not drawn across the number: the
    ink over the middle of the rest's thick bar (`_long_rests`), clear of it,
    between one and four and a half spaces up, is the number.
    """
    ink = page < 160
    first, last = int(line.x0), int(line.x1)
    out = np.zeros(last - first + 1, dtype=bool)
    for lo, hi in _long_rests(page, line, apart):
        middle = (lo + hi) // 2
        y = line.y_at(middle)
        left = max(first, middle - int(3 * apart)) - first
        right = min(last, middle + int(3 * apart)) - first
        band = ink[max(0, int(y - 4.5 * apart)):max(0, int(y - 1.0 * apart)),
                   first + left:first + right + 1]
        columns = np.flatnonzero(band.any(axis=0))
        if not columns.size:
            continue
        pad = int(round(0.4 * apart))
        out[max(0, left + columns[0] - pad):left + columns[-1] + pad + 1] = True
    return out


def _barlines_to_the_staff(out: np.ndarray, page: np.ndarray, line, apart: float) -> None:
    """A one-line staff's barlines made as tall as the staff drawn round it.

    The owner's part prints a barline on one line as a stroke a space above
    and a space below it.  Inside five lines that is half a barline, and the
    reader wrote 3 of a line's 5 bars and 2 of another's 3 (NOTES.md,
    "One-line staves on a real part").  A stroke through the line that ends a
    space above and a space below it, both ways alike, is drawn on to the
    outer lines; a stem runs one way from its head and is not touched.

    Nor is the upright that ends the thick bar of a rest of several bars.  It
    is as tall as some publishers' barlines, and drawn on it was read as one:
    an empty bar more beside the rest, four on the first line of a part that
    was right before (2027-01-01: three parts of the owner's).
    """
    from .detect import single

    height = out.shape[0]
    strokes = single.strokes_across(page < 160, line, apart)
    ends = [x for rest in _long_rests(page, line, apart) for x in rest]
    for stroke in strokes:
        if any(stroke[0][0] - 0.3 * apart <= x <= stroke[-1][0] + 0.3 * apart for x in ends):
            continue
        if len(stroke) > single.TICK * apart:
            continue        # the two bars of a percussion clef are as tall and three times as thick
        for x, top, bottom in stroke:
            y = line.y_at(x)
            grey = int(np.median(page[top:bottom + 1, x]))
            lo, hi = max(0, int(round(y - 2 * apart))), min(height - 1, int(round(y + 2 * apart)))
            out[lo:hi + 1, x] = np.minimum(out[lo:hi + 1, x], grey)


def then(*steps: Rendering) -> Rendering:
    def function(page: np.ndarray) -> np.ndarray:
        for step in steps:
            page = step(page)
        return page
    return function


register("plain", plain)
register("large", scaled(1.25))
register("small", scaled(0.8))
register("clean", cleaned)
register("levels", lambda page: cleaned(page, soften=0.0))
register("soft", lambda page: cleaned(page, soften=1.2))
register("sharp", sharpened)
register("sharp2", lambda page: sharpened(page, radius=2.5, amount=1.5))
register("clean-large", then(cleaned, scaled(1.25)))
register("clean-small", then(cleaned, scaled(0.8)))
register("deskew", deskewed)
register("oneline", staff_round_single_lines)
