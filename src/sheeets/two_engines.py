"""Read a score with two engines: one writes the file, the other checks it.

Measured on 96 real piano systems with an answer key (`NOTES.md`, "A second
engine"): Copisteria alone 0.868, Audiveris alone 0.576.  Every way of swapping
Audiveris's bars in made Copisteria *worse or no better*, including taking a bar
only where Audiveris's added up and Copisteria's did not.  What the second
engine is good for is telling you where to look:

    of 377 bars, the engines agreed on 90 and Copisteria was right on all 90;
    it was wrong on 161, and the engines differed on all 161.

So almost nothing here changes a note.  The first engine's reading is the file,
a bar the engines read differently is a doubt with both versions written out,
and a bar they agree on is simply not listed for that reason.

Two things do cross over.  The shape of a notehead: Copisteria has no class for
an x-notehead, so a drum part from it is all round heads, and Audiveris's drum
reading is the only witness to which were crosses.  And, since 2026-11-12, one
kind of bar (`take_fuller_bars`): where Audiveris read every note Copisteria
wrote and more, the same in each of its readings, in a bar that adds up.  It
was the better bar in 157 of 158 against the answer keys, and it stays listed,
marked resolved.
"""

from __future__ import annotations

import copy
import difflib
import json
import re
import tempfile
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Sequence
from xml.etree import ElementTree as ET

from . import dropped_bars, front_matter
from . import notes as notes_mod
from . import review
from .one_line import ONE_LINE  # noqa: F401  a staff printed on one line, read as five
from .recognize import Recognizer, get_recognizer
from .transcribe import (
    BAR_LENGTH,
    PAGE_FAILED,
    READINGS_DISAGREE,
    SIGNATURE,
    Doubt,
    PageRead,
    Progress,
    TranscribeResult,
    _describe,
    front_matter_of,
    _page_of,
    _preview,
    _staves_in,
    number_doubts,
    staves_declared,
    transcribe,
)

ENGINES_DIFFER = "engines-differ"
HEADS = "noteheads-from-second-engine"
SECOND_WROTE = "second-engine-wrote"  # the first engine's parts came apart page to page
# Bars of a line that no second engine compared with anything (`not_checked_doubts`).
NOT_CHECKED = "not-checked"
# Such a bar, where the first engine's own two readings differ (`reread_doubts`).
REREAD_DIFFERS = "second-reading-differs"
AS_COMPARED = "as-compared.musicxml"   # the first engine's second reading, as held against the file
PRINTED = "printed-signature"   # a time or key signature unlike what the page prints
# The same notes on the same lines, as pitches in one file and unpitched in the other.
WRITTEN_DIFFERENTLY = "engines-write-differently"

FIRST = "copisteria"
SECOND = "audiveris"
#: Words this module writes into its doubts and reads back from them.
STAVES_COUNTED = "the two engines found"
MARKS_DRAWN = re.compile(r"rehearsal mark\(s\) (.+?) are drawn on this page")

# What comes before <notehead> in a <note>, in the order MusicXML requires.
_BEFORE_NOTEHEAD = {"grace", "cue", "chord", "pitch", "rest", "unpitched", "duration", "tie",
                    "instrument", "voice", "type", "dot", "accidental", "time-modification",
                    "stem"}


def both_available() -> bool:
    return get_recognizer(FIRST) is not None and get_recognizer(SECOND) is not None


def compare_engines(tree: ET.ElementTree, other: ET.ElementTree,
                    spans, unread: set[int] | frozenset = frozenset(),
                    readings: str | Path | None = None,
                    ) -> tuple[list[Doubt], int, int]:
    """Doubts for the bars the engines read differently, and how many were
    compared and agreed: `compare_staves` without its list of unchecked bars."""
    return compare_staves(tree, other, spans, unread, readings)[:3]


# ---------------------------------------- staves the engines count differently
#
# Until 2026-11-13 two files with different numbers of staves were not compared
# at all, and a second engine that read nothing left a warning and no doubt.  On
# 100 real piano systems that was 16 systems, and 44 of the 46 wrong bars with
# no doubt of any kind on them were in those 16 (`NOTES.md`, "Systems nothing
# was compared on").  With what follows, 3 wrong bars have nothing said about
# them and 5 more are in a line said to be unchecked; on the held-out hundred,
# run once, 44 became 9 and 8.  No note of any file changes.

# A staff of the file and a staff of the second engine are the same staff when
# they share at least this many notes, at least one in `_SHARE` of the notes of
# whichever holds fewer, and `_RIVAL` times what either shares with any other
# staff.  Among files compared today the wrong staff shared up to 3 notes where
# the right one shared none; the right one is matched far above all three.
_MIN_SHARED, _SHARE, _RIVAL = 5, 5, 3


def _shared_notes(mine: notes_mod.Staff, theirs: notes_mod.Staff) -> int:
    """The notes two staves share (same time, length and spelling), their bars
    paired as `engine_disagreements` pairs them."""
    a = notes_mod.unpitched_as_pitches([mine.bars])
    b = notes_mod.unpitched_as_pitches([theirs.bars])
    return sum(sum((Counter(e.key() for e in a[0][i].notes)
                    & Counter(e.key() for e in b[0][j].notes)).values())
               for i, j in notes_mod.pair_bars(a, b) if i is not None and j is not None)


def match_staves(mine: list[notes_mod.Staff], theirs: list[notes_mod.Staff],
                 ) -> list[tuple[int, int]]:
    """(index in `mine`, index in `theirs`) of the staves that are surely the
    same staff, top to bottom; empty when none is, or when two matches cross.

    By the notes alone: a pitch is spelled under its clef, so staves that
    share notes were read under the same one.  A staff with no match is left
    out, which is the point: of two close pairings neither is taken.

    Checked on every file the engines read with the *same* number of staves
    (2026-11-13: 84 real piano systems, 30 engraved files of two to six staves
    and one fleet case), where the right answer is each staff with itself:
    all staves together, one of the second engine's alone against all of the
    file's, and one of the file's alone against all of the second engine's.
    No staff was matched with another than itself, each way: 123 of 168 piano
    staves matched, 36 of 36 percussion, 40 of 40 generated, 1 of 3 on the
    fleet case, the rest left unmatched.  With 2 shared notes enough and no
    share asked, a staff alone was matched with the wrong one twice.
    """
    shared = [[_shared_notes(x, y) for y in theirs] for x in mine]
    held = [[sum(len(bar.notes) for bar in s.bars) for s in side] for side in (mine, theirs)]
    out = []
    for i, row in enumerate(shared):
        for j, both in enumerate(row):
            rival = max([shared[k][j] for k in range(len(mine)) if k != i]
                        + [row[k] for k in range(len(theirs)) if k != j], default=0)
            if both >= _MIN_SHARED and both * _SHARE >= min(held[0][i], held[1][j]) \
                    and both >= _RIVAL * rival:
                out.append((i, j))
    if any(later[1] <= earlier[1] for earlier, later in zip(out, out[1:])):
        return []
    return out


def as_one_staff(staves: list[notes_mod.Staff]) -> notes_mod.Staff | None:
    """Several staves that never hold notes in the same bar, as the one staff
    they then are; None if two of them play together anywhere.

    Audiveris names a part by the label printed beside its line, and a part
    whose lines carry different labels comes back as several parts, each
    resting where another plays (`join_one_instrument` joins them only when
    the labels can be one instrument).  Eight engraved percussion files of
    one staff came back so, as two to four parts (2026-11-13).  Compared as
    one staff, 18 wrong bars of theirs that no doubt named are listed, among
    159 bars newly listed: on those files Audiveris puts most heads a step
    away from where Copisteria does, and each such bar is a difference.
    """
    if len(staves) < 2 or len({len(s.bars) for s in staves}) != 1:
        return None
    bars = []
    for column in zip(*(s.bars for s in staves)):
        sounding = [bar for bar in column if bar.notes]
        if len(sounding) > 1:
            return None
        bars.append(sounding[0] if sounding else column[0])
    return notes_mod.Staff(part=staves[0].part, number=staves[0].number, bars=bars)


def _staff_name(staff: notes_mod.Staff, among: list[notes_mod.Staff]) -> str:
    alone = sum(1 for s in among if s.part == staff.part) == 1
    return staff.part if alone else f"{staff.part} staff {staff.number}"


def _lined_up(mine: list[notes_mod.Staff], theirs: list[notes_mod.Staff],
              ) -> tuple[list[tuple[notes_mod.Staff, notes_mod.Staff]], str]:
    """The staves of two files with different numbers of them that can be
    compared, as (the file's, the second engine's), and how they were found."""
    if len(mine) == 1:
        one = as_one_staff(theirs)
        if one is not None:
            return [(mine[0], one)], (
                f"{SECOND} wrote this one staff as {len(theirs)} parts that never play in "
                "the same bar, so they were compared with it as one staff")
    found = match_staves(mine, theirs)
    said = ", ".join(f"its {_staff_name(theirs[j], theirs)} with this file's "
                     f"{_staff_name(mine[i], mine)}" for i, j in found)
    return [(mine[i], theirs[j]) for i, j in found], (
        f"the staves were matched by the notes they share and compared: {said}")


def offer_other_staves(doubts: Sequence[Doubt], tree: ET.ElementTree, other: ET.ElementTree,
                       spans, other_spans) -> int:
    """Where the engines count the staves differently, put the second
    engine's reading of each page it wrote no fewer bars for on the doubt
    that says so, as a suggestion; how many pages were offered.  Nothing in
    the file changes.

    The first engine can write a piano system as three staves, or as one,
    with bars missing, where the second wrote two staves and every bar.
    Handing such a system over was measured on real piano systems against
    their keys (2026-11-13; `NOTES.md`, "The key signature as printed, and a
    system handed over"): 7 systems of the fresh hundred, 166 notes right
    before and 162 after, 5 better and 2 worse; 7 of the first hundred, 332
    and 311, 1 better and 5 worse.  The second engine's page is the better
    one too rarely to be taken without a person, so it is offered.
    """
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    said = next((d for d in doubts if d.kind == ENGINES_DIFFER and d.measure is None
                 and d.page is None and d.detail.startswith(STAVES_COUNTED)), None)
    if said is None or len(mine) == len(theirs) or not theirs \
            or (len(mine) == 1 and as_one_staff(theirs) is not None):
        return 0
    offered = 0
    for span in spans:
        there = next((s for s in other_spans if s.page == span.page), None)
        if there is None or not span.measures or there.measures < span.measures:
            continue
        said.suggestions.append(
            f"{SECOND}'s reading of page {span.page}: {len(theirs)} staves, {there.measures} "
            f"bars, where this file has {len(mine)} staves, {span.measures} bars")
        offered += 1
    return offered


def rest_beside(tree: ET.ElementTree, spans: Sequence[PageRead],
                other: ET.ElementTree) -> set[str]:
    """Give the second engine's file `other` the parts a later page added to
    `tree` (`transcribe._widen`), resting: their ids, none where nothing was
    added or the files differ in some other way.

    A file with one part more than the other's was compared with nothing at
    all, and every rule that pairs staves by position stood down with it: two
    pieces, 960 and 204 bars checked before the part was kept and none after
    (2027-01-01).  The parts both have stand in the same places, since pages are
    joined from the top; the added ones are left out of the comparison."""
    from .transcribe import _blank_measure

    parts, theirs = tree.getroot().findall("part"), other.getroot().findall("part")
    opened = next((span.parts for span in spans if span.measures), 0)
    if not theirs or not opened == len(theirs) < len(parts) \
            or [p.get("id") for p in parts[:opened]] != [p.get("id") for p in theirs] \
            or any(p.find(".//staves") is not None for p in (*parts, *theirs)):
        return set()
    listed = other.getroot().find("part-list")
    for part in parts[opened:]:
        name = part.get("id", "")
        if listed is not None:
            ET.SubElement(ET.SubElement(listed, "score-part", id=name), "part-name").text = name
        resting = ET.SubElement(other.getroot(), "part", id=name)
        for measure in theirs[0].findall("measure"):
            resting.append(_blank_measure(measure))
    return {part.get("id", "") for part in parts[opened:]}


def same_parts(tree: ET.ElementTree, spans: Sequence[PageRead],
               other: ET.ElementTree, other_spans: Sequence[PageRead]) -> set[str]:
    """Give `other` the parts of `tree` where the two differ only by what a
    later page added to one of them: added to `tree`, they rest in `other`
    (`rest_beside`, whose ids are returned); added to `other`, they are left out
    of it.  A false staff on the last page of the first engine's second reading
    had kept six bars of a part from being filled out of it (2027-01-01)."""
    parts, theirs = tree.getroot().findall("part"), other.getroot().findall("part")
    opened = next((span.parts for span in other_spans if span.measures), 0)
    if opened == len(parts) < len(theirs):
        listed = other.getroot().find("part-list")
        for part in theirs[opened:]:
            other.getroot().remove(part)
            for entry in listed.findall("score-part") if listed is not None else ():
                if entry.get("id") == part.get("id"):
                    listed.remove(entry)
        return set()
    return rest_beside(tree, spans, other)


def not_checked_doubts(tree: ET.ElementTree, spans, unchecked, why: str) -> list[Doubt]:
    """One doubt for each line of each part holding bars no second engine checked.

    `unchecked` is (part id, staff number, measure index) for every such bar.
    One doubt a line and not one a bar: nothing is known about any one of
    them, and a line is what a person checks against the scan.  The doubt
    stands at the first of the bars and names the last.
    """
    left: dict[tuple[str, int], set[int]] = {}
    for part, staff, measure in unchecked:
        left.setdefault((part, measure), set()).add(staff)
    out = []
    for part in tree.getroot().findall("part"):
        name = part.get("id", "")
        measures = part.findall("measure")
        staves = max((int(n.text) for n in part.iter("staves") if (n.text or "").isdigit()),
                     default=1)
        for span in spans:
            starts = _line_starts(part, span)
            ends = [*starts[1:], min(span.first_measure + span.measures, len(measures))]
            for start, end in zip(starts, ends):
                bars = [m for m in range(start, end) if (name, m) in left]
                if not bars:
                    continue
                which = set().union(*(left[(name, m)] for m in bars))
                one = next(iter(which)) if len(which) == 1 and staves > 1 else None
                first = measures[bars[0]].get("number", "")
                last = measures[bars[-1]].get("number", "")
                staff = f", staff {one}" if one else ""
                where = (f"bar {first} of this line{staff + ',' if staff else ''} has"
                         if len(bars) == 1 else
                         f"bars {first} to {last} of this line ({len(bars)} bars{staff}) have")
                out.append(Doubt(
                    NOT_CHECKED,
                    f"{where} not been checked against a second engine: {why}",
                    page=span.page, part=name, staff=one, measure=bars[0],
                    suggestions=["check these bars against the original"]))
    number_doubts(tree, out)
    return out


def _nothing_there(doubt: Doubt) -> bool:
    """Whether all this doubt says is that the second engine has no note, or
    no bar, where the file has notes.  Its bar is the suggestion: the detail
    lists only the notes the file lacks, so "(empty)" there can be a bar with
    some of the file's notes."""
    return (doubt.kind == ENGINES_DIFFER and not doubt.resolved and bool(doubt.part)
            and doubt.measure is not None and dropped_bars.NOT_HERE.strip() not in doubt.detail
            and (f"the reading at {SECOND}: (empty)" in (doubt.suggestions or [])
                 or doubt.detail.startswith(f"the reading at {SECOND} has no bar here at all")))


def nothing_read(tree: ET.ElementTree, spans, doubts: list[Doubt],
                 again: ET.ElementTree | None = None, readings: str | Path | None = None,
                 ) -> tuple[list[Doubt], list[tuple[str, int, int]]]:
    """The doubts without those that only say the second engine has no notes
    or no bar where the file has some, and the bars they were on.

    An engine that returns nothing has not read the bar otherwise: it has not
    read it.  On the owner's second part most of the open doubts were this.
    The bars are said to be unchecked, a line at a time, and one the first
    engine reads two ways (`again`) is listed for that, as any unchecked bar
    is (`reread_doubts`)."""
    silent = [d for d in doubts if _nothing_there(d)]
    if not silent:
        return doubts, []
    gone = {id(d) for d in silent}
    bars = sorted({(d.part or "", d.staff or 1, int(d.measure or 0)) for d in silent})
    twice = reread_doubts(tree, again, bars, spans) if again is not None else []
    if twice and readings is not None:
        _rate(twice, notes_mod.staves(tree), spans, Path(readings), tree)
    return ([*(d for d in doubts if id(d) not in gone), *twice,
             *not_checked_doubts(tree, spans, bars, f"{SECOND} read no notes there")], bars)


def own_readings(tree: ET.ElementTree, again: ET.ElementTree, spans,
                 readings: str | Path, clefs: Mapping | None = None
                 ) -> tuple[list[Doubt], int, int]:
    """Where no second engine was asked: the doubts on the bars the first
    engine read two ways, with its confidence in each, how many bars were read
    twice and how many the same both times."""
    mine, twice = notes_mod.staves(tree), notes_mod.staves(again)
    matched = {(s.part, s.number) for s in mine} if len(mine) == len(twice) else {
        (mine[i].part, mine[i].number) for i, _j in match_staves(mine, twice)}
    bars = [(s.part, s.number, bar.source) for s in mine for bar in s.bars
            if (s.part, s.number) in matched]
    found = reread_doubts(tree, again, bars, spans, asked=False, clefs=clefs)
    _rate(found, mine, spans, Path(readings), tree)
    return found, len(bars), len(bars) - len(found)


def reread_doubts(tree: ET.ElementTree, again: ET.ElementTree, unchecked,
                  spans, asked: bool = True, clefs: Mapping | None = None) -> list[Doubt]:
    """A doubt on each bar no second engine checked that the first engine's
    own second reading (`read_again`) holds differently.

    `unchecked` is (part id, staff number, measure index), as `compare_staves`
    returns it.  Where the second engine compared a bar, the second reading
    only orders the doubts (`second_reading_marks`: a bar it alone points at
    was wrong 10 times in 236).  Where nothing compared the bar it is the only
    other witness there is.  Measured on the 16 real piano systems nothing was
    compared on (2026-11-13): of 47 unchecked bars on a staff of the key it
    differs on 11, 6 of them wrong, against 5 wrong of the 36 it reads the
    same; on the held-out hundred, run once, on 35 of 80, 24 of them wrong,
    against 8 of the 45.  Nothing is taken from it; its bar is the doubt's
    suggestion.  A second reading with other staves is matched as
    `match_staves` matches.  `clefs` is the bars that stood under another
    clef there, where the staff has no pitch (`read_again`): one that is the
    same but for that is said, for the clef.
    """
    mine, twice = notes_mod.staves(tree), notes_mod.staves(again)
    if len(mine) == len(twice):
        pairs = list(zip(mine, twice))
    else:
        pairs = [(mine[i], twice[j]) for i, j in match_staves(mine, twice)]
    wanted = set(unchecked)
    # a staff the second reading holds nothing of is no reading of it (`rest_beside`)
    pairs = [(x, y) for x, y in pairs if any(bar.notes for bar in y.bars)
             or not any(bar.notes for bar in x.bars)]
    if not pairs or not wanted:
        return []
    a, b = [x.bars for x, _ in pairs], [y.bars for _, y in pairs]
    # Paired by where the notes stand on the staff, whatever clef each reading
    # took: by what they sound, a page read two octaves lower the second time
    # matched in no bar, its rest of eight was paired with music, and fifteen
    # right bars of 44 were asked about (2027-01-01).
    from . import same_clef
    to = {i: j for i, j in notes_mod.pair_bars(same_clef._on_the_staff(a), same_clef._on_the_staff(b)) if i is not None}
    out = []
    for s, (staff, _other) in enumerate(pairs):
        beside: dict[int, list[Doubt]] = {}          # lines and spaces apart -> the doubts of the bars that are so
        for i, bar in enumerate(staff.bars):
            if (staff.part, staff.number, bar.source) not in wanted:
                continue
            j = to.get(i)
            there = b[s][j] if j is not None and j < len(b[s]) else None
            want = Counter(e.key() for e in bar.notes)
            got = Counter(e.key() for e in there.notes) if there is not None else Counter()
            if want == got:
                apart = (clefs or {}).get((staff.part, staff.number, bar.source))
                if apart and bar.notes:
                    said = _other_clef(apart)
                    out.append(Doubt(REREAD_DIFFERS, said, page=_page_of(spans, bar.source), part=staff.part,
                                     staff=staff.number, measure=bar.source, cause=said))
                continue
            missing = [e for e in bar.notes if (want - got)[e.key()] > 0]
            extra = [e for e in there.notes if (got - want)[e.key()] > 0] if there else []
            out.append(Doubt(
                REREAD_DIFFERS,
                f"{FIRST} read this bar twice, the second time with its other detector, and "
                f"the two differ: this file has {_describe(missing)} where its second reading "
                "has " + (_describe(extra) if there is not None else "no bar at all")
                + ("; no second engine checked this bar" if asked else ""),
                page=_page_of(spans, bar.source), part=staff.part, staff=staff.number,
                measure=bar.source,
                suggestions=[f"{FIRST}'s second reading: {_describe(there.notes)}"]
                if there is not None else [], seen=[e.key() for e in there.notes] if there is not None else []))
            apart = _lines_apart(bar, there) if there is not None else None
            if apart:
                beside.setdefault(apart, []).append(out[-1])
        for apart, same in beside.items():
            if len(same) >= ONE_CLEF:
                for doubt in same:
                    doubt.suggestions = []
                    doubt.detail = doubt.cause = _other_clef(apart)
    number_doubts(tree, out)
    return out


ONE_CLEF = 4            # bars all as many lines and spaces apart: a clef, not so many wrong notes (49 of 55 in one part)


SAME_NOW = "the bar as it is written now is the second reading's too"
BY_ITS_SIGN = "the original prints a repeat sign here, and the second reading read nothing at all"
ONLY_LESS = "the second reading has nothing but less: it missed notes this bar has, and this bar fills its time"
A_REST = "this bar is a rest, and the second reading took the sign of the rest for a whole note"


def _only_less(bar, rest: bool, keys: Sequence, theirs: Sequence) -> str:
    """Why a difference is the second reading's own fault, or "".

    Held against the original's drawing on the owner's parts as pictures, clean
    and damaged (2027-01-01): where the second reading holds some of the bar's
    notes and no other, and the bar adds up, the bar was right 65 times of 65;
    where the bar is a rest and the second reading has whole notes in it, 52 of
    52.  22 and 12 of those are in files no rule had been tried on.  The other
    ways round are questions: a bar with fewer notes than the second reading
    was wrong in one of four.  `rest`: a rest is written there, not nothing at all."""
    have, saw = Counter(keys), Counter(theirs)
    whole = Fraction(4 * bar.time[0], bar.time[1]) if bar.time else None
    if keys and not saw - have and bar.length() == whole:
        return ONLY_LESS
    if rest and not keys and theirs and {key[0] for key in theirs} == {0} \
            and len({key[1] for key in theirs}) == 1 and theirs[0][1] >= 2:
        return A_REST
    return ""


ROLLED = "the second reading took the strokes of the roll printed here for more heads of the note"


def _place(pitch: str) -> int:
    """Lines and spaces from a fixed one, whatever the clef: "x:B4", "Eb2"."""
    return 7 * int(pitch[-1]) + "CDEFGAB".index(pitch.removeprefix("x:")[0])


