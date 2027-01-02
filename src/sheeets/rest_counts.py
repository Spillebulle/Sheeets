"""A multi-bar rest's count, read off the page and written into the file.

A part prints a rest of many bars as one bar: a thick line across the staff
and a number over it.  The first engine sees the line (its detector has a
class for it) and writes one bar of rest; the number it does not read here.
Until 2026-11-30 the count reached the file only on a part that numbers its
own bars, where `reconcile` sets the rests to what the bar numbers add up to
-- and most band parts print no bar numbers at all, so a rest of fourteen
bars was one bar, every bar after it was numbered thirteen too low, and
nothing said so (`NOTES.md`, "Rolls and multi-bar rests on real parts").

Here the number over each such bar is read with the same reader the bar
numbers use (`barnum._ocr_digits`), from the page the detections were made
on, and:

- a bar the file holds as one bar of rest, under a number of two or more, is
  made that many bars (`<multiple-rest>`, MusicXML's N measures), and that is
  a resolved doubt: the count is a reading of the page, and nothing checks
  it -- no bar numbers, no second reading of the digit;
- a rest the file already holds with another count is left as it is and the
  two counts are said;
- a thick line whose number could not be read is said, with what it costs:
  the bars after it are numbered too low.

Only the bar's own rest sign is believed about where to look: the number has
to stand over the middle of the sign, which a bar number at the head of a
line and the figure under a volta bracket usually do not -- and where the
sign is not a thick line, only a count an old block sign can stand for (ten
at most) is taken, and none over the bar that opens a line after the
piece's first, because that is where a bar number stands.

The reading and placing are pure over a tree, tokens and a picture; the
digits need `tesseract`, and without it nothing is read and nothing is said.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import frame, repeat_shape, rest_cells, witness
from .barnum import CountByOne as ByOne

KIND = frame.KIND
RESOLVED = "rest count written in"
UNREAD = "rest-count-unread"
BY_ONE = ("the number over this long rest is written by hand, or in a type only one of the two number readers knows, and "
          "such a 3 is easily read as a 5: hold the rest's length against the original")
DIFFERS = "rest-count-differs"
BLOCKS_DRAWN = ("the original draws a rest of several bars here by hand, as two small blocks with a number between "
                "them, and the number was not read: what the reading has in this bar is not the original's, and the "
                "bars after it are numbered too low")

SIGNS = ("mRest", "multiRest")


def _is_sign(token: dict) -> bool:
    return str(witness._value(token, "cls") or "").startswith(SIGNS)


def _is_line(token: dict) -> bool:
    return str(witness._value(token, "cls") or "").startswith("multiRest")


FAINT = 0.2
# The most bars an old block sign stands for; a longer rest is a thick line.
# The owner's first proofread part (2026-11-30) numbers its bars, and over two
# bars of plain rest the bar number was taken for a count: 31 and 189, 218
# bars that are not there.
BLOCK_MOST = 10
BLOCKS = ("rest_whole", "rest_half", "rest_breve", "rest_long", "rest_maxima")


def _is_block(token: dict) -> bool:
    """A rest sign that can be all there is in a bar of rest, or a piece of
    an old block sign for several."""
    return _is_sign(token) or str(witness._value(token, "cls") or "").startswith(BLOCKS)


def _music(tokens: Sequence[dict]) -> list[dict]:
    return [t for t in tokens if "box" in t and witness._real(t) >= witness.REAL
            and str(witness._value(t, "cls") or "").startswith(("note_", "rest_", *SIGNS))]


def no_slash(tokens: Sequence[dict], reading: dict, gray) -> list[dict]:
    """`tokens` without what the detector called a rest of several bars and
    the picture shows as a bar-repeat sign (`repeat_shape.slashed`).

    A copyist numbers the bars of a run of such signs, and "5" over a sign
    taken for a rest was a rest of five bars, with every bar after it four too
    high and the signs behind it copies of a rest (2027-01-02)."""
    def slash(token: dict) -> bool:
        if "box" not in token or not _is_line(token) or getattr(gray, "ndim", 0) != 2:
            return False
        where = staff_of(reading, token["box"])
        return where is not None and repeat_shape.slashed(gray, token["box"], where[0], where[0] + 4 * where[1])

    return [t for t in tokens if not slash(t)]


def staff_of(reading: dict, box: Sequence[float]) -> tuple[float, float] | None:
    """(top line, space between lines) of the staff the sign in `box` is on,
    from the bar box round it: a bar's box is as tall as its staff."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for token in (reading.get("tokens") or {}).values():
        if not isinstance(token, dict) or "box" not in token \
                or witness._value(token, "cls") != "measure":
            continue
        b = token["box"]
        if b[0] <= cx <= b[2] and b[1] - 0.2 * (b[3] - b[1]) <= cy <= b[3] + 0.2 * (b[3] - b[1]) \
                and b[3] - b[1] > 8:
            return float(b[1]), (b[3] - b[1]) / 4.0
    # no bar box round it (a line's first bar, a bar the reader was unsure of): the line it is on
    for top, space, left, right in lines_of(reading):
        if top - space <= cy <= top + 5 * space and left - 2 * space <= cx <= right + 2 * space:
            return top, space
    # nor any bar box on its line: the nearest barline, which is as tall as the staff
    lines = [t["box"] for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t
             and str(witness._value(t, "cls") or "").startswith("barLine")
             and t["box"][1] - 2 <= cy <= t["box"][3] + 2 and t["box"][3] - t["box"][1] > 8]
    if lines:
        b = min(lines, key=lambda b: abs((b[0] + b[2]) / 2 - cx))
        return float(b[1]), (b[3] - b[1]) / 4.0
    return None


# How wide a number of so many digits is for its height, measured on two
# publishers' parts (2026-11-30): 37 single digits 0.46-0.89, 8 of two digits
# 1.17-1.68.
SHAPES = {1: (0.3, 1.0), 2: (1.0, 2.1), 3: (1.6, 3.2)}


