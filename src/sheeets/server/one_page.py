"""One page of a score, drawn without drawing the rest.

Every edit used to draw the whole piece to show one page of it: 1.1 s of a
nine-page part on a fast machine and over four on the server (2026-12-02).
The engraver keeps the line breaks the file has, so a page is the same page
whether the bars before and after it are there or not: what it needs is where
it starts and what is in force there.

`starts` is a list of the bar each page begins with.  It comes from a drawing
of the whole piece and is put right as pages are drawn: what is drawn first
after a page's last bar is where the next page starts, so no bar can fall
between two pages however the pages before were edited.
"""

from __future__ import annotations

import copy
import re
from bisect import bisect_right
from typing import Callable
from xml.etree import ElementTree as ET

from .. import edits
from . import render
from .choices import in_force
from .choices import _ATTRIBUTES, _leading

_BAR = re.compile(r'id="m-\d+-(\d+)"')
# Bars taken along after where the page is thought to end.
_MORE = 12


def bar_of(svg: str) -> int | None:
    """The first bar of the file drawn on a page."""
    found = [int(m) for m in _BAR.findall(svg)]
    return min(found) if found else None


def moved(starts: list[int], old: list[int | None], new: list[int | None]) -> list[int]:
    """`starts` after bars went in or came out, `old` and `new` being where
    each bar was in the version edited (`edits.origins`)."""
    before = 0
    while before < min(len(old), len(new)) and old[before] == new[before]:
        before += 1
    after = 0
    while after < min(len(old), len(new)) - before and old[-1 - after] == new[-1 - after]:
        after += 1
    out = [s if s < before or old == new else s + len(new) - len(old)
           if s >= len(old) - after else before for s in starts]
    return tidy(out, len(new))


def tidy(starts: list[int], bars: int) -> list[int]:
    return [0, *sorted({s for s in starts if 0 < s < bars})]


def page_of(starts: list[int], measure: int) -> int:
    """The page (from 0) a bar is on."""
    return max(bisect_right(starts, measure) - 1, 0)


def window(tree: ET.ElementTree, first: int, end: int) -> str:
    """Bars `first` to `end` (not included) of every part as a file of their
    own, opening with what is in force there, each bar and note carrying the
    id it has in the whole file (`edits.with_ids`)."""
    root = tree.getroot()
    out = ET.Element(root.tag, root.attrib)
    for child in root:
        if child.tag == "part":
            break
        if first == 0 or child.tag in ("defaults", "part-list"):
            out.append(copy.deepcopy(child))
    if first:
        # A line that is not the piece's first has the short name or none.
        for listed in out.iter("score-part"):
            for name, short in (("part-name", "part-abbreviation"),
                                ("part-name-display", "part-abbreviation-display")):
                node, brief = listed.find(name), listed.find(short)
                if node is not None and name == "part-name":
                    node.text = brief.text if brief is not None else ""
                elif node is not None:
                    listed.remove(node)
    for p, part in enumerate(root.findall("part")):
        measures = part.findall("measure")
        fresh = ET.SubElement(out, "part", part.attrib)
        for index in range(first, min(end, len(measures))):
            measure = copy.deepcopy(measures[index])
            measure.attrib.pop(edits.WAS, None)
            measure.attrib.pop(edits.EDITED, None)
            measure.set("id", edits.measure_id(p, index))
            for n, note in enumerate(measure.findall("note")):
                note.set("id", edits.note_id(p, index, n))
            if index == first and first:
                _open(measure, in_force(measures, first))
            fresh.append(measure)
    return ET.tostring(out, encoding="unicode")


def _open(measure: ET.Element, held: dict) -> None:
    """State what is in force at the head of a bar that now comes first.  A
    time signature the bar does not print itself is there for the engraver to
    count by and is not drawn."""
    stated = {(child.tag, child.get("number") or "")
              for attributes in _leading(measure) for child in attributes}
    opening = ET.Element("attributes")
    for key, child in sorted(held.items(), key=lambda kv: (_ATTRIBUTES.index(kv[0][0]), kv[0][1])):
        if key in stated:
            continue
        child = copy.deepcopy(child)
        if child.tag == "time":
            child.set("print-object", "no")
        opening.append(child)
    if len(opening):
        at = next((k for k, child in enumerate(measure) if child.tag != "print"), len(measure))
        measure.insert(at, opening)


def draw(tree: ET.ElementTree, starts: list[int], page: int, options: dict,
         dress: Callable[[ET.ElementTree], ET.ElementTree] = lambda tree: tree
         ) -> tuple[str, list[int]]:
    """Page number `page` (from 0) and the starts as they then are.  `dress`
    is what is done to the head of the first page before it is drawn."""
    bars = max((len(part.findall("measure")) for part in tree.getroot().findall("part")), default=0)
    first = starts[page]
    expected = starts[page + 1] if page + 1 < len(starts) else bars
    more = _MORE
    while True:
        end = min(expected + more, bars)
        music = window(tree, first, end)
        if first == 0:
            music = ET.tostring(dress(ET.ElementTree(ET.fromstring(music))).getroot(),
                                encoding="unicode")
        svg, after = render.draw_first(music,
                                       {**options, **({"header": "none"} if first else {})})
        if after or end >= bars:
            break
        more *= 4                   # it all went on the one page: there may be room for more
    following = bar_of(after) if after else bars
    if following is None:
        return svg, starts
    return svg, tidy([*starts[:page + 1], following, *(s for s in starts[page + 1:] if s > following)],
                     bars)
