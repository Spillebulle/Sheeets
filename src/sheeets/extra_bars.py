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