def _only_strokes(bar, theirs: Sequence) -> bool:
    """Whether all the second reading has more than the bar is heads that
    stand with a rolled note, as long as it, where its strokes are: the other
    detector boxes the strokes over or under a half or whole note as heads of
    the same chord.  Of 49 such questions on 56 real scans, each looked at, none
    was a head (2027-01-02).  A roll has three strokes at most here, the
    nearest a space from the head, the last under five."""
    have, saw = Counter(e.key() for e in bar.notes), Counter(theirs)
    extra = list((saw - have).elements())
    rolled = [e for e in bar.notes if e.roll and e.duration >= 2]
    if not extra or have - saw or not rolled:
        return False
    try:
        with_note = [[k for k, e in enumerate(rolled) if (e.onset, e.duration) == tuple(key[:2])
                      and 2 <= abs(_place(key[2]) - _place(e.pitch)) <= 9] for key in extra]
    except (ValueError, IndexError):
        return False
    return all(with_note) and len(extra) <= 3 * len({at[0] for at in with_note})


def heads_of(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], warnings: list[str]):
    """`heads_seen.Heads.vouch`, its pages read when first asked; a page that
    cannot be looked at vouches for nothing."""
    kept: list = []

    def printed(part: str, staff: int, measure: int, onset) -> bool:
        from . import heads_seen, repeat_ink

        try:
            if not kept:
                kept.append(heads_seen.Heads(tree, spans, repeat_ink.load(
                    holder / "first" / "xml", holder / "first" / "pages", spans)))
            return kept[0].vouch(part, staff, measure, onset)
        except Exception as exc:
            said = f"a head was not looked for on the original ({exc})"
            if said not in warnings:
                warnings.append(said)
            return False

    return printed


def reread_settled(tree: ET.ElementTree, doubts: Sequence[Doubt], printed=None) -> int:
    """Answer, in place, the bars read two ways that no longer are: a later
    step wrote the notes the second reading had (a bar written out from its
    repeat sign, a head the drawing has), or the bar stands under a repeat sign
    and the second reading is empty there, which is no reading of it.  On a
    staff of one line a note's place is not asked.  Returns how many.

    `printed(part, staff, measure, onset)`: whether a head of this page stands there
    (`heads_seen`).  Asked where the bar has one note or chord the second reading has
    not: that one is either missed there or invented here."""
    from . import signs

    staves = {(s.part, s.number): {bar.source: bar for bar in s.bars} for s in notes_mod.staves(tree)}
    measures = {part.get("id"): part.findall("measure") for part in tree.getroot().findall("part")}
    under, single = {}, {}
    for part in tree.getroot().findall("part"):
        ones, longer = signs._signed(measures[part.get("id")])
        under[part.get("id")] = ones | {k for first, after, _many in longer for k in range(first, after)}
        lines: dict[int, str] = {}
        for k, measure in enumerate(measures[part.get("id")]):
            for detail in measure.iterfind("attributes/staff-details"):
                lines[int(detail.get("number") or 1)] = detail.findtext("staff-lines") or "5"
            single[(part.get("id"), k)] = {n for n, text in lines.items() if text == "1"}
    settled = 0
    for doubt in doubts:
        if doubt.kind != REREAD_DIFFERS or doubt.resolved or doubt.seen is None or doubt.cause:
            continue
        number = doubt.staff or 1
        bar = staves.get((doubt.part, number), {}).get(doubt.measure)
        if bar is None:
            continue
        keys = [e.key() for e in bar.notes]
        theirs = list(doubt.seen)
        if number in single.get((doubt.part, doubt.measure), ()):
            keys, theirs = [key[:2] for key in keys], [key[:2] for key in theirs]
        if Counter(keys) == Counter(theirs):
            doubt.resolved = SAME_NOW
        elif not theirs and doubt.measure in under.get(doubt.part, ()):
            doubt.resolved = BY_ITS_SIGN
        elif why := _only_less(bar, any(note.find("rest") is not None and int(note.findtext("staff") or 1) == number
                                        for note in measures[doubt.part][doubt.measure].findall("note")), keys, theirs):
            if why == ONLY_LESS and printed is not None:
                over = {key[0] for key in Counter(keys) - Counter(theirs)}
                if len(over) == 1 and not printed(doubt.part, number, doubt.measure, over.pop()):
                    continue
            doubt.resolved = why
        elif len(keys) == len(bar.notes) and number not in single.get((doubt.part, doubt.measure), ()) \
                and _only_strokes(bar, theirs):
            doubt.resolved = ROLLED
        else:
            continue
        doubt.suggestions = []
        settled += 1
    return settled


def _other_clef(apart: int) -> str:
    return (f"{FIRST} read this twice, and the second time it took another clef: every note is the same, "
            f"{abs(apart)} lines and spaces {'lower' if apart > 0 else 'higher'} than in this reading.  If the clef "
            "in this reading is the original's, so are its notes")


def _lines_apart(bar, there) -> int | None:
    """How many lines and spaces higher every note of `bar` is than the same
    note of `there`, where the two hold the same notes at the same times but
    for that; None where they do not."""
    def places(notes) -> list[tuple]:
        return sorted((e.onset, e.duration, 7 * int(e.pitch[-1]) + "CDEFGAB".index(e.pitch.removeprefix("x:")[0])) for e in notes)

    try:
        mine, theirs = places(bar.notes), places(there.notes)
    except (ValueError, IndexError):
        return None
    if not mine or [e[:2] for e in mine] != [e[:2] for e in theirs]:
        return None
    steps = {x[2] - y[2] for x, y in zip(mine, theirs)}
    return steps.pop() if len(steps) == 1 else None


def compare_staves(tree: ET.ElementTree, other: ET.ElementTree,
                   spans, unread: set[int] | frozenset = frozenset(),
                   readings: str | Path | None = None,
                   added: set[str] | frozenset = frozenset(),
                   ) -> tuple[list[Doubt], int, int, list[tuple[str, int, int]]]:
    """Doubts for the bars the engines read differently, how many were
    compared and agreed, and the bars that were not compared at all.

    `unread` is the pages the second engine returned nothing for.  Their bars
    are one doubt per page, not one each: a born-digital part's first page,
    on which Audiveris crashes, came back as 21 "has no bar here at all".

    `readings` is the folder holding the first engine's `pageNNN.reading.json`;
    given, each doubt on a bar carries the engine's confidence in that bar
    (`bar_confidences`), which is what `review_order` sorts by.

    Where the engines found different numbers of staves, the staves that can
    be matched (`_lined_up`) are compared bar by bar as any others and the
    rest are said to be unchecked, a line at a time (`not_checked_doubts`);
    how they were matched is one doubt on the whole file.  The last value
    returned is (part id, staff number, measure index) of every bar of the
    file nothing was compared with: a staff with no match, a page in `unread`.

    `added`: the parts `other` was given to stand beside a later page's
    (`rest_beside`).  They are compared with nothing, and are unchecked on the
    pages that print them.
    """
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    place = {part.get("id"): at for at, part in enumerate(tree.getroot().findall("part"))}
    printed = {(name, m) for name in added for span in spans if span.parts > place[name]
               for m in range(span.first_measure, span.first_measure + span.measures)}
    everything = [(s.part, s.number, bar.source) for s in mine for bar in s.bars
                  if s.part not in added or (s.part, bar.source) in printed]
    out: list[Doubt] = []
    a = [s for s in mine if s.part not in added]
    b = [s for s in theirs if s.part not in added]
    if len(mine) != len(theirs):
        pairs, how = _lined_up(mine, theirs)
        counts = f"{STAVES_COUNTED} {len(mine)} and {len(theirs)} staves"
        if not pairs:
            return [Doubt(
                ENGINES_DIFFER,
                f"{counts}, so no bar could be compared; nothing in this file has been "
                "checked against the other engine",
                suggestions=["check the staves against the original"]),
                *not_checked_doubts(tree, spans, everything,
                                    f"{counts}, and none could be matched with another")
            ], 0, 0, everything
        a, b = [x for x, _ in pairs], [y for _, y in pairs]
        left = [_staff_name(s, mine) for s in mine if all(s is not x for x in a)]
        out.append(Doubt(
            ENGINES_DIFFER,
            f"{counts}; {how}" + (f"; {', '.join(left)} could not be matched and has not "
                                  "been checked against the other engine" if left else ""),
            suggestions=["check the staves against the original"]))
    found, checked = engine_disagreements(a, b)
    for doubt in found:
        page = _page_of(spans, doubt.measure) if doubt.measure is not None else None
        if page in unread:
            continue
        out.append(replace(doubt, page=page))
    on_unread = {m for span in spans if span.page in unread
                 for m in range(span.first_measure, span.first_measure + span.measures)}
    counted = [same for (staff, measure), same in checked.items() if measure not in on_unread]
    compared, agreed = len(counted), sum(counted)
    number_doubts(tree, out)
    if readings is not None:
        _rate(out, mine, spans, Path(readings), tree)
    for span in spans:
        if span.page in unread and span.measures:
            out.append(Doubt(
                ENGINES_DIFFER,
                f"{SECOND} could not read page {span.page}, so none of its "
                f"{span.measures} bar(s) has been checked against a second engine",
                page=span.page,
                suggestions=[f"check page {span.page} against the original bar by bar"]))
    matched = {(s.part, s.number) for s in a}
    unmatched = [bar for bar in everything if bar[:2] not in matched]
    out.extend(doubt for doubt in not_checked_doubts(
        tree, spans, unmatched, f"{SECOND} has no staff that could be matched with this one")
        if doubt.page not in unread)
    unchecked = [bar for bar in everything if bar[:2] not in matched or bar[2] in on_unread]
    return out, max(0, compared), agreed, unchecked



# A clef under which a pitch sits on the line an unpitched note of the same
# name is displayed on: `<display-step>` is written as under a treble clef.
_DISPLAYED_AS = ("G2", "percussion")


def _same_lines(here: notes_mod.Bar, there: notes_mod.Bar) -> bool:
    """Two bars whose notes differ only in being pitched in one and unpitched
    in the other, on the same lines at the same times for the same lengths.

    Nothing else is forgiven, each measured against answer keys first
    (`NOTES.md`, "What the engines differ on"): an accidental, the same line
    under two different clefs and a different length are all bars copisteria
    got wrong more often than not.
    """
    def lines(bar: notes_mod.Bar) -> Counter | None:
        out: Counter = Counter()
        for e in bar.notes:
            if e.pitch.startswith("x:"):
                out[(e.onset, e.duration, e.pitch[2:])] += 1
            elif bar.clef in _DISPLAYED_AS:
                out[(e.onset, e.duration, e.pitch)] += 1
            else:
                return None
        return out

    mine, theirs = lines(here), lines(there)
    return mine is not None and mine == theirs


def _how_written(bar: notes_mod.Bar) -> str:
    kinds = {"unpitched notes" if e.pitch.startswith("x:") else "pitches" for e in bar.notes}
    clef = f"a {bar.clef} clef" if bar.clef else "no clef read"
    return f"{' and '.join(sorted(kinds))} under {clef}"


def _rest_words(bars: int) -> str:
    return "a bar's rest" if bars == 1 else f"{bars} bars of rest"


def engine_disagreements(mine: list[notes_mod.Staff], theirs: list[notes_mod.Staff],
                         ) -> tuple[list[Doubt], dict[tuple[int, int], bool]]:
    """Where the second engine's reading differs from the first's file.

    Bars are paired by `notes.pair_bars`.  A pair whose notes differ is a
    doubt on that bar, as before.  What changes is where the two readings do
    not hold the same bars: consecutive bars with no note on either side --
    rests paired with rests, and rest bars one engine has and the other has
    not -- are taken together, and if the two sides hold a different number
    of bars there, that is **one** doubt at the first of them, naming both
    counts.  Bars with notes that only the second engine has are one doubt at
    the bar of the file they come before.  Neither gets a suggestion: a
    count of bars is not one bar to take across.  A group stops where a page
    starts, since each page is read on its own and one engine may not have
    read the page before.

    A pair that differs only in one engine writing pitches where the other
    writes unpitched notes on the same lines (`_same_lines`) agrees; what was
    read differently there is the clef, and that is one `WRITTEN_DIFFERENTLY`
    doubt at the first such bar of each page, with no suggestion.

    Returns the doubts (measure = index in the file's part) and, for every
    (staff index, measure index) of the file compared, whether it agreed.
    """
    shared = min(len(mine), len(theirs))
    a, b = [s.bars for s in mine[:shared]], [s.bars for s in theirs[:shared]]
    pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches(a),
                                notes_mod.unpitched_as_pitches(b))
    out: list[Doubt] = []
    # Bars holding the same notes written differently, per (staff, page of the file).
    written: dict[tuple[int, int], list[tuple[notes_mod.Bar, notes_mod.Bar]]] = {}
    pages = [0] * (len(a[0]) if a else 0)
    for index in range(1, len(pages)):
        pages[index] = pages[index - 1] + (1 if any(staff[index].new_page for staff in a) else 0)
    checked: dict[tuple[int, int], bool] = {
        (s, index): False for s in range(shared) for index in range(len(a[s]))}
    parts = list(dict.fromkeys(staff.part for staff in mine[:shared]))

    def has_notes(bars, index):
        return any(staff[index].notes for staff in bars)

    def new_page(bars, index):
        return any(staff[index].new_page for staff in bars)

    pending: list[int] = []   # bars only the second engine has, waiting for a bar of the file

    def say_pending(at: int, before: bool):
        if not pending:
            return
        said = [_describe([e for staff in b for e in staff[j].notes]) if has_notes(b, j)
                else _rest_words(1) for j in pending]
        listed = "; ".join(said[:3]) + ("; ..." if len(said) > 3 else "")
        out.append(Doubt(
            ENGINES_DIFFER,
            f"the reading at {SECOND} has {len(pending)} bar(s) "
            f"{'just before' if before else 'just after'} this one that this file does not: "
            f"{listed}",
            part=mine[0].part, measure=a[0][at].source))
        pending.clear()

    # Consecutive pairs with no note on either side make one group.
    groups: list[list[tuple[int | None, int | None]]] = []
    quiet: list[bool] = []
    for i, j in pairs:
        still = (i is None or not has_notes(a, i)) and (j is None or not has_notes(b, j))
        starts = (i is not None and new_page(a, i)) or (j is not None and new_page(b, j))
        if still and quiet and quiet[-1] and not starts:
            groups[-1].append((i, j))
        else:
            groups.append([(i, j)])
            quiet.append(still)

    for group, rests in zip(groups, quiet):
        if rests:
            here = [i for i, _j in group if i is not None]
            there = [j for _i, j in group if j is not None]
            if not here:
                pending.extend(there)
                continue
            say_pending(here[0], before=True)
            if len(here) == len(there):
                for s in range(shared):
                    for index in here:
                        checked[(s, index)] = True
                continue
            for part in parts:
                first = next(a[s][here[0]] for s in range(shared) if mine[s].part == part)
                out.append(Doubt(
                    ENGINES_DIFFER,
                    f"this file has {_rest_words(len(here))} here where the reading at "
                    f"{SECOND} has " + (_rest_words(len(there)) if there else "no bar at all"),
                    part=part, measure=first.source))
            continue
        i, j = group[0]
        if i is None:
            pending.append(j)
            continue
        say_pending(i, before=True)
        for s in range(shared):
            here_bar = a[s][i]
            if j is None:
                if here_bar.notes:
                    out.append(Doubt(
                        ENGINES_DIFFER, f"the reading at {SECOND} has no bar here at all",
                        part=mine[s].part, staff=mine[s].number, measure=here_bar.source))
                continue
            other_bar = b[s][j]
            want = Counter(e.key() for e in here_bar.notes)
            got = Counter(e.key() for e in other_bar.notes)
            if want == got:
                checked[(s, i)] = True
                continue
            if _same_lines(here_bar, other_bar):
                checked[(s, i)] = True
                written.setdefault((s, pages[i]), []).append((here_bar, other_bar))
                continue
            missing = [e for e in here_bar.notes if (want - got)[e.key()] > 0]
            extra = [e for e in other_bar.notes if (got - want)[e.key()] > 0]
            out.append(Doubt(
                ENGINES_DIFFER,
                f"read twice and the two differ: main reading has {_describe(missing)} "
                f"where the reading at {SECOND} has {_describe(extra)}",
                part=mine[s].part, staff=mine[s].number, measure=here_bar.source,
                suggestions=[f"the reading at {SECOND}: {_describe(other_bar.notes)}"]))
    if pending and a and a[0]:
        say_pending(len(a[0]) - 1, before=False)
    # What the engines read differently there is the clef, not the notes: one
    # doubt at the first such bar of a page, not one for every bar.
    for (s, _page), bars in written.items():
        here_bar, other_bar = bars[0]
        count = "this bar holds" if len(bars) == 1 else             f"{len(bars)} bars on this page, this the first, hold"
        out.append(Doubt(
            WRITTEN_DIFFERENTLY,
            f"{count} the same notes on the same lines in both readings, written "
            f"differently: {_how_written(here_bar)} in this file, {_how_written(other_bar)} "
            f"in the second engine's reading at {SECOND}; check the clef against the original",
            part=mine[s].part, staff=mine[s].number, measure=here_bar.source))
    # Bars the file lacks, said at a bar that is a doubt already, go into that
    # doubt: one bar, one thing to look at.
    placed = [d for d in out if d.detail.startswith(dropped_bars.SECOND_HAS)
              and dropped_bars.NOT_HERE in d.detail]
    folded = set()
    for doubt in placed:
        host = next((d for d in out if all(d is not p for p in placed)
                     and d.measure == doubt.measure and d.part == doubt.part), None)
        if host is not None:
            host.detail += f"; and {doubt.detail}"
            folded.add(id(doubt))
    return [d for d in out if id(d) not in folded], checked


# ------------------------------------------- which doubt to look at first
#
# Of the bars the engines differ on, Copisteria is wrong on about half of real
# piano and two thirds of engraved percussion.  Its own confidence in the bar
# is the one thing measured that puts the wrong ones first on both; nothing
# computed from the two readings did (`NOTES.md`, "Which doubt first").

# The decisions Copisteria makes per note or rest that its reading gives a
# probability for, and that decide what is written: what it is, where on the
# staff, when, and whether dotted.
_SURE_OF = ("cls", "pos", "dots")


def bar_confidences(reading: dict, staves: int = 1) -> dict[tuple[int, int], float | None] | None:
    """(staff of the system from 0, bar on the page from 0) -> Copisteria's
    least sure decision about any note or rest in that bar.

    `reading` is its `.reading.json`: measure tokens in the order it writes the
    bars (system, staff, bar, see `systems_from_reading`), each followed by
    what is in that bar.  A bar with no note or rest has None.  None for the
    whole page when its lines do not make up its systems.

    Measured on every engines-differ bar of 93 real piano systems and of 72
    engraved percussion readings against their keys (2026-11-11): within one
    file a wrong bar is ranked above a right one 0.785 of the time on piano,
    0.635 on clean percussion and 0.633 on a simulated photocopy.  The least
    sure decision did as well as the sum of doubt over the bar (0.765, 0.686,
    0.631) and better than any one decision alone.
    """
    from .recognize.engines import systems_from_reading

    counts = systems_from_reading(reading, staves)
    if not counts:
        return None
    bars: list[tuple[int, int]] = []
    at = 0
    for count in counts:
        bars.extend((staff, at + bar) for staff in range(staves) for bar in range(count))
        at += count
    out: dict[tuple[int, int], float | None] = {key: None for key in bars}
    current = None
    measures = iter(bars)
    for token in (reading.get("tokens") or {}).values():
        if (token.get("cls") or {}).get("v") == "measure":
            current = next(measures, None)
            continue
        if current is None or "onset_p" not in token:   # not a note or a rest
            continue
        said = [token.get("onset_p")] + [(token.get(name) or {}).get("p") for name in _SURE_OF]
        said = [float(p) for p in said if isinstance(p, (int, float))]
        if said:
            held = out[current]
            out[current] = min(said) if held is None else min(held, min(said))
    return out


def _rate(doubts: list[Doubt], staves, spans, readings: Path,
          tree: ET.ElementTree | None = None) -> None:
    """Give each engines-differ doubt on a bar the first engine's confidence.

    The reading holds the bars the page prints; the file writes a rest of N
    bars as N measures, so the two are lined up through `witness.printed_bars`
    (every part must print the same bars, or the page is left without)."""
    from .witness import printed_bars

    where = {(staff.part, staff.number): index for index, staff in enumerate(staves)}
    parts = tree.getroot().findall("part") if tree is not None else []
    for span in spans:
        from .recognize.engines import page_file

        path = page_file(readings, span.page, ".reading.json")
        if path is None:
            continue
        try:
            sure = bar_confidences(json.loads(path.read_text(encoding="utf-8")), len(staves))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
        printed = [printed_bars(part, span.first_measure, span.measures) for part in parts]
        if printed and all(p == printed[0] for p in printed):
            bars = printed[0]
        else:
            bars = list(range(span.first_measure, span.first_measure + span.measures))
        # The file's bars are the reading's only if there are as many of them.
        if not sure or len(sure) != len(bars) * len(staves):
            continue
        on_page = {measure: at for at, measure in enumerate(bars)}
        for doubt in doubts:
            if doubt.kind not in (ENGINES_DIFFER, REREAD_DIFFERS) or doubt.page != span.page \
                    or doubt.measure is None:
                continue
            if doubt.measure not in on_page:
                continue
            value = sure.get((where.get((doubt.part, doubt.staff or 1), -1), on_page[doubt.measure]))
            if value is not None:
                doubt.confidence = round(value, 4)


def review_order(doubts: Sequence[Doubt]) -> list[int]:
    """Every doubt's index, the one to look at first first.

    One order over every kind since 2026-11-13, and decided in one place:
    `review.order`, where the groups and the measurement are.  It used to
    order the engines-differ bars alone and leave every other doubt where the
    sidecar had it, which put the words and the notes on the file first.
    """
    return review.order(doubts)


READ_AGAIN = "read this bar differently"


def second_reading_marks(tree: ET.ElementTree, again: ET.ElementTree,
                         doubts: Sequence[Doubt]) -> tuple[int, int]:
    """Say on each engines-differ doubt on a bar whether the first engine's
    own second reading of the page differs there.  Returns (differing, marked).

    `tree` is the file as the first engine wrote it and `again` the same
    engine's other reading (Copisteria with its small detector), joined the
    same way.  Nothing is taken from the second reading and no doubt is added:
    the mark is what `review_order` puts first, and the bar's detail says so.

    Measured against the keys on 2026-11-12 (`NOTES.md`, "Reading a page twice
    with Copisteria"), on the bars the engines differ on: a wrong bar is ranked
    above a right bar of the same file 0.83 / 0.77 of the time on sixteen
    generated cases (clean / photocopy) with the differing bars first and the
    confidence after, against 0.57 / 0.38 for the confidence alone, and 0.73 /
    0.78 against 0.63 / 0.61 on 28 engraved percussion pieces.  On the files
    as written, among the bars still open once `take_fuller_bars` and
    `take_second_readings` have run: 0.69 against 0.56 and 0.70 / 0.75 against
    0.62 / 0.60, and no change on the clean generated cases (16 bars open).
    On 100 real piano systems, offline on the cached readings: 0.78 against
    0.70; of 386 open bars it marks, the second reading differs on 157 and
    114 of those are wrong, against 46 of the 229 it agrees on.
    A bar only the second reading points at is not listed: of those, 0 of 29
    were wrong on generated music and 10 of 207 on percussion.  Bars are
    paired by `notes.pair_bars`; a second reading with other staves marks
    nothing.
    """
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(again)
    if not mine or len(mine) != len(theirs):
        return 0, 0
    a, b = [s.bars for s in mine], [s.bars for s in theirs]
    pairs = {i: j for i, j in notes_mod.pair_bars(a, b) if i is not None}
    differs: dict[tuple[str, int], dict[int, bool]] = {}
    for index, staff in enumerate(mine):
        for i, bar in enumerate(staff.bars):
            j = pairs.get(i)
            same = j is not None and j < len(b[index]) and                 Counter(e.key() for e in bar.notes) == Counter(e.key() for e in b[index][j].notes)
            differs.setdefault((staff.part, bar.source), {})[staff.number] = not same
    differing = marked = 0
    for doubt in doubts:
        if doubt.kind != ENGINES_DIFFER or doubt.measure is None or doubt.part is None:
            continue
        found = differs.get((doubt.part, doubt.measure))
        if not found or (doubt.staff is not None and doubt.staff not in found):
            continue
        doubt.reread_differs = any(found.values()) if doubt.staff is None else found[doubt.staff]
        marked += 1
        if doubt.reread_differs:
            differing += 1
            doubt.detail += (f"; {FIRST}, reading the original again with its other detector, "
                             f"{READ_AGAIN} from its first reading")
    return differing, marked


