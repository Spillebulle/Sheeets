"""Bars the page prints that Copisteria's file does not hold.

A bar that is missing is the quietest loss there is: every bar left in the
file can add up, and when the second engine cannot read the page nothing is
compared and nothing is said.  Found on an engraved snare part on 2026-11-11
(`NOTES.md`, "Missing bars"): Copisteria's detector saw sixteen barlines on
the page, no clef and three measure boxes, and it wrote one bar.

Its own detections are the witness, counted two ways (`page_counts`):

* **Level with each clef** -- `engines.systems_from_detections`, the count
  that marks the file's systems.  Exact where the clefs were seen, and it
  never came out above a file that was right, so one bar short is a doubt.
* **Every barline, line by line** (`line_count`) -- for the page whose clefs
  the detector missed, which is the page where the loss happens.  It counts a
  repeat or a double bar it should not, one or two over on right pages, so it
  speaks only from three bars short.

The file is not changed: bars nobody wrote are not invented.  Pure functions,
except `missing_bar_doubts`, which reads each page's detections from its
folder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence
from xml.etree import ElementTree as ET

KIND = "missing-bars"

# Barline boxes the detector was less sure of than this are not counted line
# by line, nor any box that is not at least twice as tall as it is wide (a
# flat sliver along a staff line is not a barline).
LINE_CONF = 0.5
# Two barlines this close (px) on one line are one barline seen twice, or the
# two halves of a double bar.
SAME = 30
# How many bars short each count has to be before it is believed.
CLEF_SHORT = 1
LINE_SHORT = 3


def _barlines(dets: Sequence[dict]) -> list[dict]:
    out = []
    for d in dets:
        box = d.get("xyxy", ())
        if not str(d.get("cls", "")).startswith("barLine") or len(box) != 4:
            continue
        x0, y0, x1, y1 = box
        if float(d.get("conf", 0)) >= LINE_CONF and (y1 - y0) >= 2 * (x1 - x0):
            out.append(d)
    return out


def upright(dets: Sequence[dict]) -> list[dict]:
    """The detections without what is called a single barline and is no upright:
    the leaning stroke of a repeat sign drawn by hand, as wide as half its
    height.  On one page 28 of them were counted, and the reading, right on ten
    of its fifteen lines, was said to lack 29 bars (2027-01-02)."""
    def leans(d: dict) -> bool:
        box = d.get("xyxy", ())
        return str(d.get("cls", "")) == "barLine_single" and len(box) == 4 \
            and box[3] - box[1] < 2 * (box[2] - box[0])

    return [d for d in dets if not leans(d)]


def line_count(dets: Sequence[dict], staves: int = 1) -> int:
    """Bars on the page from every barline, line by line, whether or not a
    clef was seen.  Barlines that overlap in height are one line; on a line,
    barlines within `SAME` px are one.  On a system of several staves each
    staff's line opens with the barline joining them, which closes no bar."""
    rows: list[list] = []
    for d in sorted(_barlines(dets), key=lambda d: (d["xyxy"][1] + d["xyxy"][3]) / 2):
        y0, y1 = d["xyxy"][1], d["xyxy"][3]
        for row in rows:
            if not (y1 < row[0] or y0 > row[1]):
                row[0], row[1] = min(row[0], y0), max(row[1], y1)
                row[2].append(d)
                break
        else:
            rows.append([y0, y1, [d]])
    total = 0
    for _top, _bottom, found in rows:
        end = None
        for x0, x1 in sorted((d["xyxy"][0], d["xyxy"][2]) for d in found):
            if end is None or x0 - end > SAME:
                total += 1
            end = x1 if end is None else max(end, x1)
    if staves > 1:
        return round((total - len(rows)) / staves)
    return total


# What copisteria's front end counts as music in a bar (`front._segment`):
# these families at this confidence.  A first or last stretch of a line with
# none of it is no bar to it -- meant for staff lines running into a margin --
# and it drops such stretches one after another until one holds music.
MUSIC = ("note", "rest", "mRest", "multiRest", "mRpt", "multiRpt")
MUSIC_CONF = 0.4
REPEATS = ("mRpt", "multiRpt")


