"""A person's decision about a doubt, applied to the file.

Under "ingest as is" nothing changes the music on the strength of the engines
alone; the doubts list says where to look.  This is the other half: someone
has looked at the bar beside the scan and chosen.  The one choice that changes
the file is taking the second engine's reading of a bar where the two engines
disagreed, and it keeps to the rules `transcribe.combine` keeps:

*   never across a difference of clef, key or metre in force at that bar,
    because a bar read under another key brings the wrong notes under the
    right names;
*   the bar keeps its own number, its line and page breaks, its own clef, key
    and metre statements, and any rehearsal letter, which were read off the
    page and not by the engine;
*   both readings are first restated in one `divisions`, exactly, so no note
    changes length on the way across.

Pure functions over trees, like `reconcile`; the server decides when to call.
"""

from __future__ import annotations

import copy
from xml.etree import ElementTree as ET

from . import notes as notes_mod
from . import staff_text
from .recognize.movements import _common_divisions, _rescale


class Refused(Exception):
    """The decision cannot be applied; the message is a sentence to show."""


def pairing(tree: ET.ElementTree, other: ET.ElementTree) -> tuple | None:
    """How the bars of two readings line up: (the staves of each, the pairs).

    Bars are paired the way the doubts were found (`notes.pair_bars`, every
    staff voting, rests lined up with rests, unpitched notes as the pitches
    on their lines).  It is the same for every bar of the two, and lining up
    a long piece takes a second or two, so a caller that asks about many bars
    of the same two readings works it out once and hands it to `other_bar`.
    None where the readings do not hold the same number of staves.
    """
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if len(mine) != len(theirs) or not mine:
        return None
    return mine, theirs, notes_mod.pair_bars(
        notes_mod.unpitched_as_pitches([s.bars for s in mine]),
        notes_mod.unpitched_as_pitches([s.bars for s in theirs]))


def other_bar(tree: ET.ElementTree, other: ET.ElementTree, part_id: str,
              measure: int, paired: tuple | None = None
              ) -> tuple[int, notes_mod.Bar, notes_mod.Bar] | None:
    """The measure in `other` that lines up with `measure` of `part_id`, so
    that the bar offered is the one the doubt was about.  `paired` is
    `pairing` of the same two readings, where the caller has it already.
    """
    paired = paired or pairing(tree, other)
    if paired is None:
        return None
    mine, theirs, pairs = paired
    staff = next((i for i, s in enumerate(mine) if s.part == part_id), None)
    if staff is None:
        return None
    for i, j in pairs:
        if i is None or j is None:
            continue
        if i < len(mine[staff].bars) and mine[staff].bars[i].source == measure \
                and j < len(theirs[staff].bars):
            if not theirs[staff].bars[j].events:     # not read there (`beside`)
                return None
            return theirs[staff].bars[j].source, mine[staff].bars[i], theirs[staff].bars[j]
    return None


def take_bar(tree: ET.ElementTree, other: ET.ElementTree, part_id: str,
             measure: int, paired: tuple | None = None) -> str:
    """Put `other`'s reading of this bar into `tree`, in place.

    Returns a sentence saying what was done; raises `Refused` with one saying
    why not.  `other` is not changed.  `paired`: see `other_bar`.
    """
    other = copy.deepcopy(other)
    return move_bar(tree, other, part_id, measure, index_of(tree, other, part_id, measure, paired))


def index_of(tree: ET.ElementTree, other: ET.ElementTree, part_id: str, measure: int, paired: tuple | None = None) -> int:
    """Which measure of `other` may be put in place of this one; `Refused` where none may."""
    found = other_bar(tree, other, part_id, measure, paired)
    if found is None:
        raise Refused("The other reading has no bar that lines up with this one.")
    index, here, there = found
    # A reading that states no key or time (Audiveris crashed on the page that
    # set them) has not said a different one: only two stated values can differ.
    if any(a is not None and b is not None and a != b
           for a, b in ((here.clef, there.clef), (here.key, there.key),
                        (here.time, there.time))):
        raise Refused("The other reading has this bar under a different clef, key or "
                      "time signature, so its notes cannot be taken on their own.")
    return index