_OTHER_READING = re.compile(r"the reading at (\S+): (.*)$", re.S)
_READINGS_DIFFER = re.compile(r"main reading has (.*) where the reading at \S+ has (.*)$", re.S)
OWN_READING = "exactly this file's bar"


def _said(text: str) -> Counter:
    """The notes of a bar as `_describe` writes them, counted."""
    text = text.strip()
    return Counter() if text == "(empty)" else Counter(text.split())


def checker_marks(tree: ET.ElementTree, other: ET.ElementTree, said: Sequence[Doubt],
                  doubts: Sequence[Doubt]) -> tuple[int, int]:
    """Say on each engines-differ doubt on a bar how many of the second
    engine's *other* readings of the page hold exactly the file's bar.
    Returns (bars where one does, bars marked).

    `other` is the second engine's file and `said` the doubts of its own run:
    it is read several ways, and where two of its readings differ in a bar its
    sidecar holds the other reading's notes.  The reading it settled on is not
    the file's bar, or the bar would not be a doubt; one it did not settle on
    may be, and then the second engine is not of one mind and the difference
    is weak evidence against the file.  Where its own vote put another
    reading's bar in (`combine`), the main reading it replaced is counted too,
    rebuilt from what the sidecar says differed.

    Measured against the keys on 2026-11-13 (`NOTES.md`, "The checker's side
    of a difference"), among the bars still open: on 100 real piano systems
    the file's bar was right in 32 of 34 such bars, where 42 % of all open
    bars were wrong; on engraved percussion, generated music and the repeat
    cases, clean and photocopied, in 86 of 87 (67 of 67, 9 of 9, 10 of 11).
    Where the first engine's own second reading agreed with its first as
    well, 30 of 31 and 79 of 79; where it differed, 9 of 11.  So in
    `review_order` such a bar goes last among the bars the second reading
    does not put first, and its detail says what was found.  It stays listed
    and open: the piano bars say it is not certain, and the benchmark figures
    are a ceiling.  A bar the file holds empty is not marked: nothing read
    twice is not a bar read twice, and both such bars on the repeat cases
    were wrong.  Nothing else from the checker's side was worth an order on
    every set: whether its readings agree with each other, whether its bar
    adds up, whether its own vote put the bar in, the kind of difference, the
    page's agreement.

    Bars are paired as `engine_disagreements` pairs them.  No note changes and
    no doubt is added or removed.
    """
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if not mine or len(mine) != len(theirs):
        return 0, 0
    a, b = [s.bars for s in mine], [s.bars for s in theirs]
    pairs = {i: j for i, j in notes_mod.pair_bars(notes_mod.unpitched_as_pitches(a),
                                                  notes_mod.unpitched_as_pitches(b))
             if i is not None and j is not None}
    where = {(staff.part, staff.number): index for index, staff in enumerate(mine)}
    readings: dict[tuple, list[Doubt]] = {}
    voted = set()
    for doubt in said:
        if doubt.kind != READINGS_DISAGREE or doubt.measure is None:
            continue
        if doubt.resolved:
            voted.add((doubt.part, doubt.measure))
        elif doubt.staff is not None:
            readings.setdefault((doubt.part, doubt.measure, doubt.staff), []).append(doubt)
    agreeing = marked = 0
    for doubt in doubts:
        if doubt.kind != ENGINES_DIFFER or doubt.measure is None or doubt.staff is None:
            continue
        s = where.get((doubt.part, doubt.staff))
        j = pairs.get(doubt.measure)
        if s is None or j is None or doubt.measure >= len(a[s]) or j >= len(b[s]):
            continue
        here = _said(_describe(a[s][doubt.measure].notes))
        if not here:   # nothing read twice is not a bar read twice
            continue
        there = (theirs[s].part, b[s][j].source)
        count, first_counted = 0, there not in voted
        for reading in readings.get((*there, theirs[s].number), []):
            found = next((m for m in map(_OTHER_READING.match, reading.suggestions) if m), None)
            if found is None:
                continue
            held = _said(found.group(2))
            count += held == here
            differed = _READINGS_DIFFER.search(reading.detail)
            if not first_counted and differed:   # the main reading its vote replaced
                first_counted = True
                count += held - _said(differed.group(2)) + _said(differed.group(1)) == here
        doubt.checker_agrees = count
        marked += 1
        if count:
            agreeing += 1
            doubt.detail += (f"; {count} of {SECOND}'s other readings of the original "
                             f"{'is' if count == 1 else 'are'} {OWN_READING}")
    return agreeing, marked


def _unpitched_notes(part: ET.Element) -> list[dict[tuple, ET.Element]]:
    """Per measure: (staff, onset, line on the staff) -> the unpitched note."""
    out: list[dict[tuple, ET.Element]] = []
    divisions = 1
    for measure in part.findall("measure"):
        text = measure.findtext("attributes/divisions")
        if text:
            divisions = int(float(text)) or 1
        here: dict[tuple, ET.Element] = {}
        now = previous = 0
        for node in measure:
            if node.tag == "backup":
                now -= int(float(node.findtext("duration") or 0))
            elif node.tag == "forward":
                now += int(float(node.findtext("duration") or 0))
            elif node.tag == "note":
                if node.find("grace") is not None:
                    continue
                if node.find("chord") is None:
                    previous = now
                    now += int(float(node.findtext("duration") or 0))
                spot = node.find("unpitched")
                if spot is not None:
                    key = (node.findtext("staff") or "1", Fraction(previous, divisions),
                           spot.findtext("display-step"), spot.findtext("display-octave"))
                    here.setdefault(key, node)
        out.append(here)
    return out


def copy_noteheads(tree: ET.ElementTree, other: ET.ElementTree) -> int:
    """Give a note the second engine's notehead where both read it in one place.

    Only a note both engines put at the same time on the same line of a bar they
    line up on.  A note only the first engine read keeps its round head.

    Not an `inverted triangle`: Audiveris writes one where the page prints
    none (79 and 459 times in the held-out percussion caches, 0 printed).
    `noteheads.as_printed` writes a triangle the reader sees on the page.
    """
    mine, theirs = tree.getroot().findall("part"), other.getroot().findall("part")
    a, b = notes_mod.staves(tree), notes_mod.staves(other)
    if len(mine) != len(theirs) or len(a) != len(b):
        return 0
    copied = 0
    pairs = notes_mod.align([s.bars for s in a], [s.bars for s in b])
    for part, source in zip(mine, theirs):
        wanted = _unpitched_notes(part)
        given = _unpitched_notes(source)
        first = next(i for i, s in enumerate(a) if s.part == part.get("id"))
        second = next(i for i, s in enumerate(b) if s.part == source.get("id"))
        for i, j in pairs:
            if i is None or j is None or i >= len(a[first].bars) or j >= len(b[second].bars):
                continue
            here, there = a[first].bars[i].source, b[second].bars[j].source
            for key, note in wanted[here].items():
                witness = given[there].get(key)
                head = witness.find("notehead") if witness is not None else None
                if head is None or note.find("notehead") is not None                         or (head.text or "").strip() == "inverted triangle":
                    continue
                at = sum(1 for child in note if child.tag in _BEFORE_NOTEHEAD)
                note.insert(at, copy.deepcopy(head))
                copied += 1
    return copied


# ------------------------------------------- what copisteria saw printed
#
# Copisteria keeps what it detected on each page (`pageNNN.dets_*.json`, a list
# of {cls, xyxy, conf}), and those detections are a witness from the image
# that its MusicXML can be held against.  Only time and key signatures are:
# clefs were measured the same way and came out with more false alarms than
# true ones (see `printed_signature_doubts`).

_TIME_CLASS = re.compile(r"meterSig_(\d+)_(\d+)$")
_KEY_CLASS = re.compile(r"keySig_(\d+)([sf]?)$")