def count_over(gray, box: Sequence[float], top: float, space: float,
               others: Sequence[tuple[float, float]] = (), under: bool = True,
               barlines: Sequence[float] = ()) -> int | None:
    """The number printed over the middle of the sign in `box`, above the
    staff or under it, or None where none is read.

    Nothing else checks this number, and the usual misreading is a digit
    dropped (24 read as 2), so a reading is used only where the ink is as
    wide as that many digits are and no other digit-sized ink stands beside
    it.

    Most parts print the count above the staff; some publishers print it
    under, hanging from the bottom line (two of the owner's parts,
    2026-12-11), and a score of one player's two staves prints one count
    between them for both.  Both sides are looked at and the nearer
    number stands (`barnum.count_beside`); `others`, the page's other staves
    as (top line, bottom line), keep a number that stands nearer another
    staff from being taken for this one's.  `under=False` looks above only
    (a one-line staff, whose `top` is not five lines' top).  `barlines`,
    the x of the staff's barlines: under the staff a number on one is the
    bar's number, not a count."""
    from . import barnum

    cx = (box[0] + box[2]) / 2
    reach = 2.0 * space + 0.1 * (box[2] - box[0])
    # Under the staff a tuplet's 3 stands two spaces off a rest's middle (a
    # raster of the owner's backup); the counts printed there are centred
    # on the sign within half a space.
    reach_under = 1.0 * space + 0.1 * (box[2] - box[0])
    five = under

    def side(near: list, under: bool):
        said, found = one_side(near, under)
        if not five or under or any(0 <= top - foot < 7 * space for _top, foot in others):
            return said, found
        return barnum.seen_whole(gray, box, top, space, said), found

    def one_side(near: list, under: bool):
        for found in near[:2]:
            if abs(found[0] + found[2] / 2 - cx) > (reach_under if under else reach):
                continue
            beside = [o for o in near if o is not found
                      and min(abs(o[0] - (found[0] + found[2])), abs(found[0] - (o[0] + o[2]))) < space
                      and abs((o[1] + o[3] / 2) - (found[1] + found[3] / 2)) < 0.5 * found[3]
                      and o[3] >= 0.6 * found[3]]
            if under and any(found[0] - 0.5 * space <= x <= found[0] + found[2] + 0.5 * space
                             for x in barlines):
                # A part that numbers every bar prints the number under
                # the barline (a book of the owner's backup, 2026-12-20:
                # 7, 9, 10 and 12 under bars of one whole rest, each
                # within a space of the rest's middle).
                continue
            if under and not barnum._alone(gray, found):
                # Under the staff a publisher prints the bars a rest
                # stands for, "(87-88)": no count is read beside other ink,
                # and such ink says nothing about the side over the staff.
                continue
            if beside:
                return None, found
            text = barnum.count_digits(gray, found, max(1, int(round(0.4 * space))), under)
            if text is None:
                return None, found      # digits over the sign that cannot be vouched for
            if not text.isdigit() or not 1 <= int(text) <= 999:
                continue
            low, high = SHAPES.get(len(text), (0, 0))
            if low <= found[2] / max(1, found[3]) < high:
                return (ByOne if isinstance(text, barnum.ByOne) else int)(text), found
            return None, found
        return barnum.NOTHING, None

    bottom = top + 4 * space
    sides = (False, True) if five else (False,)
    return barnum.count_beside(
        lambda below: barnum._clusters_between(gray, int(box[0]), int(box[2]),
                                               int(bottom if below else top), space, 160, below)
        if below in sides else [],
        side, top, bottom, space, tuple(others))