def move_bar(tree: ET.ElementTree, other: ET.ElementTree, part_id: str,
             measure: int, index: int) -> str:
    """Put measure `index` of `other` in place of `measure` of `tree`.

    The moving itself, for a caller that has already paired the bars and
    checked what they were read under.  Both trees are restated in one
    `divisions`, so `other` must be the caller's own copy.
    """
    target = _common_divisions([tree.getroot(), other.getroot()])
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)
    source = next((p for p in other.getroot().findall("part") if p.get("id") == part_id),
                  None)
    if part is None or source is None:
        raise Refused("The other reading has no such part.")
    for p in tree.getroot().findall("part"):
        _rescale(p, target)
    _rescale(source, target)
    mine = part.findall("measure")
    theirs = source.findall("measure")
    if not (0 <= measure < len(mine) and 0 <= index < len(theirs)):
        raise Refused("The other reading has no bar that lines up with this one.")
    old = mine[measure]
    fresh = copy.deepcopy(theirs[index])
    for tag in ("print", "attributes"):
        for child in fresh.findall(tag):
            fresh.remove(child)
    at = 0
    for tag in ("print", "attributes"):
        for child in old.findall(tag):
            fresh.insert(at, copy.deepcopy(child))
            at += 1
    if fresh.find("direction/direction-type/rehearsal") is None:
        for direction in old.findall("direction"):
            if direction.find("direction-type/rehearsal") is not None:
                fresh.insert(at, copy.deepcopy(direction))
    # The words over the bar were read off the page, not by either engine
    # (`staff_text`): they are the place's and stay when its notes change.
    for direction in old.findall("direction"):
        if (direction.get("id") or "").startswith("text-"):
            if staff_text.is_end(direction):       # of a line that ran over the bar
                fresh.insert(next((k for k, c in enumerate(fresh) if c.tag == "barline" and c.get(
                    "location", "right") == "right"), len(fresh)), copy.deepcopy(direction))
                continue
            fresh.insert(at, copy.deepcopy(direction))
            at += 1
    for name in ("number", "implicit", "width"):
        if old.get(name) is not None:
            fresh.set(name, old.get(name))
        elif name in fresh.attrib:
            del fresh.attrib[name]
    position = list(part).index(old)
    part.remove(old)
    part.insert(position, fresh)
    return f"bar {old.get('number') or measure + 1} now holds the other reading"


def remove_bar(tree: ET.ElementTree, part_id: str, measure: int) -> str:
    """Take a bar out of `tree`, in place: the undoing of a bar put in from
    the second engine (`dropped_bars.put_in`).

    A line or page break the bar carried goes to the bar after it, and the
    numbers after it come down by one where they followed on from its own.
    Returns a sentence saying what was done.  The caller moves its doubts.
    """
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)
    measures = part.findall("measure") if part is not None else []
    if not 0 <= measure < len(measures) or len(measures) < 2:
        raise Refused("There is no such bar to take out.")
    old = measures[measure]
    later = measures[measure + 1:]
    if later and later[0].find("print") is None:
        for at, printing in enumerate(old.findall("print")):
            later[0].insert(at, copy.deepcopy(printing))

    def number(node: ET.Element) -> int | None:
        try:
            return int((node.get("number") or "").strip())
        except ValueError:
            return None

    last = None if old.get("implicit") == "yes" and number(old) == 0 else number(old)
    for node in later:
        value = number(node)
        if last is None or value is None or value != last + 1:
            break
        node.set("number", str(value - 1))
        last = value
    part.remove(old)
    return f"bar {old.get('number') or measure + 1} was taken out again"



def bar_of(tree: ET.ElementTree, part_id: str | None, measure: int,
           number: str | None) -> ET.Element:
    """The measure a doubt names, by index, and only if it still carries the
    number the doubt was listed with: a decision that put a bar in or took one
    out moves every bar after it, and a doubt kept from before then names
    another bar by its index.  Raises `Refused` otherwise."""
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)
    measures = part.findall("measure") if part is not None else []
    if not 0 <= measure < len(measures):
        raise Refused("The reading has no such bar.")
    if number is not None and measures[measure].get("number") != str(number):
        raise Refused("The bars have moved since this doubt was listed: the bar it names "
                      f"was bar {number} and is bar {measures[measure].get('number')} now.")
    return measures[measure]