def _detections(pages: Path, page: int) -> list[dict] | None:
    from .recognize.engines import page_file

    found = page_file(Path(pages), page, ".dets_*.json")
    if found is None:
        return None
    try:
        dets = json.loads(found.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return [d for d in dets if isinstance(d, dict) and len(d.get("xyxy", ())) == 4] \
        if isinstance(dets, list) else None


def _middle(box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _staff_rows(dets: list[dict]) -> list[tuple[float, float]]:
    """Each staff as the vertical extent of its clefs, top to bottom."""
    rows: list[tuple[float, float]] = []
    for box in sorted((d["xyxy"] for d in dets if d.get("cls", "").startswith("clef_")),
                      key=lambda b: _middle(b)[1]):
        middle = _middle(box)[1]
        if rows and rows[-1][0] <= middle <= rows[-1][1]:
            rows[-1] = (min(rows[-1][0], box[1]), max(rows[-1][1], box[3]))
        else:
            rows.append((box[1], box[3]))
    return rows


def _row_of(box, rows) -> int:
    middle = _middle(box)[1]
    return min(range(len(rows)), key=lambda r: abs((rows[r][0] + rows[r][1]) / 2 - middle))


def _opening(box, row, dets) -> bool:
    """Part of the group a line opens with: after the clef, before any barline."""
    top, bottom = row
    clefs = [d["xyxy"] for d in dets if d.get("cls", "").startswith("clef_")
             and top <= _middle(d["xyxy"])[1] <= bottom]
    lead = min(clefs, key=lambda c: c[0]) if clefs else None
    if lead is None or lead[0] >= box[0] or box[0] - lead[2] >= 3 * (box[3] - box[1]):
        return False
    height = bottom - top
    return not any(d.get("cls", "").startswith("barLine")
                   and top - height <= _middle(d["xyxy"])[1] <= bottom + height
                   and lead[2] < _middle(d["xyxy"])[0] < box[0] for d in dets)


def _courtesy(box, row, dets) -> bool:
    """A signature at the end of a line, announcing the next one.

    Taken for a change, the one at the end of a vibraphone line, read 1/4 at
    0.40 where it printed 4/4, was a doubt; so was the one closing the last
    line of a page, which put a change on the page before the one it is on.
    """
    if _opening(box, row, dets):
        return False
    top, bottom = row
    height = bottom - top
    return not any(
        top - height <= _middle(d["xyxy"])[1] <= bottom + height and _middle(d["xyxy"])[0] > box[2]
        for d in dets if not d.get("cls", "").startswith(("meterSig", "keySig", "measure", "clef")))


def _systems_of(dets, rows, staves: int, systems: int) -> list[int] | None:
    """The system each staff row of a page is in, where its systems do not all
    have the piece's `staves` staves; None where that cannot be told.

    A part for two players prints the second staff only where it differs.  Counted
    two by two, its single lines were taken for the other half of the line before,
    and the page's time signatures stood in another order than the file's: 40
    questions on one part, none of them true (2027-01-02).  Copisteria says how many systems
    it found, so as many staves as are left over hang on the one above them, and
    those are the ones whose barlines stand under its barlines."""
    joins = len(rows) - systems
    if systems < 1 or joins < 0 or staves < 2:
        return None
    lines: list[list[float]] = [[] for _ in rows]
    for d in dets:
        if str(d.get("cls", "")).startswith("barLine") and float(d.get("conf", 0)) >= 0.5:
            lines[_row_of(d["xyxy"], rows)].append(_middle(d["xyxy"])[0])
    near = 0.15 * sum(bottom - top for top, bottom in rows) / len(rows)

    def alike(a, b):
        """How many of two rows' barlines stand over each other, of all there are."""
        both = sum(any(abs(x - y) <= near for y in b) for x in a) + sum(any(abs(x - y) <= near for x in a) for y in b)
        return both / max(1, len(a) + len(b))

    order = sorted(range(1, len(rows)), key=lambda k: -alike(lines[k - 1], lines[k]))
    hangs: set[int] = set()
    for k in order:
        if len(hangs) == joins:
            break
        run = 1
        while k - run in hangs:
            run += 1
        below = 1
        while k + below in hangs:
            below += 1
        if run + below <= staves and alike(lines[k - 1], lines[k]) >= 0.6:
            hangs.add(k)
    if len(hangs) != joins:
        return None
    out = [0]
    for k in range(1, len(rows)):
        out.append(out[-1] + (k not in hangs))
    return out


def _printed_times(dets, rows, staves, systems: Sequence[int] | None = None) -> list[tuple[int, tuple[int, int]]]:
    """(line, metre) of each time signature printed, in reading order.

    Every staff of a system prints it; those level with each other are one
    signature, and the staves vote on what it says.  `systems`: the system of
    each row, where they are not all of `staves` (`_systems_of`).
    """
    found = []
    for d in dets:
        match = _TIME_CLASS.match(d.get("cls", ""))
        if not match:
            continue
        row = _row_of(d["xyxy"], rows)
        if _courtesy(d["xyxy"], rows[row], dets):
            continue
        line, place = divmod(row, staves) if systems is None else (systems[row], row)
        found.append((line, place, _middle(d["xyxy"])[0], (int(match[1]), int(match[2]))))
    near = sum(bottom - top for top, bottom in rows) / len(rows)
    out = []
    for line in sorted({f[0] for f in found}):
        groups: list[list] = []
        for item in sorted((f for f in found if f[0] == line), key=lambda f: f[2]):
            if groups and item[2] - groups[-1][-1][2] <= near:
                groups[-1].append(item)
            else:
                groups.append([item])
        for group in groups:
            said = [f[3] for f in sorted(group, key=lambda f: f[1])]
            out.append((line, max(said, key=lambda v: (said.count(v), -said.index(v)))))
    return out


def _printed_keys(dets, rows, staves) -> list[list[tuple[int, int]]]:
    """Per staff of a system: (line, fifths, implied) of each key signature
    printed, `implied` where a line opens with none read and so is in C.

    That is how C is printed -- but only if the lines either side do not
    agree on another key, and those may be on the pages either side, so
    `_unimplied` judges it over the whole piece.
    """
    keys: dict[int, list[tuple[float, int, bool]]] = {}
    for d in dets:
        match = _KEY_CLASS.match(d.get("cls", ""))
        if not match:
            continue
        row = _row_of(d["xyxy"], rows)
        if _courtesy(d["xyxy"], rows[row], dets):
            continue
        fifths = -int(match[1]) if match[2] == "f" else int(match[1])
        opens = _opening(d["xyxy"], rows[row], dets)
        keys.setdefault(row, []).append((d["xyxy"][0], fifths, opens))
    out: list[list[tuple[int, int, bool]]] = [[] for _ in range(staves)]
    for row in range(len(rows)):
        here = sorted(keys.get(row, []))
        said = [] if here and here[0][2] else [(row // staves, 0, True)]
        for _x, fifths, _o in here:
            if not said or said[-1][1] != fifths:
                said.append((row // staves, fifths, False))
        out[row % staves].extend(said)
    return out


def _unimplied(said: list[tuple]) -> list[tuple]:
    """A staff's printed keys, (..., fifths, implied) in reading order, less
    the lines in C only because no key was read on them where the lines
    either side agree on another key: one missed detection on a vibraphone
    line in one flat is not a line in C."""
    return [item[:-1] for k, item in enumerate(said)
            if not (item[-1] and 0 < k < len(said) - 1
                    and said[k - 1][-2] == said[k + 1][-2] != item[-2])]


def _collapse(items: list, value) -> list:
    out = []
    for item in items:
        if not out or value(out[-1]) != value(item):
            out.append(item)
    return out


def _metre(node: ET.Element) -> tuple[int, int] | None:
    try:
        return int(node.findtext("beats")), int(node.findtext("beat-type"))
    except (TypeError, ValueError):
        return None


def _key_name(fifths: int) -> str:
    if fifths == 0:
        return "no sharps or flats"
    count = abs(fifths)
    return f"{count} {'sharp' if fifths > 0 else 'flat'}{'s' if count > 1 else ''}"


def _line_starts(part: ET.Element, span: PageRead) -> list[int]:
    measures = part.findall("measure")
    out = []
    for index in range(span.first_measure, min(span.first_measure + span.measures, len(measures))):
        mark = measures[index].find("print")
        if index == span.first_measure or (mark is not None and "yes" in (
                mark.get("new-system"), mark.get("new-page"))):
            out.append(index)
    return out


def _compare(mine: list[tuple], printed: list[tuple], place, say) -> dict:
    """Line the file's sequence of signatures up with the page's.

    `mine` is (measure, page, value), `printed` (page, line, value), both
    already collapsed.  `place(page, line)` is the measure a line starts at,
    or None; `say(kind, measure, page, have, want, where)` makes the doubt.
    Returns what the page prints at each of the file's signatures.
    """
    paper = {}
    have, want = [m[2] for m in mine], [p[2] for p in printed]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=have, b=want, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                measure, page, value = mine[i1 + k]
                paper[measure] = value
                if page != printed[j1 + k][0]:
                    say("page", measure, page, value, value, printed[j1 + k][0])
            continue
        for k in range(i1, i2):
            measure, page, value = mine[k]
            seen = want[j1 + min(k - i1, j2 - j1 - 1)] if op == "replace" else \
                (want[j1 - 1] if j1 > 0 else None)
            paper[measure] = seen
            if seen != value:
                say(op, measure, page, value, seen, None)
        for j in range(j1 + (i2 - i1), j2):
            page, line, value = printed[j]
            say("insert", place(page, line), page, None, value, line)
    return paper


def printed_signature_doubts(tree: ET.ElementTree, spans: Sequence[PageRead],
                             pages: str | Path) -> list[Doubt]:
    """Time and key signatures the file has that the page does not print.

    On a born-digital percussion part copisteria wrote 6/4 at two bars where
    the page prints 12/8: same length, so nothing adds up wrong, and the engine
    that would have disagreed had crashed on the page.  Its own detections had
    seen what was printed.  The order of signatures on the page is compared
    with the order in the file — not each one placed in a bar, which needs
    every system found — and where they differ the doubt carries what the page
    prints.  A signature the file marks `print-object="no"` is not printed, so
    the page's last one is still in force there, and one that differs from it
    is listed.  Nothing in the file is changed.

    Measured on 44 engraved percussion pieces, each read clean and as a
    simulated photocopy, against their answer keys (2026-11-11).  Time, clean:
    4 doubts, all right, 3 of 5 wrong stretches found (missed: a pickup bar
    written as a hidden 1/4, before anything is printed, and one bar the key
    lines up badly).  Photocopy: 13 doubts, 8 right against the key, 4 on bars
    the key does not have (bars read twice, a bar on the wrong page), 1 with
    no bar to name (a 6/4 the file lacks); none wrong; 7 of 7 found.  Keys:
    1 and 4 doubts, all right, every wrong key found.  The real part: both 6/4
    bars, nothing else.  Clefs, the same way, came to 4 right against 9 wrong
    on clean (octave clefs, mid-line changes) and are not checked.
    """
    parts = tree.getroot().findall("part")
    if not parts:
        return []
    counts = [max([int(s.text) for s in part.iter("staves") if (s.text or "").strip().isdigit()]
                  or [1]) for part in parts]
    staves = sum(counts)
    read: dict[int, tuple[list[dict], list]] = {}
    mixed: dict[int, list[int]] = {}       # page -> the system of each row, where they have not all the staves
    for span in spans:
        dets = _detections(Path(pages), span.page) if span.measures else None
        rows = _staff_rows(dets) if dets else []
        systems = _systems_read(Path(pages), span.page) if rows and staves > 1 else None
        if systems and systems * staves != len(rows):
            at = _systems_of(dets, rows, staves, systems)
            if at is None:
                continue
            mixed[span.page] = at
            read[span.page] = (dets, rows)
        elif rows and len(rows) % staves == 0:
            read[span.page] = (dets, rows)
    used = [span for span in spans if span.page in read]
    if not used:
        return []
    out: list[Doubt] = []
    first = parts[0]
    numbers = [m.get("number", "") for m in first.findall("measure")]
    lines = {span.page: (_line_starts(first, span), mixed[span.page][-1] + 1 if span.page in mixed
                         else len(read[span.page][1]) // staves) for span in used}

    def place(page, line):
        starts, count = lines[page]
        return starts[line] if len(starts) == count and line is not None else None

    out.extend(_time_doubts(first, used, read, staves, place, numbers, mixed))
    # Which of the piece's staves a line of fewer is, is not known: nothing is said of its keys.
    out.extend(_key_doubts(parts, counts, [span for span in used if span.page not in mixed], read, staves, place))
    number_doubts(tree, out)
    return out


def _systems_read(pages: Path, page: int) -> int | None:
    """How many systems copisteria's reading of a page says it has."""
    from .recognize.engines import page_file

    path = page_file(pages.parent / "xml", page, ".reading.json")
    try:
        said = json.loads(path.read_text(encoding="utf-8")).get("systems") if path is not None else None
    except (OSError, ValueError):
        return None
    return said if isinstance(said, int) else None


def _time_doubts(part, spans, read, staves, place, numbers, mixed=None) -> list[Doubt]:
    measures = part.findall("measure")
    mine, printed = [], []   # (measure, page, metre, shown) / (page, line, metre)
    for span in spans:
        dets, rows = read[span.page]
        for index in range(span.first_measure,
                           min(span.first_measure + span.measures, len(measures))):
            for node in measures[index].findall("attributes/time"):
                metre = _metre(node)
                if metre:
                    mine.append((index, span.page, metre, node.get("print-object") != "no"))
        printed.extend((span.page, line, metre)
                       for line, metre in _printed_times(dets, rows, staves, (mixed or {}).get(span.page)))
    printed = _collapse(printed, lambda p: p[2])

    def text(metre):
        return f"{metre[0]}/{metre[1]}"

    def in_force(measure, page):
        if measure is not None:
            return next((m[2] for m in reversed(mine) if m[0] <= measure), None)
        span = next(s for s in spans if s.page == page)
        held = {in_force(i, page) for i in range(span.first_measure,
                                                 span.first_measure + span.measures)}
        return held.pop() if len(held) == 1 else None

    out: list[Doubt] = []

    def say(op, measure, page, have, want, where):
        if op == "insert" and in_force(measure, page) == want:
            return   # the file has it, only not marked as printed
        if want is None:
            return   # nothing printed before it: a page that starts mid-piece
        if op == "replace":
            detail = (f"the reading has a {text(have)} time signature here; "
                      f"the original prints {text(want)}")
        elif op == "delete":
            detail = (f"the reading writes a {text(have)} time signature here and the original "
                      f"prints no change of time here; {text(want)} is still in force")
        elif op == "page":
            detail = (f"the reading has its {text(have)} time signature on page {page} and the original "
                      f"prints it on page {where}: a bar may be on the wrong page")
        else:
            detail = (f"the original prints a {text(want)} time signature on page {page}"
                      + (f", line {where + 1}" if where is not None else "")
                      + " that the reading does not have")
        out.append(Doubt(PRINTED, detail, page=page, measure=measure,
                         number=numbers[measure] if measure is not None else None,
                         suggestions=["check which page this bar is on in the original"]
                         if op == "page" else [f"time signature {text(want)}"]))

    paper = _compare(_collapse([m[:3] for m in mine if m[3]], lambda m: m[2]),
                     printed, place, say)
    last = None
    starts = {span.first_measure for span in spans}
    for measure, page, metre, shown in mine:
        if shown:
            last = paper.get(measure, metre)
            continue
        held = last
        if measure in starts:
            earlier = [p[2] for p in printed if p[0] < page]
            held = earlier[-1] if earlier else last
        if held is not None and metre != held:
            out.append(Doubt(
                PRINTED, f"the reading changes the time to {text(metre)} here without printing "
                f"it, and the original prints no change here; {text(held)} is still in force",
                page=page, measure=measure, number=numbers[measure],
                suggestions=[f"time signature {text(held)}"]))
    return out


def _key_doubts(parts, counts, spans, read, staves, place) -> list[Doubt]:
    mine: list[list[tuple]] = [[] for _ in range(staves)]
    printed: list[list[tuple]] = [[] for _ in range(staves)]
    owner = [(part.get("id", ""), n + 1) for part, count in zip(parts, counts)
             for n in range(count)]
    for span in spans:
        dets, rows = read[span.page]
        at = 0
        for part, count in zip(parts, counts):
            measures = part.findall("measure")
            for index in range(span.first_measure,
                               min(span.first_measure + span.measures, len(measures))):
                for node in measures[index].findall("attributes/key"):
                    try:
                        fifths = int(node.findtext("fifths"))
                    except (TypeError, ValueError):
                        continue
                    which = node.get("number")
                    for n in ([int(which) - 1] if which and which.isdigit() else range(count)):
                        if 0 <= n < count:
                            mine[at + n].append((index, span.page, fifths))
            at += count
        for staff, said in enumerate(_printed_keys(dets, rows, staves)):
            printed[staff].extend((span.page, line, fifths, implied)
                                  for line, fifths, implied in said)
    printed = [_unimplied(said) for said in printed]
    out: list[Doubt] = []
    for staff in range(staves):
        part_id, number = owner[staff]

        def say(op, measure, page, have, want, where):
            if want is None:
                return   # nothing printed before it
            if op == "replace":
                detail = (f"the reading has {_key_name(have)} in the key signature here; "
                          f"the original prints {_key_name(want)}")
            elif op == "delete":
                detail = (f"the reading changes the key to {_key_name(have)} here and the original "
                          f"prints no change of key; {_key_name(want)} is still in force")
            elif op == "page":
                detail = (f"the reading changes the key to {_key_name(have)} on page {page} and "
                          f"the original does on page {where}: a bar may be on the wrong page")
            else:
                held = next((m[2] for m in reversed(mine[staff])
                             if measure is not None and m[0] <= measure), None)
                if measure is None or held == want:
                    return   # unplaced, or the file has it there already
                detail = (f"the original prints a key signature of {_key_name(want)} on page "
                          f"{page}, line {where + 1}, that the reading does not have")
            out.append(Doubt(PRINTED, detail, page=page, part=part_id, staff=number,
                             measure=measure,
                             suggestions=["check which page this bar is on in the original"]
                             if op == "page" else [f"key signature {_key_name(want)}"]))

        _compare(_collapse(mine[staff], lambda m: m[2]),
                 _collapse(printed[staff], lambda p: p[2]), place, say)
    return out


# ------------------------------------------- the key signature, as printed


def key_lines(tree: ET.ElementTree, spans: Sequence[PageRead], pages: str | Path,
              other: ET.ElementTree | None = None,
              other_spans: Sequence[PageRead] = ()) -> list:
    """Each line of each page as `frame.keys_as_printed` wants it: the key
    signature every staff opens with in the first engine's detections, and the
    key the second engine's file (`other`, its pages `other_spans`) has on
    every staff of the same line of the same page.

    A page is left out when its clefs are not a whole number of the file's
    systems or the file has another number of lines on it: which bars a line
    holds is then not known.  A staff's signature is the one value its opening
    boxes at `witness.SEEN` or over say; a box anywhere else on the line that
    is not a courtesy signature at its end, at any confidence, makes the line
    not plain.  The second engine's key is None unless its file has the same
    number of lines on the page and one key on every staff at the line's
    first bar.
    """
    from . import frame, witness

    parts = tree.getroot().findall("part")
    if not parts:
        return []
    staves = sum(max([int(s.text) for s in part.iter("staves") if (s.text or "").strip().isdigit()]
                     or [1]) for part in parts)
    theirs = notes_mod.staves(other) if other is not None else []
    their_first = other.getroot().find("part") if other is not None else None
    out = []
    for span in spans:
        dets = _detections(Path(pages), span.page) if span.measures else None
        rows = _staff_rows(dets) if dets else []
        starts = _line_starts(parts[0], span)
        if not rows or len(rows) % staves or len(starts) != len(rows) // staves:
            continue
        opening: dict[int, set[int]] = {}
        elsewhere: set[int] = set()
        for d in dets:
            match = _KEY_CLASS.match(d.get("cls", ""))
            if not match:
                continue
            row = _row_of(d["xyxy"], rows)
            if _opening(d["xyxy"], rows[row], dets):
                if float(d.get("conf") or 0) >= witness.SEEN:
                    opening.setdefault(row, set()).add(
                        -int(match[1]) if match[2] == "f" else int(match[1]))
            elif not _courtesy(d["xyxy"], rows[row], dets):
                elsewhere.add(row // staves)
        second: list[int | None] = [None] * len(starts)
        there = next((s for s in other_spans if s.page == span.page), None)
        if there is not None and their_first is not None and theirs:
            their_starts = _line_starts(their_first, there)
            if len(their_starts) == len(starts):
                for k, start in enumerate(their_starts):
                    held = set()
                    for staff in theirs:
                        at = [bar for bar in staff.bars if bar.source <= start]
                        held.add(at[-1].key if at else None)
                    if len(held) == 1 and None not in held:
                        second[k] = held.pop()
        ends = [*starts[1:], span.first_measure + span.measures]
        for k, start in enumerate(starts):
            seen = [opening.get(k * staves + s, set()) for s in range(staves)]
            out.append(frame.Line(
                page=span.page, first=start, measures=ends[k] - start,
                printed=tuple(next(iter(v)) if len(v) == 1 else None for v in seen),
                second=second[k], plain=k not in elsewhere))
    return out


def set_keys(tree: ET.ElementTree, spans: Sequence[PageRead], pages: str | Path,
             other: ET.ElementTree, other_spans: Sequence[PageRead], witness: str = SECOND,
             ) -> tuple[ET.ElementTree, list[Doubt]]:
    """The file with each line's key signature set to the one the page prints
    where every staff prints it and the second engine read it too, and the
    doubts that say so (`frame.keys_as_printed`, which has the rule and the
    measurements; `key_lines` reads the page).  On a copy: the tree given is
    returned untouched where nothing is set."""
    from . import frame

    trial = copy.deepcopy(tree)
    found = frame.keys_as_printed(trial, key_lines(tree, spans, pages, other, other_spans), witness)
    if not found:
        return tree, []
    return trial, [Doubt(**d) for d in found]


# ------------------------------------------------- the one bar that is taken
#
# Measured against every answer key on 2026-11-12 (`NOTES.md`, "Where the wrong
# notes come from"): an oracle choosing the better engine bar by bar would add
# 478 right notes to the 16,693 of 18,319 on engraved percussion and 170 to the
# 4,911 of 5,691 on real piano systems.  Of the rules tried that use no answer
# key, this is the one that was better on every set.

_FAILED_READING = re.compile(r"page (\d+) \((\S+) reading\): ")
TOOK = f"used the bar {SECOND} read"


def settled_bars(check: TranscribeResult, other: ET.ElementTree) -> set[tuple[str, int]]:
    """(part id, measure index) of the second engine's bars that it read more
    than once and the same every time.

    `check` is its run and `other` the file it wrote.  A page of which fewer
    than two readings came back has no settled bar: one reading agreeing with
    itself is not agreement.
    """
    failed: Counter = Counter()
    for line in check.warnings:
        found = _FAILED_READING.match(line)
        if found:
            failed[int(found.group(1))] += 1
    differed = {(d.part, d.measure) for d in check.doubts
                if d.kind == READINGS_DISAGREE and d.measure is not None}
    parts = [part.get("id", "") for part in other.getroot().findall("part")]
    out: set[tuple[str, int]] = set()
    for span in check.pages:
        if span.readings - failed[span.page] < 2:
            continue
        for measure in range(span.first_measure, span.first_measure + span.measures):
            out.update((part, measure) for part in parts if (part, measure) not in differed)
    return out


def _fuller(here: list[notes_mod.Bar], there: list[notes_mod.Bar]) -> bool:
    """`there` holds every note of `here` on every staff and more on one,
    under the same stated clef and time, and adds none to a staff `here`
    left empty."""
    more = False
    for mine, theirs in zip(here, there):
        if mine.time is None or mine.time != theirs.time:
            return False
        # A staff neither engine wrote a note on has no note to name wrongly.
        if (mine.notes or theirs.notes) and (mine.clef is None or mine.clef != theirs.clef):
            return False
        if mine.key is not None and theirs.key is not None and mine.key != theirs.key:
            return False
        want = Counter(e.key() for e in mine.notes)
        got = Counter(e.key() for e in theirs.notes)
        if want - got:
            return False
        if got - want:
            if not want:
                return False
            more = True
    return more


def _placed(measure: ET.Element) -> tuple[dict[tuple, list[ET.Element]], dict[int, int]]:
    """A measure's notes by (staff, onset, length, what is written), and the
    time each direction or harmony stands at, in the measure's own divisions."""
    def length(element: ET.Element) -> int:
        try:
            return int(float(element.findtext("duration") or 0))
        except ValueError:
            return 0

    found: dict[tuple, list[ET.Element]] = {}
    when: dict[int, int] = {}
    cursor = last = 0
    for element in measure:
        if element.tag == "note":
            if element.find("grace") is not None:
                continue
            chord = element.find("chord") is not None
            if element.find("rest") is None:
                key = (element.findtext("staff") or "1", last if chord else cursor,
                       length(element), notes_mod._pitch(element))
                found.setdefault(key, []).append(element)
            if not chord:
                last = cursor
                cursor += length(element)
        elif element.tag == "backup":
            cursor = max(0, cursor - length(element))
        elif element.tag == "forward":
            cursor += length(element)
        elif element.tag in ("direction", "harmony"):
            when[id(element)] = cursor
    return found, when


def _dress(fresh: ET.Element, old: ET.Element) -> None:
    """Leave a taken measure holding the second engine's notes and nothing
    else of its: what the first engine wrote beside its notes stays.

    The rule that takes the bar was measured on notes.  Audiveris's words are
    what it reads worst (the first bar looked at brought a title in as a
    direction and a lyric under a drum note), so its lyrics, directions and
    harmonies do not come.  The first engine's directions and harmonies are
    put back at the time they stood at, its barlines where they were, and its
    lyrics, ties, slurs and other notations on the notes they were on -- every
    one of its notes is in the taken bar, that being the rule.  A note only
    the second engine read keeps its articulations and loses any tie or slur,
    which would begin or end on a note the first engine's file does not tie.
    Both measures must be in the same divisions (`decisions.move_bar`).
    """
    mine, when = _placed(old)
    theirs, _when = _placed(fresh)
    for note in fresh.iter("note"):
        for lyric in note.findall("lyric"):
            note.remove(lyric)
    for key, found in theirs.items():
        had = list(mine.get(key, []))
        for note in found:
            source = had.pop(0) if had else None
            for tie in note.findall("tie"):
                note.remove(tie)
            if source is None:
                for notations in note.findall("notations"):
                    for child in list(notations):
                        if child.tag in ("tied", "slur"):
                            notations.remove(child)
                    if not len(notations):
                        note.remove(notations)
                continue
            for notations in note.findall("notations"):
                note.remove(notations)
            length = note.find("duration")
            at = list(note).index(length) + 1 if length is not None else len(note)
            for tie in source.findall("tie"):
                note.insert(at, copy.deepcopy(tie))
                at += 1
            for tag in ("notations", "lyric"):
                for child in source.findall(tag):
                    note.append(copy.deepcopy(child))
    for tag in ("direction", "harmony", "barline"):
        for child in fresh.findall(tag):
            fresh.remove(child)
    at = 0
    while at < len(fresh) and fresh[at].tag in ("print", "attributes"):
        at += 1
    for child in old:
        if child.tag == "barline" and child.get("location") == "left":
            fresh.insert(at, copy.deepcopy(child))
            at += 1
    for child in old:
        if child.tag not in ("direction", "harmony"):
            continue
        kept = copy.deepcopy(child)
        time = when.get(id(child), 0)
        if time:
            offset = kept.find("offset")
            if offset is None:
                offset = ET.Element("offset")
                offset.text = "0"
                before = next((index for index, node in enumerate(kept)
                               if node.tag in ("footnote", "level", "voice", "staff", "sound")),
                              len(kept))
                kept.insert(before, offset)
            try:
                offset.text = str(int(float(offset.text or 0)) + time)
            except ValueError:
                offset.text = str(time)
        fresh.insert(at, kept)
        at += 1
    for child in old:
        if child.tag == "barline" and child.get("location") != "left":
            fresh.append(copy.deepcopy(child))


def take_fuller_bars(tree: ET.ElementTree, other: ET.ElementTree,
                     settled: set[tuple[str, int]], doubts: list[Doubt]) -> int:
    """Take the second engine's bar where it only adds to the first's.

    A measure of `tree` is replaced by the measure of `other` it is paired
    with when, on every staff of the part, the second engine read every note
    the first wrote (same time, length and spelling) and more on at least one
    staff that was not empty; its bar adds up; both state the same clef and
    time; and the bar is in `settled` (`settled_bars`).  The engines then
    agree on everything the first engine wrote, and the notes added were seen
    the same way in each reading.

    Measured per measure against the keys, offline: audiveris's bar was the
    better one in 157 of 158 and exactly right in 156 -- engraved percussion
    56 of 57 clean and 58 of 58 photocopied, generated music 21 of 21 and 19
    of 19, real piano systems 3 of 3.  Each guard is there for a number:
    without the agreeing readings and the sum, the same shape of bar was
    better in 20 and worse in 13 on piano; with an empty bar allowed, the one
    more bar taken was a note audiveris made up.

    The bar keeps its number, its breaks and its own clef, key and time
    (`decisions.move_bar`), and everything the first engine wrote that is not
    a note (`_dress`).  Its engines-differ doubt stays in `doubts`,
    marked resolved, saying what the first engine read; it has no suggestion,
    since the file already holds the second engine's bar.  Returns how many
    measures were taken.
    """
    from . import score_xml
    from .decisions import Refused, move_bar
    from .transcribe import part_views

    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if not mine or len(mine) != len(theirs):
        return 0
    a, b = [s.bars for s in mine], [s.bars for s in theirs]
    sound: dict[tuple[str, int], bool] = {}
    for view in part_views(other):
        part_id = view.getroot().find("part").get("id", "")
        for index, checked in enumerate(score_xml.check(view)):
            sound[(part_id, index)] = checked.ok
    rows: dict[str, list[int]] = {}
    for index, staff in enumerate(mine):
        rows.setdefault(staff.part, []).append(index)
    source = copy.deepcopy(other)   # `move_bar` restates its durations
    taken = 0
    for i, j in notes_mod.pair_bars(notes_mod.unpitched_as_pitches(a),
                                    notes_mod.unpitched_as_pitches(b)):
        if i is None or j is None:
            continue
        for part, staves in rows.items():
            if any(theirs[s].part != part or i >= len(a[s]) or j >= len(b[s]) for s in staves):
                continue
            here, there = [a[s][i] for s in staves], [b[s][j] for s in staves]
            at, index = here[0].source, there[0].source
            if not _fuller(here, there) or (part, index) not in settled \
                    or not sound.get((part, index)):
                continue
            holder = next(p for p in tree.getroot().findall("part") if p.get("id") == part)
            was = holder.findall("measure")[at]
            try:
                move_bar(tree, source, part, at, index)
            except Refused:
                continue
            _dress(holder.findall("measure")[at], was)
            taken += 1
            added: list[notes_mod.Event] = []
            for one, two in zip(here, there):
                spare = Counter(e.key() for e in two.notes) - Counter(e.key() for e in one.notes)
                for event in two.notes:
                    if spare[event.key()] > 0:
                        spare[event.key()] -= 1
                        added.append(event)
            detail = (f"{SECOND} read every note {FIRST} wrote in this bar and more "
                      f"({_describe(added)}), the same in each of its readings, and its bar "
                      f"adds up; the reading holds {SECOND}'s bar.  {FIRST} read "
                      f"{_describe([e for bar in here for e in bar.notes])}")
            hosts = [d for d in doubts if d.kind == ENGINES_DIFFER and d.part == part
                     and d.measure == at]
            if hosts:
                keep = hosts[0]
                if len(hosts) > 1:   # one bar, one thing to look at
                    keep.staff = None
                    for spare_doubt in hosts[1:]:
                        doubts.remove(spare_doubt)
            else:
                keep = Doubt(ENGINES_DIFFER, "", part=part, measure=at)
                number_doubts(tree, [keep])
                doubts.append(keep)
            keep.detail, keep.resolved, keep.suggestions = detail, TOOK, []
            for doubt in doubts:
                if doubt.kind == BAR_LENGTH and doubt.part == part and doubt.measure == at \
                        and not doubt.resolved:
                    doubt.resolved = f"the bar now holds {SECOND}'s reading, which adds up"
    return taken


def uneven_grouping(first_pages, second_pages, mine: int, theirs: int,
                    first: str = FIRST, second: str = SECOND) -> str | None:
    """Why the second engine's file is the one to keep, or None.

    Only when the first engine's pages hold different numbers of parts, the
    second engine read the same number on every page, and the two files end
    with different numbers of parts.  Copisteria finds every staff and then
    groups them into systems: on the bound score of 19 parts it made systems of
    2 to 6 staves, so its pages held 5, 13, 6 and 6 parts and the file 5 parts
    of 310 bars, where Audiveris read 19 parts of 54 bars on all four pages.
    Its notes then belong to no instrument, and no bar can be compared.  A
    score can hide its empty staves, so pages that differ are not wrong on
    their own; the steady second reading is what says which is.
    """
    a = [page.parts for page in first_pages]
    b = [page.parts for page in second_pages]
    if mine == theirs or len(set(a)) < 2 or len(set(b)) != 1 or len(a) != len(b):
        return None
    return (f"this file is {second}'s reading: {first}'s pages held "
            f"{', '.join(str(n) for n in a)} part(s) where {second} read {b[0]} "
            f"part(s) on every page, so {first} grouped the staves into systems "
            f"differently from page to page and its parts are not instruments; "
            f"nothing in this file has been checked against {first}")


TOOK_AGAIN = f"used {FIRST}'s second reading"


def timed_apart(first: ET.ElementTree, again: ET.ElementTree) -> set[tuple[str, int]]:
    """(part, measure index) of every bar of `first` that stands under another
    time signature than the bar of `again` it is paired with: two readings of
    one page, both as the engine wrote them, before `set_frame`.
    `take_second_readings` leaves these bars."""
    mine, twice = notes_mod.staves(first), notes_mod.staves(again)
    if not mine or len(mine) != len(twice):
        return set()
    pairs = notes_mod.pair_bars([s.bars for s in mine], [s.bars for s in twice])
    return {(staff.part, staff.bars[i].source)
            for i, j in pairs if i is not None and j is not None
            for staff, other in zip(mine, twice)
            if i < len(staff.bars) and j < len(other.bars)
            and staff.bars[i].time != other.bars[j].time}


def take_second_readings(tree: ET.ElementTree, again: ET.ElementTree, other: ET.ElementTree,
                         doubts: list[Doubt], leave: set[tuple[str, int]] | None = None) -> int:
    """Take the first engine's own second reading of a bar where the second
    engine read exactly that.

    `tree` is the file, `again` the first engine's other reading of the same
    pages (`read_again`) and `other` the second engine's.  A measure of `tree`
    is replaced by the measure of `again` it is paired with when, on every
    staff of the part, the two readings either hold the same notes or the
    second reading's notes are note for note the second engine's (same time,
    length and spelling, or the same lines written as drums by one and as
    pitches by the other, `_same_lines`), are not fewer than the first
    reading's, and stand under the same stated clef, key and time; and at
    least one staff differs.  One engine reading a bar two ways and the other
    engine agreeing with one of them is three witnesses, two for and one
    against.

    Measured per bar against the keys on 2026-11-12 (`NOTES.md`, "Reading a
    page twice with Copisteria"), run after `take_fuller_bars` as it is here:
    8 and 10 bars taken on sixteen generated cases (clean, photocopy), every
    one then exactly right, and 19 and 17 on 28 engraved percussion pieces,
    35 of the 36 better; the other is a bar the key does not have at all.
    Wrong bars 12 to 4, 17 to 7, 236 to 218 and 236 to 221, and no case with
    a note fewer.  On 100 real piano systems, offline on the cached readings:
    6 bars, each a note better, none worse.  "Not fewer" is there for one kit bar, three whole notes of
    which the small detector and Audiveris both missed the cymbal: two
    engines missing the same hard sign is the common mistake.  A plain vote
    between Copisteria's two readings was measured too and not taken up (it
    changed 15 percussion bars for the better and 3 for the worse).

    `leave` is bars not to take, as (part, measure index): the ones the two
    readings wrote under different time signatures (`timed_apart`).  They
    were never taken, the stated time being different; but `set_frame` sets
    both readings to the time the page prints, and letting the second reading
    into those bars was measured on 2026-11-12: twelve bars of one marimba
    piece taken, all under an octave line the first reading had applied and
    the other two readers had not, 33 notes lost.  Refusing bars that differ
    only by octave instead was measured as well and lost 15 notes on another
    piece, where the first reading's octave line was the mistake.

    The bar keeps its number, its breaks and its own clef, key and time
    (`decisions.move_bar`).  Its engines-differ doubt stays in `doubts`,
    marked resolved, saying what the first reading held; it has no
    suggestion, since the file's notes are now the second engine's too.
    Returns how many measures were taken.
    """
    from . import score_xml
    from .decisions import Refused, move_bar
    from .transcribe import part_views

    mine, twice, theirs = notes_mod.staves(tree), notes_mod.staves(again), notes_mod.staves(other)
    if not mine or len(mine) != len(twice) or len(mine) != len(theirs):
        return 0
    a, b, c = ([s.bars for s in side] for side in (mine, twice, theirs))
    to_again = {i: j for i, j in notes_mod.pair_bars(a, b) if i is not None and j is not None}
    to_other = {i: j for i, j in notes_mod.pair_bars(notes_mod.unpitched_as_pitches(a),
                                                     notes_mod.unpitched_as_pitches(c))
                if i is not None and j is not None}
    sound: dict[tuple[str, int], bool] = {}
    for view in part_views(again):
        part_id = view.getroot().find("part").get("id", "")
        for index, checked in enumerate(score_xml.check(view)):
            sound[(part_id, index)] = checked.ok
    rows: dict[str, list[int]] = {}
    for index, staff in enumerate(mine):
        rows.setdefault(staff.part, []).append(index)

    def held(bar: notes_mod.Bar) -> Counter:
        return Counter(e.key() for e in bar.notes)

    def stated(bar: notes_mod.Bar) -> tuple:
        return (bar.clef, bar.key or 0, bar.time)

    source = copy.deepcopy(again)   # `move_bar` restates its durations
    leave = set(leave or ())
    taken = 0
    for i in sorted(to_again):
        j, k = to_again[i], to_other.get(i)
        if k is None:
            continue
        for part, staves in rows.items():
            if any(twice[s].part != part or i >= len(a[s]) or j >= len(b[s]) or k >= len(c[s])
                   for s in staves):
                continue
            if (part, a[staves[0]][i].source) in leave:
                continue
            changed = False
            for s in staves:
                first, second, checker = a[s][i], b[s][j], c[s][k]
                if held(first) == held(second):
                    continue
                if (not second.notes or len(second.notes) < len(first.notes)
                        or stated(first) != stated(second)
                        or not (held(second) == held(checker) or _same_lines(second, checker))):
                    break
                changed = True
            else:
                if not changed:
                    continue
                at, index = a[staves[0]][i].source, b[staves[0]][j].source
                try:
                    move_bar(tree, source, part, at, index)
                except Refused:
                    continue
                taken += 1
                was = [e for s in staves for e in a[s][i].notes]
                detail = (f"{FIRST} read this bar two ways, and its second reading (its other "
                          f"detector) is note for note what {SECOND} read; the reading holds "
                          f"that reading.  Its first reading was {_describe(was)}")
                hosts = [d for d in doubts if d.kind == ENGINES_DIFFER and d.part == part
                         and d.measure == at]
                if hosts:
                    keep = hosts[0]
                    if len(hosts) > 1:   # one bar, one thing to look at
                        keep.staff = None
                        for spare in hosts[1:]:
                            doubts.remove(spare)
                else:
                    keep = Doubt(ENGINES_DIFFER, "", part=part, measure=at)
                    number_doubts(tree, [keep])
                    doubts.append(keep)
                # The doubt may say more than the notes (bars only the second
                # engine has are told at the bar they come before): keep it.
                said = f"  Listed before the bar was taken: {keep.detail}" if keep.detail else ""
                keep.detail, keep.resolved, keep.suggestions = detail + said, TOOK_AGAIN, []
                keep.reread_differs = True
                if sound.get((part, index)):
                    for doubt in doubts:
                        if (doubt.kind == BAR_LENGTH and doubt.part == part
                                and doubt.measure == at and not doubt.resolved):
                            doubt.resolved = (f"the bar now holds {FIRST}'s second reading, "
                                              "which adds up")
    return taken


def take_agreed_rhythms(tree: ET.ElementTree, other: ET.ElementTree,
                        settled: set[tuple[str, int]], again: ET.ElementTree | None,
                        doubts: list[Doubt]) -> int:
    """Take the second engine's bar where the engines read the same pitches
    in another rhythm and the first engine's own reading of it is in doubt.

    A measure of `tree` is replaced by the measure of `other` it is paired
    with when, on every staff of the part, the two hold the same pitches in
    the same number (as written: a drum is not a pitch) and on at least one
    the times or lengths differ; both state the same time, and the same clef
    and key on any staff with notes; the second engine's measure adds up and
    is in `settled` (`settled_bars`); and one of two things says the first
    engine's rhythm is not to be trusted: its measure does not add up, or its
    own second reading (`again`, from `read_again`; may be None) read the bar
    differently under the same clef, key and time.

    Measured per measure against the keys on 2026-11-13 (`NOTES.md`, "A
    rhythm two readers doubt"), as run here after the other rules: 23
    measures taken on 43 engraved percussion pieces clean and 18 photocopied,
    all 41 better and 39 then exactly right (+87 and +64 notes), in eight
    pieces.  One wrong length early in a bar puts every note after it in the
    wrong place, which is why a bar is worth several notes.  The second
    reading is what makes it safe: where the first engine's bar adds up and
    its second reading agrees with its first, the same shape of bar was
    better 14 times and worse 5.  And the pitches have to be the same: where
    only the pitches differ Audiveris was the worse engine (2 better, 41
    worse).  The situation did not arise once on sixteen generated cases,
    nine repeat-sign cases, 100 real piano systems or the eight real fleet
    cases, so those say nothing either way: nothing here has been held
    against a key for real paper.

    The bar keeps its number, its breaks, its own clef, key and time and what
    the first engine wrote that is not a note (`decisions.move_bar`,
    `_dress`).  Its engines-differ doubt stays in `doubts`, resolved, saying
    what the first engine read.  Returns how many measures were taken.
    """
    from . import score_xml
    from .decisions import Refused, move_bar
    from .transcribe import part_views

    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if not mine or len(mine) != len(theirs):
        return 0
    a, b = [s.bars for s in mine], [s.bars for s in theirs]

    def adds_up(score: ET.ElementTree) -> dict[tuple[str, int], bool]:
        out: dict[tuple[str, int], bool] = {}
        for view in part_views(score):
            part_id = view.getroot().find("part").get("id", "")
            for index, checked in enumerate(score_xml.check(view)):
                out[(part_id, index)] = checked.ok
        return out

    sound, sound_here = adds_up(other), adds_up(tree)
    c: list[list[notes_mod.Bar]] | None = None
    to_again: dict[int, int] = {}
    if again is not None:
        twice = notes_mod.staves(again)
        if len(twice) == len(mine) and all(x.part == y.part for x, y in zip(mine, twice)):
            c = [s.bars for s in twice]
            to_again = {i: j for i, j in notes_mod.pair_bars(a, c)
                        if i is not None and j is not None}
    rows: dict[str, list[int]] = {}
    for index, staff in enumerate(mine):
        rows.setdefault(staff.part, []).append(index)

    def held(bar: notes_mod.Bar) -> Counter:
        return Counter(e.key() for e in bar.notes)

    def stated(bar: notes_mod.Bar) -> tuple:
        return (bar.clef, bar.key or 0, bar.time)

    def read_two_ways(staves: list[int], i: int) -> bool:
        j = to_again.get(i)
        if c is None or j is None or any(j >= len(c[s]) for s in staves):
            return False
        if any(stated(a[s][i]) != stated(c[s][j]) for s in staves):
            return False
        return any(held(a[s][i]) != held(c[s][j]) for s in staves)

    source = copy.deepcopy(other)   # `move_bar` restates its durations
    taken = 0
    for i, j in notes_mod.pair_bars(notes_mod.unpitched_as_pitches(a),
                                    notes_mod.unpitched_as_pitches(b)):
        if i is None or j is None:
            continue
        for part, staves in rows.items():
            if any(theirs[s].part != part or i >= len(a[s]) or j >= len(b[s]) for s in staves):
                continue
            here, there = [a[s][i] for s in staves], [b[s][j] for s in staves]
            at, index = here[0].source, there[0].source
            if (part, index) not in settled or not sound.get((part, index)):
                continue
            if any(x.time is None or x.time != y.time
                   or ((x.notes or y.notes) and (x.clef is None or stated(x) != stated(y)))
                   or sorted(e.pitch for e in x.notes) != sorted(e.pitch for e in y.notes)
                   for x, y in zip(here, there)):
                continue
            if all(held(x) == held(y) for x, y in zip(here, there)):
                continue
            unsound = not sound_here.get((part, at), True)
            if not (unsound or read_two_ways(staves, i)):
                continue
            holder = next(p for p in tree.getroot().findall("part") if p.get("id") == part)
            was = holder.findall("measure")[at]
            try:
                move_bar(tree, source, part, at, index)
            except Refused:
                continue
            _dress(holder.findall("measure")[at], was)
            taken += 1
            why = (f"{FIRST}'s bar does not add up" if unsound else
                   f"{FIRST}'s own second reading read this bar differently from its first")
            detail = (f"the engines read the same notes here in another rhythm; {SECOND} read "
                      f"it the same in each of its readings and its bar adds up, and {why}; "
                      f"the reading holds {SECOND}'s bar.  {FIRST} read "
                      f"{_describe([e for bar in here for e in bar.notes])}")
            hosts = [d for d in doubts if d.kind == ENGINES_DIFFER and d.part == part
                     and d.measure == at]
            if hosts:
                keep = hosts[0]
                if len(hosts) > 1:   # one bar, one thing to look at
                    keep.staff = None
                    for spare in hosts[1:]:
                        doubts.remove(spare)
            else:
                keep = Doubt(ENGINES_DIFFER, "", part=part, measure=at)
                number_doubts(tree, [keep])
                doubts.append(keep)
            said = f"  Listed before the bar was taken: {keep.detail}" if keep.detail else ""
            keep.detail, keep.resolved, keep.suggestions = detail + said, TOOK, []
            for doubt in doubts:
                if doubt.kind == BAR_LENGTH and doubt.part == part and doubt.measure == at \
                        and not doubt.resolved:
                    doubt.resolved = f"the bar now holds {SECOND}'s reading, which adds up"
    return taken


def said_by_the_rhythm(found: dict, doubts: Sequence[Doubt]) -> bool:
    """`found` (the fields of a doubt from `witness`) says the file writes a
    tuplet no figure prints, of a bar whose triplets `rhythm` wrote in from
    the beams: that is the change itself, and is said by its own doubt."""
    from . import rhythm, witness

    return found.get("kind") == witness.KIND and found.get("detail") == witness.UNPRINTED         and any(d.resolved == rhythm.TRIPLETS and d.part == found.get("part")
                and d.measure == found.get("measure")
                and (d.staff is None or found.get("staff") is None
                     or d.staff == found.get("staff")) for d in doubts)


def agreed_bars(tree: ET.ElementTree, other: ET.ElementTree) -> set[tuple[str, int, int]]:
    """(part id, staff number, measure index) of the bars of `tree` holding
    notes that the second engine's file `other` has note for note: the staves
    matched and the bars paired as `compare_staves` does it."""
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    a, b = mine, theirs
    if len(mine) != len(theirs):
        pairs, _how = _lined_up(mine, theirs)
        a, b = [x for x, _ in pairs], [y for _, y in pairs]
    if not a:
        return set()
    _found, checked = engine_disagreements(a, b)
    sounding = {(s, bar.source) for s, staff in enumerate(a) for bar in staff.bars if bar.notes}
    return {(a[s].part, a[s].number, measure) for (s, measure), same in checked.items()
            if same and (s, measure) in sounding}


def set_frame(tree: ET.ElementTree, spans: Sequence[PageRead], readings: str | Path,
              doubts: list[Doubt], warnings: list[str] | None = None,
              other: ET.ElementTree | None = None,
              ) -> tuple[ET.ElementTree, list[Doubt], int]:
    """The first engine's file with its time signatures set to the ones the
    page prints and the gaps and tuplets its writer fitted bars with taken out
    (`frame.as_printed`, which has the measurements), before anything is held
    against it.  Returns the tree, the doubts and how many changes were made.

    Then, under that frame, each bar's rhythm is read again from the heads,
    beams and tuplet figures the detector saw (`rhythm.as_read`, which has its
    own measurements): a bar of unfigured triplets, or one that does not add
    up and whose heads at their printed values do, is rewritten; any other
    bar the page spells differently is listed with the rebuilt bar as its
    suggestion.  The detections are the `pages` folder beside `readings`.

    Two things keep a change out (2026-11-13; `NOTES.md`, "The older rules,
    held to a second witness").  The frame is given the boxes of the
    detections where the page has them, so that a clef standing on another
    line of the picture is not taken for the staff's
    (`frame._not_this_staffs`).  And `other`, the second engine's file where
    it read one, says which bars the two engines hold alike under the frame
    as set (`agreed_bars`): printed values are not written into those, they
    are offered.

    Every change is a doubt, resolved.  The bars are added up again afterwards:
    a bar that did not add up only under the metre the file had is no longer
    listed, and one that does not close up to the page's metre now is.  The
    work is done on a copy, so a failure part-way leaves the file as read; a
    failure of the rhythm alone leaves the frame set and goes in `warnings`.
    """
    from . import frame, rhythm, witness
    from .transcribe import REST_AND_NOTES, VOICE_RESTS, arithmetic_doubts

    trial = copy.deepcopy(tree)
    boxed: dict[int, dict] | None = None
    try:
        boxed = rhythm.load(Path(readings), Path(readings).parent / "pages", spans)
    except Exception as exc:
        failed: Exception | None = exc
    else:
        failed = None
    found = []
    if boxed:       # notes measured from the staff beside their own
        from . import other_staff
        before = copy.deepcopy(trial)
        try:
            found = other_staff.as_printed(trial, spans, boxed)
        except Exception as exc:
            trial, found = before, []
            if warnings is not None:
                warnings.append(f"the notes under beams between two staves were not looked at ({exc})")
    if boxed:       # octave lines and clefs by the figure the original has at them
        from . import drum_clef, noteheads, octave_ink
        before = copy.deepcopy(trial)
        try:
            pictures = noteheads.page_images(
                Path(readings), Path(readings).parent / "pages", spans)
            octaves = octave_ink.as_printed(trial, spans, boxed, pictures)
            for page, reading in boxed.items():
                if pictures.get(page) is not None:
                    drum_clef.mark(reading, noteheads._picture(pictures[page]))
            found += octaves
        except Exception as exc:
            trial = before
            if warnings is not None:
                warnings.append(f"the octave signs were not held against the original ({exc})")
    found += frame.as_printed(trial, spans,
                              {**witness.readings(Path(readings), spans), **(boxed or {})})
    try:
        if failed is not None:
            raise failed
        again = copy.deepcopy(trial)
        alike: set[tuple[str, int, int]] = set()
        if other is not None:
            try:
                alike = agreed_bars(trial, other)
            except Exception:
                alike = set()
        from . import rest_aside

        beside = copy.deepcopy(again)
        try:            # before the rhythm: its heads are then all in the file
            more = rest_aside.put_back(again, spans, boxed or {})
        except Exception as exc:
            again, more = beside, []
            if warnings is not None:
                warnings.append(f"the bars with a silent second voice were not looked at ({exc})")
        more += rhythm.as_read(again, spans, boxed, alike)
    except Exception as exc:
        if warnings is not None:
            warnings.append(f"the rhythm of the bars was not read again from the original ({exc})")
    else:
        if more:
            trial, found = again, [*found, *more]
    if not found:
        return tree, doubts, 0
    sums = (BAR_LENGTH, REST_AND_NOTES, VOICE_RESTS)
    kept = [d for d in doubts if d.kind not in sums]
    at = next((k for k, d in enumerate(doubts) if d.kind in sums), len(kept))
    at = len([d for d in doubts[:at] if d.kind not in sums])
    fresh = arithmetic_doubts(trial, list(spans))
    return (trial, [*kept[:at], *fresh, *kept[at:], *(Doubt(**d) for d in found)],
            sum(1 for d in found if d["resolved"]))


def warned_bars(spans: Sequence[PageRead], readings: Path) -> list[Doubt]:
    """One line per page for the bars the first engine made of a time
    signature printed as a warning after a line's last barline, which were
    taken out as the page was read (`recognize.engines.drop_warned_bars`)."""
    from . import witness
    from .recognize.engines import WARNED

    out = []
    for page, reading in witness.readings(readings, spans).items():
        count = len(reading.get(WARNED) or ())
        if count:
            out.append(Doubt(
                "written-as-printed", f"{count} line(s) of page {page} end with the next line's time "
                "signature, printed after the last barline; the first engine read its digits as "
                "a bar of whole notes", page=page, resolved="the bar that is not there taken out"))
    return out


def one_line_pages(source, folder: Path, pages, dpi: float, engine,
                   stretches: dict | None = None) -> dict[int, int]:
    """page (from 1) -> how many one-line staves it prints, for the pages that
    print them and no five-line staff (`detect.single`).  A page that has
    five-line staves as well goes into `stretches`, where one is given:
    page -> the stretches of one line on it (`single.stretches`).

    Looked for on the page as the first engine is given it -- rasterised and
    turned level by `transcribe`'s own steps into `folder`, the files it would
    write there anyway -- so a page that is not one of these reads exactly as
    before.  On such a page neither engine reads anything (snare-03,
    g-snare-02 and g-snare-06 of the engraved sets: 0 of 664 notes).
    """
    import numpy as np
    from PIL import Image

    from .detect import single
    from .sources import open_source, parse_pages
    from .transcribe import _rasterise, _rendered

    src = open_source(source) if isinstance(source, (str, Path)) else source
    indices = (parse_pages(pages, src.page_count()) if pages is None or isinstance(pages, str)
               else list(pages))
    recognizer = engine if isinstance(engine, Recognizer) else (
        get_recognizer(engine) if engine else None)
    most = getattr(recognizer, "max_pixels", None)
    found: dict[int, int] = {}
    for index, path in _rasterise(src, indices, Path(folder) / "pages", dpi, most_pixels=most):
        level = _rendered(path, "deskew", Path(folder) / "pages", most)
        with Image.open(level) as image:
            grey = np.asarray(image.convert("L"))
        lines = single.find(grey)
        if lines.one_line_page:
            found[index + 1] = len(lines.lines)
        elif stretches is not None:
            some = single.stretches(grey)
            if some:
                stretches[index + 1] = some
    return found


def one_line_bars(tree: ET.ElementTree, holder: Path, spans: Sequence,
                  stretches: dict) -> tuple[dict, list[int]]:
    """Which bars of the file are printed on the one-line stretches of their
    page (`one_line.stretch_bars`), by where the first engine's own boxes
    are: its reading lined up with the file's bars as every other check
    lines it up (`witness.tokens_by_bar`)."""
    from . import one_line, rhythm, witness

    if not stretches:
        return {}, []
    return one_line.stretch_bars(tree, spans, _bars_by_page(tree, holder / "first", spans),
                                 stretches)


def _bars_by_page(tree: ET.ElementTree, folder: Path, spans: Sequence):
    """`bars_of(span)`: the first engine's tokens of that page, with their
    boxes, by the bar of the file they are in; None where they do not line up."""
    from . import rhythm, witness

    readings = rhythm.load(folder / "xml", folder / "pages", spans)
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")

    def bars_of(span):
        reading = readings.get(span.page)
        if not reading or not parts:
            return None
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        return witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span))

    return bars_of


def five_lines_as_printed(source, holder: Path, first, tree: ET.ElementTree,
                          main: TranscribeResult, doubts: list[Doubt], stretches: dict,
                          common: dict, say,
                          checker: ET.ElementTree | None = None) -> list[Doubt]:
    """On pages with one-line stretches, the bars that are not on a stretch
    as the first engine reads them with nothing drawn on the page
    (`one_line.keep_as_printed`, which has the rule and the measurement); the
    doubts, those bars' own replaced by the ones that reading has for them.

    The pages are read once more, as printed, into their own folder
    (`plain/`): the checks on the first reading find its detections by page.
    Those checks hold a bar against the detections of the drawn page, which
    are not this bar's; the one that writes into the notes, the noteheads,
    is therefore made here first, on the plain reading with its own
    detections and `checker` (the second engine's file) as its witness.
    Without it 5 of the proofread part's 21 such bars lost crosses the plain
    page had been given.
    """
    from . import noteheads, one_line, rhythm

    quiet = dict(common, progress=lambda line: say(f"  as printed: {line.strip()}"))
    plain = transcribe(source, holder / "plain" / "score.musicxml", engine=first,
                       readings=["deskew"], workdir=holder / "plain", **quiet)
    other = ET.parse(plain.musicxml)
    theirs = list(plain.doubts)
    try:
        folder = holder / "plain"
        theirs.extend(Doubt(**fields) for fields in noteheads.as_printed(
            other, plain.pages, rhythm.load(folder / "xml", folder / "pages", plain.pages),
            noteheads.page_images(folder / "xml", folder / "pages", plain.pages), checker))
    except Exception:
        pass
    placed, _lost = one_line_bars(tree, holder, main.pages, stretches)
    changed = one_line.keep_as_printed(
        tree, main.pages, _bars_by_page(tree, holder / "first", main.pages),
        other, plain.pages, _bars_by_page(other, holder / "plain", plain.pages),
        placed, stretches)
    if not changed:
        return doubts
    say(f"{len(changed)} bar(s) on five lines, on pages with lines drawn round a one-line "
        "stretch: written as the page reads with nothing drawn")
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    back = {theirs: ours for ours, theirs in changed.items()}
    kept = [d for d in doubts if d.measure not in changed]
    for doubt in theirs:
        if doubt.measure in back:
            ours = back[doubt.measure]
            kept.append(replace(doubt, measure=ours, number=measures[ours].get("number"),
                                part=part.get("id") if doubt.part else doubt.part))
    return kept


def read_again(source, holder: Path, first, tree: ET.ElementTree, doubts: Sequence[Doubt],
               common: dict, say, unchecked: bool = False,
               second: tuple | None = None, reading: str = "deskew",
               spans: list[PageRead] | None = None,
               pages: Sequence[PageRead] | None = None,
               single: Mapping[int, int] | None = None,
               clefs: dict | None = None) -> ET.ElementTree | None:
    """Read the pages once more with the first engine's other way of reading
    (`second_opinion()`: Copisteria's small detector), mark the bars the
    engines differ on with whether that reading differs too, and return it.

    None when the engine has no other way, or the engines differ on no bar
    and none went unchecked (`unchecked`): the reading is only worth its time
    where there is something to order, or a bar it is the only other witness
    to (`reread_doubts`).
    About 20 s a page on this machine's GPU, 10 of them the engine (measured
    with other runs going).  It goes in its own folder (`again/`), because
    the checks on the first reading find its detections by page, newest first.
    `second` is the second engine's file and its pages, where it read any:
    the reading's keys are then set as the first reading's were (`set_keys`).
    `reading` is how the page is prepared, as for the first reading: with
    lines drawn round a one-line staff where the first had them.
    `spans` is filled with the pages of this reading; `pages` are those of
    `tree`, where given, for the two to hold the same parts (`same_parts`).
    `single` is the pages read with lines drawn round their one line; where a
    staff has no pitch, `clefs` is filled with the bars that stood under
    another clef (`same_clef.put_under`).
    """
    engine = first if isinstance(first, Recognizer) else get_recognizer(first)
    other_way = getattr(engine, "second_opinion", None)
    reader = other_way() if other_way is not None else None
    if reader is None or not (unchecked or any(
            d.kind == ENGINES_DIFFER and d.measure is not None for d in doubts)):
        return None
    say(f"{getattr(engine, 'name', first)} once more, another way, to say which bars to look at first")
    # Not in the words the server counts pages by: this is a third pass.
    quiet = dict(common, progress=lambda line: say(f"  again: {line.strip()}"))
    reread = transcribe(source, holder / "again" / "score.musicxml", engine=reader,
                        readings=[reading], workdir=holder / "again", **quiet)
    again = ET.parse(reread.musicxml)
    if spans is not None:
        spans.extend(reread.pages)
    try:  # the same frame as the first reading was given, so that bars compare
        again = set_frame(again, reread.pages, holder / "again" / "xml", [],
                          other=second[0] if second is not None else None)[0]
    except Exception:
        pass
    if second is not None:
        try:
            again = set_keys(again, reread.pages, holder / "again" / "pages", *second)[0]
        except Exception:
            pass
    if pages is not None:
        same_parts(tree, pages, again, reread.pages)
        try:
            from . import same_clef
            on_one = {k for span in pages if span.page in (single or {})
                      for k in range(span.first_measure, span.first_measure + span.measures)}
            shifted = same_clef.put_under(tree, again, on_one)
            if clefs is not None:
                clefs.update({bar: by for bar, by in shifted.items() if bar[2] not in on_one})
        except Exception:
            pass
    second_reading_marks(tree, again, doubts)
    return again


def keep_second_reading(again: ET.ElementTree, spans: Sequence[PageRead], tree: ET.ElementTree,
                        holder: Path, drawn: dict, stretches: dict) -> None:
    """Write the first engine's second reading beside its first
    (`again/as-compared.musicxml`), so that a person can take a bar of it: with
    the file's noteheads, which that detector does not read either, and its
    one-line staves on one line.  Called while the file is still as drawn."""
    from . import one_line

    kept = copy.deepcopy(again)
    copy_noteheads(kept, tree)
    if drawn or stretches:
        placed = one_line.stretch_bars(kept, spans, _bars_by_page(kept, holder / "again", spans),
                                       stretches)[0] if stretches else {}
        one_line.write(kept, spans, drawn, placed)
    one_line.no_key_when_unpitched(kept)
    kept.write(holder / "again" / AS_COMPARED, encoding="UTF-8", xml_declaration=True)


def keys_set(tree: ET.ElementTree, spans: Sequence[PageRead], holder: Path,
             other: ET.ElementTree, other_spans: Sequence[PageRead], doubts: list[Doubt],
             signature: list[Doubt], warnings: list[str], say, witness: str,
             ) -> tuple[ET.ElementTree, list[Doubt]]:
    """`set_keys` with `other` as the witness, and the doubts as they then
    stand: `signature`, what was said of the printed signatures, is said anew."""
    try:
        tree, keyed = set_keys(tree, spans, holder / "first" / "pages", other, other_spans,
                               witness)
        if not keyed:
            return tree, doubts
        say(f"{len(keyed)} key signature(s) set to what the page prints on every "
            f"staff and {witness} read too")
        at = min([k for k, d in enumerate(doubts)
                  if any(d is s for s in signature)] or [len(doubts)])
        doubts = [d for d in doubts if not any(d is s for s in signature)]
        doubts[at:at] = [*printed_signature_doubts(tree, spans, holder / "first" / "pages"),
                         *keyed]
    except Exception as exc:
        warnings.append(f"the key signature was not held against what the original prints ({exc})")
    return tree, doubts


def read_with_two_engines(
    source: str | Path,
    out: str | Path = "score.musicxml",
    pages: str | Sequence[int] | None = None,
    dpi: float = 300.0,
    first: Recognizer | str = FIRST,
    second: Recognizer | str = SECOND,
    readings: int | Sequence[str] = 3,
    workdir: str | Path | None = None,
    reuse: bool = False,
    jobs: int = 1,
    preview: bool = True,
    title: str = "",
    progress: Progress | None = None,
    name: str = "",
    thorough: bool = True,
    opens: bool | None = None,
) -> TranscribeResult:
    """`thorough`: the second engine reads every page too and is compared with
    the file bar by bar.  Without it the first engine's own second reading is
    the only witness, held against every bar (`reread_doubts`), and the second
    engine is asked only where the first reads nothing or its parts come apart
    from page to page (`uneven_grouping`).  What each is worth, in wrong bars
    named and right bars doubted: `NOTES.md`, "Is the second engine worth its
    time?"."""
    say = progress or (lambda _line: None)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = None if workdir else tempfile.TemporaryDirectory(prefix="sheeets-two-")
    holder = Path(workdir or temporary.name)
    common = dict(pages=pages, dpi=dpi, reuse=reuse, jobs=jobs, preview=False, title=title,
                  opens=opens, progress=progress, front=False)   # the front matter is read once, below
    try:
        # A page printing one-line staves is read with four lines drawn round
        # each (`one_line_pages`, `render`'s `oneline`); any other is not touched.
        stretches: dict = {}
        try:
            drawn = one_line_pages(source, holder / "first", pages, dpi, first, stretches)
        except Exception:
            drawn, stretches = {}, {}
        reading = "deskew-oneline" if drawn or stretches else "deskew"
        if drawn:
            say(f"one-line staves on page(s) {', '.join(map(str, drawn))}: read with four "
                "lines drawn round each")
        if stretches:
            say(f"one-line stretches of staff on page(s) {', '.join(map(str, sorted(stretches)))}"
                ": read with four lines drawn round each")
        say(f"first engine: {getattr(first, 'name', first)}")
        try:
            main = transcribe(source, holder / "first" / "score.musicxml", engine=first,
                              readings=[reading], workdir=holder / "first", **common)
        except Exception as exc:
            say(f"the first engine read nothing ({exc}); using the second alone")
            return transcribe(source, out, engine=second, readings=readings,
                              workdir=holder / "second",
                              **{**common, "preview": preview, "front": True})
        tree = ET.parse(main.musicxml)
        warnings = list(main.warnings)
        doubts = list(main.doubts)
        as_read = tree   # as the first engine wrote it: `timed_apart` wants that
        # The second engine is read here, before the frame is set: `set_frame`
        # wants to know which bars it holds as the file does.  What is done
        # with its reading, or with its failure, is further down as it was.
        check: TranscribeResult | None = None
        other: ET.ElementTree | None = None
        unread_why: Exception | None = None
        asked = thorough or len({page.parts for page in main.pages}) > 1
        if asked:
            say(f"second engine: {getattr(second, 'name', second)}")
            try:
                check = transcribe(source, holder / "second" / "score.musicxml", engine=second,
                                   readings=readings, workdir=holder / "second", **common)
            except Exception as exc:
                unread_why = exc
            else:
                other = ET.parse(check.musicxml)
                read_as = len(tree.getroot().findall("part")), len(other.getroot().findall("part"))
                added = rest_beside(tree, main.pages, other)
                if added:       # the later page's parts do not say which file to keep
                    read_as = read_as[1], read_as[1]
        if stretches:   # before anything is held against the file
            try:
                doubts = five_lines_as_printed(source, holder, first, tree, main, doubts,
                                               stretches, common, say, other)
            except Exception as exc:
                warnings.append("the five-line bars of the pages with one-line stretches "
                                f"were not read as printed ({exc})")
        doubts.extend(warned_bars(main.pages, holder / "first" / "xml"))
        try:  # first of all: the frame set to what the page prints; see `set_frame`
            tree, doubts, fixed = set_frame(tree, main.pages, holder / "first" / "xml", doubts,
                                            warnings, other)
        except Exception as exc:
            warnings.append(f"the reading was not held against what the original prints ({exc})")
        else:
            if fixed:
                say(f"{fixed} change(s) to time signatures, clefs, gaps, tuplets and "
                    "rhythms: set to what the page prints")
        signature: list[Doubt] = []   # held again if a key is set; see `set_keys`
        try:  # a check that only adds doubts must not cost the reading
            signature = printed_signature_doubts(tree, main.pages, holder / "first" / "pages")
            doubts.extend(signature)
        except Exception as exc:
            warnings.append(f"the printed signatures were not checked ({exc})")
        try:  # the same: copisteria's reading of each page against its file
            from . import witness
            doubts.extend(Doubt(**found) for found in witness.reading_doubts(
                tree, main.pages, witness.readings(holder / "first" / "xml", main.pages))
                if not said_by_the_rhythm(found, doubts))
        except Exception as exc:
            warnings.append(f"copisteria's reading was not held against what it wrote ({exc})")
        try:  # the same: bars copisteria wrote that the page does not print
            from . import extra_bars
            doubts.extend(Doubt(**found) for found in extra_bars.split_doubts(tree, main.pages))
            doubts.extend(Doubt(**found) for found in extra_bars.cut_line_doubts(
                holder / "first" / "pages", main.pages))
        except Exception as exc:
            warnings.append(f"the reading was not checked for extra bars ({exc})")
        try:  # the same: bars the page shows that copisteria did not write
            from . import missing_bars
            doubts.extend(Doubt(**found) for found in missing_bars.missing_bar_doubts(
                tree, main.pages, holder / "first" / "pages"))
        except Exception as exc:
            warnings.append(f"the reading was not checked for missing bars ({exc})")
        sign_bars, sign_shapes, forgiven = [], {}, False
        try:  # bar-repeat signs copisteria saw, and empty bars where one may stand
            from . import repeat_signs, witness
            page_readings = witness.readings(holder / "first" / "xml", main.pages)
            signs = repeat_signs.seen(tree, main.pages, page_readings)
            sign_bars = repeat_signs.written_out(tree, main.pages, signs)
            sign_shapes = repeat_signs.shapes(tree, sign_bars)
            if any(sign.cls == "mRpt" for sign in signs.values()):
                from . import repeat_ink, sign_beside, two_slashes
                inked = repeat_ink.load(holder / "first" / "xml", holder / "first" / "pages", main.pages)
                two_slashes.look(tree, main.pages, inked)
                sign_beside.look(tree, main.pages, inked)
            doubts.extend(Doubt(**found) for found in repeat_signs.unread_doubts(
                tree, main.pages, signs,
                repeat_signs.signed_pages(tree, main.pages, page_readings)))
            doubts.extend(Doubt(**found) for found in repeat_signs.two_bar_doubts(
                tree, main.pages, signs))
            doubts.extend(Doubt(**found) for found in repeat_signs.inside_doubts(
                tree, main.pages, signs))
        except Exception as exc:
            warnings.append(f"the original was not checked for bar-repeat signs ({exc})")
        compared = agreed = 0
        unchecked: list[tuple[str, int, int]] = []   # bars no second engine compared
        again: ET.ElementTree | None = None          # the first engine's own second reading
        twice: list[PageRead] = []                   # and its pages
        clefs: dict = {}                             # its bars that stood under another clef
        if not asked:
            try:
                again = read_again(source, holder, first, tree, doubts, common, say,
                                   unchecked=True, reading=reading, spans=twice,
                                   pages=main.pages, single=drawn, clefs=clefs)
                if again is not None:
                    tree, doubts = keys_set(tree, main.pages, holder, again, twice, doubts,
                                            signature, warnings, say, "its second reading")
                    found, compared, agreed = own_readings(
                        tree, again, main.pages, holder / "first" / "xml", clefs)
                    doubts.extend(found)
                else:
                    warnings.append(f"{getattr(first, 'name', first)} has no second way of "
                                    "reading, so no bar has been read twice")
            except Exception as failed:
                warnings.append(f"{getattr(first, 'name', first)} was not read again "
                                f"({failed}); no bar it reads two ways is listed")
            heads_as_printed(tree, holder, main.pages, None, doubts, warnings, say)
        elif check is None or other is None:
            warnings.append(f"the second engine read nothing ({unread_why}); "
                            "no bar has been checked against it")
            unchecked = [(staff.part, staff.number, bar.source)
                         for staff in notes_mod.staves(tree) for bar in staff.bars]
            doubts.extend(not_checked_doubts(tree, main.pages, unchecked,
                                             f"{SECOND} read nothing"))
            try:  # the first engine's own second reading is the only other witness
                again = read_again(source, holder, first, tree, doubts, common, say,
                                   unchecked=bool(unchecked), reading=reading, spans=twice,
                                   pages=main.pages, single=drawn, clefs=clefs)
                if again is not None:
                    doubts.extend(reread_doubts(tree, again, unchecked, main.pages, clefs=clefs))
            except Exception as failed:
                warnings.append(f"{getattr(first, 'name', first)} was not read again "
                                f"({failed}); no bar it reads two ways is listed")
            heads_as_printed(tree, holder, main.pages, None, doubts, warnings, say)
        else:
            warnings.extend(f"{SECOND}: {line}" for line in check.warnings)
            why = uneven_grouping(main.pages, check.pages, *read_as,
                                  getattr(first, "name", first), getattr(second, "name", second))
            if why:
                say(why)
                theirs, front_block = front_matter_of(
                    other, check.pages, source, pages, dpi, title, list(check.doubts),
                    warnings, say, name)
                staves_declared(other, theirs)
                other.write(out, encoding="UTF-8", xml_declaration=True)
                result = replace(
                    check, musicxml=out, report=out.with_suffix(".doubts.json"),
                    front_matter=front_block,
                    doubts=[Doubt(SECOND_WROTE, why,
                                  suggestions=["check the parts against the original"]),
                            *theirs],
                    warnings=[*check.warnings,
                              *(f"{getattr(first, 'name', first)}: {line}"
                                for line in main.warnings)],
                    engine=f"{getattr(second, 'name', second)}, as "
                           f"{getattr(first, 'name', first)}'s parts came apart")
                return _finish(result, other, out, preview, say)
            # before the engines are compared: the key the page prints
            tree, doubts = keys_set(tree, main.pages, holder, other, check.pages, doubts,
                                    signature, warnings, say, SECOND)
            unread = {d.page for d in check.doubts if d.kind == PAGE_FAILED and d.page}
            found, compared, agreed, unchecked = compare_staves(
                tree, other, main.pages, unread, readings=holder / "first" / "xml", added=added)
            try:  # a suggestion only; see `offer_other_staves`
                offer_other_staves(found, tree, other, main.pages, check.pages)
            except Exception as exc:
                warnings.append(f"{SECOND}'s staves were not held against this file's ({exc})")
            try:  # an order and a sentence only; see `checker_marks`
                checker_marks(tree, other, check.doubts, found)
            except Exception as exc:
                warnings.append(f"{SECOND}'s other readings were not held against the "
                                f"bars the engines differ on ({exc})")
            doubts.extend(found)
            try:  # where the second engine read a repeat sign in a bar this file has empty
                from . import repeat_signs
                filled = repeat_signs.fill(tree, main.pages, {}, other, doubts, SECOND)
                if filled:
                    say(f"{len(filled)} empty bar(s) written out as the bar before: "
                        f"{SECOND} read a bar-repeat sign there")
                    sign_bars = sorted({*sign_bars, *filled}, key=lambda bar: (bar[1], bar[0]))
                    sign_shapes.update(repeat_signs.shapes(tree, filled))
                repeat_signs.second_saw(doubts, tree, other, SECOND)
            except Exception as exc:
                warnings.append(f"{SECOND}'s bar-repeat signs were not looked at ({exc})")
            if sign_bars:  # the second engine's empty bar is not a reading of a sign
                doubts, _dropped = repeat_signs.forgive(doubts, tree, other, sign_bars)
                forgiven = bool(_dropped)
            try:  # which of those bars to look at first; see `second_reading_marks`
                again = read_again(source, holder, first, tree, doubts, common, say,
                                   unchecked=bool(unchecked), second=(other, check.pages),
                                   reading=reading, spans=twice, pages=main.pages,
                                   single=drawn, clefs=clefs)
                if again is not None and unchecked:
                    doubts.extend(reread_doubts(tree, again, unchecked, main.pages, clefs=clefs))
            except Exception as exc:
                again = None
                warnings.append(f"{getattr(first, 'name', first)} was not read again ({exc}); "
                                "the bars the engines differ on are in the order of its "
                                "confidence alone")
            try:  # the one swap the answer keys support; see `take_fuller_bars`
                took = take_fuller_bars(tree, other, settled_bars(check, other), doubts)
            except Exception as exc:
                warnings.append(f"no bar was taken from {SECOND} ({exc})")
            else:
                if took:
                    say(f"{took} bar(s) taken from {SECOND}: it read every note "
                        f"{FIRST} wrote there and more, the same each time")
            try:  # after it: the first engine's second reading; `take_second_readings`
                took = 0
                if again:
                    try:   # the second reading as written, beside the first as written
                        raw = ET.parse(holder / "again" / "score.musicxml")
                        same_parts(as_read, main.pages, raw, twice)
                        apart = timed_apart(as_read, raw)
                    except (OSError, ET.ParseError):
                        apart = set()
                    took = take_second_readings(tree, again, other, doubts, apart)
            except Exception as exc:
                warnings.append(f"no bar was taken from {FIRST}'s second reading ({exc})")
            else:
                if took:
                    say(f"{took} bar(s) are {FIRST}'s second reading: {SECOND} read "
                        "exactly that")
            try:  # then: a rhythm two readers doubt; see `take_agreed_rhythms`
                took = take_agreed_rhythms(tree, other, settled_bars(check, other), again,
                                           doubts)
            except Exception as exc:
                warnings.append(f"no rhythm was taken from {SECOND} ({exc})")
            else:
                if took:
                    say(f"{took} bar(s) taken from {SECOND} for their rhythm: the same "
                        f"notes, and {FIRST}'s own reading of the rhythm in doubt")
            heads = copy_noteheads(tree, other)
            if heads:
                doubts.append(Doubt(
                    HEADS, f"{heads} notehead shape(s) taken from the second engine, which "
                    "can also invent them", resolved="noteheads copied"))
            heads_as_printed(tree, holder, main.pages, other, doubts, warnings, say)
            try:  # a bar dropped from a line that the page shows and the second engine has
                from . import dropped_bars
                put, pages_now = dropped_bars.put_in(
                    tree, other, settled_bars(check, other), main.pages, check.pages,
                    dropped_bars.page_lines(holder / "first" / "pages", main.pages), doubts)
            except Exception as exc:
                warnings.append(f"no dropped bar was put in from {SECOND} ({exc})")
            else:
                if put:
                    say(f"{len(put)} bar(s) put in from {SECOND}: the page's barlines show "
                        f"them and {FIRST} wrote none there")
                    main = replace(main, pages=pages_now, measures=main.measures + len(put))
                    moved = dropped_bars.shifted(list(sign_shapes), put)
                    sign_shapes = dict(zip(moved, sign_shapes.values()))
                    sign_bars = dropped_bars.shifted(sign_bars, put)
            doubts, silent = nothing_read(tree, main.pages, doubts, again,
                                          holder / "first" / "xml")
            unchecked = [*unchecked, *silent]
        if again is not None:
            try:  # a gap the first reading left in a voice, where its second fills it
                from . import gap_fill, witness
                rows = witness._staves(tree)
                copies = {(rows[row][0].get("id"), rows[row][1], index)
                          for row, index in sign_bars if row < len(rows)}
                filled = gap_fill.fill(tree, again, copies)
                if filled:
                    gap_fill.resolve(doubts, tree, filled, Doubt, number_doubts)
                    say(f"{len(filled)} bar(s) filled where {FIRST} left part of the bar "
                        "unread and its second reading holds the bar and the rest of it")
            except Exception as exc:
                warnings.append(f"no gap was filled from {FIRST}'s second reading ({exc})")
        pictures, scanned = {}, {}
        try:
            pictures, scanned = page_pictures(holder, main.pages, source)
        except Exception as exc:
            warnings.append(f"the original's pictures were not looked at again ({exc})")
        # Before the repeat signs: a sign after a bar of slashes repeats slashes.
        sign_bars = slashes_as_printed(tree, main.pages, pictures, doubts, sign_bars,
                                       sign_shapes, warnings, say)
        try:  # an empty bar whose ink is the page's own bar-repeat sign; see `repeat_ink`
            inked = signs_in_ink(tree, main.pages, scanned, doubts)
        except Exception as exc:
            inked = []
            warnings.append(f"the empty bars were not held against the original's own "
                            f"bar-repeat signs ({exc})")
        if inked:
            from . import repeat_signs
            say(f"{len(inked)} bar(s) hold the bar-repeat sign by their ink: each is the "
                "bar before again")
            sign_bars = sorted({*sign_bars, *inked}, key=lambda bar: (bar[1], bar[0]))
            sign_shapes.update(repeat_signs.shapes(tree, inked))
        from . import dropped_bars, repeat_signs
        from . import sign_bars as lost
        longer: list[tuple[int, int]] = []
        try:  # the bars of signs the reading ran together, and those under a longer sign
            before = copy.deepcopy(tree), copy.deepcopy(doubts)
            pages_now, put, single, longer = lost.put_in(tree, main.pages, scanned, doubts)
        except Exception as exc:
            tree, doubts = before
            sign_shapes = repeat_signs.shapes(tree, sign_bars)
            warnings.append(f"no bar of a bar-repeat sign the reading ran together was put in "
                            f"({exc})")
        else:
            if put:
                say(f"{len(put)} bar(s) put in: the original prints a bar-repeat sign there "
                    f"and {FIRST} ran them into the bar before")
                main = replace(main, pages=pages_now, measures=main.measures + len(put))
                moved = dropped_bars.shifted(list(sign_shapes), put)
                sign_shapes = dict(zip(moved, sign_shapes.values()))
                sign_bars = dropped_bars.shifted(sign_bars, put)
            under = {k for first, count in longer for k in range(first, first + count)}
            fresh = [(0, k) for k in single]
            sign_bars = sorted({bar for bar in (*map(tuple, sign_bars), *fresh)
                                if bar[1] not in under}, key=lambda bar: (bar[1], bar[0]))
            sign_shapes.update(repeat_signs.shapes(tree, fresh))
        if sign_bars:  # last, so that a bar taken above is not marked as its old self
            try:
                sign_bars, stale = repeat_signs.follow(tree, main.pages, sign_bars, sign_shapes)
                doubts.extend(Doubt(**found) for found in stale)
                marked = repeat_signs.mark(tree, sign_bars)
                doubts.extend(Doubt(**found) for found in repeat_signs.written_doubts(
                    tree, main.pages, sign_bars, marked, forgiven))
            except Exception as exc:
                warnings.append(f"the bar-repeat signs were not marked in the reading ({exc})")
        if longer:
            from . import repeat_signs
            say(f"{len(longer)} sign(s) that repeat several bars, found by their ink, written out")
            repeat_signs.mark_longer(tree, [(0, first, count) for first, count in longer])
        main = rests_as_printed(tree, holder, main, doubts, warnings, say, stretches, source,
                                drawn_round=drawn)
        doubts = drawn_as_printed(tree, holder, main.pages, source, doubts, warnings, say)
        waves_as_printed(tree, holder, main.pages, doubts, warnings, say)
        if again is not None:
            try:
                keep_second_reading(again, twice, tree, holder, drawn, stretches)
            except Exception as exc:
                warnings.append(f"{FIRST}'s second reading was not kept ({exc})")
        if drawn:  # a staff of one line has no clef but its own, whatever was read at a line's head
            doubts = [d for d in doubts if not (d.kind == SIGNATURE and d.page in drawn
                                                and d.detail.startswith("the clef changes"))]
        if drawn or stretches:  # last: every check above was made on the staff as drawn
            from . import one_line
            try:
                placed, lost = one_line_bars(tree, holder, main.pages, stretches)
            except Exception as exc:
                warnings.append(f"the one-line stretches were not given their bars ({exc})")
                placed, lost = {}, sorted(stretches)
            doubts.extend(Doubt(**found)
                          for found in one_line.write(tree, main.pages, drawn, placed))
            doubts.extend(Doubt(**found) for found in one_line.unplaced(lost, stretches))
        try:  # an unpitched staff prints no key signature: none is carried onto it
            from . import one_line
            doubts.extend(Doubt(**found) for found in one_line.no_key_when_unpitched(tree))
        except Exception as exc:
            warnings.append(f"key signatures under a percussion clef were left ({exc})")
        # Last of all, and no note is touched: the words round the music.
        doubts, front_block = front_matter_of(tree, main.pages, source, pages, dpi, title,
                                              doubts, warnings, say, name)
        # And the words above and below the staff, from a PDF's own text.
        texts, text_block = staff_text_of(tree, main.pages, source, dpi, holder / "first",
                                          front_block, warnings, say)
        doubts.extend(texts)
        from . import front_matter
        front_matter.placed_since(doubts, front_block, (text_block or {}).get("items") or [])
        close_letters(tree, doubts)
        # After everything that lines the file up with a reading of the page:
        # a bar put in here is one no reading has.
        main, doubts = bars_as_drawn(tree, holder, main, source, doubts, front_block,
                                     text_block, warnings, say)
        main = rests_run_in(tree, holder, main, doubts, front_block, text_block, warnings, say,
                            leave=[*(stretches or {}), *(drawn or {})])
        main = empty_bars_as_printed(tree, holder, main, doubts, front_block, text_block, warnings, say)
        from . import empty_bars
        empty_bars.answer_counted(tree, doubts)
        holes_said(tree, holder, main.pages, doubts, warnings, say)
        ties_possible(tree, main.pages, doubts, warnings, say)
        signs_as_drawn(tree, holder, main.pages, source, doubts, text_block, warnings, say)
        end_lines_as_printed(tree, holder, main.pages, doubts, warnings, say)
        playing_order(tree, holder, main.pages, doubts, warnings, say)
        front_matter.follow_tempi(tree, front_block, text_block, doubts)

        try:  # a first bar the page counts, numbered 0
            from . import begins_again
            doubts.extend(Doubt(**found) for found in begins_again.first_bar(
                tree, main.pages, source, doubts, say))
        except Exception as exc:
            warnings.append(f"the first bar's number was not held against the original ({exc})")
        try:  # numbers only: behind a switch until the app bears two bars of one number
            from . import begins_again
            doubts.extend(Doubt(**found) for found in begins_again.as_printed(
                tree, main.pages, front_block, source, doubts, say))
        except Exception as exc:
            warnings.append(f"the movements' own bar numbers were not looked for ({exc})")

        main = lines_held(tree, holder, main, source, doubts, warnings, say, front_block, text_block)
        numbers_proved(tree, doubts)    # no step after this puts a bar in or takes one out

        # Every staff named is stated, from the part's first bar: no note is touched.
        staves_declared(tree, doubts)
        from . import repeat_signs, two_slashes
        repeat_signs.ended_by_rests(tree)
        slashes = two_slashes.noted(tree)
        signs_beside_notes(tree, holder, main.pages, source, doubts, warnings, say)
        double = two_slashes.write_out(tree, main.pages, doubts, slashes)
        if double:
            say(f"{double} bar(s) under a repeat sign of two slashes written out as the two bars before, going on")
        again = repeat_signs.renewed(tree)
        if again:
            say(f"{again} bar(s) under a repeat sign written out again as the bar they repeat now stands")
        # Keep this last: each bar of the file as it is written held against the page.
        # A step that changes the file goes before it, or a bar is confirmed that is gone.
        drawing, confirmed = held_against_drawing(tree, holder, main.pages, source, doubts,
                                                  warnings, say)
        # And the doubts of one cause on many bars made one (`grouped`).
        from . import accidental_ink, grouped
        reread_settled(tree, doubts, heads_of(tree, holder, main.pages, warnings))
        accidental_ink.settled(tree, doubts)
        doubts = grouped.together(tree, doubts)
        doubts = grouped.headings(grouped.with_repeats(tree, doubts))
        tree.write(out, encoding="UTF-8", xml_declaration=True)
        result = replace(main, musicxml=out, report=out.with_suffix(".doubts.json"),
                         front_matter=front_block, staff_text=text_block,
                         doubts=doubts, warnings=warnings, compared=compared, agreed=agreed,
                         unchecked=len(unchecked), drawing=drawing, confirmed=confirmed,
                         engine=f"{getattr(first, 'name', first)}, "
                                + (f"checked by {getattr(second, 'name', second)}" if asked
                                   else "read twice"))
        return _finish(result, tree, out, preview, say)
    finally:
        if temporary is not None:
            temporary.cleanup()


def close_letters(tree: ET.ElementTree, doubts: Sequence[Doubt]) -> None:
    """An open doubt that letters were not written is settled where the file's
    own text has since put every one of them in (`staff_text_of` runs last).
    Measured on the owner's part on 2026-12-02: F stood at its bar and in an
    open doubt that said it was not written."""
    import re

    from . import drawn

    held = {(mark.text or "").strip() for mark in tree.getroot().iter("rehearsal")}
    for doubt in doubts:
        if doubt.kind != drawn.MARKS or doubt.resolved:
            continue
        named = MARKS_DRAWN.search(doubt.detail or "")
        letters = re.findall(r"[^\s,]+", named.group(1)) if named else []
        if letters and all(letter in held for letter in letters):
            doubt.resolved = "written from the original's own text"


def staff_text_of(tree: ET.ElementTree, spans, source, dpi: float, first: Path,
                  front: dict | None, warnings: list[str], say) -> tuple[list[Doubt], dict | None]:
    """The words above and below the staff, written at their bars
    (`staff_text`, which has the rules): what they say from the PDF's own
    text or, where the page is a picture, read off it (`scan_text`); which
    bar from the first engine's boxes in `first`.  A page the first engine
    left no boxes for gets nothing.  No note is touched, and a failure here
    costs only the words."""
    try:
        import json

        from PIL import Image

        from . import front_read, instruments, rhythm, scan_text, staff_text
        from .pipeline import analyse
        from .recognize.engines import page_file
        from .sources import PageSource, open_source
        from .transcribe import _StretchesDrawn

        src = source if isinstance(source, PageSource) else open_source(source)
        document = getattr(src, "_doc", None)
        lines, readings, staves = {}, {}, {}
        for span in spans:
            path = page_file(first / "xml", span.page, ".reading.json")
            if path is None or not 0 < span.page <= src.page_count():
                continue
            stem = path.name[:-len(".reading.json")]
            found = sorted((first / "pages").glob(f"{stem}.dets_*.json"),
                           key=lambda p: p.stat().st_mtime)
            picture = first / "pages" / f"{stem}.png"
            if not found or not picture.exists():
                continue
            # The boxes are pixels of the picture the engine read; the PDF's
            # words are put on the same scale by that picture's own width.
            with Image.open(picture) as image:
                width = image.width
            lines[span.page] = None
            if document is not None:
                scale = width / document[span.page - 1].rect.width
                lines[span.page] = staff_text.read_pdf(src, span.page - 1, 72.0 * scale)
            if lines[span.page] is None:
                lines[span.page], staves[span.page] = scan_text.page(
                    picture, json.loads(found[-1].read_text(encoding="utf-8")),
                    front, span.page)
            if lines[span.page] is None:
                continue
            readings[span.page] = rhythm.boxed(
                json.loads(path.read_text(encoding="utf-8")),
                json.loads(found[-1].read_text(encoding="utf-8")))
            if staves.get(span.page):
                continue
            try:  # where the staves are, from the page and not from the engine
                # (a stretch of one line with its staff drawn round it, as the
                # engine read it: the last two lines of the owner's part are
                # nothing else, and the eight words over them had no staff)
                _src, seen, _dpi = analyse(_StretchesDrawn(src), pages=[span.page - 1],
                                           dpi=72.0 * scale)
                staves[span.page] = [(staff.top, staff.bottom) for system in seen[0].systems
                                     for staff in system.staves]
            except Exception:
                pass
        if not any(lines.values()):
            return [], None
        known: list[str] = []
        for entry in ((front or {}).get("fields") or {}).values():
            known += [entry.get("text", ""), entry.get("read", "")]
        # (a name over the first bar is no heading: taken for one, "Tub. Bells"
        # was left out wherever a part had it)
        known += [entry.get("text", "") for entry in (front or {}).get("others") or []
                  if not instruments.is_change(entry.get("text", ""))]
        known += [entry.get("title", "") for entry in (front or {}).get("movements") or []]
        known += [entry.get("part", "") for entry in (front or {}).get("pages") or []]
        if any(line.scanned for read in lines.values() for line in read or []):
            known = scan_text.claimed(known, front or {})
        found, block = staff_text.write(tree, spans, readings, lines, known,
                                        front_read.instrument_in, staves)
    except Exception as exc:
        warnings.append(f"the words beside the staff were not read ({exc})")
        return [], None
    written = sum(page["written"] for page in block["pages"])
    lost = sum(page["not_written"] for page in block["pages"])
    offered = sum(page.get("offered", 0) for page in block["pages"])
    if written or lost or offered:
        off = any(page["source"] == "ocr" for page in block["pages"])
        say(f"words beside the staff: {written} written at their bars "
            + ("as read off the scan" if off else "from the file's own text")
            + (f"; {offered} not read surely, listed" if offered else "")
            + (f"; {lost} over a bar that is not known, listed" if lost else ""))
    return [Doubt(**fields) for fields in found], block


def dynamics_as_printed(tree: ET.ElementTree, spans: Sequence[PageRead], readings, layers, seen,
                        warnings: list[str]) -> list[dict]:
    """`dynamics.as_printed`; a fault in it leaves the dynamics as they were
    and the rest of the drawing to be written."""
    import copy

    from . import dynamics

    root = tree.getroot()
    was = copy.deepcopy(root)
    try:
        return dynamics.as_printed(tree, spans, readings, layers, seen)
    except Exception as exc:
        root[:] = list(was)
        warnings.append(f"the dynamics were not put on the notes they are printed at ({exc})")
        return []


def page_pictures(holder: Path, spans: Sequence[PageRead], source) -> tuple[dict, dict]:
    """page -> (its reading with boxes, its picture), for every page, and the
    same for the pages whose repeat signs are looked for in the ink.  Those
    are all of them too: until 2027-01-01 a page that is drawn was left to its
    drawing, and `drawn_bars` only puts in a bar the reading lacks: one the
    reading has with nothing in it stayed empty (22 in one piece of three
    parts, every one a clear sign)."""
    from . import repeat_ink

    every = repeat_ink.load(holder / "first" / "xml", holder / "first" / "pages", spans)
    return every, every


def slashes_as_printed(tree: ET.ElementTree, spans: Sequence[PageRead], pictures: dict,
                       doubts: list[Doubt], sign_bars: list[tuple[int, int]], sign_shapes: dict,
                       warnings: list[str], say) -> list[tuple[int, int]]:
    """Rhythm slashes written as slashes (`slashes.as_printed`).  Returns the
    bars written out from a repeat sign as they then are; `sign_shapes`
    follows them."""
    from . import repeat_signs, slashes

    try:
        changed = slashes.as_printed(tree, spans, pictures, doubts)
        still, again = slashes.follow(tree, spans, sign_bars, changed)
    except Exception as exc:
        warnings.append(f"the rhythm slashes were not read off the original ({exc})")
        return sign_bars
    if changed:
        say(f"{len(changed)} bar(s) of rhythm slashes written as slashes")
    sign_shapes.update(repeat_signs.shapes(tree, again))
    return still


def signs_in_ink(tree: ET.ElementTree, spans: Sequence[PageRead], scanned: dict,
                 doubts: list[Doubt]) -> list[tuple[int, int]]:
    """The bars `repeat_ink.fill` writes out: on the scanned pages
    (`page_pictures`), each empty bar a `repeat-sign-unread` doubt names whose
    ink is the sign as the page prints it elsewhere, or is the sign by its
    shape; and then each bar a `two-bar-repeat` doubt names whose sign is a
    one-bar sign with a counting number over it (`repeat_ink.counted`), after
    those so that it repeats the bar just before it as it now stands.  First of
    all the signs that were read as a rest (`repeat_ink.called_rests`).
    Returns them, (staff from 0, measure index)."""
    from . import repeat_ink

    if not scanned:
        return []
    here = [span for span in spans if span.page in scanned]
    called, said = repeat_ink.called_rests(tree, here, scanned)
    doubts.extend(Doubt(**fields) for fields in said)
    if not any(d.kind in (repeat_ink.KIND, repeat_ink.TWO) and not d.resolved for d in doubts):
        return called
    filled, _looked = repeat_ink.fill(tree, here, scanned, doubts)
    counted, _looked = repeat_ink.counted(tree, here, scanned, doubts)
    return sorted({*counted, *filled, *called}, key=lambda bar: (bar[1], bar[0]))


def seen_boxes(pages: str | Path, spans: Sequence[PageRead]
               ) -> dict[int, list[tuple[str, Sequence[float]]]]:
    """page -> (class, box) of each thing the first engine's detector was sure
    enough of to count as seen (`drawn.sure_of`)."""
    from . import drawn, noteheads, octave_ink, rhythm

    seen = {span.page: [(d.get("cls", ""), d["xyxy"])
                        for d in _detections(Path(pages), span.page) or ()
                        if float(d.get("conf", 0)) >= drawn.sure_of(d.get("cls", ""))]
            for span in spans}
    signed = [span for span in spans if any(
        name.startswith("octave_") or octave_ink._CLEF.match(name) for name, _b in seen[span.page])]
    if not signed:
        return seen
    readings = Path(pages).parent / "xml"
    try:            # an octave line or clef by the number the original has at it
        return octave_ink.boxes_as_read(seen, rhythm.load(readings, pages, signed),
                                        noteheads.page_images(readings, pages, signed))
    except Exception:
        return seen


def drawn_as_printed(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], source,
                     doubts: list[Doubt], warnings: list[str], say) -> list[Doubt]:
    """What the PDF itself draws on a page that is not a scan: dynamics
    (`dynamics`, on a scan too), rehearsal marks, hairpins, noteheads,
    fermatas, double and final barlines, a clef where the file opened a
    repeat (`drawn.as_printed`, which has the rules), and the rolls, on whole
    notes too (`drawn_rolls`; `vector` says what a drawn page is).  On a
    scan: the boxed rehearsal
    letters put on the bars under them, and the fermatas the first engine
    saw and did not write, as doubts.  After
    `rests_as_printed`, which adds bars: the bars a doubt here names in
    words are the file's as it is written.  Returns the
    doubts, without the ones the drawing answers: rehearsal letters read off
    the picture on a page whose drawn marks replace them, and a notehead
    that may be another shape in a bar whose heads are all drawn.  On a
    scan, a doubt that letters could not be placed by counting is resolved
    where every letter it names is now in the file or in a doubt of its own."""
    from . import drawn, drawn_heads, drawn_rolls, noteheads, rhythm, ringing, vector

    try:
        readings = holder / "first" / "xml"
        pages = holder / "first" / "pages"
        images = noteheads.page_images(readings, pages, spans)
        layers = drawn.layers(source, spans, images)
        seen = seen_boxes(pages, spans)
        read = rhythm.load(readings, pages, spans)
        # First, so that a hairpin written next stops before the dynamic it leads to.
        placed_dynamics = dynamics_as_printed(tree, spans, read, layers, seen, warnings)
        look = vector.closer(source, next(iter(layers.values())).scale) if layers else None
        try:
            found, settled = drawn.as_printed(tree, spans, read, layers, seen, images, look)
            if layers:
                rolls = drawn_rolls.as_printed(tree, spans, read, layers, look)
                doubts = [d for d in doubts if not drawn_rolls.answered(d, rolls)]
                found += rolls + drawn_heads.as_printed(tree, spans, read, layers, look)
            found += ringing.as_printed(tree, spans, read, seen, layers)    # a scan's curves to nothing
        finally:
            if look is not None:
                look.close()
        found = [*placed_dynamics, *found]
    except Exception as exc:
        warnings.append(f"the original's own drawing and its boxed letters were not read ({exc})")
        return doubts
    moved = {fields.get("page") for fields in found if fields["resolved"] == drawn.MARKS_DRAWN}
    if all(span.page in layers for span in spans):
        moved.add(None)         # "9 box-like shapes", of the whole file: its marks are read off the drawing
    doubts = [d for d in doubts if not (d.kind == drawn.MARKS and d.page in moved and moved - {None})
              and not (d.kind == noteheads.UNSURE and (d.part, d.measure) in settled)]
    placed = {fields.get("page") for fields in found
              if fields["resolved"] == drawn.MARKS_PLACED}
    for doubt in doubts:    # letters refused by count: now on the bar under them, or said anew
        if doubt.kind == drawn.MARKS and doubt.page in placed and not doubt.resolved \
                and drawn.letters_all_in(tree, doubt.detail, drawn.refused(found, doubt.page)):
            doubt.resolved = drawn.MARKS_PLACED
    doubts.extend(Doubt(**fields) for fields in found)
    if layers:
        say(f"{len(layers)} page(s) are drawn, not scanned: rehearsal marks, hairpins, "
            "noteheads, fermatas, rolls and barlines written as the file draws them")
    return doubts


def waves_as_printed(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead],
                     doubts: list[Doubt], warnings: list[str], say) -> None:
    """The rolls and trills written as a wavy line over their notes
    (`waved.as_printed`), which neither engine reads.  After every step that
    writes a bar anew from a reading, which would lose them."""
    from . import noteheads, rhythm, waved

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        found = waved.as_printed(tree, spans, rhythm.load(readings, pages, spans),
                                 noteheads.page_images(readings, pages, spans))
    except Exception as exc:
        warnings.append(f"the original was not looked over for wavy lines ({exc})")
        return
    doubts.extend(Doubt(**fields) for fields in found)
    written = sum(1 for fields in found if fields["resolved"])
    if written:
        say(f"{written} roll(s) or trill(s) written that the page draws as a wavy line")


def signs_beside_notes(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], source,
                       doubts: list[Doubt], warnings: list[str], say) -> None:
    """The bar a repeat sign repeats, written under the notes printed over the
    sign (`sign_beside`): where a page's drawing shows the two together, or the
    ink did as the page was read.  On a copy: a failure leaves the file as it was."""
    from . import confirm, drawn, noteheads, sign_beside

    known = sign_beside.noted(tree)
    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        layers = drawn.layers(source, spans, noteheads.page_images(readings, pages, spans))
        if layers:
            staves = confirm.witness._staves(tree)
            for row, bars in confirm.read(tree, spans, layers, seen_boxes(pages, spans)).items():
                known |= {(staves[row][0].get("id") or "", bar.indices[0]) for bar in bars
                          if bar.why == confirm.AMONG and len(bar.indices) == 1}
        if not known:
            return
        trial, asked = copy.deepcopy(tree), copy.deepcopy(doubts)
        written = sign_beside.write_out(trial, spans, known, asked)
    except Exception as exc:
        warnings.append(f"no repeat sign beside notes of its own was written out ({exc})")
        return
    if written:
        tree._setroot(trial.getroot())
        doubts[:] = asked
        say(f"{written} bar(s) from a repeat sign with notes of its own: what the sign repeats goes on under them")


def held_against_drawing(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], source,
                         doubts: list[Doubt], warnings: list[str], say
                         ) -> tuple[dict | None, set[tuple[str, int]]]:
    """On a page that is drawn, not scanned: every bar of the finished file
    held against what the page draws in it (`confirm`, which has the rule and
    what it was measured on).  A doubt about a bar the drawing agrees with is
    settled, one about a bar it contradicts says what is different.  The file
    is only read.  Returns (how many bars of each, the bars that agree)."""
    from . import confirm, drawn, noteheads

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        layers = drawn.layers(source, spans, noteheads.page_images(readings, pages, spans))
        verdicts = confirm.check(tree, spans, layers, seen_boxes(pages, spans)) if layers else []
        if not verdicts:
            return None, set()
        open_before = sum(1 for d in doubts if not d.resolved)
        fresh, confirmed = confirm.settle(doubts, verdicts, {
            part.get("id") or "": [m.get("number") or "" for m in part.findall("measure")]
            for part in tree.getroot().findall("part")})
    except Exception as exc:
        warnings.append(f"the reading's bars were not held against the original's own drawing ({exc})")
        return None, set()
    settled = open_before - sum(1 for d in doubts if not d.resolved)
    doubts.extend(Doubt(**fields) for fields in fresh)
    count = {what: sum(1 for v in verdicts if v.what == what)
             for what in (confirm.AGREES, confirm.DIFFERS, confirm.UNCHECKED)}
    say(f"the page's own drawing agrees with {count[confirm.AGREES]} bar(s), differs from "
        f"{count[confirm.DIFFERS]} and could not be held against {count[confirm.UNCHECKED]}; "
        f"{settled} doubt(s) settled by it")
    return count, confirmed


def bars_as_drawn(tree: ET.ElementTree, holder: Path, main: TranscribeResult, source,
                  doubts: list[Doubt], front: dict | None, text: dict | None,
                  warnings: list[str], say) -> tuple[TranscribeResult, list[Doubt]]:
    """On a page that is drawn, not scanned: the bars, rest counts and time
    signatures the page draws and the file has not (`drawn_bars`, which has
    the rules).  Last of all, because every step before it lines the file's
    bars up with the first engine's reading, and a bar put in has none.  So
    whatever names a bar moves here: each doubt, with the bars it names in
    words, the pages' spans, the movements and the words beside the staff.
    The bars are added up again where anything changed.  On a copy: a failure
    leaves the file and the doubts as they were."""
    from . import drawn, drawn_bars, dropped_bars, noteheads, rhythm
    from .transcribe import REST_AND_NOTES, VOICE_RESTS, arithmetic_doubts

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        pictures = noteheads.page_images(readings, pages, main.pages)
        layers = drawn.layers(source, main.pages, pictures)
        if not layers:
            return main, doubts
        seen = seen_boxes(pages, main.pages)
        read = rhythm.load(readings, pages, main.pages)
        stray = drawn_bars.strays(tree, main.pages, read, layers, seen)
        if stray:
            main = strays_taken_out(tree, main, stray, doubts, front, text)
            say(f"{len(stray)} bar(s) of a repeat sign stood where the original draws none: "
                "left to its drawing")
        trial = copy.deepcopy(tree)
        written = drawn_bars.as_printed(trial, main.pages, read, layers, seen, pictures)
        spans, before = [], 0
        for span in main.pages:
            more = sum(count for _at, count, page in written.put_in if page == span.page)
            spans.append(replace(span, first_measure=span.first_measure + before,
                                 measures=span.measures + more))
            before += more
        sums = arithmetic_doubts(trial, spans) if written.doubts else []
    except Exception as exc:
        warnings.append(f"the reading's bars were not held against the bars the original draws ({exc})")
        return main, doubts
    if written.put_in:
        was = [m.get("number") or "" for m in tree.getroot().find("part").findall("measure")]
        now = [m.get("number") or "" for m in trial.getroot().find("part").findall("measure")]
        drawn_bars.move(doubts, written.put_in, was, now)
        for entry in [*((front or {}).get("movements") or []), *((text or {}).get("items") or [])]:
            if isinstance(entry.get("measure"), int):
                entry["measure"] = drawn_bars.shifted(entry["measure"], written.put_in)
        main = replace(main, pages=spans, measures=main.measures + before,
                       parts=[{**entry, "measures": len(now)} for entry in main.parts])
    if written.doubts:
        kinds = (BAR_LENGTH, REST_AND_NOTES, VOICE_RESTS)
        kept = [d for d in doubts if d.kind not in kinds]
        at = next((k for k, d in enumerate(doubts) if d.kind in kinds), len(kept))
        at = len([d for d in doubts[:at] if d.kind not in kinds])
        doubts = [*kept[:at], *sums, *kept[at:]]
        tree._setroot(trial.getroot())
    drawn_bars.settle(doubts, written)
    doubts.extend(Doubt(**fields) for fields in written.doubts)
    if written.doubts:
        say(f"the bars the page draws: {before} put in, "
            f"{sum(1 for d in written.doubts if d['resolved'])} change(s) written, "
            f"{sum(1 for d in written.doubts if not d['resolved'])} left as doubts")
    return main, notes_as_drawn(tree, main.pages, read, layers, seen, doubts, warnings, say)


def lines_held(tree: ET.ElementTree, holder: Path, main: TranscribeResult, source,
               doubts: list[Doubt], warnings: list[str], say, front: dict | None = None,
               text: dict | None = None) -> TranscribeResult:
    """The numbers printed at the lines against the bars the reading ends with
    (`line_numbers`, which has the rule): the older doubts they answer, and one
    for each stretch that is still short or long.  Before that the bars the
    original does not print are taken out, where its numbers count them
    (`extra_bars.as_counted`)."""
    from . import begins_again, drawn, extra_bars, line_numbers, noteheads, ruled

    try:
        numbers, rows, end = main.line_numbers, main.line_rows, None
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        layers = drawn.layers(source, main.pages, noteheads.page_images(readings, pages, main.pages))
        staves = [_staves_in(part) for part in tree.getroot().findall("part")]
        if layers and len(layers) == len(main.pages):
            lines = ruled.lines_of(layers, seen_boxes(pages, main.pages), [span.page for span in main.pages])
            drawn_numbers, drawn_rows, last = line_numbers.from_drawing(lines, sum(staves))
            if len(drawn_numbers) >= max(len(numbers), 2):
                numbers, rows, end = drawn_numbers, drawn_rows, last
            if lines:
                doubts.extend(Doubt(**fields) for fields in begins_again.not_counted(
                    tree, main.pages, numbers, [bar.count for bar in lines[0].bars], doubts, say))
        elif numbers and not layers:
            opening = begins_again.opening_seen(tree, main.pages, pages, doubts)
            if opening:
                doubts.extend(Doubt(**fields) for fields in begins_again.not_counted(
                    tree, main.pages, numbers, opening, doubts, say))
        gone = extra_bars.as_counted(tree, line_numbers.too_long(tree, main.pages, numbers, rows, end), doubts)
        if gone:
            main = bars_taken_out(tree, main, gone, doubts, front, text)
            say(f"{len(gone)} bar(s) the original does not print taken out: its numbers count without them")
        found = line_numbers.held(tree, main.pages, numbers, rows, doubts, end)
    except Exception as exc:
        warnings.append(f"the reading's bars were not held against the numbers at the lines ({exc})")
        return main
    doubts.extend(Doubt(**fields) for fields in found)
    if numbers:
        say("the numbers printed at the lines: " + (
            f"{len(found)} stretch(es) with more or fewer bars than they count" if found else
            "the reading holds the bars they count"))
    return main


def strays_taken_out(tree: ET.ElementTree, main: TranscribeResult, stray: Sequence[int],
                     doubts: list[Doubt], front: dict | None, text: dict | None) -> TranscribeResult:
    """Bars put in by a repeat sign's ink at a guessed place
    (`drawn_bars.strays`) taken out again, and what was said of them: they
    were never the reading's."""
    from . import sign_bars

    doubts[:] = [d for d in doubts if not (d.resolved == sign_bars.PUT and d.measure in stray)]
    said = {id(d) for d in doubts}
    main = bars_taken_out(tree, main, [(k, None) for k in stray], doubts, front, text)
    doubts[:] = [d for d in doubts if id(d) in said]
    return main


def bars_taken_out(tree: ET.ElementTree, main: TranscribeResult, gone: Sequence[tuple[int, int | None]],
                   doubts: list[Doubt], front: dict | None, text: dict | None) -> TranscribeResult:
    """The bars of `extra_bars.as_counted` taken out: every doubt, movement,
    text and page keeps its bars, and one resolved doubt at each place says
    which were taken out."""
    from . import extra_bars, frame

    trial = copy.deepcopy(tree)
    part = trial.getroot().find("part")
    was = [m.get("number") or "" for m in part.findall("measure")]
    extra_bars.take_out(trial, gone)
    now = [m.get("number") or "" for m in part.findall("measure")]
    left = dict(gone)

    def where(index: int) -> int:
        """A bar taken out is the bar that holds its notes, or the next one."""
        keep = left.get(index, index)
        while keep is None:
            index += 1
            keep = left.get(index, index)
        return min(keep - sum(1 for k in left if k < keep), len(now) - 1)

    said: dict[int, list[int]] = {}
    for index, keep in gone:
        said.setdefault(where(index), []).append(index)
    for doubt in doubts:
        if doubt.measure in left and not doubt.resolved:
            doubt.resolved = extra_bars.COUNTED
        elif doubt.kind == extra_bars.SPLIT and not doubt.resolved and doubt.measure in left.values():
            doubt.resolved = extra_bars.COUNTED
    if len(set(was)) == len(was):
        dropped_bars.retell(doubts, {number: now[where(k)] for k, number in enumerate(was) if k not in left})
    for doubt in doubts:
        if doubt.measure is not None and 0 <= doubt.measure < len(was):
            index, doubt.measure = doubt.measure, where(doubt.measure)
            if doubt.number == was[index]:
                doubt.number = now[doubt.measure]
    for entry in [*((front or {}).get("movements") or []), *((text or {}).get("items") or [])]:
        if isinstance(entry.get("measure"), int):
            entry["measure"] = where(entry["measure"])
    spans, before = [], 0
    for span in main.pages:
        fewer = sum(1 for k in left if span.first_measure <= k < span.first_measure + span.measures)
        spans.append(replace(span, first_measure=span.first_measure - before, measures=span.measures - fewer))
        before += fewer
    for at, indices in sorted(said.items()):
        held = any(left[k] is not None for k in indices)
        doubts.append(Doubt(
            frame.KIND,
            f"{len(indices)} bar(s) that the original does not print were taken out "
            + ("here: this bar had been read in pieces, and one of them holds all its notes" if held else
               "before this one: nothing was read in them")
            + ".  The numbers printed at the lines before and after count the bars without them",
            page=next((s.page for s in spans if s.first_measure <= at < s.first_measure + s.measures), None),
            part=part.get("id"), measure=at, number=now[at], resolved=extra_bars.COUNTED))
    tree._setroot(trial.getroot())
    return replace(main, pages=spans, measures=main.measures - len(gone),
                   parts=[{**entry, "measures": len(now)} for entry in main.parts])


def notes_as_drawn(tree: ET.ElementTree, spans: Sequence[PageRead], readings, layers, seen,
                   doubts: list[Doubt], warnings: list[str], say) -> list[Doubt]:
    """The clefs, note values, rests, tuplets and beams a drawn page draws
    (`drawn_notes`, which has the rules), once the file holds its bars, and
    then each bar the drawing still contradicts, written whole where the
    drawing is sure of it (`drawn_whole`).  The bars are added up again where
    anything changed.  On a copy, as `bars_as_drawn`."""
    from . import drawn_notes, drawn_whole, tuplet_brackets
    from .transcribe import REST_AND_NOTES, VOICE_RESTS, arithmetic_doubts

    try:
        trial = copy.deepcopy(tree)
        bracketed = drawn_notes.brackets(trial, spans, readings, layers, seen)
        found = drawn_notes.as_drawn(trial, spans, readings, layers, seen)
        whole = drawn_whole.as_drawn(trial, spans, layers, seen)
        found += whole
        # Last: a bar written again above has its tuplets' brackets guessed
        # from its beams; the page says which it draws.
        page_of = {index: span.page for span in spans
                   for index in range(span.first_measure, span.first_measure + span.measures)}
        found += tuplet_brackets.write(trial, bracketed, page_of, "draws")
        sums = arithmetic_doubts(trial, spans) if found else []
    except Exception as exc:
        warnings.append(f"the reading's notes were not held against the ones the original draws ({exc})")
        return doubts
    if not found:
        return doubts
    tree._setroot(trial.getroot())
    kinds = (BAR_LENGTH, REST_AND_NOTES, VOICE_RESTS)
    at = next((k for k, d in enumerate(doubts) if d.kind in kinds), len(doubts))
    doubts = [*doubts[:at], *sums, *(d for d in doubts[at:] if d.kind not in kinds)]
    drawn_notes.settle(doubts, found)
    doubts.extend(Doubt(**fields) for fields in found)
    drawn_whole.settle(doubts, whole)
    say(f"the notes the page draws: {sum(1 for d in found if d['resolved'])} change(s) written")
    return doubts


def signs_as_drawn(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], source,
                   doubts: list[Doubt], text: dict | None, warnings: list[str], say) -> None:
    """On a page that is drawn, not scanned: accents and dots, ties, grace
    notes, rolled chords, the dashed line after a "rit.", and words printed at
    a barline, each where the page draws it (`drawn_signs`, which has the
    rules).  After `bars_as_drawn`, which gives each bar drawn its measure.
    On a copy: a failure leaves the file as it was."""
    from . import drawn, drawn_signs, noteheads, rhythm

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        layers = drawn.layers(source, spans, noteheads.page_images(readings, pages, spans))
        if not layers:
            return
        seen = {span.page: [(d.get("cls", ""), d["xyxy"])
                            for d in _detections(pages, span.page) or ()
                            if float(d.get("conf", 0)) >= drawn.sure_of(d.get("cls", ""))]
                for span in spans}
        trial, items = copy.deepcopy(tree), copy.deepcopy((text or {}).get("items") or [])
        found = drawn_signs.as_printed(trial, spans, rhythm.load(readings, pages, spans),
                                       layers, seen, items)
    except Exception as exc:
        warnings.append(f"accents, ties and grace notes were not held against the original ({exc})")
        return
    if found:
        tree._setroot(trial.getroot())
        if text and items:
            text["items"] = items
        doubts.extend(Doubt(**fields) for fields in found)
        say(f"accents, ties, grace notes and the length of a rit. as the page draws them: "
            f"{sum(1 for fields in found if fields['resolved'])} kind(s) of change written")


def rests_as_printed(tree: ET.ElementTree, holder: Path, main: TranscribeResult,
                     doubts: list[Doubt], warnings: list[str], say,
                     stretches: dict | None = None, source=None,
                     drawn_round: dict | None = None) -> TranscribeResult:
    """The count over each multi-bar rest, read off the page and written in
    (`rest_counts.as_printed`, which has the rule).  After everything that
    holds a bar by its index: bars are added, every doubt keeps its bar and
    the pages' spans grow.  Returns the result with those spans."""
    from . import drawn, dropped_bars, noteheads, rest_counts, rhythm, ruled

    try:
        readings = holder / "first" / "xml"
        part = tree.getroot().find("part")
        was = [m.get("number") for m in part.findall("measure")] if part is not None else []
        plain = rest_counts.as_printed_pictures(readings, holder / "first" / "pages",
                                                main.pages) if stretches or drawn_round else {}
        # On a page whose PDF draws its music, a count the drawn bars under
        # the sign deny is not taken (`rest_counts.found`).
        drawn_lines: dict[int, list] = {}
        if source is not None:
            layers = drawn.layers(source, main.pages, noteheads.page_images(
                readings, holder / "first" / "pages", main.pages))
            if layers:
                for line in ruled.lines_of(layers, seen_boxes(holder / "first" / "pages",
                                                              main.pages),
                                           [span.page for span in main.pages]):
                    drawn_lines.setdefault(line.page, []).append(
                        (line.y, line.space, [(bar.x0, bar.x1, bar.count) for bar in line.bars],
                         line.checked))
        found, put = rest_counts.as_printed(
            tree, main.pages, rhythm.load(readings, holder / "first" / "pages", main.pages),
            rest_counts.images(readings, holder / "first" / "pages", main.pages),
            one_line={page: ((stretches or {}).get(page), plain[page]) for page in plain
                      if page in (stretches or {}) or page in (drawn_round or {})},
            drawn=drawn_lines)
    except Exception as exc:
        warnings.append(f"the multi-bar rests' counts were not read off the original ({exc})")
        return main
    if put:
        now = [m.get("number") for m in part.findall("measure")]

        def where(index: int) -> int:
            return index + sum(added for at, added in put if at < index)

        for doubt in doubts:
            if doubt.measure is None or not 0 <= doubt.measure < len(was):
                continue
            index = doubt.measure
            doubt.measure = where(index)
            if doubt.number == was[index]:
                doubt.number = now[doubt.measure]
        # and the bars they name in their words
        once = {number for number, many in Counter(was).items() if many == 1}
        dropped_bars.retell([d for d in doubts if d.part in (None, part.get("id"))],
                            {number: now[where(index)] for index, number in enumerate(was)
                             if number in once and number})
        pages, before = [], 0
        for span in main.pages:
            more = sum(added for at, added in put
                       if span.first_measure <= at < span.first_measure + span.measures)
            pages.append(replace(span, first_measure=span.first_measure + before,
                                 measures=span.measures + more))
            before += more
        main = replace(main, pages=pages, measures=main.measures + before)
        say(f"{len(put)} multi-bar rest(s) given the count the page prints over them: "
            f"{before} bar(s) added")
    for fields in found:        # a time signature written with its rest answers the question about it
        if fields["kind"] == SIGNATURE and fields["resolved"]:
            metre = fields["detail"].split(" time signature", 1)[0]
            asked = [d for d in doubts if d.kind == SIGNATURE and not d.resolved and d.page == fields["page"]
                     and d.detail.startswith(f"{metre} time signature on page")
                     and d.measure is not None and d.measure <= fields["measure"]]
            if asked:
                doubts.remove(max(asked, key=lambda d: d.measure))
    doubts.extend(Doubt(**fields) for fields in found)
    unread = sum(1 for fields in found if fields["kind"] == rest_counts.UNREAD)
    if unread:
        say(f"{unread} multi-bar rest(s) whose count could not be read: the bars after "
            "each are numbered too low")
    return main


def rests_run_in(tree: ET.ElementTree, holder: Path, main: TranscribeResult,
                 doubts: list[Doubt], front: dict | None, text: dict | None,
                 warnings: list[str], say, leave: Sequence[int] = ()) -> TranscribeResult:
    """The rests of many bars the first engine ran into the bar of music
    beside them, put in (`rest_run_in`, which has the rule).  After
    `bars_as_drawn`, which has the better witness where there is one, and like
    it everything that names a bar moves.  On a copy: a failure leaves the
    file as it was."""
    from . import drawn, drawn_bars, rest_by_marks, rest_counts, rest_run_in, rhythm

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        trial, items = copy.deepcopy(tree), copy.deepcopy((text or {}).get("items") or [])
        read, images = (rhythm.load(readings, pages, main.pages),
                        rest_counts.images(readings, pages, main.pages))
        found, put, done = rest_run_in.as_printed(
            trial, main.pages, read, images, leave=leave, items=items,
            marks=lambda: drawn.letters_in_picture(tree, main.pages, read, images))
    except Exception as exc:
        warnings.append(f"the rests run into the bar beside them were not looked for ({exc})")
        return main
    if put:
        if text:
            text["items"] = items
        main = bars_put_in(tree, trial, main, put, doubts, front)
        rest_run_in.settle(doubts, done, put)
        drawn.letters_now_in(tree, doubts)
        say(f"{len(put)} rest(s) the first engine ran into the bar beside them put in: "
            f"{sum(count for _at, count, _page in put)} bar(s)")
    doubts.extend(Doubt(**fields) for fields in rest_run_in.not_said(doubts, found))
    # and a count nothing could read, where the boxed bar numbers after it agree on it
    try:
        trial, told = copy.deepcopy(tree), copy.deepcopy(doubts)
        put = rest_by_marks.as_printed(trial, told)
    except Exception as exc:
        warnings.append(f"the unread rests were not held against the boxed bar numbers ({exc})")
        return main
    if put:
        doubts[:] = told
        for item in (text or {}).get("items") or []:
            if isinstance(item.get("measure"), int):
                item["measure"] = drawn_bars.shifted(item["measure"], put)
        main = bars_put_in(tree, trial, main, put, doubts, front)
        say(f"{len(put)} rest(s) whose number was not read given the length the boxed bar "
            "numbers want")
    return main


def empty_bars_as_printed(tree: ET.ElementTree, holder: Path, main: TranscribeResult,
                          doubts: list[Doubt], front: dict | None, text: dict | None,
                          warnings: list[str], say) -> TranscribeResult:
    """The bars that hold nothing at all, looked at on the picture again
    (`empty_bars`, which has the rule).  After every step that puts bars in or
    fills one.  On a copy: a failure leaves the file and the doubts."""
    from . import drawn_bars, empty_bars, frame, rest_counts, rhythm

    try:
        readings, pages = holder / "first" / "xml", holder / "first" / "pages"
        boxed = rhythm.load(readings, pages, main.pages)
        gone = empty_bars.headings(tree, main.pages, boxed)
        if gone:
            trial, held = copy.deepcopy(tree), list(doubts)
            empty_bars.without_headings(trial, gone)
            tree._setroot(trial.getroot())
            main = bars_taken_out(tree, main, [(k, None) for k in gone], doubts, front, text)
            known = {id(d) for d in held}
            for doubt in doubts:
                if id(doubt) not in known:
                    doubt.kind, doubt.resolved = frame.KIND, empty_bars.HEADING
                    doubt.detail = ("the line opens with a repeat behind its clef; the first engine had a bar of "
                                    "its own for the clef, which the original does not print, and it was taken out")
            say(f"{len(gone)} bar(s) that were only a clef before a repeat taken out")
            boxed = rhythm.load(readings, pages, main.pages)
        trial, told, blocks = copy.deepcopy(tree), copy.deepcopy(doubts), []
        found = empty_bars.as_printed(trial, main.pages, boxed,
                                      rest_counts.images(readings, pages, main.pages), told, blocks)
        filled = copy.deepcopy(trial)
        put = empty_bars.put_in(filled, blocks) if blocks else []
    except Exception as exc:
        warnings.append(f"the bars nothing was read in were not looked at again ({exc})")
        return main
    if not found:
        return main
    tree._setroot(trial.getroot())
    doubts[:] = told
    doubts.extend(Doubt(**fields) for fields in found)
    if put:
        for item in (text or {}).get("items") or []:
            if isinstance(item.get("measure"), int):
                item["measure"] = drawn_bars.shifted(item["measure"], put)
        main = bars_put_in(tree, filled, main, put, doubts, front)
    say(f"bars nothing was read in: {len(found)} doubt(s)")
    return main


def ties_possible(tree: ET.ElementTree, spans: Sequence[PageRead], doubts: list[Doubt],
                  warnings: list[str], say) -> None:
    """A tie between two different drums made the first one ringing on
    (`ringing.no_ties`).  After every step that writes a head, a tie or an
    instrument's name.  On a copy: a failure leaves the file."""
    from . import ringing

    try:
        trial = copy.deepcopy(tree)
        found = ringing.no_ties(trial)
    except Exception as exc:
        warnings.append(f"the ties on the percussion staves were not looked at ({exc})")
        return
    if found:
        tree._setroot(trial.getroot())
        for fields in found:
            fields["page"] = next((s.page for s in spans if s.first_measure <= fields["measure"]
                                   < s.first_measure + s.measures), None)
        doubts.extend(Doubt(**fields) for fields in found)
        say(f"{len(found)} tie(s) between two different drums written as the first ringing on")


def holes_said(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead], doubts: list[Doubt],
               warnings: list[str], say) -> None:
    """Part of a bar nothing was read in: the printed rest written, or filled
    as the like bars of the piece and asked about (`holes`, which has the rule).  After every step
    that fills a bar from the original.  On a copy: a failure leaves both."""
    from . import hole_rests, holes, repeat_ink

    try:
        trial, told = copy.deepcopy(tree), copy.deepcopy(doubts)
        try:
            pictures = hole_rests.Pictures(trial, spans, repeat_ink.load(
                holder / "first" / "xml", holder / "first" / "pages", spans))
            found = holes.as_printed(trial, spans, told, pictures)
        except Exception as exc:
            warnings.append(f"the gaps were not looked at on the original ({exc})")
            trial, told = copy.deepcopy(tree), copy.deepcopy(doubts)
            found = holes.as_printed(trial, spans, told)
    except Exception as exc:
        warnings.append(f"the bars partly read were not looked for ({exc})")
        return
    tree._setroot(trial.getroot())
    doubts[:] = told
    doubts.extend(Doubt(**fields) for fields in found)
    if found:
        say(f"bars part of which was not read: {len(found)} doubt(s)")


def end_lines_as_printed(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead],
                         doubts: list[Doubt], warnings: list[str], say) -> None:
    """A final barline that is a double or a plain one by its ink written as
    that (`end_lines`).  On a copy: a failure leaves the file."""
    from . import end_lines, repeat_ink

    try:
        trial = copy.deepcopy(tree)
        found = end_lines.as_printed(trial, spans, repeat_ink.load(holder / "first" / "xml", holder / "first" / "pages", spans))
    except Exception as exc:
        warnings.append(f"the final barlines were not held against the original ({exc})")
        return
    if found:
        tree._setroot(trial.getroot())
        doubts.extend(Doubt(**fields) for fields in found)
        say("final barlines the original does not draw were written as it draws them")