def lines_of(reading: dict) -> list[tuple[float, float, float, float]]:
    """(top line, space, left, right) of each staff line of the page, top to
    bottom, from the reading's bar boxes."""
    boxes = [t["box"] for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t and witness._value(t, "cls") == "measure"
             and t["box"][3] - t["box"][1] > 8]
    rows: list[list] = []
    for box in sorted(boxes, key=lambda b: (b[1], b[0])):
        for row in rows:
            if abs(row[0][1] - box[1]) < 0.5 * (box[3] - box[1]):
                row.append(box)
                break
        else:
            rows.append([box])
    out = []
    for row in rows:
        tops, bottoms = sorted(b[1] for b in row), sorted(b[3] for b in row)
        top, bottom = tops[len(tops) // 2], bottoms[len(bottoms) // 2]
        out.append((float(top), (bottom - top) / 4.0, min(b[0] for b in row),
                    max(b[2] for b in row)))
    return out


def _margins(lines: Sequence[tuple[float, float, float, float]]) -> tuple[float, float]:
    """Where the page's staves begin and end.  Not each line's own bar boxes: on
    a line of rests of 8, 9 and 11 bars only the last bar was boxed, and the
    other two rests were outside "the line" and nothing was said of them."""
    return min((line[2] for line in lines), default=0.0), max((line[3] for line in lines), default=0.0)


def thick_lines(reading: dict, gray, least: float = 3.0) -> list[dict]:
    """The multi-bar rests the picture shows that the first engine has no
    sign for: {"line" (of the page, from 1), "x", "y", "space", "count"}.  Found as the
    bar numbers' reader finds them (`barnum.multi_rests`: a thick bar on the
    middle line with white above and below), at least `least` spaces long --
    a publisher's long thin bar is the one the detector misses."""
    from types import SimpleNamespace

    from . import barnum

    signs = [t["box"] for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t and _is_sign(t)]
    # A beam lies as a thick line across a staff of one line with four drawn
    # round it: nothing is printed in the bar of a rest (2027-01-01).
    music = [t["box"] for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t and witness._real(t) >= witness.REAL
             and str(witness._value(t, "cls") or "").startswith("note_")]
    out = []
    lines = lines_of(reading)
    page = _margins(lines)
    for k, (top, space, _left, _right) in enumerate(lines, 1):
        left, right = page
        staff = SimpleNamespace(lines=[top + i * space for i in range(5)], space=space)
        others = tuple((t, t + 4 * sp) for t, sp, *_ in lines if abs(t - top) > 2 * space)
        for rest in barnum.multi_rests(gray, staff, others=others):
            if rest.x1 - rest.x0 < least * space or rest.x0 < left - space                     or rest.x1 > right + space:
                continue
            if any(b[0] <= rest.x1 and rest.x0 <= b[2] and top - space <= (b[1] + b[3]) / 2
                   <= top + 5 * space for b in signs):
                continue
            if any(rest.x0 <= (b[0] + b[2]) / 2 <= rest.x1 and top - 2 * space <= (b[1] + b[3]) / 2
                   <= top + 6 * space for b in music):
                continue
            out.append({"line": k, "x": rest.centre_x, "y": top + 2 * space, "space": space,
                        "count": rest.count})
    return out


def images(readings: str | Path, pages: str | Path, spans: Sequence) -> dict:
    """page -> the grey picture its detections were made on."""
    import numpy as np
    from PIL import Image

    from .recognize.engines import page_file

    out = {}
    for span in spans:
        path = page_file(Path(readings), span.page, ".reading.json")
        if path is None:
            continue
        picture = Path(pages) / (path.name[:-len(".reading.json")] + ".png")
        if picture.exists():
            out[span.page] = np.asarray(Image.open(picture).convert("L"))
    return out


def _only_rest(measure: ET.Element) -> bool:
    """A bar of nothing but rest, and not one standing for a repeated bar.
    A `<measure-repeat type="stop">` closes the run of repeats before it: the
    bar that carries it is not a repeat (a rest straight after a run of
    one-bar repeat signs lost its count over it)."""
    notes = measure.findall("note")
    return bool(notes) and all(n.find("rest") is not None for n in notes) \
        and all(r.get("type") == "stop"
                for r in measure.findall("attributes/measure-style/measure-repeat"))


def _closes_repeats(style: ET.Element) -> bool:
    return any(r.get("type") == "stop" for r in style.findall("measure-repeat"))


def _held(measure: ET.Element) -> int | None:
    text = (measure.findtext("attributes/measure-style/multiple-rest") or "").strip()
    return int(text) if text.isdigit() else None


def as_printed_pictures(readings: str | Path, pages: str | Path, spans: Sequence) -> dict:
    """page -> the grey picture of the page as it is printed, where the
    detections were made on one with a staff drawn round its one-line
    stretches (`render`'s `oneline`: the same page, `-oneline` off its name)."""
    import numpy as np
    from PIL import Image

    from .recognize.engines import page_file

    out = {}
    for span in spans:
        path = page_file(Path(readings), span.page, ".reading.json")
        if path is None:
            continue
        stem = path.name[:-len(".reading.json")]
        if not stem.endswith("-oneline"):
            continue
        picture = Path(pages) / (stem[:-len("-oneline")] + ".png")
        if picture.exists():
            out[span.page] = np.asarray(Image.open(picture).convert("L"))
    return out


def _on_one_line(box: Sequence[float], where: tuple[float, float],
                 stretches: Sequence | None) -> bool:
    """Whether the sign in `box`, on the staff `where` (top line, space),
    stands on one of the page's one-line stretches (`detect.single`); None for
    a page whose every staff is one line."""
    if stretches is None:
        return True
    cx = (box[0] + box[2]) / 2
    top, space = where
    return any(s.x0 - space <= cx <= s.x1 + space and abs(s.y_at(cx) - (top + 2 * space)) <= space
               for s in stretches)


#: One line of a drawn page as `ruled` counts it, in the picture's pixels:
#: (middle line's y, staff space, [(left, right, count) of each printed bar]),
#: the count 1 for a bar with no number read over it, None for a number
#: that is not known; and, as a fourth, whether the printed bar numbers prove
#: the line (`ruled.Line.checked`), so that `drawn_bars` writes its rests.
DrawnLine = tuple


def _drawn_line(box: Sequence[float], lines: Sequence[DrawnLine] | None) -> DrawnLine | None:
    """The drawn line a box stands on."""
    if not lines:
        return None
    middle = (box[1] + box[3]) / 2
    line = min(lines, key=lambda one: abs(one[0] - middle))
    return line if abs(line[0] - middle) <= 4 * line[1] else None


def _under(box: Sequence[float], line: DrawnLine) -> list:
    """The drawn bars of a line that a box stands over."""
    return [bar for bar in line[2] if min(bar[1], box[2]) - max(bar[0], box[0]) > 0.5 * line[1]]


def _proved(box: Sequence[float], lines: Sequence[DrawnLine] | None) -> bool:
    line = _drawn_line(box, lines)
    return line is not None and len(line) > 3 and bool(line[3])


def _drawing_says(box: Sequence[float], lines: Sequence[DrawnLine] | None) -> int | None:
    """The count the drawing has for the one bar a thick line fills."""
    line = _drawn_line(box, lines)
    under = _under(box, line) if line is not None else []
    return under[0][2] if len(under) == 1 and (under[0][2] or 0) > 1 else None


def _drawing_denies(count: int, box: Sequence[float], lines: Sequence[DrawnLine] | None) -> bool:
    """Whether the drawn bars under a rest's sign say its count is not
    `count`: the sign stands over more than one printed bar (the first
    engine ran them into one), or over one with another number drawn over
    it.  A bar with no number read, or one not known, says nothing."""
    line = _drawn_line(box, lines)
    under = _under(box, line) if line is not None else []
    return len(under) > 1 or len(under) == 1 and under[0][2] not in (None, 1, count)


def _read_bar(tokens: Sequence[dict], reading: dict, gray, page_lines, span, spans: Sequence,
              index: int, read, one_line, drawn, shared: float | None = None) -> dict | None:
    """One staff's bar of rest signs: {"line", "count", "top"} as `found`
    says them, or None where the drawn bars deny the count read.  `shared`:
    the top line of a neighbouring staff whose number this staff may share
    (it is not counted among the others a number may be nearer)."""
    # An old block sign for a few bars comes back as several pieces,
    # whole-bar rests and long ones: the number is looked for over
    # the middle of all of them together.
    pieces = [t for t in tokens if "box" in t and _is_block(t)
              and witness._real(t) >= FAINT]      # a faint piece is still where the sign is
    box = [min(t["box"][0] for t in pieces), min(t["box"][1] for t in pieces),
           max(t["box"][2] for t in pieces), max(t["box"][3] for t in pieces)]
    where = staff_of(reading, box)
    stretches, printed_page = (one_line or {}).get(span.page) or ((), None)
    if where and printed_page is not None and _on_one_line(box, where, stretches):
        # On one line the count stands close over the bar, its foot
        # where the drawn staff has its top line: it is looked for on
        # the page as printed, from a space above the line.
        count = read(printed_page, box, where[0] + where[1], where[1], under=False)
        if count is None and len(pieces) > 1:
            # The detector boxed the bar in two overlapping pieces,
            # neither the whole of it (the part's last line): the
            # count is over one piece's middle, not over both's.
            for piece in sorted((t for t in pieces if _is_line(t)),
                                key=witness._real, reverse=True):
                count = read(printed_page, piece["box"], where[0] + where[1], where[1],
                             under=False)
                if count is not None:
                    break
    elif where:
        others = [(t, t + 4 * sp) for t, sp, *_ in page_lines
                  if abs(t - where[0]) > 2 * where[1]
                  and (shared is None or abs(t - shared) > 2 * where[1])]
        top, space = where
        barlines = [(t["box"][0] + t["box"][2]) / 2 for t in (reading.get("tokens") or {}).values()
                    if isinstance(t, dict) and "box" in t
                    and str(witness._value(t, "cls") or "").startswith("barLine")
                    and t["box"][1] < top + 4.5 * space and t["box"][3] > top - 0.5 * space]
        count = read(gray, box, *where, others=others, barlines=barlines)
    else:
        count = None
    line = any(_is_line(t) for t in pieces)
    opens = any(str(witness._value(t, "cls") or "").startswith("clef_") for t in tokens) \
        and not (span is spans[0] and index == span.first_measure)
    if count is not None and not line and (count > BLOCK_MOST or opens):
        count = None        # a bar number over a bar of rest, not a count
    if count is None and line and not _proved(box, (drawn or {}).get(span.page)):
        count = _drawing_says(box, (drawn or {}).get(span.page))
    if count is not None and _drawing_denies(count, box, (drawn or {}).get(span.page)):
        return None          # the drawn bars there say otherwise: theirs to answer
    return {"line": line, "count": count, "top": where[0] if where else None}


def found(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
          pictures: Mapping, read=count_over,
          one_line: Mapping[int, tuple[Sequence, object]] | None = None,
          drawn: Mapping[int, Sequence[DrawnLine]] | None = None,
          places: dict[int, list] | None = None, by_hand: list | None = None) -> list[dict]:
    """Every bar of the file that the page prints as rests: `_signs`, bar by
    bar where the first engine read a rest's sign and nothing else, and
    `_by_cells` where it did not or read two rests as one bar."""
    seen = _signs(tree, spans, readings, pictures, read, one_line, drawn)
    at = {one["measure"]: k for k, one in enumerate(seen)}
    for one in _by_cells(tree, spans, readings, pictures, read, one_line, drawn, places, by_hand):
        k = at.get(one["measure"])
        if k is None:
            seen.append(one)
        elif len(one["cells"]) > 1 and seen[k]["held"] is None \
                or seen[k]["count"] is None and one["cells"][0] is not None \
                and seen[k]["held"] is None \
                or any(one["signs"]) and one["count"] != seen[k]["count"] \
                and seen[k]["held"] is None:        # the old signs say another count
            seen[k] = one
    return sorted(seen, key=lambda one: one["measure"])


def _by_cells(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
              pictures: Mapping, read, one_line, drawn,
              places: dict[int, list] | None = None, by_hand: list | None = None) -> list[dict]:
    """The bars whose every cell between two barlines is a rest
    (`rest_cells`): {"page", "measure", "line", "held": None, "count" (of a
    bar of one cell), "cells" (each rest's count, None unread), "notes"
    (whether the file has notes there)}.

    Every staff of the system has to say the same: a measure is the whole
    score's.  A number one of them could not read is taken from the staff
    beside it.  Where the PDF draws its music, a drawing that says otherwise of
    any of the rests has the last word (`_drawing_denies`), and one that has a
    number for a rest the picture gave none for gives it.  A line whose bars the
    printed numbers prove is left to `drawn_bars` where that step can run (one
    part, one staff): cut here first with a count off the picture, a line of
    a percussion part lost the rests of 8 and 4 bars that step had put in, for it
    could not be lined up again (2026-12-31).  A page that has both one-line
    stretches and five lines is left to the other way.

    A block for four bars that the engine took for a barline has cut its bar in
    two in the file as well: the bar before the block is then one of the
    rest's own, and the rest is written one shorter ("before", how many).

    A bar not told so, or a rest with no number, is looked at once more with the thick lines followed from
    column to column (`rest_cells.followed`): on a page that leans a little the
    first of three rests in one bar was not seen, and eleven bars of rest stayed
    one bar of two whole notes, the last rest's number (2027-01-01).

    `places`, where given, is filled with where each bar of the reading
    stands: page -> [(measure, top, space, left, right)], for `_not_said`, and
    `by_hand` with (page, measure) of the rests a copyist drew (`rest_cells.by_blocks`)."""
    from types import SimpleNamespace

    from . import barnum, rest_signs

    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    measures = [part.findall("measure") for part in parts]
    alone = len(parts) == len(staves) == 1
    out = []
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        lone = (one_line or {}).get(span.page)
        if lone is not None:            # one line, with four drawn round it: the page as printed
            if lone[0] is not None or lone[1] is None:
                continue
            gray = lone[1]
        if not reading or gray is None or getattr(gray, "ndim", 0) != 2:
            continue
        here = witness.staves_on(staves, span)
        if not here:
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(here), printed, here) or {}
        rows_at = [(top, top + 4 * space) for top, space, *_ in lines_of(reading)]
        thick: dict[tuple[int, int], list] = {}
        by_index: dict[int, dict[int, list | None]] = {}
        before: dict[tuple[int, int], int] = {}         # bars cut off it at a block, by bar and staff
        for row in range(len(here)):
            for line in _lines_of_bars(bars, row):
                where = rest_cells.staff([t for index in line for t in bars[(row, index)]])
                if where is None:
                    continue
                top, space = where
                left = min((t["box"][0] for t in bars[(row, line[0])] if "box" in t), default=0.0)
                key = (round(top), round(space))
                ink = thick.setdefault(key, barnum.thick_bars(gray, SimpleNamespace(
                    lines=[top + k * space for k in range(5)], space=space)))
                others = [(t, b) for t, b in rows_at if abs(t - top) > 2 * space]

                def number(box):
                    if lone is not None:        # as `_read_bar` looks on one line
                        return read(gray, box, top + space, space, under=False)
                    return read(gray, box, top, space, others=others)

                def old_signs(a, b, known):
                    return rest_signs.count(gray, a + 0.3 * space, b - 0.3 * space, top, space, known)

                carried: list[dict] = []
                for index in line:
                    tokens = [*carried, *no_slash(bars[(row, index)], reading, gray)]
                    edges = rest_cells.barlines(tokens, space, top if lone is None else None)
                    if not edges and index != line[-1] and rest_cells.barlines(tokens, space):
                        carried = tokens                # it ends at a block, not at a barline
                        before[index + 1, row] = before.pop((index, row), 0) + 1
                        continue
                    carried = []
                    signs_in = old_signs if lone is None else None
                    told = rest_cells.of_bar(tokens, left, top, space, ink, number, signs_in)
                    if edges and (told is None or any(c.thick and c.count is None for c in told)):
                        more = [(x0, x1) for x0, x1, _y in rest_cells.followed(
                            gray, left, edges[-1], top, space)]
                        if more:        # a piece of one of them is that one
                            rest = [(c, d) for c, d in ink if not any(x0 <= d and c <= x1 for x0, x1 in more)]
                            told = rest_cells.of_bar(tokens, left, top, space, sorted([*rest, *more]),
                                                     number, signs_in) or told
                    by_index.setdefault(index, {})[row] = told
                    if by_hand is not None and told is None and alone and lone is None \
                            and rest_cells.by_blocks(tokens, left, top, space):
                        by_hand.append((span.page, index))
                    if places is not None:
                        places.setdefault(span.page, []).append(
                            (index, top, space, left, rest_cells.end_of(tokens, left, edges)))
                    left = rest_cells.end_of(tokens, left, edges)
        lines_drawn = (drawn or {}).get(span.page)
        for index, rows in sorted(by_index.items()):
            cells = [rows.get(row) for row in range(len(here))]
            if alone and any(_proved(cell.box, lines_drawn) for one in cells for cell in one or ()):
                continue
            cells = _agreed_on(cells, [ms[index] for ms in measures if index < len(ms)])
            if any(one is None for one in cells) or len({len(one) for one in cells}) != 1 \
                    or not any(cell.many for cell in cells[0]) \
                    or any(index >= len(ms) or _held(ms[index]) is not None for ms in measures) \
                    or any(_drawing_denies(cell.count or _drawing_says(cell.box, lines_drawn) or 0,
                                           cell.box, lines_drawn)
                           for one in cells for cell in one if cell.many):
                continue
            cut = {before.get((index, row), 0) for row in range(len(here))}
            if len(cut) != 1 or any(_notes_in(ms[index - k])
                                    for ms in measures for k in range(1, max(cut) + 1)):
                continue
            first = cut.pop()
            counts = []
            for column in zip(*cells):
                said = {cell.count for cell in column if cell.count is not None} \
                    or {n for cell in column if cell.thick
                        for n in [_drawing_says(cell.box, lines_drawn)] if n is not None}
                counts.append(said.pop() if len(said) == 1 else None)
            if first and (counts[0] is None or counts[0] <= first):
                continue
            if first:
                counts[0] -= first
            out.append({"page": span.page, "measure": index, "line": True, "held": None,
                        "count": counts[0] if len(counts) == 1 else None, "cells": counts,
                        "counts": counts, "before": first,
                        "signs": [next((c.signs for c in column if c.signs), None)
                                  for column in zip(*cells)],
                        "numbers": [next((c.number for c in column if c.number), None)
                                    for column in zip(*cells)],
                        "boxes": [cell.box for one in cells for cell in one if cell.many],
                        "metres": [said.pop() if len(said) == 1 else None
                                   for column in zip(*cells) for said in [{c.metre for c in column}]],
                        "then": _opens_in([bars.get((row, index + 1), ()) for row in range(len(here))]),
                        "notes": any(n.find("rest") is None for ms in measures
                                     for n in ms[index].findall("note"))})
    return out


