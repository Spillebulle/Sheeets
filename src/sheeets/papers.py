"""A file that holds several parts printed each on its own paper.

The reader puts such parts under one another, as MusicXML has it, and says in
the file which of them are papers of their own (`several_parts`).  They are
drawn, turned and played one after another like the original, not as a score.
A file without that mark, or with one that does not fit it, is a score or a
single part, and everything here answers that there is nothing to do.

A leaf: it knows the file and nothing of who draws it."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET

# What the reader writes, as `several_parts` has them (`tests/test_papers.py`).
IN_FILE = "sheeets-printed-parts"
# A bar that is in a part only to make it as long as the others.
FILLED = "filled-"
# On the root of one printed part's own file (`alone`): how many parts of the
# whole stand before it, and how many bars of it before its own first.
BEFORE, LEAD = "sheeets-before", "sheeets-lead"
ALONE = (BEFORE, LEAD)
# On a filling bar whose id was needed for something else (`viewer.with_bar_ids`).
FILLS = "sheeets-fills"
_STAMP = re.compile(r'<svg data-paper="(\d+)"')


@dataclass(frozen=True)
class Paper:
    """One printed part: which parts of the file (`at` the first's place),
    the bars that are its own, and what the original prints over it."""
    parts: tuple[str, ...]
    at: int
    first: int
    end: int
    title: str = ""
    number: int = 1


def filled(measure: ET.Element) -> bool:
    return (measure.get("id") or "").startswith(FILLED) or measure.get(FILLS) is not None


def stamped(svg: str, k: int) -> str:
    """A page that says which printed part it is of."""
    return svg.replace("<svg ", f'<svg data-paper="{k}" ', 1)


def stamp_of(svg: str) -> int | None:
    found = _STAMP.search(svg, 0, 4000)
    return int(found.group(1)) if found else None


def _said(tree: ET.ElementTree) -> list[dict]:
    for field in tree.getroot().iterfind("identification/miscellaneous/miscellaneous-field"):
        if field.get("name") == IN_FILE:
            try:
                said = json.loads(field.text or "")
            except ValueError:
                return []
            return said if isinstance(said, list) and all(isinstance(one, dict) for one in said) else []
    return []


def groups(tree: ET.ElementTree) -> list[Paper]:
    """The printed parts in the original's order; none where the file is not
    of two or more, each part of it in exactly one, those of one together."""
    said = _said(tree)
    if len(said) < 2:
        return []
    parts = {p.get("id"): p for p in tree.getroot().findall("part")}
    ids, out, named = list(parts), [], []
    for one in said:
        mine = one.get("parts")
        if not isinstance(mine, list) or not mine or any(p not in parts for p in mine):
            return []
        at = ids.index(mine[0])
        if ids[at:at + len(mine)] != mine:
            return []
        named += mine
        bars = parts[mine[0]].findall("measure")
        own = [k for k, bar in enumerate(bars) if not filled(bar)]
        first, end = (own[0], own[-1] + 1) if own else (0, len(bars))
        number = one.get("number")
        out.append(Paper(tuple(mine), at, first, end, str(one.get("title") or "").strip(), number if isinstance(number, int) else 1))
    return out if sorted(named) == sorted(ids) else []


def titled(found: list[Paper]) -> bool:
    """Whether the papers have titles of their own: a book of pieces, not one piece's parts."""
    return len({paper.title for paper in found}) > 1


def alone(tree: ET.ElementTree, paper: Paper, several: bool = False) -> ET.ElementTree:
    """One printed part as a file, its bars the very ones of the whole.  Those
    that fill it up behind its end are left out; those before its beginning
    stay, so that a bar has the same place in both.  `several`: the papers have titles
    of their own, and what else the file's head says is another's."""
    root = tree.getroot()
    out = ET.Element(root.tag, {**root.attrib, BEFORE: str(paper.at), LEAD: str(paper.first)})
    for child in root:
        if child.tag == "part-list":
            listing = ET.SubElement(out, "part-list")
            listing.extend(c for c in child if c.tag == "score-part" and c.get("id") in paper.parts)
        elif child.tag == "part":
            if child.get("id") in paper.parts:
                ET.SubElement(out, "part", child.attrib).extend(child.findall("measure")[:paper.end])
        elif child.tag == "credit":
            kind = (child.findtext("credit-type") or "").strip()
            if kind != "part name" and not several:
                out.append(child)
        elif not (several and child.tag in ("work", "movement-title", "movement-number")):
            out.append(child)
    _headed(out, paper)
    return ET.ElementTree(out)


def _plain(name: str | None, title: str) -> str:
    """A part's name without the title the reader puts before it in a file of several pieces."""
    name = " ".join((name or "").split())
    return name[len(title) + 2:] if title and name.startswith(f"{title}: ") and len(name) > len(title) + 2 else name


def called(tree: ET.ElementTree, paper: Paper) -> str:
    """Its name as the original prints it (a pair of staves has one)."""
    names = [_plain(c.findtext("part-name"), paper.title) for c in tree.getroot().iterfind("part-list/score-part")
             if c.get("id") in paper.parts]
    return ", ".join(dict.fromkeys(name for name in names if name))


def said_of(tree: ET.ElementTree, paper: Paper) -> dict:
    """What is the same of it however it is asked: its parts, name, title and bars."""
    return {"parts": list(paper.parts), "name": called(tree, paper), **({"title": paper.title} if paper.title else {}),
            "first": paper.first, "bars": paper.end - paper.first}


def _headed(out: ET.Element, paper: Paper) -> None:
    """Its own title and name at the head of its first page."""
    names = [_plain(c.findtext("part-name"), paper.title) for c in out.iterfind("part-list/score-part")]
    said = [("title", paper.title, "center")] if paper.title else []
    if said:
        for credit in [c for c in out.findall("credit") if (c.findtext("credit-type") or "").strip() == "title"]:
            out.remove(credit)
    if len(names) == 1 and names[0]:
        said.append(("part name", names[0], "left"))
    at = next((k for k, child in enumerate(out) if child.tag in ("credit", "part-list")), len(out))
    for kind, text, side in reversed(said):
        credit = ET.Element("credit", page="1")
        ET.SubElement(credit, "credit-type").text = kind
        ET.SubElement(credit, "credit-words", justify=side, halign=side, valign="top").text = text
        out.insert(at, credit)


def each(tree: ET.ElementTree) -> list[tuple[Paper, ET.ElementTree]]:
    """Every printed part with its file; nothing for an ordinary file."""
    found = groups(tree)
    return [(paper, alone(tree, paper, titled(found))) for paper in found]


def before(tree: ET.ElementTree) -> int:
    return int(tree.getroot().get(BEFORE, 0))


def lead(tree: ET.ElementTree) -> int:
    """The bar a file begins with: 0, or that of a printed part which the
    original begins later than the others."""
    return int(tree.getroot().get(LEAD, 0))


_ORDER = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef", "staff-details", "transpose")


def by_itself(tree: ET.ElementTree, paper: Paper, several: bool = False) -> ET.ElementTree:
    """One printed part as the file of a piece of its own: no bar before its
    first, no mark that it was ever one of several, its own title and name."""
    made = ET.ElementTree(copy.deepcopy(alone(tree, paper, several).getroot()))
    root = made.getroot()
    for key in (BEFORE, LEAD):
        root.attrib.pop(key, None)
    for held in root.iterfind("identification/miscellaneous"):
        for field in [f for f in held if f.get("name") == IN_FILE]:
            held.remove(field)
    for listed in root.iterfind("part-list/score-part"):
        name = listed.find("part-name")
        if name is not None:
            name.text = _plain(name.text, paper.title)
        if len(paper.parts) == 1:           # a short name before every line tells staves apart: here is one
            for node in [*listed.findall("part-abbreviation"), *listed.findall("part-abbreviation-display")]:
                listed.remove(node)
    for part in root.findall("part"):
        _begun(part, paper.first)
    return made


def _begun(part: ET.Element, first: int) -> None:
    """Without the bars before its first; what they stated and it does not, it states now."""
    bars, stated = part.findall("measure"), {}
    if not 0 < first < len(bars):
        return
    for bar in bars[:first]:
        for node in (n for a in bar.findall("attributes") for n in a):
            stated[node.tag, node.get("number")] = node
        part.remove(bar)
    own = bars[first].find("attributes")
    have = {(n.tag, n.get("number")) for n in own} if own is not None else set()
    missing = [node for key, node in stated.items() if key not in have and key[0] in _ORDER]
    if missing:
        if own is None:
            own = ET.Element("attributes")
            bars[first].insert(0, own)
        own[:] = sorted([*own, *missing], key=lambda n: _ORDER.index(n.tag) if n.tag in _ORDER else len(_ORDER))