def playing_order(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead],
                  doubts: list[Doubt], warnings: list[str], say) -> None:
    """Segno and coda held against their shapes on the picture, and what sends
    a player nowhere said (`jumps`).  After the words are written and every bar
    is in its place.  On a copy: a failure leaves the file."""
    from . import jumps, repeat_ink

    try:
        trial = copy.deepcopy(tree)
        pictures = repeat_ink.load(holder / "first" / "xml", holder / "first" / "pages", spans)
        begins = jumps.corners(trial, spans, pictures)
        found, asked = jumps.as_printed(trial, spans, pictures)
        def page_of(index: int) -> int | None:
            return next((span.page for span in spans
                         if span.first_measure <= index < span.first_measure + span.measures), None)

        found += jumps.unanswered(trial, page_of, asked)
        found += jumps.brackets(trial, page_of, begins)
        found += jumps.unended(trial, page_of)
    except Exception as exc:
        warnings.append(f"the segno and coda signs were not held against the original ({exc})")
        return
    tree._setroot(trial.getroot())
    doubts.extend(Doubt(**fields) for fields in found)
    if found:
        say(f"segno, coda and the words that go with them: {len(found)} doubt(s)")


def numbers_proved(tree: ET.ElementTree, doubts: list[Doubt]) -> None:
    """The numbers in frames put on their bars (`drawn.numbers_proved`), after
    the last step that changes how many bars there are and before the bars are
    numbered anew by movement."""
    from . import drawn

    found = drawn.numbers_proved(tree)
    doubts.extend(Doubt(**fields) for fields in found)
    if any(fields["resolved"] for fields in found):
        for doubt in doubts:
            if doubt.kind == drawn.MARKS and not doubt.resolved and "box-like shape(s)" in doubt.detail:
                doubt.resolved = drawn.NUMBERS_PLACED