def _opens_in(staves: Sequence[Sequence[dict]]) -> tuple[int, int] | None:
    """The time signature every staff of a bar opens with, None for none."""
    said = set()
    for tokens in staves:
        music = [t["box"][0] for t in _music(tokens)]
        ends = [t["box"][0] for t in tokens if "box" in t and str(witness._value(t, "cls") or "").startswith("barLine")]
        said.add(rest_cells.metre_before(tokens, float("-inf"), min(music or ends, default=0.0)))
    return said.pop() if len(said) == 1 else None


def _timed(part: ET.Element, one: dict, heads: Sequence[ET.Element]) -> bool:
    """Write the time signatures printed before the second and later rests of
    a bar that was cut (`heads`, the first bar of each), and what the bar after
    them goes on in.  Only where that is known: the next bar prints a signature
    or the reading has one there.  Whether any was written.

    Before 2027-01-02 a rest of five bars in 2/4 and a bar's rest in 3/4 run
    into one came out as six bars of 2/4, with a question about the 3/4."""
    metres = one["metres"]
    if not any(metres[1:]) or len(heads) != len(metres):
        return False
    measures = part.findall("measure")
    last = measures.index(heads[-1]) + (one["cells"][-1] or 1)
    follows = measures[last] if last < len(measures) else None
    if follows is not None and frame._stated(follows)[1] is None:
        if one["then"] is None:
            return False
        frame._write_time(follows, one["then"], True)
    divisions = frame._divisions([part])[0][measures.index(heads[0])]
    held = None
    for head, metre, count in zip(heads[1:], metres[1:], one["cells"][1:]):
        if metre is not None:
            frame._write_time(head, metre, True)
            held = metre
        if held is None:
            continue
        at = measures.index(head)
        for measure in measures[at:at + (count or 1)]:
            for node in measure.iter("duration"):
                node.text = str(round(divisions * 4 * held[0] / held[1]))
    return True


