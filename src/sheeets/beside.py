"""The other readings of a file of several printed parts, one file each as the
reading itself is.

A reader leaves two readings beside the file it writes: the second engine's and
the first engine's own second one.  The server keeps them, and a person who
takes "the second reading" of a bar gets the bar of one of them that lines up
(`decisions.pairing`).  `several_parts` reads each printed part on its own, and
each part's two lay where the last part's had lain: what was kept of a file of
four parts was the fourth's, no bar of it lined up, and every such answer was
refused (2027-01-01).

`laid` puts one part's other reading bar for bar beside the part as it is in
the file, and `joined` sets those under one another.  A bar the other reading
lacks is a measure with nothing in it, which `decisions.other_bar` does not
offer.

A card printed twice on a sheet is in the reading once, and its other print is
a free second reading of the same bars (`copy_doubts`): taken from paper of its
own, so its specks and breaks are others.  Nothing is taken from it; where the
two differ the bar is a doubt with the other as its suggestion.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Sequence

from . import decisions, notes as notes_mod
from .recognize.movements import _common_divisions, _rescale
from .transcribe import Doubt, _describe

SECOND = Path("second") / "score.musicxml"
AGAIN = Path("again") / "as-compared.musicxml"
LEFT = (SECOND, AGAIN)            # where `two_engines` leaves them in its work folder

DIFFERS = "second-reading-differs"
_OF_A_PLACE = ("divisions", "key", "time", "staves", "clef", "transpose", "staff-details")


def taken(holder: Path) -> dict[Path, ET.ElementTree]:
    """The other readings a reader left in `holder`, out of the next one's way."""
    found = {}
    for name in LEFT:
        try:
            found[name] = ET.parse(holder / name)
            (holder / name).unlink()
        except (OSError, ET.ParseError):
            pass
    return found


def _measures(tree: ET.ElementTree) -> list[list[ET.Element]]:
    return [part.findall("measure") for part in tree.getroot().findall("part")]


def _stated(measure: ET.Element) -> list[ET.Element]:
    return [node for attributes in measure.findall("attributes") for node in attributes
            if node.tag in _OF_A_PLACE]


def _empty(like: ET.Element, state: Sequence[ET.Element]) -> ET.Element:
    made = ET.Element("measure", number=like.get("number", "0"))
    if state:
        attributes = ET.SubElement(made, "attributes")
        attributes.extend(copy.deepcopy(list(state)))
    return made


def nothing(tree: ET.ElementTree) -> list[ET.Element]:
    """The file's parts with no bar of them read."""
    out = []
    for part in tree.getroot().findall("part"):
        made = ET.Element("part", id=part.get("id", ""))
        for k, measure in enumerate(part.findall("measure")):
            made.append(_empty(measure, _stated(measure) if k == 0 else ()))
        out.append(made)
    return out


def laid(tree: ET.ElementTree, other: ET.ElementTree | None) -> list[ET.Element] | None:
    """`other`'s parts with as many bars as the file's, each where the file has
    the bar it lines up with; None where its staves are not the file's."""
    if other is None:
        return None
    ours = tree.getroot().findall("part")
    theirs = other.getroot().findall("part")
    paired = decisions.pairing(tree, other)
    if paired is None or len(ours) != len(theirs):
        return None
    mine, others, pairs = paired
    if [s.number for s in mine] != [s.number for s in others]:
        return None
    to = {mine[0].bars[i].source: others[0].bars[j].source for i, j in pairs
          if i is not None and j is not None and i < len(mine[0].bars) and j < len(others[0].bars)}
    out = []
    for part, source in zip(ours, theirs):
        bars = source.findall("measure")
        made = ET.Element("part", id=part.get("id", ""))
        seen = 0                         # bars of the other whose signatures have been said
        for at, like in enumerate(part.findall("measure")):
            index = to.get(at)
            if index is None or not seen <= index < len(bars):
                made.append(_empty(like, ()))
                continue
            # What a bar left out changed is still in force after it.
            state: dict[tuple, ET.Element] = {}
            for left in bars[seen:index]:
                for node in _stated(left):
                    state[(node.tag, node.get("number"))] = node
            seen = index + 1
            bar = copy.deepcopy(bars[index])
            bar.set("number", like.get("number", "0"))
            if state:
                attributes = ET.Element("attributes")
                attributes.extend(copy.deepcopy(node) for node in sorted(
                    state.values(), key=lambda node: _OF_A_PLACE.index(node.tag)))
                bar.insert(0, attributes)
            made.append(bar)
        out.append(made)
    return out


