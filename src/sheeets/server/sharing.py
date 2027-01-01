"""Some of the instruments on one staff, as a piece of its own: what there is
to choose from as the app is told it, and the doubts such a piece has.

`sheeets.share` makes the music.  The doubts go along as in any split
(`split`), and every one about music stays, at a bar that is a rest now too: a
note of this player may be what the reading missed there.  What changes:

* the other readings have the others' notes as well, so they are made into this
  part in the same way, bar by bar where a doubt asks (`readings`).  Where the
  two then have the same, they differed in somebody else's notes: settled;
* at a bar something was taken out of (`others`), nothing is offered that
  could not be made so (`alone`);
* a doubt about notes or words that are not in this part is not in it either;
* a row nobody decided stays in the part, with one doubt at all its bars
  (`UNDECIDED`), and what could not be known in the making is asked (`LEFT_OUT`).
"""

from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence
from xml.etree import ElementTree as ET

from .. import decisions, edits, instrument_doubts, many_bars, missing_bars, noteheads, review, share, texts
from .. import notes as notes_mod
from ..transcribe import _describe
from ..two_engines import FIRST, SECOND
from . import offers

# An open doubt's offer, the reading it is taken from, and how that reading's bar is told in the doubt.
_FROM = {"second-engine-bar": (offers.SECOND_READING, f"the reading at {SECOND}"), "second-reading-bar": (offers.OWN_SECOND_READING, f"{FIRST}'s second reading")}
SAME = "the two readings have the same for the instruments in this piece: they differ in the others' notes"
LEFT_OUT = "left-out"
UNDECIDED = "not-decided"
NAMES = 3               # so many are named in the title; of more the first two and how many


def name_of(row: share.Row) -> str:
    one = row.instrument or row.perhaps
    said = share.named(one) if one else row.where
    return said[:1].upper() + said[1:]


def called(rows: Iterable[share.Row]) -> str:
    """"Snare drum, Triangle": what the player has of it."""
    names = list(dict.fromkeys(name_of(row) for row in rows))
    return ", ".join(names) if len(names) <= NAMES else f"{', '.join(names[:2])} and {len(names) - 2} more"


