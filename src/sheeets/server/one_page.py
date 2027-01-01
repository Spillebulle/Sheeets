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

from .. import breaks, edits, papers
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


def followed(starts: list[int], old: list[int | None], new: list[int | None]) -> list[int]:
    """The same where several printed parts were edited each for itself, by the
    bars of one of them: each start goes with its own bar, or the next one still
    there.  (Bars that fill a part up come and go at its end, and `moved` looks
    from the end.)"""
    now = {w: k for k, w in enumerate(new) if w is not None}
    return tidy([next((now[w] for w in old[s:] if w in now), s) for s in starts], len(new))


def tidy(starts: list[int], bars: int, lead: int = 0) -> list[int]:
    return [lead, *sorted({s for s in starts if lead < s < bars})]


def unkept(tree: ET.ElementTree, starts: list[int]) -> list[int]:
    """`starts` with none at a bar kept on the line before: such a page
    begins at the first bar after the kept ones.  A start is otherwise put
    right only by drawing the page before it, and the page with the bar is
    drawn first: the bar kept was then drawn on both pages (owner,
    2026-12-11: "the part of the piece that gets added to the previous page
    where the break was, gets duplicated")."""
    part = next(iter(tree.getroot().findall("part")), None)
    if part is None:
        return starts
    measures = part.findall("measure")
    out = []
    for s in starts:
        while 0 < s < len(measures) and breaks.chosen_at(measures[s]) == "keep":
            s += 1
        out.append(s)
    return tidy(out, len(measures), papers.lead(tree))


def page_of(starts: list[int], measure: int) -> int:
    """The page (from 0) a bar is on."""
    return max(bisect_right(starts, measure) - 1, 0)


def window(tree: ET.ElementTree, first: int, end: int, opens: bool = False,
           lines: list[int] = (), until: int | None = None) -> str:
    """Bars `first` to `end` (not included) of every part as a file of their
    own, opening with what is in force there, each bar and note carrying the
    id it has in the whole file (`edits.with_ids`).  `opens`: it begins a
    movement on a page of its own, with the names and the time signature."""
    return ET.tostring(window_tree(tree, first, end, opens, lines, until), encoding="unicode")


def window_tree(tree: ET.ElementTree, first: int, end: int, opens: bool = False,
                lines: list[int] = (), until: int | None = None, before: int = 0) -> ET.Element:
    """`window` before it is written out: what is drawn takes it as it is,
    which spared writing a page out and reading it back on every press.
    `before`: how many bars of the piece stand before this file's first, where
    it is an `excerpt`; the ids are the piece's."""
    root, over, lead = tree.getroot(), papers.before(tree), papers.lead(tree)
    heads = first + before <= lead              # (the piece's first page)
    out = ET.Element(root.tag, {k: v for k, v in root.attrib.items() if k not in papers.ALONE})
    for child in root:
        if child.tag == "part":
            break
        if first == 0 or heads or child.tag in ("defaults", "part-list"):
            out.append(copy.deepcopy(child))
    if not heads and not opens:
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
            measure.set("id", edits.measure_id(p, index + before))
            for n, note in enumerate(measure.findall("note")):
                note.set("id", edits.note_id(p + over, index + before, n))
            if index == first and first:
                _open(measure, in_force(measures, first), opens or heads)
            if lines and (until is None or index <= until):
                # The lines shown are kept, but a line a person chose still
                # begins and a bar kept on the line before begins none.
                how = breaks.chosen_at(measure)
                for printing in measure.findall("print"):
                    if how is None or not (breaks.chosen(printing) or printing.get("new-system") == "no"):
                        measure.remove(printing)
                if index in lines and index != first and how is None:
                    measure.insert(0, ET.Element("print", {"new-system": "yes"}))
            fresh.append(measure)
    return out


def stated(measures: list[ET.Element], first: int) -> dict:
    """What is in force at a bar, to be compared."""
    return {key: ET.tostring(child) for key, child in in_force(measures, first).items()}


def excerpt(tree: ET.ElementTree, first: int, end: int, opens: bool = False) -> ET.ElementTree:
    """Bars `first` to `end` (not included) of every part as a file of their
    own to make an edit in: opening with what is in force there (`opens`: as
    a movement on a page of its own does), and marked as they are in the
    whole file.  What an edit costs in it does not follow
    from how long the piece is."""
    root = tree.getroot()
    out = ET.Element(root.tag, root.attrib)
    for child in root:
        if child.tag == "part":
            break
        if not first or child.tag in ("defaults", "part-list"):
            out.append(copy.deepcopy(child))
    for part in root.findall("part"):
        measures = part.findall("measure")
        fresh = ET.SubElement(out, "part", part.attrib)
        fresh.extend([copy.deepcopy(measure) for measure in measures[first:end]])
        if first and len(fresh):
            _open(fresh[0], in_force(measures, first), opens or first == papers.lead(tree))
    return ET.ElementTree(out)


def same(tree: ET.ElementTree, other: ET.ElementTree, first: int, end: int) -> bool:
    """Whether a page of one file is that page of another: the same bars with
    the same numbers, under the same clef, key and time, and the same head."""
    for part in tree.getroot().findall("part"):     # a bar worked on: no need to write both out
        if any(m.get(edits.EDITED) is not None for m in part.findall("measure")[first:end]):
            return False
    return window(tree, first, end) == window(other, first, end)