def _agreed_on(cells: list, bars: Sequence[ET.Element]) -> list:
    """The cells of one bar on each staff of a score, where some staves say how
    many bars it rests and the others could not be told: a rest of many bars is
    printed on every staff, so two staves that count alike, or one whose old
    signs and number say the same, speak for a staff that shows nothing (None)
    or was taken for one bar of rest.  Only where the file has no note in the
    bar on any staff.  Else as given.

    A score of three percussion staves (2027-01-01) printed each count three
    times, and lost five of its first ten rests to the one staff whose block or
    number had not been made out."""
    if len(cells) < 2 or all(one is not None for one in cells) and len({
            tuple(cell.count for cell in one) for one in cells}) == 1:
        return cells
    saying = [one for one in cells if one is not None and len(one) == 1 and one[0].many
              and one[0].count is not None]
    if not saying or any(_notes_in(bar) for bar in bars) \
            or any(one is not None and not (len(one) == 1 and (one in saying or one[0].count in (None, 1)))
                   for one in cells) \
            or len({one[0].count for one in saying}) != 1:
        return cells
    if len(saying) < 2 and not (saying[0][0].signs and saying[0][0].signs == saying[0][0].number):
        return cells
    return [one if one in saying else saying[0] for one in cells]


def _not_said(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
              pictures: Mapping, drawn, places: Mapping[int, Sequence],
              seen: Sequence[dict]) -> list[dict]:
    """The rests of many bars a page of several staves shows and nothing was
    said of: {"page", "line" (of the page, from 1), "measure" (None where the
    page's bars are not known), "count" (the drawing's, or None)}, once for
    the staves that rest together.

    A file of one part and two staves had no rest of many bars at all and no
    doubt either: 800 bars of one book of parts were missing in silence, and
    the reading looked whole (the owner's pieces, 2026-12-31)."""
    from types import SimpleNamespace

    from . import barnum

    measures = tree.getroot().find("part").findall("measure")
    known = {one["measure"] for one in seen}
    out = []
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        if not reading or gray is None or getattr(gray, "ndim", 0) != 2:
            continue
        lines = lines_of(reading)
        together = max(int(reading.get("staves") or 1), 1)
        if len(lines) % together:
            together = 1
        said: list[tuple[int, float, float]] = []       # (system, left, right)
        left, right = _margins(lines)
        for k, (top, space, _left, _right) in enumerate(lines):
            for x0, x1 in barnum.thick_bars(gray, SimpleNamespace(
                    lines=[top + i * space for i in range(5)], space=space)):
                if x1 - x0 < rest_cells.LONG * space or x0 < left - space or x1 > right + space:
                    continue
                if any(s == k // together and min(b, x1) - max(a, x0) > 0.5 * (x1 - x0)
                       for s, a, b in said):
                    continue
                said.append((k // together, x0, x1))
                middle = (x0 + x1) / 2
                index = next((i for i, t, sp, a, b in places.get(span.page) or ()
                              if abs(t - top) <= 2 * sp and a <= middle <= b), None)
                if index is not None and (index in known or index < len(measures)
                                          and _held(measures[index]) is not None):
                    continue
                box = (x0, top + 1.7 * space, x1, top + 2.3 * space)
                out.append({"page": span.page, "line": k + 1, "measure": index,
                            "count": _drawing_says(box, (drawn or {}).get(span.page))})
    return out


def _lines_of_bars(bars: Mapping[tuple[int, int], Sequence[dict]], row: int) -> list[list[int]]:
    """The measure indexes of one staff, a list for each printed line: a bar
    that ends left of the one before it begins another."""
    out: list[list[int]] = []
    last = None
    for index in sorted(i for r, i in bars if r == row):
        ends = max((t["box"][2] for t in bars[(row, index)] if "box" in t), default=None)
        if not out or ends is not None and last is not None and ends <= last:
            out.append([])
        out[-1].append(index)
        last = ends if ends is not None else last
    return out


def _signs(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
           pictures: Mapping, read=count_over,
           one_line: Mapping[int, tuple[Sequence, object]] | None = None,
           drawn: Mapping[int, Sequence[DrawnLine]] | None = None) -> list[dict]:
    """Every bar the file holds as rest whose only signs on the page are rests
    of a bar or longer:
    {"page", "measure", "line" (a thick line, not a whole-bar rest), "count"
    (read over it, None where unread), "held" (the file's count, None for a
    plain bar)}.  One part of one staff, or several parts of one staff each
    (`_together`).

    `drawn` is, for a page whose PDF draws its music, its lines as the
    drawing counts them (`ruled`; see `_drawing_denies`).  A count the drawn
    bars under the sign deny is left out, for them to answer (`drawn_bars`):
    two printed rests of 2 and 3 bars that the first engine ran into one bar
    were read as one rest of 60, and the 55 bars too many kept the drawn bars
    from being lined up at all.  Not reading the picture on a drawn page at
    all lost 11 counts of 27 on engraved percussion, where no printed bar
    number proves the drawing's; taking only a count drawn somewhere on the
    page lost 2 more, rests whose number the drawing does not read."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if len(parts) != len(staves):
        return []
    if len(parts) > 1:
        return _together(tree, spans, readings, pictures, read, one_line, drawn)
    measures = parts[0].findall("measure")
    out = []
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        if not reading or gray is None:
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        page_lines = lines_of(reading)
        bars = witness.tokens_by_bar(reading, 1, printed, witness.staves_on(staves, span))
        for (row, index), tokens in sorted((bars or {}).items(), key=lambda kv: kv[0][1]):
            tokens = no_slash(tokens, reading, gray)
            music = _music(tokens)
            if row != 0 or not music or not all(_is_block(t) for t in music) \
                    or index >= len(measures) or not _only_rest(measures[index]):
                continue
            seen = _read_bar(tokens, reading, gray, page_lines, span, spans, index, read,
                             one_line, drawn)
            if seen is None:
                continue
            out.append({"page": span.page, "measure": index, "line": seen["line"],
                        "count": seen["count"], "held": _held(measures[index])})
    return out


def _together(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
              pictures: Mapping, read, one_line, drawn) -> list[dict]:
    """`found` for a page of several parts, one staff each: a bar is a rest
    of many bars only in every part at once (MusicXML's measures are the
    score's), so it is one where every part's staff on the page holds only
    rest signs and every part's bar is plain rest: also that of a part whose
    staff this page does not print (a player who opens on one staff and
    divides later; 2027-01-01).  Each staff's count is
    read as on a part of its own; one count printed between two staves is
    as near both and read for both (`barnum.nearer_another`).  The bar's
    count is the one every staff read, or two of them where no other read
    another; else it is None, and "counts" says what each staff read.  "held" is
    the file's count where every part holds the same, else the bar is left
    out."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    measures = [part.findall("measure") for part in parts]
    out = []
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        if not reading or gray is None:
            continue
        here = witness.staves_on(staves, span)
        if not here or len({id(part) for part, _n in here}) != len(here):
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        page_lines = lines_of(reading)
        bars = witness.tokens_by_bar(reading, len(here), printed, here)
        by_index: dict[int, dict[int, list[dict]]] = {}
        for (row, index), tokens in (bars or {}).items():
            by_index.setdefault(index, {})[row] = no_slash(tokens, reading, gray)
        for index, rows in sorted(by_index.items()):
            if sorted(rows) != list(range(len(here))) \
                    or any(index >= len(bars_of) or not _only_rest(bars_of[index])
                           for bars_of in measures):
                continue
            musics = [_music(rows[row]) for row in sorted(rows)]
            if not all(music and all(_is_block(t) for t in music) for music in musics):
                continue
            helds = {_held(bars_of[index]) for bars_of in measures}
            if len(helds) != 1:
                continue
            seen = [_read_bar(rows[row], reading, gray, page_lines, span, spans, index, read,
                              one_line, drawn) for row in sorted(rows)]
            if any(one is None for one in seen):
                continue
            # One number printed between two resting staves (one player's
            # two staves, 2026-12-11): read for the staff it is a little
            # nearer, and denied the other.  Where a staff read nothing and
            # a neighbour read a count, it is read again with that
            # neighbour's number allowed; the same count is the shared one.
            for k, one in enumerate(seen):
                if one["count"] is not None:
                    continue
                for j in (k - 1, k + 1):
                    if not 0 <= j < len(seen) or seen[j]["count"] is None \
                            or seen[j]["top"] is None:
                        continue
                    again = _read_bar(rows[sorted(rows)[k]], reading, gray, page_lines, span,
                                      spans, index, read, one_line, drawn, shared=seen[j]["top"])
                    if again is not None and again["count"] == seen[j]["count"]:
                        seen[k] = {**one, "count": again["count"]}
                        break
            counts = [one["count"] for one in seen]
            said = [one for one in counts if one is not None]
            # two staves that read the same speak for one that read nothing (`_agreed_on`)
            count = said[0] if len(set(said)) == 1 and (len(said) == len(counts) or len(said) > 1) else None
            out.append({"page": span.page, "measure": index,
                        "line": all(one["line"] for one in seen), "count": count,
                        "held": helds.pop(), "counts": counts})
    return out


def _make(part: ET.Element, measure: ET.Element, count: int) -> list[ET.Element]:
    """`measure`, one bar of rest, made the first of `count`; the bars added."""
    from . import score_xml

    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        measure.insert(1 if measure.find("print") is not None else 0, attributes)
    for style in list(attributes.findall("measure-style")):
        if not _closes_repeats(style):      # the run of repeats before still ends here
            attributes.remove(style)
    ET.SubElement(ET.SubElement(attributes, "measure-style"), "multiple-rest").text = str(count)
    at = list(part).index(measure)
    fresh = []
    for step in range(count - 1):
        copy = score_xml._copy_bar_rest(measure)
        part.insert(at + 1 + step, copy)
        fresh.append(copy)
    _ends_after(measure, fresh)
    return fresh


def _ends_after(measure: ET.Element, fresh: Sequence[ET.Element]) -> None:
    """The barline the page prints after a rest of many bars is the last
    bar's: left on the first, a double bar cut a rest of 16 into 1 and 15."""
    if not fresh:
        return
    for line in measure.findall("barline"):
        if line.get("location", "right") == "right":
            measure.remove(line)
            fresh[-1].append(line)


def _made_rests(part: ET.Element, measure: ET.Element, counts: Sequence[int | None],
                duration: int, staves: int) -> list[ET.Element]:
    """`measure` made the rests of its cells, one after the other, a bar for
    one whose number was not read; the bars added.  What was read in it as
    notes is the number over the rest, or its line."""
    for child in list(measure):
        if child.tag in ("note", "backup", "forward"):
            measure.remove(child)
    where = next((k for k, child in enumerate(measure)
                  if child.tag == "barline" and child.get("location", "right") == "right"), len(measure))
    for staff in range(1, staves + 1):
        if staff > 1:
            back = ET.Element("backup")
            ET.SubElement(back, "duration").text = str(duration)
            measure.insert(where, back)
            where += 1
        note = ET.Element("note")
        ET.SubElement(note, "rest").set("measure", "yes")
        ET.SubElement(note, "duration").text = str(duration)
        ET.SubElement(note, "voice").text = str(1 + 4 * (staff - 1))
        if staves > 1:
            ET.SubElement(note, "staff").text = str(staff)
        measure.insert(where, note)
        where += 1
    from . import score_xml
    from .reconcile import CUT_OFF

    ends = [line for line in measure.findall("barline") if line.get("location", "right") == "right"]
    for line in ends:
        measure.remove(line)
    fresh: list[ET.Element] = []
    head = measure
    for k, count in enumerate(counts):
        if k:
            head = score_xml._copy_bar_rest(measure)
            part.insert(list(part).index(fresh[-1] if fresh else measure) + 1, head)
            fresh.append(head)
        if (count or 1) > 1:
            fresh += _make(part, head, count)
        if k:
            # The reading has no bar of its own for it: whoever lines the two up steps over it.
            head.set("id", f"{CUT_OFF}cell-{measure.get('number')}-{k}")
    for line in ends:
        (fresh[-1] if fresh else measure).append(line)
    return fresh


def _bar_durations(part: ET.Element) -> list[int]:
    """How long a bar's rest is in each measure, in its own divisions."""
    divisions, beats, unit, out = 1, 4, 4, []
    for measure in part.findall("measure"):
        for attributes in measure.findall("attributes"):
            divisions = int(attributes.findtext("divisions") or divisions)
            time = attributes.find("time")
            if time is not None:
                try:
                    beats = sum(int(b) for b in (time.findtext("beats") or "4").split("+"))
                    unit = int(time.findtext("beat-type") or 4)
                except ValueError:
                    pass
        out.append(max(1, round(divisions * 4 * beats / unit)))
    return out


def _notes_in(measure: ET.Element) -> bool:
    return any(note.find("rest") is None for note in measure.findall("note"))


def _empty(measure: ET.Element) -> bool:
    """Nothing was read in the bar: a gap, and no note, rest or sign."""
    return measure.find("note") is None and not measure.findall("attributes/measure-style") \
        and not measure.findall("direction")


def _with_empties(measures: Sequence[ET.Element], index: int, held: int, count: int) -> int | None:
    """The first bar of a rest of `count` bars the file holds as one of `held`
    beside as many bars nothing was read in as it lacks, made one rest; None,
    nothing changed, where the two do not come out the same.

    A thick line's end strokes count as barlines, and one rest of 8 came out
    as two empty bars and a rest of 6, which the bar numbers had set
    (2027-01-01)."""
    lacks = count - held
    if lacks < 1:
        return None
    before = 0
    while before < lacks and index - before > 0 and _empty(measures[index - before - 1]) \
            and measures[index - before].find("print") is None:
        before += 1
    after = 0
    end = index + held
    while before + after < lacks and end + after < len(measures) and _empty(measures[end + after]) \
            and measures[end + after].find("print") is None:
        after += 1
    if before + after != lacks:
        return None
    first, rest = index - before, measures[index].find("note")
    style = next(s for s in measures[index].findall("attributes/measure-style")
                 if s.find("multiple-rest") is not None)
    if rest is None or any(line.get("location", "right") == "right" or line.find("repeat") is not None
                           for m in measures[first:index] for line in m.findall("barline")):
        return None
    for k in [*range(first, index), *range(end, end + after)]:
        for gap in [c for c in measures[k] if c.tag in ("forward", "backup")]:
            measures[k].remove(gap)
        at = next((n for n, c in enumerate(measures[k]) if c.tag == "barline"
                   and c.get("location", "right") == "right"), len(measures[k]))
        measures[k].insert(at, copy.deepcopy(rest))
    # Whoever lines the file up with the reading finds its bars there still.
    own = [m for m in measures[first:index + 1] + measures[end:end + after]
           if not (m.get("id") or "").startswith(witness.PUT_IN)]
    if len(own) > 1 and not measures[first].get("id") and not measures[index].get("id"):
        measures[first].set("id", f"{witness.READ_AS}{len(own)}-{first}")
    if before:
        measures[index].find("attributes").remove(style)
        attributes = measures[first].find("attributes")
        if attributes is None:
            attributes = ET.Element("attributes")
            measures[first].insert(1 if measures[first].find("print") is not None else 0, attributes)
        attributes.append(style)
    style.find("multiple-rest").text = str(count)
    return first


def asked(fields: dict, count: int | None) -> dict:
    """The doubt of a rest written as `count` bars, open where the number was
    read by one reader only.  `line_numbers` answers it where the numbers
    printed at the lines count the same."""
    if not isinstance(count, ByOne):
        return fields
    return {**fields, "kind": DIFFERS, "resolved": "", "cause": BY_ONE, "suggestions": [],
            "detail": f"the reading has a rest of {int(count)} bars here: {BY_ONE}"}


def _said_of_cells(base: dict, one: dict, now: Sequence[ET.Element]) -> list[dict]:
    """The doubts of a bar written again as the rests its cells are."""
    counts = one["cells"]
    signs, numbers = one["signs"], one["numbers"]
    was = "a bar with notes in it" if one["notes"] else "one bar of rest"
    out, at = [], base["measure"]
    for k, count in enumerate(counts):
        here = {**base, "measure": at, "number": now[at].get("number")}
        if k and one.get("timed") and one["metres"][k]:
            metre = frame._text(one["metres"][k])
            out.append({**here, "kind": frame.PRINTED, "resolved": frame.SET_TIME, "suggestions": [],
                        "detail": f"the original prints a {metre} time signature here, before a rest the first "
                                  "engine ran into the bar before it: written in"})
        if signs[k] and count is None:
            both = f"the old rest signs here count {signs[k]} bars and the number by them "\
                   f"reads {numbers[k]}"
            out.append({**here, "kind": UNREAD, "resolved": "",
                        "suggestions": [f"a rest of {n} bars" for n in (signs[k], numbers[k])],
                        "detail": f"{both}; the reading has one bar of rest, so every bar after "
                                  "this one is numbered too low"})
        elif signs[k]:
            whole = count + (one["before"] if k == 0 else 0)
            out.append({**here, "kind": KIND, "resolved": RESOLVED,
                        "suggestions": [f"{was}, as the first engine wrote it"],
                        "detail": f"a rest of {whole} bars: the original draws it with the old rest "
                                  f"signs, which count {whole}"
                                  + (", as the number by them does" if numbers[k] else
                                     "; no number was read by them")
                                  + (f"; the bar before this one is the first of the {whole}"
                                     if whole != count else "")})
        elif count is None:
            out.append({**here, "kind": UNREAD, "resolved": "",
                        "suggestions": ["set the rest's length to the number the original prints"],
                        "detail": "the original prints a multi-bar rest here (a thick line across "
                                  "the staff) and the number over or under it could not be read; "
                                  "the reading has one bar of rest, so every bar after this one is "
                                  "numbered too low by the rest's length less one"})
        elif count > 1 or len(counts) > 1 or one["notes"]:
            rest = f"a rest of {count} bars" if count > 1 else "a bar of rest"
            out.append(asked({**here, "kind": KIND, "resolved": RESOLVED,
                        "suggestions": [f"{was}, as the first engine wrote it"],
                        "detail": f"{rest}: the original prints "
                                  + (f"a thick line from barline to barline with {count} over or "
                                     "under it" if count > 1 else "a bar's rest and nothing else")
                                  + (f", one of {len(counts)} rests the first engine ran into one bar"
                                     if len(counts) > 1 else f", and the first engine wrote {was}")
                                  + ".  Nothing else checks the number: look at it"}, count))
        at += count or 1
    return out


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               pictures: Mapping, read=count_over,
               one_line: Mapping[int, tuple[Sequence, object]] | None = None,
               drawn: Mapping[int, Sequence[DrawnLine]] | None = None
               ) -> tuple[list[dict], list[tuple[int, int]]]:
    """Write the counts read off the page into `tree`, in place.  Returns the
    doubts (their `measure` an index into the file as it now stands) and, for
    whoever holds other bar indexes, (measure index before, bars added) for
    each rest lengthened, in order."""
    from . import dropped_bars

    places: dict[int, list] = {}
    by_hand: list[tuple[int, int]] = []
    seen = found(tree, spans, readings, pictures, read, one_line, drawn, places, by_hand)
    parts = tree.getroot().findall("part")
    if not parts:
        return [], []
    cells = {one["measure"]: one["cells"] for one in seen if "cells" in one}
    by_index = {one["measure"]: one for one in seen if "cells" in one}
    put = [(one["measure"], sum(c or 1 for c in one["cells"]) - 1 if "cells" in one
            else one["count"] - 1) for one in seen
           if "cells" in one or one["held"] is None and (one["count"] or 0) >= 2]
    staves = witness._staves(tree)
    missed = _not_said(tree, spans, readings, pictures, drawn, places, seen) \
        if read is count_over and len(staves) > 1 else []
    for each in parts:          # every part alike: a score's measures are all its parts'
        measures = each.findall("measure")
        durations = _bar_durations(each) if cells else []
        fresh: list[ET.Element] = []
        for index, added in reversed(put):
            if index in cells:
                made = _made_rests(each, measures[index], cells[index], durations[index],
                                   sum(1 for part, _n in staves if part is each))
                fresh.extend(made)
                one = by_index[index]
                row = [measures[index], *made]
                heads = [row[sum(c or 1 for c in cells[index][:k])] for k in range(len(cells[index]))]
                one["timed"] = _timed(each, one, heads)
            else:
                fresh.extend(_make(each, measures[index], added + 1))
        now = each.findall("measure")
        if fresh:
            ids = {id(m) for m in fresh}
            dropped_bars._renumber(now, {k for k, m in enumerate(now) if id(m) in ids})
    part = parts[0]
    now = part.findall("measure")

    def where(index: int) -> int:
        return index + sum(added for at, added in put if at < index)

    doubts = []
    part_id = part.get("id")
    for one in seen:
        at = where(one["measure"])
        base = {"page": one["page"], "part": part_id, "staff": None, "measure": at,
                "number": now[at].get("number")}
        count, held = one["count"], one["held"]
        if len(parts) > 1:
            base["part"] = None         # the bar of every part
        if "cells" in one:
            doubts += _said_of_cells(base, one, now)
            continue
        if len(parts) > 1 and count is None and held is None \
                and any(c is not None for c in one["counts"]):
            said = ", ".join("nothing" if c is None else str(c) for c in one["counts"])
            doubts.append({**base, "kind": DIFFERS if len({c for c in one["counts"]
                                                           if c is not None}) > 1 else UNREAD,
                           "resolved": "",
                           "suggestions": [f"a rest of {c} bars" for c in
                                           sorted({c for c in one["counts"] if c is not None})],
                           "detail": f"every part rests here, and the counts read with each "
                                     f"part's rest, top to bottom, are {said}; the reading has "
                                     "one bar of rest, so every bar after this one may be "
                                     "numbered too low"})
            continue
        if held is None and (count or 0) >= 2:
            doubts.append(asked({**base, "kind": KIND, "resolved": RESOLVED,
                           "suggestions": ["one bar of rest, as the first engine wrote it"],
                           "detail": f"a rest of {count} bars: the original prints one bar with "
                                     f"{count} over or under it, the first engine wrote one bar of rest, "
                                     f"and the count was read off the original and written in "
                                     f"({count - 1} bars added; the bars after are renumbered).  "
                                     "Nothing else checks the number: look at it"}, count))
        elif held is not None and count is not None and count != held and len(parts) == 1 \
                and (begins := _with_empties(now, at, held, count)) is not None:
            doubts.append({**base, "measure": begins, "number": now[begins].get("number"),
                           "kind": KIND, "resolved": RESOLVED,
                           "suggestions": [],
                           "detail": f"a rest of {count} bars, as the number over or under it on the original "
                                     f"says: the reading had {held} of them, and nothing in the "
                                     f"{count - held} bar(s) beside them"})
        elif held is not None and count is not None and count != held and count >= 1:
            doubts.append({**base, "kind": DIFFERS, "resolved": "",
                           "suggestions": [f"a rest of {count} bars"],
                           "detail": f"the reading has a rest of {held} bars here and the number "
                                     f"over or under it on the original reads {count}; the reading is unchanged"})
        elif held is not None and count == held and isinstance(count, ByOne):
            doubts.append(asked(base, count))       # written before, from the same number
        elif held is None and count is None and one["line"]:
            doubts.append({**base, "kind": UNREAD, "resolved": "",
                           "suggestions": ["set the rest's length to the number the original prints"],
                           "detail": "the original prints a multi-bar rest here (a thick line across "
                                     "the staff) and the number over or under it could not be read; the "
                                     "reading has one bar of rest, so every bar after this one is "
                                     "numbered too low by the rest's length less one"})
    known = {one["measure"] for one in seen if "cells" in one or one["line"]
             or one["count"] is not None or one["held"] is not None}
    by_hand = [(page, index) for page, index in by_hand if index not in known]
    for page, index in by_hand if len(by_hand) >= 2 else ():        # one alone may be anything
        at = where(index)
        doubts.append({"page": page, "part": part_id, "staff": None, "measure": at,
                       "number": now[at].get("number"), "kind": UNREAD, "resolved": "",
                       "cause": BLOCKS_DRAWN, "suggestions": [], "detail": BLOCKS_DRAWN})
    for one in missed:
        at = None if one["measure"] is None else where(one["measure"])
        doubts.append({"page": one["page"], "part": part_id if len(parts) == 1 else None,
                       "staff": None, "measure": at,
                       "number": None if at is None else now[at].get("number"),
                       "kind": UNREAD, "resolved": "",
                       "suggestions": [f"a rest of {one['count']} bars there" if one["count"] else
                                       "a rest of as many bars as the original prints there"],
                       "detail": f"line {one['line']} of this page shows a multi-bar rest (a thick "
                                 "line across the staff)"
                                 + (f", with {one['count']} for it" if one["count"] else "")
                                 + " that could not be written in; the reading holds one bar there or "
                                   "none, and the bars after it are numbered too low"})
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        if not reading or gray is None or read is not count_over or len(staves) > 1:
            continue
        done = [box for one in seen if one["page"] == span.page for box in one.get("boxes", ())]
        for one in thick_lines(reading, gray):
            if any(box[0] <= one["x"] <= box[2] and abs((box[1] + box[3]) / 2 - one["y"])
                   < 2 * one["space"] for box in done):
                continue            # written in by `_by_cells`, or said
            count = one["count"]
            doubts.append({"page": span.page, "part": part_id, "staff": None, "measure": None,
                           "number": None, "kind": UNREAD, "resolved": "",
                           "suggestions": [f"a rest of {count} bars there" if count else
                                           "a rest of as many bars as the original prints there"],
                           "detail": f"line {one['line']} of this page shows a multi-bar rest "
                                     "(a thick line across the staff) that the first engine "
                                     "has no sign for"
                                     + (f", with {count} over it" if count else "")
                                     + "; the reading holds one bar there or none, and the bars "
                                     "after it are numbered too low"})
    return doubts, put
