"""Bar-repeat signs: what Copisteria saw, what it wrote, and what is said.

The sign that means "play the bar before again" is everywhere in percussion
and drum-kit parts.  Copisteria's detector has a class for it (`mRpt`; and
`multiRpt`), and where its reading keeps the sign in a bar with no note it
writes the last bar that held anything out again, as notes, and nothing in
the file says the page printed a sign.  Audiveris writes such a bar empty.
Measured on 2026-11-12 (`NOTES.md`, "Bar-repeat signs", `tools/repeats.py`).

What follows from that, each measured first:

* `mark` -- a bar Copisteria wrote out from a sign it saw is marked in the
  file as what the page prints (`<measure-repeat>`), the notes left in place.
* `forgive` -- on such a bar, Audiveris's empty bar is not a second reading
  of the notes, so the bar is not listed as one the engines differ on;
  `written_doubts` says once per page which bars they are (`WRITTEN`).
* `fill` -- on a clean engraving Audiveris reads the sign itself.  A bar
  Copisteria left empty where Audiveris read a one-bar sign is written out
  as Copisteria's own bar before, and listed (40 of 40 a printed sign).
* `unread_doubts` -- any other bar the file holds with nothing in it, no
  note and no rest, where a sign may stand: a doubt at the bar with "repeat
  the bar before" as the candidate (`UNREAD`).  The file is not changed.
* `two_bar_doubts`, `inside_doubts` -- the two-bar sign, which Copisteria
  writes as one bar, and a sign kept among a bar's own notes, which on the
  engraved cases is a beat repeat.  Doubts only.

Functions over a tree and Copisteria's `.reading.json` per page; `fill`, `mark`
and `forgive` change what they are given and nothing else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import notes as notes_mod
from . import witness

WRITTEN = "repeat-signs"          # bars written out from a sign the engine saw
UNREAD = "repeat-sign-unread"     # an empty bar where a sign may stand
TWO_BAR = "two-bar-repeat"        # a two-bar sign written as one bar
INSIDE = "repeat-sign-in-notes"   # a sign kept in a bar that holds its own notes
ENGINES_DIFFER = "engines-differ"
CLASSES = ("mRpt", "multiRpt")
FIRST = "copisteria"
# The reading's own judgement that the box is there (`witness.REAL`).
KEPT = witness.REAL


@dataclass(frozen=True)
class Sign:
    cls: str        # "mRpt" or "multiRpt"
    conf: float     # the detector's confidence in the box
    kept: bool      # the reading judged it to be there


def seen(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]
         ) -> dict[tuple[int, int], Sign]:
    """(staff top to bottom from 0, measure index) -> the repeat sign
    Copisteria's detector reported in that bar, the surest where several.

    From its reading of each page, which says which bar every box fell in.  A
    page with no reading, or whose reading does not hold exactly the page's
    bars, gives nothing: a sign is not placed by guessing."""
    staves = witness._staves(tree)
    out: dict[tuple[int, int], Sign] = {}
    if not staves:
        return out
    for span in spans:
        reading = readings.get(span.page)
        if not reading:
            continue
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span))
        if not bars:
            continue
        for where, tokens in bars.items():
            for token in tokens:
                cls = witness._detected(token)
                if cls.split("_", 1)[0] not in CLASSES:
                    continue
                sign = Sign(cls.split("_", 1)[0], witness._confidence(token),
                            witness._real(token) >= KEPT)
                old = out.get(where)
                if old is None or (sign.kept, sign.conf) > (old.kept, old.conf):
                    out[where] = sign
    return out


def _of_staff(measure: ET.Element, number: int) -> list[ET.Element]:
    return [n for n in measure.findall("note")
            if (n.findtext("staff") or "1").strip() == str(number)]


def _shape(found: list[ET.Element]) -> list[tuple]:
    """A bar's notes and rests as what is played: copies differ from their
    original in ties, slurs and marks, which Copisteria leaves off a copy."""
    out = []
    for n in found:
        pitch = n.find("pitch")
        drum = n.find("unpitched")
        out.append((
            n.find("rest") is not None, n.find("chord") is not None,
            n.find("grace") is not None,
            (pitch.findtext("step"), pitch.findtext("alter") or "0", pitch.findtext("octave"))
            if pitch is not None else
            (drum.findtext("display-step"), drum.findtext("display-octave"))
            if drum is not None else None,
            n.findtext("duration"), n.findtext("type"), len(n.findall("dot"))))
    return out


def _page_start(spans: Sequence, index: int) -> int:
    for span in spans:
        if span.first_measure <= index < span.first_measure + span.measures:
            return span.first_measure
    return 0


def before(measures: list[ET.Element], number: int, index: int, start: int = 0
           ) -> int | None:
    """The bar a sign at `index` repeats, as Copisteria takes it: the nearest
    earlier bar of the page that holds anything on this staff."""
    for at in range(index - 1, start - 1, -1):
        if _of_staff(measures[at], number):
            return at
    return None


def written_out(tree: ET.ElementTree, spans: Sequence, signs: Mapping[tuple[int, int], Sign]
                ) -> list[tuple[int, int]]:
    """The bars where the reading kept a one-bar sign and the file holds the
    bar before written out again: (staff from 0, measure index), in order."""
    staves = witness._staves(tree)
    out = []
    for (row, index), sign in sorted(signs.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if not sign.kept or sign.cls != "mRpt" or row >= len(staves):
            continue
        part, number = staves[row]
        measures = part.findall("measure")
        if index >= len(measures):
            continue
        here = _of_staff(measures[index], number)
        source = before(measures, number, index, _page_start(spans, index))
        if here and source is not None and \
                _shape(here) == _shape(_of_staff(measures[source], number)):
            out.append((row, index))
    return out


def shapes(tree: ET.ElementTree, bars: Sequence[tuple[int, int]]) -> dict[tuple[int, int], list]:
    """The notes each of these bars holds now, to tell later whether the bar
    was replaced.  The elements themselves, not what they say: the two-engine
    run restates every duration of the file in common divisions on the way,
    which changes each note and replaces none."""
    staves = witness._staves(tree)
    return {(row, index): _of_staff(staves[row][0].findall("measure")[index], staves[row][1])
            for row, index in bars}


_NOT_COPIED = ("tie", "notations", "lyric", "beam")


def follow(tree: ET.ElementTree, spans: Sequence, bars: Sequence[tuple[int, int]],
           was: Mapping[tuple[int, int], list]) -> tuple[list[tuple[int, int]], list[dict]]:
    """Which of the bars written out from a sign are still the bar before
    again, after other bars of the file have been replaced; and a doubt (as
    the fields of one) for each that is not.

    A sign says "the bar before again".  When that bar is afterwards taken
    from the second engine or from a second reading, the copy Copisteria made
    of the old bar is no longer what the page says.  It is not written out
    afresh -- that never happened on the eighteen engraved runs of
    2026-11-12, so nothing measures it -- but said, with the bar to repeat as
    the candidate.  A sign bar that was itself replaced is left alone and is
    no longer one of them."""
    staves = witness._staves(tree)
    several = {part.get("id") for part, number in staves if number > 1}
    still, stale = [], []
    for row, index in sorted(bars, key=lambda bar: (bar[1], bar[0])):
        part, number = staves[row]
        measures = part.findall("measure")
        here = _of_staff(measures[index], number)
        old = was.get((row, index)) or []
        if len(here) != len(old) or any(a is not b for a, b in zip(here, old)):
            continue
        source = before(measures, number, index, _page_start(spans, index))
        if source is None:
            continue
        if _shape(here) == _shape(_of_staff(measures[source], number)):
            still.append((row, index))
            continue
        page = next((span.page for span in spans
                     if span.first_measure <= index < span.first_measure + span.measures), None)
        stale.append({
            "kind": UNREAD,
            "detail": (f"this bar is printed as a bar-repeat sign and holds bar "
                       f"{measures[source].get('number')} as {FIRST} first read it; that bar "
                       "was replaced afterwards, so the two no longer match and the sign "
                       "means the bar as it now stands"),
            "page": page, "part": part.get("id"),
            "staff": number if part.get("id") in several else None,
            "measure": index, "number": measures[index].get("number"),
            "suggestions": [f"repeat bar {measures[source].get('number')} as it now stands"]})
    return still, stale


def _style(measure: ET.Element) -> ET.Element:
    """The measure's `<attributes>`, made first in the measure if it has none
    (after `<print>`, which MusicXML wants before it)."""
    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        at = 1 if len(measure) and measure[0].tag == "print" else 0
        measure.insert(at, attributes)
    return attributes


def _repeat(measure: ET.Element) -> ET.Element | None:
    return measure.find("attributes/measure-style/measure-repeat")


def mark(tree: ET.ElementTree, bars: Sequence[tuple[int, int]]) -> int:
    """Write `<measure-repeat>` on the bars given (`written_out`), the notes
    left as they are; returns how many measures were marked.

    A run of signs is opened on its first bar and closed on the bar after its
    last: a reader of MusicXML draws every measure as a sign from a "start"
    until it meets a "stop" (measured with Verovio: a start with no stop drew
    the sign in every bar to the end of the piece).  Only a part of one staff
    is marked: the mark belongs to the whole measure of a part, and on two
    staves one hand's sign would hide the other hand's notes."""
    staves = witness._staves(tree)
    marked = 0
    for row, (part, number) in enumerate(staves):
        if sum(1 for p, _n in staves if p is part) != 1:
            continue
        chosen = sorted({index for r, index in bars if r == row})
        measures = part.findall("measure")
        for index in chosen:
            measure = measures[index]
            if _repeat(measure) is not None and _repeat(measure).get("type") == "start":
                continue
            if index - 1 not in chosen:
                style = ET.SubElement(_style(measure), "measure-style")
                node = ET.SubElement(style, "measure-repeat", type="start")
                node.text = "1"
            marked += 1
            if index + 1 not in chosen and index + 1 < len(measures):
                style = ET.SubElement(_style(measures[index + 1]), "measure-style")
                ET.SubElement(style, "measure-repeat", type="stop")
    return marked


def mark_longer(tree: ET.ElementTree, longer: Sequence[tuple[int, int, int]]) -> None:
    """Write `<measure-repeat>` with its count over the bars of each sign that
    repeats several, (staff from 0, first bar's index, how many), beside the
    signs already marked: a run that ends where another begins is closed
    before it is opened (`signs._sign_bars`)."""
    from . import signs

    staves = witness._staves(tree)
    for row in sorted({row for row, _first, _count in longer}):
        measures = staves[row][0].findall("measure")
        under, known = signs._signed(measures)
        new = [(first, first + count, count) for r, first, count in longer if r == row]
        taken = {k for first, after, _ in new for k in range(first, after)}
        signs._sign_bars(measures, under - taken, [*known, *new])


def _numbers(measures: list[ET.Element], indexes: Sequence[int]) -> str:
    said = [measures[i].get("number", str(i + 1)) for i in indexes]
    return ", ".join(said[:12]) + (f" and {len(said) - 12} more" if len(said) > 12 else "")


def forgive(doubts: list, tree: ET.ElementTree, other: ET.ElementTree,
            bars: Sequence[tuple[int, int]]) -> tuple[list, int]:
    """The doubts without "the engines differ" on a bar Copisteria wrote out
    from a sign it saw where Audiveris has an empty bar or none; and how many
    were taken off.  `written_doubts` says once per page which bars they are.

    Where Audiveris read notes in the bar the doubt stays, and says a sign
    was seen: that is two readings of the bar, not two ways of writing it.
    Nothing is taken off where the two files hold different numbers of
    staves: rows are paired by their place, and are then not the same rows."""
    if not bars:
        return doubts, 0
    staves = witness._staves(tree)
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    shared = len(mine) if len(mine) == len(theirs) else 0
    quiet: set[tuple[int, int]] = set()
    if shared:
        a, b = [s.bars for s in mine[:shared]], [s.bars for s in theirs[:shared]]
        pairs = dict((i, j) for i, j in notes_mod.pair_bars(
            notes_mod.unpitched_as_pitches(a), notes_mod.unpitched_as_pitches(b))
            if i is not None)
        for row, index in bars:
            if row >= shared:
                continue
            j = pairs.get(index)
            if j is None or not b[row][j].notes:
                quiet.add((row, index))
    out, dropped = [], 0
    rows = {(part.get("id"), number): row for row, (part, number) in enumerate(staves)}
    chosen = set(bars)
    for doubt in doubts:
        if doubt.kind != ENGINES_DIFFER or doubt.measure is None or doubt.resolved:
            out.append(doubt)
            continue
        on = [row for (part, number), row in rows.items()
              if part == doubt.part and (doubt.staff is None or doubt.staff == number)]
        if on and all((row, doubt.measure) in quiet for row in on):
            dropped += 1
            continue
        if any((row, doubt.measure) in chosen for row in on):
            doubt.detail += (f"; {FIRST} saw a bar-repeat sign in this bar and wrote "
                             "the bar before it out again")
        out.append(doubt)
    return out, dropped


def marked_by(other: ET.ElementTree) -> list[dict[int, int]]:
    """Per part of a file, the measures inside a `<measure-repeat>` run (from
    a "start" up to the measure that holds the "stop"): measure index -> how
    many bars the sign repeats (Audiveris writes it as `slashes`)."""
    out = []
    for part in other.getroot().findall("part"):
        found, on = {}, 0
        for index, measure in enumerate(part.findall("measure")):
            for node in measure.iterfind("attributes/measure-style/measure-repeat"):
                text = node.get("slashes") or (node.text or "").strip() or "1"
                on = (int(text) if text.isdigit() else 1) if node.get("type") == "start" else 0
            if on:
                found[index] = on
        out.append(found)
    return out


def _paired(tree: ET.ElementTree, other: ET.ElementTree):
    """(the file's staves, the other's, file bar -> other bar) for two files
    of one-staff parts, part for part; None otherwise."""
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if len(mine) != len(theirs) or not mine or len({s.part for s in mine}) != len(mine)             or len({s.part for s in theirs}) != len(theirs):
        return None
    a, b = [s.bars for s in mine], [s.bars for s in theirs]
    pairs = dict((i, j) for i, j in notes_mod.pair_bars(
        notes_mod.unpitched_as_pitches(a), notes_mod.unpitched_as_pitches(b)) if i is not None)
    return mine, theirs, pairs


def _copy_bar(measure: ET.Element, source: ET.Element) -> None:
    """Write `source`'s notes into `measure` as Copisteria copies a bar: no
    ties, slurs, beams or words.  What else the measure holds stays."""
    import copy

    keep = [child for child in measure if child.tag in ("attributes", "print")]
    rest = [child for child in measure
            if child.tag not in ("attributes", "print", "note", "backup", "forward")]
    for child in list(measure):
        measure.remove(child)
    measure.extend(keep)
    for child in source:
        if child.tag not in ("note", "backup", "forward"):
            continue
        twin = copy.deepcopy(child)
        for node in list(twin):
            if node.tag in _NOT_COPIED:
                twin.remove(node)
        measure.append(twin)
    measure.extend(rest)


def ended_by_rests(tree: ET.ElementTree) -> int:
    """Close each repeat at the rest of several bars that stands inside it; how
    many.

    The mark that ends a run of signs is on the bar after it.  A rest put in
    between the two (its barlines, its thick line and its number are drawn) came
    to stand under the signs, and `renewed` wrote the repeated stroke into each
    of its three bars (2027-01-01: nothing said so).  No sign repeats into a
    printed rest: the mark moves to it."""
    count = 0
    for part in tree.getroot().findall("part"):
        measures, on = part.findall("measure"), False
        for index, measure in enumerate(measures):
            sign = _repeat(measure)
            if sign is not None:
                on = sign.get("type") == "start"
                continue
            held = (measure.findtext("attributes/measure-style/multiple-rest") or "").strip()
            if not on or not held.isdigit() or int(held) < 2:
                continue
            for later in measures[index + 1:]:
                end = _repeat(later)
                if end is None:
                    continue
                if end.get("type") == "stop":
                    attributes = later.find("attributes")
                    for style in [st for st in attributes.findall("measure-style") if end in list(st)]:
                        style.remove(end)
                        if not len(style):
                            attributes.remove(style)
                    if not len(attributes):
                        later.remove(attributes)
                break
            ET.SubElement(ET.SubElement(_style(measure), "measure-style"), "measure-repeat", type="stop")
            on = False
            count += 1
    return count


def _with_heads(measure: ET.Element) -> list[tuple]:
    notes = measure.findall("note")
    return [(*shape, n.findtext("notehead") or "normal") for shape, n in zip(_shape(notes), notes)]


def renewed(tree: ET.ElementTree) -> int:
    """Write out again each bar under a repeat sign whose bar to repeat has
    changed since; how many.

    The app draws the sign and plays the bar before, whatever such a bar
    holds, so this is for whoever takes the file elsewhere (2027-01-01: a head
    written in from the drawing after the signs were written out was missing
    from the six bars that repeat it; 23 copies on the 56 scans had round heads
    where the bar they repeat has its crosses, 2027-01-02).  Not across a change of time, nor from
    a bar with nothing in it."""
    from .sounding import copied

    count = 0
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        for index, source in sorted(copied(measures).items()):
            old, new = measures[index], measures[source]
            if not new.findall("note") or new.find("attributes/measure-style/multiple-rest") is not None \
                    or any(m.find("attributes/time") is not None for m in measures[source + 1:index + 1]) \
                    or _with_heads(old) == _with_heads(new):
                continue
            _copy_bar(old, new)
            count += 1
    return count


def fill(tree: ET.ElementTree, spans: Sequence, signs: Mapping[tuple[int, int], Sign],
         other: ET.ElementTree, doubts: list, second: str = "audiveris") -> list[tuple[int, int]]:
    """Write the bar before into each bar the file holds empty where the
    second engine read a one-bar repeat sign, and list it; returns the bars
    filled, (staff from 0, measure index).

    Set to what the page prints: an engine read the sign there, and the notes
    are Copisteria's own bar before, not the second engine's.  The bar's
    `UNREAD` doubt is marked resolved (one is made where there was none), and
    "the engines differ" on the bar goes where they now agree.  One-staff
    parts only; a two-bar sign is not filled (the bar before is the wrong
    bar for it)."""
    found = _paired(tree, other)
    marks = marked_by(other)
    if found is None or not any(marks):
        return []
    mine, theirs, pairs = found
    staves = witness._staves(tree)
    filled = []
    for row, (part, number) in enumerate(staves):
        measures = part.findall("measure")
        for span in spans:
            for index in witness.printed_bars(part, span.first_measure, span.measures):
                measure = measures[index]
                if _of_staff(measure, number) or                         measure.find("attributes/measure-style/multiple-rest") is not None:
                    continue
                j = pairs.get(index)
                if j is None or j >= len(theirs[row].bars) or                         marks[row].get(theirs[row].bars[j].source) != 1:
                    continue
                source = before(measures, number, index, span.first_measure)
                if source is None or not any(n.find("rest") is None
                                             for n in _of_staff(measures[source], number)):
                    continue
                _copy_bar(measure, measures[source])
                filled.append((row, index))
                why = (f"{second} read a bar-repeat sign in this bar, so it is written out "
                       f"as the bar before it (bar {measures[source].get('number')}) again")
                took = "written out as the bar before: the second engine read a repeat sign"
                mineable = [d for d in doubts if d.kind == UNREAD and d.part == part.get("id")
                            and d.measure == index]
                for doubt in mineable:
                    doubt.detail += "; " + why
                    doubt.resolved = took
                if not mineable:
                    from .transcribe import Doubt
                    doubts.append(Doubt(
                        UNREAD, f"{FIRST} read nothing in this bar, no note and no rest; "
                        + why, page=span.page, part=part.get("id"), measure=index,
                        number=measure.get("number"), resolved=took))
    if not filled:
        return []
    # Where the engines now hold the same notes the bar is not one they differ on.
    after = notes_mod.unpitched_as_pitches([s.bars for s in notes_mod.staves(tree)])
    theirs_named = notes_mod.unpitched_as_pitches([s.bars for s in theirs])
    rows = {staff.part: row for row, staff in enumerate(mine)}
    done = set(filled)
    for doubt in list(doubts):
        row = rows.get(doubt.part)
        if doubt.kind != ENGINES_DIFFER or row is None or (row, doubt.measure) not in done:
            continue
        j = pairs.get(doubt.measure)
        here = [e.key() for e in after[row][doubt.measure].notes]
        there = [e.key() for e in theirs_named[row][j].notes] if j is not None else None
        if there is not None and sorted(here) == sorted(there):
            doubts.remove(doubt)
        else:
            doubt.detail += ("; since then this bar was written out as the bar before it, "
                             "for the repeat sign the second engine read")
    return filled


def second_saw(doubts: Sequence, tree: ET.ElementTree, other: ET.ElementTree,
               second: str = "audiveris") -> int:
    """Say, on each doubt about a bar the file holds empty, that the second
    engine read a bar-repeat sign in its bar there; returns how many were
    told.  One-staff parts, bars paired as the comparison pairs them."""
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if len(mine) != len(theirs) or not mine or             len({s.part for s in mine}) != len(mine) or len({s.part for s in theirs}) != len(theirs):
        return 0
    marks = marked_by(other)
    if not any(marks):
        return 0
    a, b = [s.bars for s in mine], [s.bars for s in theirs]
    pairs = dict((i, j) for i, j in notes_mod.pair_bars(
        notes_mod.unpitched_as_pitches(a), notes_mod.unpitched_as_pitches(b)) if i is not None)
    rows = {staff.part: row for row, staff in enumerate(mine)}
    told = 0
    for doubt in doubts:
        row = rows.get(doubt.part)
        if doubt.kind not in (UNREAD, ENGINES_DIFFER) or doubt.measure is None or row is None                 or doubt.resolved:
            continue
        j = pairs.get(doubt.measure)
        if j is None or j >= len(b[row]) or b[row][j].source not in marks[row]                 or a[row][doubt.measure].events:
            continue
        if marks[row][b[row][j].source] == 1:
            doubt.detail += (f"; {second} read a bar-repeat sign in this bar and wrote the "
                             "bar before it out again")
        else:
            # The bar before is the wrong bar for it: say so where a fix says otherwise.
            doubt.detail += (f"; {second} read a two-bar repeat sign over this bar: it "
                             "stands for one of the two bars before the sign, not for the "
                             "bar before it")
        told += 1
    return told


def written_doubts(tree: ET.ElementTree, spans: Sequence, bars: Sequence[tuple[int, int]],
                   marked: int = 0, compared: bool = True) -> list[dict]:
    """One doubt (as the fields of one) per page and staff at the first bar
    written out from a sign, naming them all."""
    staves = witness._staves(tree)
    several = {part.get("id") for part, number in staves if number > 1}
    out = []
    for span in spans:
        for row, (part, number) in enumerate(staves):
            here = [index for r, index in bars if r == row
                    and span.first_measure <= index < span.first_measure + span.measures]
            if not here:
                continue
            measures = part.findall("measure")
            count = len(here)
            out.append({
                "kind": WRITTEN,
                "detail": (
                    f"{count} bar{'s' if count != 1 else ''} of page {span.page} "
                    f"{'are' if count != 1 else 'is'} printed as a bar-repeat sign, as an "
                    f"engine read it: bar{'s' if count != 1 else ''} "
                    f"{_numbers(measures, here)}. Each holds the bar before it written out "
                    "again" + (" and is marked as a repeat in the reading" if marked else "")
                    + ("; the second engine writes such a bar empty, so they are not listed "
                       "one by one as bars the engines differ on" if compared else "")
                    + ". A sign is right only if the bar it repeats is"),
                "page": span.page, "part": part.get("id"),
                "staff": number if part.get("id") in several else None,
                "measure": here[0], "number": measures[here[0]].get("number"),
                "suggestions": [],
                "resolved": "written out from the repeat signs the original prints"})
    return out


def signed_pages(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]
                 ) -> set[int]:
    """The pages whose reading kept a one-bar sign but does not line up with
    the file's bars (`witness.tokens_by_bar`), so that `seen` places none of
    them.  On the 56 real finding scans 4 pages, with 36 empty bars after
    music and no word said of them (35 of them a one-bar sign on the page,
    the other most likely one bar of a two-bar sign; `NOTES.md`, "The scan
    campaign, round s5"): one clef head the reading missed is enough to
    merge two of its lines."""
    staves = witness._staves(tree)
    out: set[int] = set()
    if not staves:
        return out
    for span in spans:
        reading = readings.get(span.page)
        if not reading or not any(
                witness._detected(t) == "mRpt" and witness._real(t) >= KEPT
                for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)):
            continue
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        if not witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)):
            out.add(span.page)
    return out


def unread_doubts(tree: ET.ElementTree, spans: Sequence,
                  signs: Mapping[tuple[int, int], Sign],
                  signed: Sequence[int] = ()) -> list[dict]:
    """A doubt (as the fields of one) for each bar the file holds with nothing
    in it on a staff -- no note and no rest -- where a bar-repeat sign may
    stand:

    * the detector saw a sign in the bar and the reading set it aside, or
      kept it and had no bar to repeat (the first bar of a page);
    * or the page has a sign somewhere, and the bar follows a bar of music or
      a sign, with only such empty bars between.  A page in `signed`
      (`signed_pages`) has a sign though none is placed in a bar.

    The candidate is to repeat the bar before; a whole-bar rest the detector
    missed looks the same from here and is said too.  Nothing is changed."""
    staves = witness._staves(tree)
    several = {part.get("id") for part, number in staves if number > 1}
    all_notes = notes_mod.staves(tree)
    out = []
    for span in spans:
        stop = span.first_measure + span.measures
        for row, (part, number) in enumerate(staves):
            on_page = [index for (r, index) in signs
                       if r == row and span.first_measure <= index < stop]
            unplaced = span.page in signed
            if not on_page and not unplaced:
                continue
            measures = part.findall("measure")
            printed = witness.printed_bars(part, span.first_measure, span.measures)
            follows = False    # the bar before held music, a sign, or one of these
            for index in printed:
                measure = measures[index]
                here = _of_staff(measure, number)
                sign = signs.get((row, index))
                multi = measure.find("attributes/measure-style/multiple-rest") is not None
                if here or multi:
                    follows = any(n.find("rest") is None for n in here)
                    continue
                if sign is None and not follows:
                    continue
                source = before(measures, number, index, 0)
                if source is None or not any(n.find("rest") is None
                                             for n in _of_staff(measures[source], number)):
                    follows = False
                    continue
                if sign is not None and sign.kept:
                    why = (f"copisteria saw a bar-repeat sign here ({sign.cls} "
                           f"{sign.conf:.2f}) and wrote nothing: it had no bar of this page "
                           "to repeat")
                elif sign is not None:
                    why = (f"copisteria's detector saw a bar-repeat sign here ({sign.cls} "
                           f"{sign.conf:.2f}) and its reading set it aside; the bar is empty "
                           "in the reading")
                else:
                    why = ("nothing was read in this bar, no note and no rest, on a page "
                           "where copisteria saw bar-repeat signs; it follows "
                           + ("a bar of music" if source == index - 1 else "such bars")
                           + " and may be a sign its detector missed"
                           + ("; its reading of this page does not line up with these bars, "
                              "so which bars its signs stand in is not known" if unplaced
                              else ""))
                bar = next((b for s in all_notes if s.part == part.get("id")
                            and s.number == number for b in s.bars if b.source == source), None)
                from .transcribe import _describe as describe
                again = describe(bar.notes) if bar is not None else ""
                out.append({
                    "kind": UNREAD, "detail": why, "page": span.page,
                    "part": part.get("id"),
                    "staff": number if part.get("id") in several else None,
                    "measure": index, "number": measure.get("number"),
                    "suggestions": [
                        f"repeat the previous bar (bar {measures[source].get('number')}): "
                        f"{again}",
                        "or a whole-bar rest, if that is what the original prints"]})
                follows = True
    return out


def two_bar_doubts(tree: ET.ElementTree, spans: Sequence,
                   signs: Mapping[tuple[int, int], Sign]) -> list[dict]:
    """A doubt (as the fields of one) at each bar where the reading kept a
    two-bar repeat sign.

    The sign stands across the barline between the two bars it fills.
    Copisteria makes one bar of them and writes the one bar before into it
    (measured on three engraved cases, 2026-11-12), so the file is a bar
    short there and holds the second of the two bars only.  The candidate is
    the two bars before, again; nothing is changed."""
    staves = witness._staves(tree)
    several = {part.get("id") for part, number in staves if number > 1}
    out = []
    for (row, index), sign in sorted(signs.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if sign.cls != "multiRpt" or not sign.kept or row >= len(staves):
            continue
        part, number = staves[row]
        measures = part.findall("measure")
        if index >= len(measures):
            continue
        start = _page_start(spans, index)
        # The two bars it repeats: the nearest two before it that are not
        # themselves two-bar signs.
        found = []
        for at in range(index - 1, start - 1, -1):
            other = signs.get((row, at))
            if other is not None and other.cls == "multiRpt" and other.kept:
                continue
            found.append(at)
            if len(found) == 2:
                break
        fix = []
        if len(found) == 2:
            fix = [f"replace this bar with bars {measures[found[1]].get('number')} and "
                   f"{measures[found[0]].get('number')} again"]
        page = next((span.page for span in spans
                     if span.first_measure <= index < span.first_measure + span.measures), None)
        out.append({
            "kind": TWO_BAR,
            "detail": (f"{FIRST} saw a two-bar repeat sign here ({sign.cls} {sign.conf:.2f}) "
                       "and wrote one bar, the one bar before it again: the original prints two "
                       "bars here, the two bars before them again, so the reading is a bar short "
                       "and this bar holds only the second of them"),
            "page": page, "part": part.get("id"),
            "staff": number if part.get("id") in several else None,
            "measure": index, "number": measures[index].get("number"),
            "suggestions": fix})
    return out


def inside_doubts(tree: ET.ElementTree, spans: Sequence,
                  signs: Mapping[tuple[int, int], Sign]) -> list[dict]:
    """A doubt (as the fields of one) at each bar where the reading kept a
    one-bar sign and the bar holds notes that are not the bar before again.

    Either notes were read into a bar that is a sign, or -- what it was on
    the engraved cases -- the bar prints a beat and slashes that repeat it,
    which the detector reports as a bar-repeat sign and nothing writes out."""
    staves = witness._staves(tree)
    several = {part.get("id") for part, number in staves if number > 1}
    again = set(written_out(tree, spans, signs))
    out = []
    for (row, index), sign in sorted(signs.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if sign.cls != "mRpt" or not sign.kept or (row, index) in again or row >= len(staves):
            continue
        part, number = staves[row]
        measures = part.findall("measure")
        if index >= len(measures) or not any(
                n.find("rest") is None for n in _of_staff(measures[index], number)):
            continue
        page = next((span.page for span in spans
                     if span.first_measure <= index < span.first_measure + span.measures), None)
        out.append({
            "kind": INSIDE,
            "detail": (f"{FIRST} saw a repeat sign in this bar ({sign.cls} {sign.conf:.2f}) "
                       "beside notes of its own: the bar may print slashes that repeat a "
                       "beat, which are not written out, or be a bar-repeat sign with notes "
                       "read into it"),
            "page": page, "part": part.get("id"),
            "staff": number if part.get("id") in several else None,
            "measure": index, "number": measures[index].get("number"),
            "suggestions": ["check the bar against the original for beats printed as slashes"]})
    return out



def repeat_previous(tree: ET.ElementTree, part_id: str | None, measure: int,
                    named: str | None = None) -> str:
    """A person's choice of an `UNREAD` doubt's candidate: the empty bar is
    written out as the bar before it, the way Copisteria copies a bar for a
    sign it read (`_copy_bar`).  The bar must still hold nothing, and the bar
    to repeat must be the one the doubt named (`named`, its number), as it
    now stands.  A part of one staff only.  Returns a sentence; raises
    `decisions.Refused`, nothing changed, otherwise.  No `<measure-repeat>`
    is written: the notes are what was chosen."""
    from .decisions import Refused

    part = next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)
    if part is None or sum(1 for p, _n in witness._staves(tree) if p is part) != 1:
        raise Refused("A bar is written out as the bar before only in a part of one staff.")
    measures = part.findall("measure")
    if not 0 <= measure < len(measures):
        raise Refused("The reading has no such bar.")
    bar = measures[measure]
    if _of_staff(bar, 1) or bar.find("attributes/measure-style/multiple-rest") is not None:
        raise Refused("This bar is no longer empty, so nothing is written over it.")
    source = before(measures, 1, measure, 0)
    if source is None or not any(n.find("rest") is None for n in _of_staff(measures[source], 1)):
        raise Refused("There is no bar of music before this one to repeat.")
    if named is not None and measures[source].get("number") != str(named):
        raise Refused(f"The bar before this one is not bar {named} any more, so the bar to "
                      "repeat is not the one this doubt offered.")
    _copy_bar(bar, measures[source])
    return (f"bar {bar.get('number') or measure + 1} now holds bar "
            f"{measures[source].get('number') or source + 1} again")
