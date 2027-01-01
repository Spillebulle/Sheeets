"""Bars in Copisteria's file that the page does not print.

An extra bar is worse than a wrong one: every printed bar number, multi-bar
rest count and rehearsal letter after it lands one bar out.  Counted against
answer keys on 2026-11-11 (`NOTES.md`, "Extra bars"), they have two causes
that leave a mark something here can see, and both are listed as doubts --
merging bars is an edit, so nothing in the file is changed.

* **One printed bar cut in pieces.**  Copisteria's measure detector put two or
  three measure boxes over one printed bar, with no barline between them (none
  of 20 such boundaries whose tokens could be placed had a barline token).  Its
  writer keeps each note's onset *within the printed bar*, so the first piece
  is the bar's opening music and then a hidden rest, and each later piece
  starts with a `<forward>` as far into the bar as its music really is; a
  piece with nothing in it is a bar of `<forward>` alone.  When the pieces'
  music follows on -- each starts no earlier than the one before it ended --
  they are one bar (`split_bars`).
* **A line cut by the edge of the image.**  A crop that catches part of the
  next system gives a line of measure boxes half the height of the others,
  touching the image's edge, and Copisteria writes its bars into the file as
  more bars or another staff (`cut_lines`).

Pure functions over a tree and detections, except `cut_line_doubts`, which
reads a page's detections and image size from its folder.
"""

from __future__ import annotations

import json
import re
import statistics
from fractions import Fraction
from pathlib import Path
from typing import Sequence
from xml.etree import ElementTree as ET

SPLIT = "split-bar"
CUT = "cut-off-line"

# A line of measure boxes this much shorter than the tallest line is not a
# whole staff.  Boxes the detector was less sure of than this are not counted.
SHORT = 0.7
MEASURE_CONF = 0.1
# How near the image's edge (px) a box has to come to be cut by it.
EDGE = 3


def _int(text: str | None, default: int = 0) -> int:
    try:
        return int((text or "").strip())
    except ValueError:
        return default


def _printed(tree: ET.ElementTree) -> list[tuple[Fraction | None, Fraction | None, bool]]:
    """Per measure index, over every staff of every part: where the first
    printed note or rest starts, where the last printed one ends (None, None
    when nothing is printed), and whether the bar holds a whole-bar rest.
    Hidden rests (`print-object="no"`), grace notes and `<forward>` print
    nothing."""
    out: list[list] = []
    for part in tree.getroot().findall("part"):
        divisions = 1
        for index, measure in enumerate(part.findall("measure")):
            while len(out) <= index:
                out.append([None, None, False])
            held = out[index]
            cursor = last = Fraction(0)
            for element in measure:
                if element.tag == "attributes":
                    value = _int(element.findtext("divisions"))
                    if value > 0:
                        divisions = value
                elif element.tag == "note":
                    length = Fraction(_int(element.findtext("duration")), divisions)
                    grace = element.find("grace") is not None
                    chord = element.find("chord") is not None
                    onset = last if chord else cursor
                    rest = element.find("rest")
                    if rest is not None and rest.get("measure") == "yes":
                        held[2] = True
                    elif not grace and element.get("print-object") != "no":
                        held[0] = onset if held[0] is None else min(held[0], onset)
                        end = onset + length
                        held[1] = end if held[1] is None else max(held[1], end)
                    if not chord and not grace:
                        last, cursor = cursor, cursor + length
                elif element.tag == "backup":
                    cursor = max(Fraction(0), cursor - Fraction(
                        _int(element.findtext("duration")), divisions))
                elif element.tag == "forward":
                    cursor += Fraction(_int(element.findtext("duration")), divisions)
    return [tuple(x) for x in out]