def _open(measure: ET.Element, held: dict, show: bool = False) -> None:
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
        if child.tag == "time" and not show:
            child.set("print-object", "no")
        opening.append(child)
    if len(opening):
        at = next((k for k, child in enumerate(measure) if child.tag != "print"), len(measure))
        measure.insert(at, opening)


def draw(tree: ET.ElementTree, starts: list[int], page: int,
         pages: Callable[[ET.ElementTree, bool], list[str]], breaks: list[int] = (),
         lines: list[int] = (), until: int | None = None) -> tuple[str, list[int]]:
    """Page number `page` (from 0) and the starts as they then are.

    `pages` draws a file's first two pages and is told whether it is the
    piece's beginning (`viewer.Print.page`).  `breaks` are the bars that
    begin a page whatever is before them.  `lines` are the bars the lines
    begin with, kept up to the bar `until` (all of them where it is None)."""
    bars = max((len(part.findall("measure")) for part in tree.getroot().findall("part")), default=0)
    lead = papers.lead(tree)
    starts = tidy([*unkept(tree, starts), *breaks], bars, lead)
    page = min(page, len(starts) - 1)
    first = starts[page]
    stop = next((b for b in sorted(breaks) if b > first), bars)
    expected = min(starts[page + 1] if page + 1 < len(starts) else bars, stop)
    more = _MORE
    while True:
        end = min(_whole_rest(tree, expected + more), stop)
        made = pages(ET.ElementTree(window_tree(tree, first, end, first in breaks, lines, until)), first == lead)
        svg, after = made[0] if made else "", made[1] if len(made) > 1 else ""
        if after or end >= stop:
            break
        more *= 4                   # it all went on the one page: there may be room for more
    following = bar_of(after) if after else stop
    if following is None:
        return svg, starts
    return svg, unkept(tree, [*starts[:page + 1], following, *(s for s in starts[page + 1:] if s > following)])


def _whole_rest(tree: ET.ElementTree, end: int) -> int:
    """`end`, or the end of the bars of rest it would cut in two: they are
    drawn as one, with the number of bars that are there."""
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        while 0 < end < len(measures) and all(
                note.find("rest") is not None for k in (end - 1, end)
                for note in measures[k].findall("note")):
            end += 1
    return end


# What is drawn from one bar into another, by its element, and the types that
# begin one.
_DRAWN_ACROSS = frozenset({"slur", "wedge", "octave-shift", "dashes", "bracket", "pedal", "glissando",
                           "slide", "wavy-line"})
_BEGINS = frozenset({"start", "crescendo", "diminuendo", "up", "down"})


def reaching_over(tree: ET.ElementTree, first: int, end: int, heads: bool = False) -> tuple[bool, bool] | None:
    """Whether something is drawn over the barline before bar `first` and over
    the one before bar `end` (a tie, a slur, a hairpin, a line).  None where
    the file, an `excerpt`, does not hold both ends of it: it cannot be drawn
    from these bars alone.  `heads`: nothing before bar `first` is drawn, and
    what reaches over from there is not either."""
    into = out_of = False
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        opened: dict[tuple, int] = {}
        for k, measure in enumerate(measures):
            if k == first and heads:
                opened.clear()
            if k == first:
                into = into or bool(opened)
            if k == end:
                out_of = out_of or bool(opened)
            for node in measure.iter():
                if node.tag not in _DRAWN_ACROSS:
                    continue
                key, kind = (node.tag, node.get("number") or "1"), node.get("type")
                if kind in _BEGINS:
                    opened[key] = k
                elif kind == "stop":
                    if key not in opened and k >= first and not heads:
                        return None
                    opened.pop(key, None)
        if any(k < end for k in opened.values()):
            return None
        for at in (first, end):
            if 0 < at < len(measures) and _tied(measures[at - 1], "start") and _tied(measures[at], "stop"):
                into, out_of = into or at == first, out_of or at == end
    return into, out_of


def _tied(measure: ET.Element, kind: str) -> bool:
    return any(node.get("type") == kind for node in measure.iter("tie"))


_SYSTEM = re.compile(r'<g\b[^>]*\bclass="system"[^>]*>')
_MEASURE_AT = re.compile(r'<g\b[^>]*\bclass="measure"[^>]*>')
_GROUP = re.compile(r"<(/?)g\b[^>]*?(/?)>")


def system_with(svg: str, first: int, end: int) -> str | None:
    """The bars of the drawn line that begins with bar `first`, from its first
    bar's group to the line's end, where it holds every bar up to `end` and
    none after it; else None."""
    systems = [m.start() for m in _SYSTEM.finditer(svg)]
    for at, begin in enumerate(systems):
        begins = _MEASURE_AT.search(svg, begin)
        named = _BAR.search(begins.group()) if begins else None
        if named is None or int(named.group(1)) != first:
            continue
        depth = 1
        for tag in _GROUP.finditer(svg, svg.index(">", begin) + 1):
            depth += -1 if tag.group(1) else 0 if tag.group(2) else 1
            if not depth:
                text = svg[begins.start():tag.start()]
                held = [int(m) for m in _BAR.findall(text)]
                after = bar_of(svg[systems[at + 1]:]) if at + 1 < len(systems) else None
                return text if max(held) < end and (after is None or after == end) else None
    return None