def edge_drops(dets: Sequence[dict]) -> list[tuple[int, int, int]] | None:
    """Per line of a one-staff part: (bars counted level with its clef, bars
    copisteria will drop from its start, bars it will drop from its end).

    Measured on the 27 pages where this check fired (2026-11-11): on the 21
    it can predict (one staff, a clef seen, no line printed empty) it gave
    copisteria's lines exactly.  The bars lost held a whole-bar rest its
    detector missed or saw below 0.4, a multi-bar rest seen faintly, a
    bar-repeat sign, or nothing at all.  Copisteria keeps a line's last bar
    whatever is in it."""
    found = _edges(dets)
    return None if found is None else [drop[:3] for drop in found]


def _edges(dets: Sequence[dict]) -> list[tuple] | None:
    """`edge_drops`, and per line what copisteria's detector saw in the bars
    it drops below the confidence it counts ("multiRest 0.26")."""
    from .recognize.engines import bar_spans_from_detections

    spans = bar_spans_from_detections(list(dets))
    if spans is None:
        return None
    family = [d for d in dets if str(d.get("cls", "")).split("_", 1)[0] in MUSIC]
    music = [d for d in family if float(d.get("conf", 0)) >= MUSIC_CONF]
    out = []
    boxes = [d for d in dets if d.get("cls") == "measure" and float(d.get("conf", 0)) >= 0.5]
    for clef, bars in spans:
        # Copisteria takes music up to four staff spaces above and below the
        # staff.  The staff is where its measure boxes level with the clef
        # are (a treble clef stands well beyond it: two clef heights, the
        # clef count's band, reached the next line's notes on xylophone-02).
        top, bottom = clef["xyxy"][1], clef["xyxy"][3]
        level = sorted((d["xyxy"][1], d["xyxy"][3]) for d in boxes
                       if not (d["xyxy"][3] < top or d["xyxy"][1] > bottom))
        if level:
            top, bottom = level[len(level) // 2]
        height = bottom - top
        here = [(d["xyxy"][0] + d["xyxy"][2]) / 2 for d in music
                if top - height <= (d["xyxy"][1] + d["xyxy"][3]) / 2 <= bottom + height]
        held = [any(x0 <= x <= x1 for x in here) for x0, x1 in bars]
        last = len(held)
        while last > 1 and not held[last - 1]:
            last -= 1
        first = 0
        while first < last - 1 and not held[first]:
            first += 1
        def faint(dropped):
            found = sorted((d for d in family if float(d.get("conf", 0)) < MUSIC_CONF
                            and top - height <= (d["xyxy"][1] + d["xyxy"][3]) / 2 <= bottom + height
                            and any(x0 <= (d["xyxy"][0] + d["xyxy"][2]) / 2 <= x1
                                    for x0, x1 in dropped)),
                           key=lambda d: -float(d.get("conf", 0)))
            return [f"{d['cls']} {float(d['conf']):.2f}" for d in found]

        # The fourth is the line's (as the doubt has said it since 2026-11-11);
        # the last two say which edge each faint box was at.
        out.append((len(bars), first, len(bars) - last, faint(bars[:first] + bars[last:]),
                    faint(bars[:first]), faint(bars[last:])))
    return out


def signs_seen(dets: Sequence[dict]) -> int:
    """Bar-repeat signs copisteria's detector saw on the page at the
    confidence its front end counts."""
    return sum(1 for d in dets if str(d.get("cls", "")).split("_", 1)[0] in REPEATS
               and float(d.get("conf", 0)) >= MUSIC_CONF)


def page_counts(dets: Sequence[dict], staves: int = 1) -> tuple[int | None, int]:
    """(bars counted level with each clef, or None where no clef was seen;
    bars counted line by line)."""
    from .recognize.engines import systems_from_detections

    try:
        systems = systems_from_detections(list(dets), staves)
    except (KeyError, TypeError, ValueError, IndexError):
        systems = None
    return (sum(systems) if systems else None), line_count(dets, staves)


def _staves(tree: ET.ElementTree) -> int:
    total = 0
    for part in tree.getroot().findall("part"):
        most = 1
        for node in part.iter("staves"):
            try:
                most = max(most, int((node.text or "").strip()))
            except ValueError:
                pass
        total += most
    return total or 1


def file_lines(part: ET.Element, first: int, measures: int) -> list[list[int]]:
    """The page's bars in the file, line by line: the measure index of each
    printed bar, split where a system break was written."""
    from . import witness

    lines: list[list[int]] = []
    every = part.findall("measure")
    for index in witness.printed_bars(part, first, measures):
        printing = every[index].find("print")
        broken = printing is not None and printing.get("new-system") == "yes"
        if not lines or (broken and lines[-1]):
            lines.append([])
        lines[-1].append(index)
    return lines


def name_lines(part: ET.Element, lines: list[list[int]], shown: Sequence[int]
               ) -> tuple[list[str], int | None]:
    """The file's lines that hold fewer bars than the page's, or two of the
    page's lines with no break between them, where the two line up
    (`engines.line_up`); and the measure to look at first.  Nothing where
    they do not line up."""
    from .recognize.engines import line_up

    if len(lines) < 2:
        return [], None
    groups = line_up([len(line) for line in lines], list(shown))
    if groups is None:
        return [], None
    every = part.findall("measure")

    def bars(line):
        first, last = every[line[0]].get("number", ""), every[line[-1]].get("number", "")
        return f"bars {first}-{last}" if first != last else f"bar {first}"

    said, at = [], None
    for line, (start, stop) in zip(lines, groups):
        page = sum(shown[start:stop])
        if stop - start > 1:
            said.append(f"lines {start + 1}-{stop} of the original ({bars(line)}) are one system "
                        f"in the reading, holding {len(line)} bars where the original shows {page}: "
                        "no break could be placed between them")
        elif len(line) < page:
            said.append(f"line {start + 1} ({bars(line)}) holds {len(line)} and the original "
                        f"shows {page} there")
        else:
            continue
        at = line[0] if at is None else at
    return said, at


def missing_bar_doubts(tree: ET.ElementTree, spans: Sequence, pages: str | Path) -> list[dict]:
    """A doubt for each page whose file holds clearly fewer bars than
    Copisteria's own detections show on it.  `pages` is the folder of
    `pageNNN*.dets_*.json`; a page without one is not checked."""
    from . import witness
    from .recognize.engines import page_file

    parts = tree.getroot().findall("part")
    if not parts:
        return []
    staves = _staves(tree)
    out = []
    for span in spans:
        found = page_file(Path(pages), span.page, ".dets_*.json")
        if found is None:
            continue
        try:
            dets = json.loads(found.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(dets, list):
            continue
        dets = upright([d for d in dets if isinstance(d, dict)])
        written = len(witness.printed_bars(parts[0], span.first_measure, span.measures))
        by_clef, by_line = page_counts(dets, staves)
        if by_clef is not None and by_clef - written >= CLEF_SHORT:
            shown, how = by_clef, "counting the barlines level with each clef"
        elif by_line - written >= LINE_SHORT:
            shown, how = by_line, ("counting every barline line by line"
                                   + (", with no clef seen" if by_clef is None else ""))
        else:
            continue
        short = shown - written
        # Where the file's systems line up with the page's lines, say which
        # line is short, so the bar is looked for in one line, not one page.
        named, at, fixes = [], None, []
        if by_clef is not None and staves == 1 and len(parts) == 1:
            from .recognize.engines import systems_from_detections
            have = file_lines(parts[0], span.first_measure, span.measures)
            # First: the bars copisteria drops at a line's edge, where its
            # lines are exactly the page's less those.
            named, fixes, at = name_dropped(parts[0], have, _edges(dets) or [],
                                            signs_seen(dets))
            lines = systems_from_detections(dets, staves)
            if lines and not named:
                named, at = name_lines(parts[0], have, lines)
        out.append({
            "kind": KIND,
            "detail": (f"copisteria's file holds {written} bar{'s' if written != 1 else ''} "
                       f"from page {span.page}, and its own detections show {shown} on the "
                       f"original ({how}): about {short} bar{'s' if short != 1 else ''} of this "
                       "page may be missing from the reading"
                       + ("; " + "; ".join(named) if named else "")),
            "page": span.page, "part": None, "staff": None, "measure": at,
            "number": parts[0].findall("measure")[at].get("number") if at is not None else None,
            "suggestions": fixes + [f"check page {span.page} against the original for bars that "
                                    "are not in the reading"]})
    return out


def name_dropped(part: ET.Element, lines: list[list[int]], drops: Sequence[tuple],
                 signs: int = 0) -> tuple[list[str], list[str], int | None]:
    """The bars copisteria dropped at the edge of a line (`edge_drops`),
    each run named by the bar it follows or precedes, with the bars of rest
    to put back as a candidate fix; and the measure to look at first.

    Only where the file's lines are the page's lines less the dropped bars,
    one for one -- or, on a page the file holds as one line, where those
    lines add up to exactly its bars (kit-02 page 2: copisteria's reading
    refused its breaks, and the prediction is its eight lines).  Otherwise
    nothing, and the line-by-line naming speaks."""
    edges = [(drop[4], drop[5]) if len(drop) > 5 else (None, None) for drop in drops]
    drops = [(*drop[:3], drop[3] if len(drop) > 3 else []) for drop in drops]
    if not drops or not any(lead or trail for _bars, lead, trail, _faint in drops):
        return [], [], None
    expected = [bars - lead - trail for bars, lead, trail, _faint in drops]
    if any(count < 1 for count in expected):
        return [], [], None
    flat = [index for line in lines for index in line]
    if [len(line) for line in lines] != expected:
        if len(lines) != 1 or sum(expected) != len(flat):
            return [], [], None
        lines, start = [], 0
        for count in expected:
            lines.append(flat[start:start + count])
            start += count
    every = part.findall("measure")

    def number(index):
        return every[index].get("number", str(index + 1))

    def bars(count):
        return f"{count} bar{'s' if count != 1 else ''}"

    said, fixes, at = [], [], None
    for row, (line, (_bars, lead, trail, faint)) in enumerate(zip(lines, drops), start=1):
        for count, index, where, own in ((lead, line[0], "before", edges[row - 1][0]),
                                         (trail, line[-1], "after", edges[row - 1][1])):
            if not count:
                continue
            own = faint if own is None else own
            edge = "start" if where == "before" else "end"
            seen = (f" (its detector saw {', '.join(faint)} there, below the {MUSIC_CONF} "
                    "it counts)" if faint else "")
            said.append(f"{bars(count)} {where} bar {number(index)} (the {edge} of line {row}), "
                        f"where copisteria saw no note or rest{seen}; it drops such bars at "
                        "the edge of a line")
            # A suggestion, never an edit: a missed whole-bar rest, a
            # multi-bar rest, a bar-repeat sign and an empty bar all look
            # alike from here (all four were found on 2026-11-11).
            # Unless a sign was seen there, faintly: its detector reported no
            # repeat sign at any confidence on 314 engraved pages that print
            # none (2026-11-12).  And on a page where it saw signs elsewhere
            # the sign is named first; it is still one of four.
            again = flat.index(index) - (1 if where == "before" else 0)
            if count == 1 and again >= 0 and                     any(seen.split("_", 1)[0].split(" ")[0] in REPEATS for seen in own):
                fixes.append(f"put back the 1 bar the original prints {where} bar "
                             f"{number(index)}: a bar-repeat sign, which copisteria's detector "
                             f"saw faintly ({', '.join(s for s in own if s.split(' ')[0] in REPEATS)})"
                             f": bar {number(flat[again])} again")
            elif signs:
                fixes.append(f"put back the {bars(count)} the original prints {where} bar "
                             f"{number(index)}: a bar-repeat sign (copisteria saw {signs} on "
                             "this page; it would be the bar before again), a whole-bar rest, "
                             "a multi-bar rest (with the count the original prints) or an empty "
                             "bar that copisteria's detector missed")
            else:
                fixes.append(f"put back the {bars(count)} the original prints {where} bar "
                             f"{number(index)}: a whole-bar rest, a multi-bar rest (with the "
                             "count the original prints), a bar-repeat sign or an empty bar that "
                             "copisteria's detector missed")
            at = index if at is None else at
    return said, fixes, at
