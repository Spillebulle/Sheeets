"""One doubt for one cause, however many bars it is in.

A part whose snare line is printed with an odd notehead had a doubt on every
bar (149 of 153), and a bass drum part whose second reading took another clef
49 of 55: the doubts that matter drowned (2027-01-01, from a musician who
went through them).  Where the cause is the same and the answer to it is the
same for every bar, there is one doubt, which names its bars.

`together` is the last step of a reading: until then each bar keeps its own
doubt, so that the steps that put a bar in, take one out or settle one need
not know of this.  The doubt is at its first bar; `bars` are all of them (the
measures' indices in their part, ascending) and the last sentence of `detail`
says them as printed, "Bars: 3, 7, 12-15.".  Of a doubt about noteheads
`heads` are the notes ([measure, pitch, onset in quarters]) and `shape` is the
notehead to write, None where the ink was not told.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable, Sequence
from xml.etree import ElementTree as ET

HEADS = "notehead-differs"
# Doubts about the notes and rests a bar holds: a bar that repeats it holds the same.
HOLDS = (HEADS, "second-reading-differs", "engines-differ", "bar-length", "rhythm-as-printed", "nothing-read",
         "head-not-read", "drawing-differs", "detections-differ", "roll-not-written")
ASKED = "this bar stands under a sign that repeats a bar which is asked about: the answer there is the answer here"
LEAST = 4                       # bars of one cause that are one doubt
# Doubts that say the same thing word for word on many bars, and mean one thing.
SAME = {
    "bar-length": ("these bars all {detail}: where so many do, it is most often the time signature that was read wrong, or a "
                   "change of it that was missed"),
    "voice-rests-alone": "in each of these bars {detail}",
    "key-change-late": "{detail}",
}

# A staff with nothing read on it for bars on end: no time signature's fault.
NOTHING = ("nothing was read in these bars, no note and no rest (they {detail}): the original may print nothing on this "
           "staff there")


def bars_said(numbers: Sequence[str]) -> str:
    """"Bars: 3, 7, 12-15." of printed numbers."""
    runs: list[list[str]] = []
    for number in numbers:
        last = runs[-1][-1] if runs else ""
        if number.isdigit() and last.isdigit() and int(number) == int(last) + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    said = [f"{run[0]}-{run[-1]}" if len(run) > 2 else ", ".join(run) for run in runs]
    return f"Bars: {', '.join(said)}."


def _numbers(tree: ET.ElementTree) -> dict[str, list[str]]:
    return {part.get("id", ""): [m.get("number") or str(k + 1) for k, m in enumerate(part.findall("measure"))]
            for part in tree.getroot().findall("part")}


def _one(same: Sequence, numbers: dict[str, list[str]], detail: str, **fields):
    """The doubt the doubts `same` are together."""
    same = sorted(same, key=lambda d: d.measure)
    first = same[0]
    bars = sorted({d.measure for d in same})
    here = numbers.get(first.part or "", [])
    offers = same[0].suggestions if all(d.suggestions == first.suggestions for d in same) else []
    sure = [d.confidence for d in same if d.confidence is not None]
    made = {"suggestions": list(offers), "confidence": min(sure) if sure else None, **fields}
    return replace(first, staff=first.staff or 1, bars=bars, cause=None, seen=None,
                   detail=f"{detail.rstrip('.')}.  {bars_said([here[k] for k in bars if k < len(here)])}", **made)


def _groups(doubts: Iterable, key) -> dict:
    out: dict = {}
    for doubt in doubts:
        # (a bar the original's drawing speaks against is a question of its own)
        if doubt.resolved or doubt.measure is None or not doubt.part or doubt.drawing_differs:
            continue
        what = key(doubt)
        if what is not None:
            out.setdefault((doubt.part, doubt.staff or 1, *what), []).append(doubt)
    return {what: same for what, same in out.items() if len({d.measure for d in same}) >= LEAST}


def _of_heads(doubts: list, numbers: dict[str, list[str]]) -> list:
    """The notehead doubts: one for each line and shape that is odd on many
    bars; a bar that has another besides keeps a doubt of its own for that."""
    from . import noteheads

    each: dict[tuple, dict[int, list]] = {}
    for doubt in doubts:
        if doubt.kind != HEADS or doubt.resolved or doubt.measure is None or not doubt.part:
            continue
        for shape, pitch, onset in doubt.seen or []:
            each.setdefault((doubt.part, doubt.staff or 1, shape, pitch), {}).setdefault(doubt.measure, []).append((doubt, onset))
    many = {what: bars for what, bars in each.items() if len(bars) >= LEAST}
    if not many:
        return doubts
    out = []
    for doubt in doubts:
        if doubt.kind != HEADS or doubt.resolved or not doubt.seen:
            out.append(doubt)
            continue
        left = [one for one in doubt.seen if (doubt.part, doubt.staff or 1, one[0], one[1]) not in many]
        if len(left) == len(doubt.seen):
            out.append(doubt)
        elif left:
            detail, offers = noteheads.unsure_said(left)
            out.append(replace(doubt, seen=left, detail=detail, suggestions=offers))
    for (_part, _staff, shape, pitch), bars in many.items():
        heads = sorted([measure, pitch, float(onset)] for measure, found in bars.items() for _doubt, onset in found)
        count = len(heads)
        printed = noteheads.named(shape)
        detail = (f"the original prints {printed} for {count} notes on {pitch[0]}{pitch[1:]} in {len(bars)} bars, and the reading "
                  f"has another head there; the reading was not changed")
        known = None if shape == noteheads.OTHER else shape
        out.append(_one([doubt for found in bars.values() for doubt, _onset in found], numbers, detail,
                        suggestions=[f"{known} for all of them"] if known else [], heads=heads, shape=known))
    return out


def together(tree: ET.ElementTree, doubts: list) -> list:
    """`doubts` with those of one cause on many bars made one."""
    numbers = _numbers(tree)
    out = _of_heads(doubts, numbers)
    groups = _groups(out, lambda d: ("cause", d.kind, d.cause) if d.cause else None)
    groups.update(_groups(out, lambda d: ("same", d.kind, d.detail) if d.kind in SAME and not d.cause else None))
    gone = {id(doubt) for same in groups.values() for doubt in same}
    out = [doubt for doubt in out if id(doubt) not in gone]
    for (_part, _staff, how, kind, said), same in groups.items():
        out.append(_one(same, numbers, said if how == "cause" else
                        (NOTHING if said.startswith("adds up to 0 ") else SAME[kind]).format(
            detail=said.replace("adds up to", "add up to", 1))))
    return [doubt if doubt.cause is None and doubt.seen is None else replace(doubt, cause=None, seen=None) for doubt in out]


def with_repeats(tree: ET.ElementTree, doubts: list) -> list:
    """Each open doubt about what a bar holds told which bars repeat that bar
    under a sign (`Doubt.repeats`, and said), and the same question asked at
    such a bar settled by it.  After `together`.

    A bar under a sign is played, and drawn, as the bar it repeats.  A
    wrong one was copied with its fault and not with its question: 3 of the 14
    such bars among 96 taken by lot from those nothing was asked about were
    wrong, each the copy of a wrong bar, against 1 in 80 of the others
    (2027-01-01).  On the owner's pieces 459 such bars repeat one that is asked
    about, and 174 more were asked about as well."""
    from .sounding import copied

    numbers = _numbers(tree)
    of: dict[str, dict[int, list[int]]] = {}
    source: dict[tuple[str, int], int] = {}
    for part in tree.getroot().findall("part"):
        for bar, first in copied(part.findall("measure")).items():
            of.setdefault(part.get("id", ""), {}).setdefault(first, []).append(bar)
            source[(part.get("id", ""), bar)] = first
    if not source:
        return doubts
    asked = {(d.part, d.staff or 1, d.kind, bar) for d in doubts
             if d.kind in HOLDS and not d.resolved and d.measure is not None for bar in d.bars or [d.measure]}
    out = []
    for doubt in doubts:
        if doubt.kind not in HOLDS or doubt.resolved or doubt.measure is None or not doubt.part:
            out.append(doubt)
            continue
        first = source.get((doubt.part, doubt.measure))
        if first is not None and not doubt.bars and (doubt.part, doubt.staff or 1, doubt.kind, first) in asked:
            out.append(replace(doubt, resolved=ASKED, suggestions=[]))
            continue
        mine = set(doubt.bars or [doubt.measure])
        bars = sorted({bar for one in mine for bar in of.get(doubt.part, {}).get(one, ())} - mine)
        if not bars:
            out.append(doubt)
            continue
        here = numbers.get(doubt.part, [])
        said = bars_said([here[k] for k in bars if k < len(here)]).replace("Bars: ", "bars " if len(bars) > 1 else "bar ")
        out.append(replace(doubt, repeats=bars, detail=f"{doubt.detail.rstrip('.')}.  Repeated under a sign, and right "
                                                       f"when this is: {said}"))
    return out


def headings(doubts: list) -> list:
    """`doubts` with one question for the same line at the head of several
    parts: the first stays and says how many parts more print it.  On the
    owner's pieces 52 open ones were such copies, 22 of them one arranger's
    name in a book of parts (2027-01-01)."""
    same: dict[str, list] = {}
    for doubt in doubts:
        if doubt.kind == "front-matter" and not doubt.resolved and doubt.measure is None:
            same.setdefault(doubt.detail, []).append(doubt)
    more = {id(found[0]): len(found) - 1 for found in same.values() if len(found) > 1}
    gone = {id(doubt) for found in same.values() for doubt in found[1:]}
    return [replace(doubt, detail=f"{doubt.detail.rstrip('.')}.  The same stands at the head of {more[id(doubt)]} "
                                  f"more {'part' if more[id(doubt)] == 1 else 'parts'}.")
            if id(doubt) in more else doubt for doubt in doubts if id(doubt) not in gone]
