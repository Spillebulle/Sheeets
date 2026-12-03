"""One instrument's part out of a score, as a piece of its own.

What is for everybody stands once in a score, over the first instrument:
tempo, rehearsal marks, segno and coda, D.C., a movement's heading.  A part
gets all of it.  Nothing else is changed, so the bars are the score's bars
and markings follow them when the part is made again (`server.viewer.bar_map`).
"""

from __future__ import annotations

import copy
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, front_matter, signs, streams, texts
from .edits import Refused

_HEADINGS = (front_matter.TITLE_ID, front_matter.TEMPO_ID)
_SENT = ("dacapo", "dalsegno", "segno", "coda", "tocoda", "fine")


def _for_all(node: ET.Element) -> bool:
    if node.tag != "direction":
        return False
    sound = node.find("sound")
    return ((node.get("id") or "").startswith(_HEADINGS) or texts.kind_of(node) in ("tempo", texts.REHEARSAL)
            or node.find("direction-type/segno") is not None or node.find("direction-type/coda") is not None
            or sound is not None and any(sound.get(name) for name in _SENT))


def _said(node: ET.Element) -> tuple:
    """What a direction says, to know it again in another part."""
    kinds = tuple(child.tag for kind in node.findall("direction-type") for child in kind)
    return kinds, " ".join("".join(node.itertext()).split())


def _shared(part: ET.Element) -> dict[int, list[tuple[Fraction, ET.Element]]]:
    out: dict[int, list[tuple[Fraction, ET.Element]]] = {}
    for k, (measure, frame) in enumerate(zip(part.findall("measure"), edits.frames(part))):
        bar = streams.read(measure, frame)
        for at, node in [(Fraction(0), e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            if _for_all(node):
                out.setdefault(k, []).append((at, node))
    return out


def listing(tree: ET.ElementTree) -> list[dict]:
    """The instruments of a score: {"part", "name", "notes"}; `notes` says
    whether it plays anything at all."""
    return [{"part": part.get("id"), "name": name_of(tree, part.get("id")),
             "notes": any(n.find("rest") is None for n in part.iter("note"))} for part in edits._parts(tree)]


def name_of(tree: ET.ElementTree, part_id: str | None) -> str:
    name = tree.getroot().findtext(f"part-list//score-part[@id='{part_id}']/part-name")
    return " ".join((name or "").split())


def single(tree: ET.ElementTree, part_id: str) -> ET.ElementTree:
    """The piece with this instrument only.  `tree` is left as it is."""
    parts = edits._parts(tree)
    if not any(p.get("id") == part_id for p in parts):
        raise Refused("The piece has no such instrument.")
    shared: dict[int, list[tuple[Fraction, ET.Element]]] = {}
    for part in parts:
        for k, found in _shared(part).items():
            have = shared.setdefault(k, [])
            said = {_said(n) for _, n in have}
            have += [(at, n) for at, n in found if _said(n) not in said]
    made = ET.ElementTree(copy.deepcopy(tree.getroot()))
    root = made.getroot()
    for part in root.findall("part"):
        if part.get("id") != part_id:
            root.remove(part)
    listed = root.find("part-list")
    if listed is not None:
        for child in list(listed):
            if child.tag != "score-part" or child.get("id") != part_id:
                listed.remove(child)
            else:                       # a short name before every line tells staves apart: here is one
                for node in [*child.findall("part-abbreviation"), *child.findall("part-abbreviation-display")]:
                    child.remove(node)
    part = root.find("part")
    measures = part.findall("measure")
    for measure in measures:                            # the score's lines and pages are not the part's
        for node in measure.findall("print"):
            measure.remove(node)
    mine = {k: {_said(n) for _, n in found} for k, found in _shared(part).items()}
    for k, found in shared.items():
        if k >= len(measures):
            continue
        missing = [(at, n) for at, n in found if _said(n) not in mine.get(k, set())]
        # put in from the last to the first, each before what is there already
        for at, node in reversed(missing):
            fresh = copy.deepcopy(node)
            for staff in fresh.findall("staff"):
                fresh.remove(staff)
            signs._hang(part, k, min(at, streams.read(measures[k], edits.frames(part)[k]).length), 1, fresh)
    name = name_of(tree, part_id)
    if name:
        front_matter.set_field(made, "part", name)
    front_matter.renumber(made)
    return made