def split_bars(tree: ET.ElementTree, spans: Sequence | None = None) -> list[tuple[int, int]]:
    """(first, last) measure index of each run of bars that are pieces of one
    printed bar: a bar with printed music, then bars that are empty or start
    late -- no earlier than the music before them in the run ended -- ending
    on one with printed music.  A whole-bar rest ends a run.  With `spans`
    (the pages), a run does not cross from one page to the next.

    Measured against answer keys on 44 engraved percussion pieces and 100 real
    piano systems (2026-11-11): on a simulated photocopy it fires on 31 runs,
    29 holding a bar the key has not (17/17 and 12/14 by halves of the pieces),
    finding 53 of the 89 extra bars; it fires on none of 1,904 clean bars, 423
    piano bars or 211 bars of real quartet pages.
    """
    bars = _printed(tree)
    breaks = {span.first_measure for span in spans or ()}
    out = []
    start = 0
    while start < len(bars):
        first, end, whole = bars[start]
        if first is None or whole:
            start += 1
            continue
        last = start
        at = start
        while at + 1 < len(bars) and at + 1 not in breaks:
            nxt_first, nxt_end, nxt_whole = bars[at + 1]
            if nxt_whole:
                break
            if nxt_first is None:
                at += 1
                continue
            if nxt_first > 0 and nxt_first >= end:
                at += 1
                last = at
                end = max(end, nxt_end)
                continue
            break
        if last > start:
            out.append((start, last))
            start = last
        else:
            start += 1
    return out


def _page_of(spans: Sequence, measure: int) -> int | None:
    for span in spans:
        if span.first_measure <= measure < span.first_measure + span.measures:
            return span.page
    return None


def split_doubts(tree: ET.ElementTree, spans: Sequence) -> list[dict]:
    """Each run of `split_bars` as the fields of a doubt, its suggestion the
    merge.  The file is not changed."""
    parts = tree.getroot().findall("part")
    measures = parts[0].findall("measure") if parts else []
    out = []
    for first, last in split_bars(tree, spans):
        a = measures[first].get("number") or str(first + 1)
        b = measures[last].get("number") or str(last + 1)
        count = last - first + 1
        out.append({
            "kind": SPLIT,
            "detail": (f"bars {a} to {b} look like one printed bar cut in {count} pieces: "
                       "each piece's music starts where the one before it stopped, and "
                       "copisteria saw no barline between them"),
            "page": _page_of(spans, first), "part": None, "staff": None,
            "measure": first, "number": a,
            "suggestions": [f"merge bars {a} to {b} into one bar"]})
    return out


_PIECES = re.compile(r"one printed bar cut in (\d+) pieces")
COUNTED = "taken out: the numbers printed at the lines count the bars without them"


def _whole_piece(bars: Sequence, pieces: Sequence[int], full: Fraction) -> int | None:
    """Of the pieces of one printed bar, the one that holds all of it: it
    fills the bar and has every note of the others at its own time."""
    for k in pieces:
        mine = {(e.onset, e.pitch, e.duration) for e in bars[k].notes}
        if mine and max((e.onset + e.duration for e in bars[k].events), default=Fraction(0)) == full \
                and all((e.onset, e.pitch, e.duration) in mine for j in pieces if j != k for e in bars[j].notes):
            return k
    return None


def as_counted(tree: ET.ElementTree, long: Sequence[tuple[int, int, int]], doubts: Sequence
               ) -> list[tuple[int, int | None]]:
    """The bars the original does not print, where its numbers prove how many
    and the bars themselves say which: (index, the bar that holds all of it or
    None for a bar with nothing in it), in order.

    `long` is (first bar, the bar after the last, how many too many) of each
    run of lines between two printed numbers.  A bar there is one too many
    where nothing was read in it, or where it is a piece of a printed bar cut
    in several (`split_bars`) and one piece holds the whole.  Only where these
    are exactly as many as the numbers say; a bar that may be an unread repeat
    sign is a printed one, and so is one that states a clef, key or time.

    2027-01-01: on a part of one line, 8 bars too many in three places, all
    the numbers after them too high: 2 empty bars and three bars cut in three."""
    from . import empty_bars, notes as notes_mod
    from .rest_counts import _bar_durations

    parts = tree.getroot().findall("part")
    staves = notes_mod.staves(tree)
    if len(parts) != 1 or len(staves) != 1 or not long:
        return []
    measures, bars = parts[0].findall("measure"), {bar.source: bar for bar in staves[0].bars}
    divisions, full = 1, []
    for measure, length in zip(measures, _bar_durations(parts[0])):
        divisions = _int(measure.findtext("attributes/divisions"), divisions)
        full.append(Fraction(length, max(divisions, 1)))
    nothing = set(empty_bars.empty(parts[0]))
    asked = {d.measure for d in doubts if d.kind == "repeat-sign-unread" and not d.resolved}
    out: list[tuple[int, int | None]] = []
    for start, end, many in long:
        gone: dict[int, int | None] = {k: None for k in nothing if start <= k < end}
        for doubt in doubts:
            found = _PIECES.search(doubt.detail or "") if doubt.kind == SPLIT and not doubt.resolved else None
            if found is None or doubt.measure is None or not start <= doubt.measure < end:
                continue
            pieces = range(doubt.measure, doubt.measure + int(found[1]))
            keep = _whole_piece(bars, pieces, full[doubt.measure]) \
                if pieces[-1] < end and all(k in bars for k in pieces) else None
            if keep is None:        # its pieces belong together, and how is not known
                gone = {}
                break
            gone.update({k: keep for k in pieces if k != keep})
        if gone and len(gone) == many and not any(
                k in asked or keep is None and measures[k].find("attributes") is not None
                for k, keep in gone.items()):
            out += sorted(gone.items())
    return sorted(out)