def joined(each: Sequence[Sequence[ET.Element]], tree: ET.ElementTree,
           leads: Sequence[int] = ()) -> ET.ElementTree:
    """The parts of every printed part under one another, under the ids and in
    the length the file has them; `leads`, how many of the file's bars stand
    before each printed part's first."""
    root = ET.Element("score-partwise", version="4.0")
    listing = tree.getroot().find("part-list")
    root.append(copy.deepcopy(listing) if listing is not None else ET.Element("part-list"))
    ours = tree.getroot().findall("part")
    before = [lead for parts, lead in zip(each, leads or [0] * len(each)) for _ in parts]
    for part, mine, lead in zip([p for parts in each for p in parts], ours, before):
        part.set("id", mine.get("id", ""))
        for at, like in enumerate(mine.findall("measure")[:lead]):
            part.insert(at, _empty(like, _stated(like) if at == 0 else ()))
        for like in mine.findall("measure")[len(part.findall("measure")):]:
            part.append(_empty(like, ()))
        root.append(part)
    return ET.ElementTree(root)


# ------------------------------------------------------ the same card, printed twice


def _rolled(measure: ET.Element, staff: int) -> int:
    return sum(1 for note in measure.findall("note")
               if (note.findtext("staff") or "1") == str(staff)
               and any(note.find(f"notations/ornaments/{tag}") is not None
                       for tag in ("tremolo", "trill-mark")))


def copy_doubts(tree: ET.ElementTree, twin: ET.ElementTree, spans, doubts: Sequence[Doubt],
                beside: list[ET.Element] | None) -> tuple[list[Doubt], list[ET.Element] | None]:
    """A doubt on each bar the other print of the same music was read
    otherwise in, and no open doubt is on already; and `beside` (the first
    engine's second reading, laid) with the other print's bar in those places,
    so that it is the bar a person takes.

    Notes of one chord in another order are the same notes.  A roll one print
    has and the other lacks is said too: it is in no other comparison."""
    other = laid(tree, twin)
    if other is None:
        return [], beside
    lone = ET.ElementTree(_root(other))
    said = {(d.part, d.measure) for d in doubts if d.measure is not None and not d.resolved}
    ours, theirs = tree.getroot().findall("part"), other
    place = {part.get("id"): k for k, part in enumerate(ours)}
    found, takes = [], set()
    for mine, there in zip(notes_mod.staves(tree), notes_mod.staves(lone)):
        at = place[mine.part]
        for bar, twin_bar in zip(mine.bars, there.bars):
            if (mine.part, bar.source) in said or not twin_bar.events:
                continue
            want, got = (Counter(e.key() for e in b.notes) for b in (bar, twin_bar))
            if want != got:
                detail = f"this file has {_describe(_lone(bar, want - got))} where its second " \
                    f"reading has {_describe(_lone(twin_bar, got - want))}"
            else:
                rolls, twins = (_rolled(part.findall("measure")[bar.source], mine.number)
                                for part in (ours[at], theirs[at]))
                if rolls == twins:
                    continue
                detail = f"the notes are the same, with {rolls} of them rolled in this file " \
                    f"and {twins} in the second reading"
            found.append(Doubt(
                DIFFERS, "the same music is printed twice on this sheet and the two were not read "
                "the same: " + detail,
                page=next((s.page for s in spans if s.first_measure <= bar.source
                           < s.first_measure + s.measures), None),
                part=mine.part, staff=mine.number, measure=bar.source,
                number=ours[at].findall("measure")[bar.source].get("number"),
                suggestions=[f"the other print: {_describe(twin_bar.notes)}"]))
            takes.add((at, bar.source))
    if not takes:
        return found, beside
    if beside is None or len(beside) != len(theirs):
        return found, theirs
    target = _common_divisions([_root(beside), _root(theirs)])
    for part in [*beside, *theirs]:
        _rescale(part, target)
    for at, index in takes:
        old = beside[at].findall("measure")[index]
        fresh = copy.deepcopy(theirs[at].findall("measure")[index])
        # its own signatures stay: what comes after it is still read under them
        for node in fresh.findall("attributes"):
            fresh.remove(node)
        for k, node in enumerate(copy.deepcopy(old.findall("attributes"))):
            fresh.insert(k, node)
        beside[at].insert(list(beside[at]).index(old), fresh)
        beside[at].remove(old)
    return found, beside


def _root(parts: Sequence[ET.Element]) -> ET.Element:
    root = ET.Element("score-partwise", version="4.0")
    root.extend(parts)
    return root


def _lone(bar: notes_mod.Bar, keys: Counter) -> list[notes_mod.Event]:
    return [e for e in bar.notes if keys[e.key()] > 0]