def runs(bars: Sequence[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for bar in bars:
        if out and out[-1][1] == bar - 1:
            out[-1][1] = bar
        else:
            out.append([bar, bar])
    return out


def _named_notes(part: ET.Element, doubt: Mapping) -> Iterable[tuple[list, ET.Element]]:
    """Of the noteheads a doubt names, those whose notes are still there, each with its note."""
    measures, divisions = part.findall("measure"), noteheads._divisions(part)
    for at, pitch, onset in doubt.get("heads") or ():
        found = (note for when, note in noteheads._staff_notes(measures[at], doubt.get("staff") or 1, divisions[at])
                 if "".join(noteheads._line(note) or ()) == pitch and abs(float(when) - float(onset)) < 0.01) if 0 <= at < len(measures) else ()
        if (note := next(iter(found), None)) is not None:
            yield [at, pitch, onset], note


def said(rows: Iterable[share.Row], part: ET.Element, doubts: Iterable[Mapping] = ()) -> list[dict]:
    """The rows for the app; `bars` are places in the part as it is split, `from` and `to` the numbers printed there.

    `odd`: of how many of a place's notes an open doubt says that the original prints another head.  A hi-hat read with
    ordinary heads stands among the toms (a real kit part: 406 notes of them)."""
    measures, odd = part.findall("measure"), Counter()
    for doubt in doubts:
        if doubt.get("kind") == noteheads.UNSURE and not doubt.get("resolved"):
            for (at, _pitch, _onset), note in _named_notes(part, doubt):
                odd[at, doubt.get("staff") or 1, edits._position(note), share._head(note)] += 1
    number = lambda k: measures[k].get("number") or str(k + 1)      # noqa: E731
    return [{"key": row.key, "name": name_of(row), "sure": row.instrument is not None, "known": bool(row.instrument or row.perhaps),
             "where": row.where, "under": row.under, "staff": row.staff, "place": row.place, "head": row.head, "lines": row.lines, "kit": row.kit,
             "bars": runs(row.bars), "from": number(row.bars[0]), "to": number(row.bars[-1]), "notes": row.notes, "odd": 0 if row.place is None else sum(odd[at, row.staff, row.place + 30, row.head] for at in row.bars),
             "missed": [{"bar": number(one["measure"]), "text": one["text"]} for one in row.missed]} for row in rows]


@dataclass
class Other:
    """Another reading, made into the same part: this part itself but for `taken`, the bars that are as it reads them."""
    data: bytes
    taken: set[int] = field(default_factory=set)
    bars: dict[int, dict[int, notes_mod.Bar]] = field(default_factory=dict)     # {staff: {bar: as it has it}}


def _action(doubt: Mapping) -> str | None:
    """Which of `_FROM` an open doubt at one bar would be shown with."""
    if doubt.get("resolved") or doubt.get("measure") is None:
        return None
    got = offers.offered(doubt) or ("second-reading-bar" if offers.other_reading(doubt) else None)
    return got if got in _FROM else None


def _by_staff(tree: ET.ElementTree, part_id: str) -> dict[int, dict[int, notes_mod.Bar]]:
    return {s.number: {bar.source: bar for bar in s.bars} for s in notes_mod.staves(tree) if s.part == part_id}


def readings(tree: ET.ElementTree, part_id: str, leave: Iterable[str], own: dict, files: Mapping[str, bytes]) -> dict[str, Other]:
    """The other readings of the part `tree` (`files`), without the same rows.  One that does not line up with it is not among them."""
    out, leave = {}, set(leave)
    for name, data in files.items():
        bars = sorted({d["measure"] for d in own.get("doubts") or [] if (action := _action(d)) and _FROM[action][0] == name})
        if not bars:
            continue
        other, alt, taken = ET.ElementTree(ET.fromstring(data)), ET.ElementTree(copy.deepcopy(tree.getroot())), set()
        paired = decisions.pairing(tree, other)
        for bar in bars if paired else ():
            try:
                decisions.move_bar(alt, other, part_id, bar, decisions.index_of(alt, other, part_id, bar, paired))
                taken.add(bar)
            except decisions.Refused:
                pass
        if not taken:
            continue
        try:
            # (a row whose every note the other reading has elsewhere is not there to be left out)
            done = share.only(alt, part_id, leave & {row.key for row in share.rows(alt, part_id)})
        except share.Refused:
            continue
        out[name] = Other(ET.tostring(done.tree.getroot(), encoding="UTF-8", xml_declaration=True), taken, _by_staff(done.tree, part_id))
    return out


def _read_otherwise(doubt: dict, name: str, mine: notes_mod.Bar, theirs: notes_mod.Bar) -> None:
    """What the doubt says the two readings have, as they have it for this part; and whether it is a note this one rests at."""
    want, got = (Counter(e.key() for e in bar.notes) for bar in (mine, theirs))
    if any(not any(own.onset < e.onset + e.duration and e.onset < own.onset + own.duration for own in mine.notes) for e in theirs.notes):
        doubt["at_rest"] = True
    if want == got and doubt["kind"] in ("engines-differ", "second-reading-differs"):
        doubt.update(resolved=SAME, suggestions=[])
        return
    if doubt["kind"] not in ("engines-differ", "second-reading-differs"):
        return
    here, there = _describe([e for e in mine.notes if (want - got)[e.key()] > 0]), _describe([e for e in theirs.notes if (got - want)[e.key()] > 0])
    doubt["detail"] = (f"read twice and the two differ: main reading has {here} where the reading at {SECOND} has {there}" if doubt["kind"] == "engines-differ" else
                       f"{FIRST} read this bar twice, the second time with its other detector, and the two differ: this file has {here} where its second reading has {there}")
    doubt["suggestions"] = [f"{name}: {_describe(theirs.notes)}"]


def doubts(own: dict, made: share.Made, part_id: str, undecided: Sequence[share.Row], other: Mapping[str, Other] | None = None) -> tuple[dict, dict[int, int]]:
    """The sidecar `own` for the part as `made`, and where each of its doubts was in its list.  `other`: the other readings, as `readings` made them."""
    other, mine = other or {}, _by_staff(made.tree, part_id) if other else {}
    part = share._part(made.tree, part_id)
    measures = part.findall("measure")
    touched, emptied = set(made.touched), set(made.emptied)
    out, came = [], {}
    for at, doubt in enumerate(own.get("doubts") or []):
        one, bars = dict(doubt), many_bars.of(doubt)
        if one.get("heads"):
            one["heads"] = [head for head, _note in _named_notes(part, one)]
            left = {h[0] for h in one["heads"]}
            if not left:
                continue
            many_bars.moved(one, lambda bar: bar if bar in left else None)
            one.update({"repeats": doubt["repeats"]} if doubt.get("repeats") else {})     # (bars with none of these heads of their own)
            one["number"] = measures[one["measure"]].get("number")
        elif bars and one.get("resolved") and set(bars) <= emptied:
            continue                        # what was done to notes that are not here
        elif one.get("kind") == instrument_doubts.KIND and one.get("text") and one.get("written") is not False and bars and bars[0] < len(measures) \
                and not any(texts.spelled(node) == one["text"] for node in texts.of_bar(measures[bars[0]])):
            continue                        # the words went with the instrument
        if not one.get("heads"):
            name, said_as = _FROM.get(_action(doubt) or "", (None, ""))
            theirs, changed = other.get(name), set(bars) & touched or one.get("kind") == missing_bars.KIND
            staff = one.get("staff") or 1
            if changed:
                one["others"] = True
            if theirs and one["measure"] in theirs.taken and one["measure"] in theirs.bars.get(staff, {}):
                if changed:
                    _read_otherwise(one, said_as, mine[staff][one["measure"]], theirs.bars[staff][one["measure"]])
            elif changed or theirs:
                one["alone"], one["suggestions"] = True, []
        came[at] = len(out)
        out.append(one)

    def page(bar: int):
        return next((s.get("page") for s in own.get("pages") or [] if isinstance(s.get("first_measure"), int) and isinstance(s.get("measures"), int)
                     and s["first_measure"] <= bar < s["first_measure"] + s["measures"]), None)

    def at_bars(bars: list[int]) -> dict:
        return {"page": page(bars[0]), "part": part_id, "staff": None, "measure": bars[0], "number": measures[bars[0]].get("number"),
                "suggestions": [], "resolved": "", **({"bars": bars} if len(bars) > 1 else {})}
    for row in undecided:
        taken_for = f"; they are played as {share.named(row.perhaps)}" if row.perhaps and not row.instrument else ""
        what = f"on the {row.where}" if row.where and row.place is not None else f"of {share.named(row.instrument)}" if row.instrument else "with pitches"
        out.append({"kind": UNDECIDED, "detail": f"{row.notes} note(s) {what} are in this part, and it was not decided whether they are this player's{taken_for}",
                    **at_bars(list(row.bars))})
    for one in made.said:
        out.append({"kind": LEFT_OUT, "detail": one["detail"], **at_bars([one["measure"]])})
    report = {**own, "doubts": out}
    if isinstance(own.get("review_order"), list):
        report["review_order"] = review.order(out)
    return report, came