def bars_put_in(tree: ET.ElementTree, trial: ET.ElementTree, main: TranscribeResult,
                put: Sequence[tuple[int, int, int]], doubts: list[Doubt],
                front: dict | None) -> TranscribeResult:
    """`trial`, a copy of `tree` with bars put in (`drawn_bars.Written.put_in`),
    made the reading: every doubt, movement and page keeps its bars."""
    from . import drawn_bars

    was = [m.get("number") or "" for m in tree.getroot().find("part").findall("measure")]
    now = [m.get("number") or "" for m in trial.getroot().find("part").findall("measure")]
    drawn_bars.move(doubts, put, was, now)
    for entry in (front or {}).get("movements") or []:
        if isinstance(entry.get("measure"), int):
            entry["measure"] = drawn_bars.shifted(entry["measure"], put)
    spans, before = [], 0
    for span in main.pages:
        more = sum(count for _at, count, page in put if page == span.page)
        spans.append(replace(span, first_measure=span.first_measure + before,
                             measures=span.measures + more))
        before += more
    tree._setroot(trial.getroot())
    return replace(main, pages=spans, measures=main.measures + before,
                   parts=[{**entry, "measures": len(now)} for entry in main.parts])


def heads_as_printed(tree: ET.ElementTree, holder: Path, spans: Sequence[PageRead],
                     other: ET.ElementTree | None, doubts: list[Doubt], warnings: list[str],
                     say) -> None:
    """The noteheads the page prints, read off the first engine's own boxes
    (`noteheads.as_printed`, which has the rule and its measurements): a
    cross a second witness confirms is written, anything else it sees is a
    doubt.  After `copy_noteheads`, whose crosses on a line are a witness."""
    from . import accidental_ink, noteheads, rhythm

    try:
        readings = holder / "first" / "xml"
        boxed = rhythm.load(readings, holder / "first" / "pages", spans)
        pictures = noteheads.page_images(readings, holder / "first" / "pages", spans)
        found = noteheads.as_printed(tree, spans, boxed, pictures, other)
    except Exception as exc:
        warnings.append(f"the noteheads were not read off the original ({exc})")
        return
    trial = copy.deepcopy(tree)
    try:  # the sharps, flats and naturals the reading lost, and those it made up
        signs = accidental_ink.as_printed(trial, spans, boxed, pictures)
    except Exception as exc:
        warnings.append(f"the accidentals were not held against the original ({exc})")
    else:
        if signs:
            tree.getroot()[:] = list(trial.getroot())
            doubts.extend(Doubt(**fields) for fields in signs)
            say(f"accidentals held against what the original prints: {len(signs)} bar(s)")
    # a bar taken from the page read plain has its record already
    # (`five_lines_as_printed`); it is not said twice
    said = {(d.kind, d.measure) for d in doubts if d.measure is not None}
    found = [fields for fields in found
             if (fields["kind"], fields.get("measure")) not in said]
    doubts.extend(Doubt(**fields) for fields in found)
    written = sum(1 for fields in found if fields["kind"] == noteheads.WRITTEN)
    if written:
        say(f"cross or triangle noteheads written in {written} bar(s) as the page "
            "prints them")


def _finish(result: TranscribeResult, tree: ET.ElementTree, out: Path, preview: bool,
            say) -> TranscribeResult:
    if preview:
        try:
            result.preview = _preview(tree, out.with_suffix(".preview.pdf"), result.warnings)
        except Exception as exc:
            result.warnings.append(f"no preview: {exc}")
    result.report.write_text(json.dumps(result.as_dict(), indent=2), encoding="utf-8")
    say(result.summary())
    return result