def take_out(tree: ET.ElementTree, gone: Sequence[tuple[int, int | None]]) -> None:
    """Take the bars of `as_counted` out of `tree`.  What is written over one
    of them goes to the bar that holds its notes, or to the bar after it."""
    from .decisions import remove_bar

    for part in tree.getroot().findall("part"):         # a bar of a score is every part's
        measures = part.findall("measure")
        for index, keep in reversed(gone):
            bar = measures[index]
            to = measures[keep] if keep is not None else next(
                (measures[k] for k in range(index + 1, len(measures)) if all(k != g for g, _ in gone)), None)
            if to is not None:
                at = next((k for k, n in enumerate(to) if n.tag not in ("print", "attributes")), len(to))
                moved = bar.findall("direction")
                stated = bar.find("attributes")
                if keep is not None and keep > index and stated is not None and to.find("attributes") is None:
                    moved = [stated, *moved]
                for node in reversed(moved):
                    bar.remove(node)
                    to.insert(at, node)
            remove_bar(tree, part.get("id"), index)


def cut_lines(dets: Sequence[dict], height: float) -> list[str]:
    """"top" and/or "bottom": a first or last line of measure boxes that is
    much shorter than the tallest line and reaches the image's edge."""
    boxes = [d for d in dets or () if d.get("cls") == "measure"
             and float(d.get("conf", 0)) >= MEASURE_CONF and len(d.get("xyxy", ())) == 4]
    rows: list[tuple[float, list[dict]]] = []
    for box in sorted(boxes, key=lambda d: (d["xyxy"][1] + d["xyxy"][3]) / 2):
        middle = (box["xyxy"][1] + box["xyxy"][3]) / 2
        tall = box["xyxy"][3] - box["xyxy"][1]
        if rows and abs(rows[-1][0] - middle) < 0.5 * tall:
            rows[-1][1].append(box)
        else:
            rows.append((middle, [box]))
    if len(rows) < 2:
        return []
    heights = [statistics.median(b["xyxy"][3] - b["xyxy"][1] for b in row) for _, row in rows]
    out = []
    for name, k in (("top", 0), ("bottom", len(rows) - 1)):
        row = rows[k][1]
        edge = (min(b["xyxy"][1] for b in row) <= EDGE if k == 0
                else max(b["xyxy"][3] for b in row) >= height - EDGE)
        if edge and heights[k] < SHORT * max(heights):
            out.append(name)
    return out


def cut_line_doubts(pages: str | Path, spans: Sequence) -> list[dict]:
    """A doubt for each page whose image cuts a line of music at its edge.
    `pages` is the folder of `pageNNN.png` and `pageNNN.dets_*.json`; a page
    without both is not checked."""
    out = []
    for span in spans:
        folder = Path(pages)
        from .recognize.engines import page_file

        found = page_file(folder, span.page, ".dets_*.json")
        # the image the detections were made on: same name before ".dets_"
        image = found.with_name(found.name.split(".dets_")[0] + ".png") if found else None
        if found is None or not image.exists():
            continue
        try:
            dets = json.loads(found.read_text(encoding="utf-8"))
            from PIL import Image
            with Image.open(image) as picture:
                height = picture.size[1]
        except (OSError, ValueError):
            continue
        if not isinstance(dets, list):
            continue
        for where in cut_lines([d for d in dets if isinstance(d, dict)], height):
            out.append({
                "kind": CUT,
                "detail": (f"the {where} line of page {span.page} is cut off by the edge "
                           "of the image, so it is probably part of a neighbouring system; "
                           "bars or a staff read from it are not this page's music"),
                "page": span.page, "part": None, "staff": None, "measure": None,
                "number": None,
                "suggestions": [f"check the {where} line of page {span.page} against the "
                                "original and remove what does not belong"]})
    return out
