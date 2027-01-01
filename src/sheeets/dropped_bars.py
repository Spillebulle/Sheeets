"""A bar the first engine dropped from a line, put in from the second.

Copisteria's front end counts a first or last stretch of a line as a bar only
if it holds something its detector calls music (`missing_bars.edge_drops`), so
a whole-bar rest it missed or a bar-repeat sign it did not see takes the bar
with it: every bar after it is numbered one low and the music in it, if any,
is gone.  `missing_bars` says so and changes nothing.  Audiveris usually has
the bar.

This puts it in, where four things hold, each there for a count (`NOTES.md`,
"Dropped bars, put in from Audiveris (2026-11-13)"):

- **The page shows it.**  Copisteria's own barlines, counted level with the
  line's clef, give the line exactly the bars Audiveris has in it, and the
  file's line holds exactly as many fewer as Audiveris has bars that pair with
  none of the file's; every bar of the file's line pairs with a bar of
  Audiveris's line; and the page has the same number of lines in all three.
  Without the count a rest the engines count differently was taken for two
  bars (a timpani piece) with every other guard passed.
- **Audiveris read it the same each time** and it adds up
  (`two_engines.settled_bars`, `score_xml.check`).  Bars with notes that it
  read differently from one reading to the next were worse in four runs of
  four on engraved percussion.
- **The same clef, key and time** as the file's bar before it.
- **The place is certain**: the file's bars either side of it hold the same
  notes in both engines (or there is no bar on that side at all), or
  Copisteria's detections say it dropped exactly these bars from that edge of
  the line.

Measured on the engraved sets (a ceiling): 47 runs of bars, 56 bars, every
one exactly the key's bar.  A bar of a multi-bar rest is never put in, nor
anything into a part of several staves or a file of several parts: the
barlines are only counted line by line for one staff.

Only the notes cross (as in `two_engines._dress`): Audiveris's words, clefs,
barlines, ties and slurs stay behind.  The bars after it are renumbered, the
doubts that name a bar by its index follow, and each bar put in is a doubt,
resolved, with taking it out again as its candidate (`decisions.remove_bar`).

Pure functions over two trees and the page's line counts, except
`page_lines`, which reads each page's detections from its folder.
"""

from __future__ import annotations

import copy
import json
import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import many_bars, missing_bars, notes as notes_mod

KIND = "bar-put-in"
FIRST = "copisteria"
SECOND = "audiveris"
#: The words of an engine-difference doubt for bars the second engine has and the
#: first lacks, as `two_engines` writes them, read here.
SECOND_HAS = f"the reading at {SECOND} has "
NOT_HERE = " this one that this file does not"
#: How many bars `missing_bars` says a page may lack.
SHORT = re.compile(r"about (\d+) bars? of this page")
PUT_IN = f"put in the bar {SECOND} read"
ENGINES_DIFFER = "engines-differ"
TWO_BAR = "two-bar-repeat"
_BARS = re.compile(r"\b(bars? |bar\(s\) |Bars: )(\d+(?:(?:, | and | to |-)\d+(?![\d/]| more))*)")
# A number the page prints, not one of the file's: "bar 35 as the original
# counts", "begins at bar 150 in the original", "system 3: bar 1 is a 14-bar
# rest on the original", "this system ... (it starts at bar 58)".
_PRINTED_AFTER = re.compile(r"\s*(?:as the original counts|(?:is a \d+-bar rest )?[io]n the original)")
_PRINTED_BEFORE = re.compile(r"(?:system \d+: |it starts at )$")
_NOT_COPIED = ("print", "attributes", "direction", "harmony", "barline", "sound")


@dataclass
class Found:
    at: int               # the bar is put in before this measure of the file
    sources: list[int]    # measures of the second engine's file, in order
    page: int
    row: int              # line of the page, from 0
    shown: int            # bars the page's barlines count in the line
    held: int             # bars the file held there
    opens: bool           # the first of them opens the line


def page_lines(pages: str | Path, spans: Sequence) -> dict[int, list[tuple]]:
    """page -> per line (bars counted level with its clef, bars the first
    engine drops from its start, from its end), from the first engine's
    detections.  A page without detections, or with no clef seen, has none."""
    from .recognize.engines import page_file

    out = {}
    for span in spans:
        found = page_file(Path(pages), span.page, ".dets_*.json")
        if found is None:
            continue
        try:
            dets = json.loads(found.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(dets, list):
            continue
        try:
            edges = missing_bars._edges([d for d in dets if isinstance(d, dict)])
        except (KeyError, TypeError, ValueError, IndexError):
            edges = None
        if edges:
            out[span.page] = [tuple(edge[:3]) for edge in edges]
    return out


def _in_multi_rest(part: ET.Element) -> set[int]:
    out, left = set(), 0
    for index, measure in enumerate(part.findall("measure")):
        count = measure.findtext("attributes/measure-style/multiple-rest")
        if count and count.strip().isdigit() and int(count) > 1:
            left = int(count)
        if left:
            out.add(index)
            left -= 1
    return out


def _same(here: notes_mod.Bar, there: notes_mod.Bar) -> bool:
    return bool(here.notes) and \
        Counter(e.key() for e in here.notes) == Counter(e.key() for e in there.notes)


def find(tree: ET.ElementTree, other: ET.ElementTree, settled: set[tuple[str, int]],
         spans: Sequence, other_spans: Sequence, shown: Mapping[int, Sequence[tuple]],
         refused: list[tuple[Found, str]] | None = None) -> list[Found]:
    """The bars of `other` to put into `tree`, by the rules at the top.

    Given a list as `refused`, the bars the page's barlines and the second
    engine both show that fail one of the other rules are added to it, each
    with the reason in words: they are candidates, not changes."""
    refused = [] if refused is None else refused
    from . import score_xml

    parts, others = tree.getroot().findall("part"), other.getroot().findall("part")
    if len(parts) != 1 or len(others) != 1 or missing_bars._staves(tree) != 1 \
            or missing_bars._staves(other) != 1:
        return []
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    if len(mine) != 1 or len(theirs) != 1 or not mine[0].bars or not theirs[0].bars:
        return []
    a, b = mine[0].bars, theirs[0].bars
    pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches([a]),
                                notes_mod.unpitched_as_pitches([b]))
    to_other = {i: j for i, j in pairs if i is not None and j is not None}
    to_mine = {j: i for i, j in to_other.items()}
    part_id = others[0].get("id", "")
    sound = [checked.ok for checked in score_xml.check(other)]
    rests = _in_multi_rest(others[0])
    by_page = {span.page: span for span in other_spans}
    out: list[Found] = []
    for span in spans:
        edges, there_span = shown.get(span.page), by_page.get(span.page)
        if not edges or there_span is None:
            continue
        here = missing_bars.file_lines(parts[0], span.first_measure, span.measures)
        there = missing_bars.file_lines(others[0], there_span.first_measure, there_span.measures)
        if not (len(here) == len(there) == len(edges)):
            continue
        for row, (line, line_there, edge) in enumerate(zip(here, there, edges)):
            count, lead, trail = edge[:3]
            if not line or len(line_there) != count or len(line) >= count:
                continue
            partners = [to_other.get(i) for i in line]
            if any(j is None or j not in line_there for j in partners):
                continue
            spare = [j for j in line_there if j not in partners]
            if len(line) + len(spare) != count or any(j in to_mine for j in spare):
                continue
            runs: list[list[int]] = []
            for j in spare:
                if runs and line_there.index(j) == line_there.index(runs[-1][-1]) + 1:
                    runs[-1].append(j)
                else:
                    runs.append([j])
            predicted = count - lead - trail == len(line)
            for run in runs:
                later = [i for i in line if to_other[i] > run[-1]]
                at = later[0] if later else line[-1] + 1
                one = Found(at, run, span.page, row, count, len(line), run[0] == line_there[0])
                if any(j in rests or b[j].span != 1 for j in run):
                    refused.append((one, "it is part of a multi-bar rest, whose length is "
                                         "what an engine reads worst"))
                    continue
                if any((part_id, j) not in settled for j in run):
                    refused.append((one, f"{SECOND}'s readings of the original did not agree on it"))
                    continue
                if any(j >= len(sound) or not sound[j] for j in run):
                    refused.append((one, f"as {SECOND} read it, it does not add up"))
                    continue
                frame = a[at - 1] if at > 0 else a[at]
                if any(b[j].time != frame.time or b[j].clef != frame.clef
                       or (b[j].key or 0) != (frame.key or 0) for j in run):
                    refused.append((one, f"{SECOND} read it under another clef, key or time "
                                         "signature than the reading has there"))
                    continue
                before, after = run[0] - 1, run[-1] + 1
                before_sure = at == 0 if before < 0 else \
                    (to_mine.get(before) == at - 1 and _same(a[at - 1], b[before]))
                after_sure = at == len(a) if after >= len(b) else \
                    (at < len(a) and to_mine.get(after) == at and _same(a[at], b[after]))
                dropped = predicted and (
                    (run[0] == line_there[0] and lead == len(run))
                    or (run[-1] == line_there[-1] and trail == len(run)))
                if not ((before_sure and after_sure) or dropped):
                    refused.append((one, "the engines read the bars beside it differently, so "
                                         "where in the line it goes is not certain"))
                    continue
                out.append(one)
    return out


def _bare(measure: ET.Element) -> ET.Element:
    """A copy holding the measure's notes and what moves the time between
    them, and nothing else of the second engine's."""
    fresh = copy.deepcopy(measure)
    for child in list(fresh):
        if child.tag in _NOT_COPIED:
            fresh.remove(child)
    for note in fresh.iter("note"):
        for tag in ("lyric", "tie"):
            for child in note.findall(tag):
                note.remove(child)
        for notations in note.findall("notations"):
            for child in list(notations):
                if child.tag in ("tied", "slur"):
                    notations.remove(child)
            if not len(notations):
                note.remove(notations)
    for name in ("width", "implicit"):
        fresh.attrib.pop(name, None)
    return fresh


def _number(text: str | None) -> int | None:
    try:
        return int((text or "").strip())
    except ValueError:
        return None


def _renumber(measures: list[ET.Element], fresh: set[int]) -> None:
    """Number the bars put in after the bar before them, and move the numbers
    after them up only as far as keeps them rising: a gap the file already
    had there is used first.  Where the page's own numbers begin again, a new
    tune's, they stay as printed."""
    last, offset, pending, was = None, 0, False, None
    first = next((_number(m.get("number")) for k, m in enumerate(measures)
                  if k not in fresh and _number(m.get("number")) is not None), 1)
    for index, measure in enumerate(measures):
        if index in fresh:
            last = first if last is None else last + 1
            measure.set("number", str(last))
            pending = True
            continue
        value = _number(measure.get("number"))
        if value is None:
            continue
        if was is not None and value < was:
            offset, pending = 0, False
        was = value
        if pending and last is not None and value + offset <= last:
            offset = last + 1 - value
        pending = False
        if offset:
            measure.set("number", str(value + offset))
        last = value + offset


def _retell(text: str, told: Mapping[str, str]) -> str:
    """`text` with the bars it names by number ("bar 4", "bars 4 and 5",
    "bars 4-6") named as they are numbered now."""
    def renamed(match: re.Match) -> str:
        if _PRINTED_AFTER.match(text, match.end()) or _PRINTED_BEFORE.search(text[:match.start()]):
            return match[0]
        return match[1] + re.sub(r"\d+", lambda n: told.get(n[0], n[0]), match[2])
    return _BARS.sub(renamed, text)


def retell(doubts: Sequence, told: Mapping[str, str]) -> None:
    """What each doubt says of a bar by its number, said of that bar still.
    `told` is old number -> new.  Every step that numbers bars afresh calls
    this for the doubts made before it: 2027-01-01 doubts of 34 pieces named
    other bars in their words than those they were about, through the steps
    that did not."""
    for doubt in doubts if told else ():
        doubt.detail = _retell(doubt.detail or "", told)
        doubt.suggestions = [_retell(fix, told) for fix in doubt.suggestions or []]


def shifted(bars: Sequence[tuple[int, int]], put_in: Sequence[int]) -> list[tuple[int, int]]:
    """(staff, measure index) pairs kept from before bars were put in, as they
    stand now.  `put_in` is the new index of each bar put in."""
    out = []
    for row, index in bars:
        for at in sorted(put_in):
            if at <= index:
                index += 1
        out.append((row, index))
    return out


def _say(bar: notes_mod.Bar) -> str:
    def one(e: notes_mod.Event) -> str:
        return f"{e.pitch}@{float(e.onset):g}+{float(e.duration):g}"
    return " ".join(one(e) for e in bar.notes) or "a bar's rest"


def put_in(tree: ET.ElementTree, other: ET.ElementTree, settled: set[tuple[str, int]],
           spans: Sequence, other_spans: Sequence, shown: Mapping[int, Sequence[tuple]],
           doubts: list) -> tuple[list[int], list]:
    """Put the bars `find` finds into `tree`, in place.  Returns the measure
    index each now has, in order, and the pages' spans as they now stand.

    `doubts` is changed in place: every doubt on a bar keeps its bar, each bar
    put in gets a doubt of its own (resolved, with taking it out as the
    candidate), and what was said of the missing bar before is marked.
    """
    from .recognize.movements import _common_divisions, _rescale
    from .transcribe import Doubt

    refused: list[tuple[Found, str]] = []
    found = sorted(find(tree, other, settled, spans, other_spans, shown, refused),
                   key=lambda f: f.at)
    if not found:
        _candidates(tree, other, refused, lambda index: index, doubts)
        return [], list(spans)
    source = copy.deepcopy(other)
    target = _common_divisions([tree.getroot(), source.getroot()])
    for part in (*tree.getroot().findall("part"), *source.getroot().findall("part")):
        _rescale(part, target)
    part = tree.getroot().find("part")
    theirs = source.getroot().find("part").findall("measure")
    read = notes_mod.staves(other)[0].bars
    marked = {index for index, m in enumerate(other.getroot().find("part").findall("measure"))
              if m.find("attributes/measure-style/measure-repeat") is not None}
    old = part.findall("measure")
    was = [m.get("number") for m in old]
    for one in reversed(found):
        fresh = [_bare(theirs[j]) for j in one.sources]
        if one.at < len(old):
            host = old[one.at]
            if one.opens:   # the line's break is on the bar that opened it till now
                for k, printing in enumerate(host.findall("print")):
                    host.remove(printing)
                    fresh[0].insert(k, printing)
            position = list(part).index(host)
        else:
            position = list(part).index(old[-1]) + 1
        for k, measure in enumerate(fresh):
            part.insert(position + k, measure)
    now = part.findall("measure")
    at_now, moved = [], 0
    for one in found:
        at_now.extend(range(one.at + moved, one.at + moved + len(one.sources)))
        moved += len(one.sources)
    _renumber(now, set(at_now))

    def where(index: int) -> int:
        return index + sum(len(one.sources) for one in found if one.at <= index)

    # What a doubt says of a bar by its number is said of the bar still.
    told = {}
    if len(set(was)) == len(was) and all(_number(text) is not None for text in was):
        told = {text: now[where(index)].get("number") for index, text in enumerate(was)}
        told = {text: new for text, new in told.items() if text != new}
    retell(doubts, told)
    for doubt in doubts:
        if doubt.measure is None:
            continue
        index = doubt.measure
        doubt.measure = where(index)
        if 0 <= index < len(was) and doubt.number == was[index]:
            doubt.number = now[doubt.measure].get("number")
    pages, before = [], 0
    for span in spans:
        more = sum(len(one.sources) for one in found if one.page == span.page)
        pages.append(replace(span, first_measure=span.first_measure + before,
                             measures=span.measures + more))
        before += more
    part_id = part.get("id", "")
    earlier = list(doubts)
    by_page: dict[int, list] = {}
    start = 0
    for one in found:
        numbers = []
        for k, j in enumerate(one.sources):
            index = at_now[start + k]
            number = now[index].get("number")
            numbers.append(number)
            empty = not read[j].notes
            detail = (
                f"{FIRST}'s file had no bar here: its own barlines count {one.shown} bars in "
                f"line {one.row + 1} of page {one.page} and the reading held {one.held}.  "
                f"{SECOND} has {one.shown} bars in that line and read this one the same in "
                f"each of its readings: {_say(read[j])}.  The bar is {SECOND}'s; the bars "
                "after it were renumbered and nothing else was changed")
            if j in marked:
                detail += (f".  {SECOND} read a bar-repeat sign here and wrote the bar before "
                           "it out")
            elif empty:
                detail += (f".  A sign {SECOND} does not read, a bar-repeat sign among them, "
                           "also comes out of it as an empty bar")
            fixes = [f"take this bar out again: {FIRST} did not write it"]
            if empty and j not in marked:
                fixes.append("repeat the bar before, if the original prints a bar-repeat sign here")
            doubts.append(Doubt(KIND, detail, page=one.page, part=part_id, measure=index,
                                number=number, suggestions=fixes, resolved=PUT_IN))
        start += len(one.sources)
        count, said = len(one.sources), ", ".join(str(n) for n in numbers)
        first, last = at_now[start - count], at_now[start - 1]
        for doubt in earlier:
            lacked = (doubt.kind == ENGINES_DIFFER and not doubt.resolved
                      and doubt.detail.startswith(f"{SECOND_HAS}{count} bar(s) ")
                      and NOT_HERE in doubt.detail)
            if lacked and doubt.measure in (last + 1, first - 1):
                doubt.resolved = f"put in: bar {said}"
                doubt.suggestions = []
            elif doubt.kind == TWO_BAR and not doubt.resolved and doubt.measure == last + 1:
                doubt.resolved = (f"the first of the two bars was put in from {SECOND} "
                                  f"(bar {numbers[-1]})")
                doubt.suggestions = []
        by_page.setdefault(one.page, []).extend(numbers)
    for page, numbers in by_page.items():
        for doubt in earlier:
            if doubt.kind != missing_bars.KIND or doubt.page != page:
                continue
            short = SHORT.search(doubt.detail)
            doubt.detail += (f"; {len(numbers)} of them put in from {SECOND} since, now bar "
                             f"{', '.join(str(n) for n in numbers)}")
            if short and int(short.group(1)) == len(numbers) and not doubt.resolved:
                doubt.resolved = f"{len(numbers)} bar(s) put in from {SECOND}"
                doubt.suggestions = []
    _candidates(tree, other, refused, where, doubts)
    return at_now, pages


def _candidates(tree: ET.ElementTree, other: ET.ElementTree,
                refused: Sequence[tuple[Found, str]], where, doubts: list) -> None:
    """A doubt for each run of bars the page and the second engine both show
    and that was not put in, with the second engine's bars as the candidate.
    `where` gives the index a measure of the file has now."""
    from .transcribe import Doubt

    if not refused:
        return
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    read = notes_mod.staves(other)[0].bars
    for one, why in refused:
        index = where(one.at)
        last = index >= len(measures)
        host = measures[-1] if last else measures[index]
        place = f"{'after' if last else 'before'} bar {host.get('number')}"
        count = len(one.sources)
        what = "a bar" if count == 1 else f"{count} bars"
        notes = "; ".join(_say(read[j]) for j in one.sources)
        doubts.append(Doubt(
            missing_bars.KIND,
            f"{FIRST}'s own barlines count {one.shown} bars in line {one.row + 1} of page "
            f"{one.page} and the reading holds {one.held}; {SECOND} has {one.shown} there, and "
            f"{what} {place} that the reading has not: {notes}.  Not put in: {why}",
            page=one.page, part=part.get("id", ""),
            measure=len(measures) - 1 if last else index, number=host.get("number"),
            suggestions=[f"put in the bar{'s' if count != 1 else ''} {SECOND} read {place}: "
                         f"{notes}"]))



# ------------------------------------------------------ on a person's choice
#
# The same putting in and taking out, one bar's doubt at a time, when someone
# has looked at the bar beside the scan and chosen.  The doubts here are the
# sidecar's own (dicts), and they are moved the way `put_in` moves them.

_OFFER = re.compile(rf"^put in the bars? {SECOND} read (before|after) bar (\S+): (.*)$", re.S)
_READ_AS = f".  The bar is {SECOND}'s"
_SETTLED = re.compile(rf"^\d+ bar\(s\) put in from {SECOND}$")


def offer(doubt: Mapping) -> re.Match | None:
    """The second engine's bars a `missing-bars` doubt offers (`_candidates`):
    before or after which bar, and the notes, as the doubt says them."""
    if doubt.get("kind") != missing_bars.KIND or doubt.get("resolved") \
            or doubt.get("measure") is None:
        return None
    return next((found for found in map(_OFFER.match, doubt.get("suggestions") or [])
                 if found), None)


def still_put_in(doubt: Mapping) -> bool:
    """A bar put in and not taken out since, as its doubt has it."""
    return doubt.get("kind") == KIND and doubt.get("resolved") == PUT_IN \
        and doubt.get("measure") is not None


def _follow(doubts: list[dict], was: Sequence, now: Sequence, where) -> None:
    """Every doubt at the bar it was about, after bars went in or came out.
    `where` gives a measure's index now, None for a bar that is gone."""
    told = {}
    if len(set(was)) == len(was) and all(_number(text) is not None for text in was):
        for index, text in enumerate(was):
            at = where(index)
            if at is not None and now[at] != text:
                told[text] = now[at]
    for doubt in doubts:
        if told:
            doubt["detail"] = _retell(doubt.get("detail") or "", told)
            doubt["suggestions"] = [_retell(fix, told) for fix in doubt.get("suggestions") or []]
        if many_bars.moved(doubt, where):
            doubt["number"] = None if doubt["measure"] is None else now[doubt["measure"]]
            continue
        index = doubt.get("measure")
        if index is None or not 0 <= index < len(was):
            continue
        at = where(index)
        if at is None:
            doubt["measure"] = doubt["number"] = None
            continue
        doubt["measure"] = at
        if doubt.get("number") == was[index]:
            doubt["number"] = now[at]


def spans_after(spans: Sequence[Mapping], at: int, by: int, page: int | None = None
                ) -> list[dict]:
    """Pages' spans ({"page", "first_measure", "measures"}) after `by` bars
    went in at measure `at` (or, negative, came out from it).  The page is the
    one given, else the one that holds the measure."""
    out = [dict(span) for span in spans]
    held = next((k for k, span in enumerate(out) if page is not None and span["page"] == page),
                None)
    if held is None:
        held = next((k for k, span in enumerate(out) if span["first_measure"] <= at
                     < span["first_measure"] + span["measures"]), len(out) - 1)
    for k, span in enumerate(out):
        if k == held:
            span["measures"] += by
        elif k > held:
            span["first_measure"] += by
    return out


def _one_staff(tree: ET.ElementTree, part_id: str | None) -> ET.Element:
    from .decisions import Refused

    parts = tree.getroot().findall("part")
    if len(parts) != 1 or parts[0].get("id") != part_id or missing_bars._staves(tree) != 1:
        raise Refused("A bar is put in or taken out only in a file of one part on one staff: "
                      "in any other the bars of the other staves would no longer line up.")
    return parts[0]


def take_out(tree: ET.ElementTree, doubts: list[dict], index: int) -> tuple[str, int, int]:
    """A person's choice to take out again the bar `doubts[index]` (a `KIND`
    doubt) says was put in.  `tree` and `doubts` are changed in place: the
    bars after it come down and every doubt follows its bar; a doubt of the
    bar itself names no bar any more.  Returns a sentence, the measure index
    it had and -1; raises `decisions.Refused`, nothing changed, when the bar
    is not there as it was put in.
    """
    from .decisions import Refused, bar_of, remove_bar

    doubt = doubts[index]
    if not still_put_in(doubt):
        raise Refused("This is not a bar that was put in and is still in the reading.")
    part = _one_staff(tree, doubt.get("part"))
    at = doubt["measure"]
    bar_of(tree, doubt.get("part"), at, doubt.get("number"))
    held = next((bar for bar in notes_mod.staves(tree)[0].bars if bar.source == at), None)
    detail = doubt.get("detail") or ""
    read = detail.split(_READ_AS)[0].rsplit(": ", 1)[-1]
    if held is None or _READ_AS not in detail or _say(held) != read:
        raise Refused("This bar has been changed since it was put in, so taking it out would "
                      "undo more than the putting in.")
    was = [m.get("number") for m in part.findall("measure")]
    said = remove_bar(tree, doubt.get("part"), at)
    now = [m.get("number") for m in part.findall("measure")]
    others = [d for k, d in enumerate(doubts) if k != index and d.get("measure") == at]
    _follow(doubts, was, now, lambda i: None if i == at else i - (i > at))
    for other in others:
        if not other.get("resolved"):
            other["resolved"] = "the bar this was about was taken out again"
    for other in doubts:
        if other.get("kind") == missing_bars.KIND and other.get("page") == doubt.get("page") \
                and f"put in from {SECOND}" in (other.get("detail") or ""):
            other["detail"] += f"; one of them (then bar {was[at]}) was taken out again since"
            if _SETTLED.match(other.get("resolved") or ""):
                other["resolved"] = ""
    return said, at, -1


def put_in_chosen(tree: ET.ElementTree, other: ET.ElementTree, doubts: list[dict],
                  index: int) -> tuple[str, int, int]:
    """A person's choice of the bars `doubts[index]` offers (a `missing-bars`
    doubt with the second engine's bars as its candidate: the page and the
    second engine both show them, and one of `find`'s other rules failed).

    The bars are found again in `other` -- next to the bar the doubt names,
    pairing with no bar of the file, and holding exactly the notes the doubt
    says -- and put in as `put_in` puts a bar in: only the notes cross, the
    bars after are renumbered, every doubt follows its bar.  The doubt comes
    to name the first bar put in, and each bar gets a `KIND` doubt with taking
    it out again as its candidate.  Never across a stated difference of clef,
    key or time, and never a bar of a multi-bar rest.

    Returns a sentence, the measure index of the first bar put in and how
    many; raises `decisions.Refused`, nothing changed, otherwise.  `other` is
    not changed.
    """
    from .decisions import Refused, bar_of
    from .recognize.movements import _common_divisions, _rescale

    doubt = doubts[index]
    found = offer(doubt)
    if found is None:
        raise Refused("This doubt offers no bar of the second engine's to put in.")
    place, named, notes = found.groups()
    part = _one_staff(tree, doubt.get("part"))
    others = other.getroot().findall("part")
    if len(others) != 1 or missing_bars._staves(other) != 1:
        raise Refused("The second engine's reading is not one part on one staff.")
    old = part.findall("measure")
    host = doubt["measure"]
    if bar_of(tree, doubt.get("part"), host, doubt.get("number")).get("number") != named:
        raise Refused("The bars have moved since this doubt was listed: the bar it names "
                      f"was bar {named}.")
    mine, theirs = notes_mod.staves(tree), notes_mod.staves(other)
    a, b = mine[0].bars, theirs[0].bars
    measures_there = others[0].findall("measure")
    if len(a) != len(old) or len(b) != len(measures_there):
        raise Refused("The bars of the two readings cannot be lined up.")
    pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches([a]),
                                notes_mod.unpitched_as_pitches([b]))
    to_other = {i: j for i, j in pairs if i is not None and j is not None}
    to_mine = set(to_other.values())

    def spare(start: int, step: int) -> list[int]:
        out, j = [], start
        while 0 <= j < len(b) and j not in to_mine:
            out.append(j)
            j += step
        return sorted(out)

    runs = []
    if place == "before":
        at = host
        if host in to_other:
            runs.append(spare(to_other[host] - 1, -1))
        if host - 1 in to_other:
            runs.append(spare(to_other[host - 1] + 1, 1))
    else:
        at = len(old)
        if host == len(old) - 1 and host in to_other:
            runs.append(spare(to_other[host] + 1, 1))
    run = next((r for r in runs if r and "; ".join(_say(b[j]) for j in r) == notes), None)
    if run is None:
        raise Refused("The second engine's reading has no bar beside this one that the reading "
                      "lacks and that holds the notes this doubt offered: the bar may be in "
                      "the reading already.")
    rests = _in_multi_rest(others[0])
    if any(j in rests or b[j].span != 1 for j in run):
        raise Refused("The bar offered is part of a multi-bar rest, whose length has to be "
                      "set by hand.")
    frame = a[at - 1] if at > 0 else a[at]
    if any(x is not None and y is not None and x != y for j in run
           for x, y in ((b[j].clef, frame.clef), (b[j].key, frame.key), (b[j].time, frame.time))):
        raise Refused("The second engine read this bar under a different clef, key or time "
                      "signature, so its notes cannot be taken on their own.")

    source = copy.deepcopy(other)
    target = _common_divisions([tree.getroot(), source.getroot()])
    for one in (*tree.getroot().findall("part"), *source.getroot().findall("part")):
        _rescale(one, target)
    there = source.getroot().find("part").findall("measure")
    fresh = [_bare(there[j]) for j in run]
    was = [m.get("number") for m in old]
    if at < len(old):
        if run[0] == 0 or measures_there[run[0]].find("print") is not None:
            # it opens the line: the break is on the bar that opened it till now
            for k, printing in enumerate(old[at].findall("print")):
                old[at].remove(printing)
                fresh[0].insert(k, printing)
        position = list(part).index(old[at])
    else:
        position = list(part).index(old[-1]) + 1
    for k, measure in enumerate(fresh):
        part.insert(position + k, measure)
    count = len(fresh)
    measures_now = part.findall("measure")
    _renumber(measures_now, set(range(at, at + count)))
    now = [m.get("number") for m in measures_now]
    _follow(doubts, was, now, lambda i: i + count if i >= at else i)
    numbers = now[at:at + count]
    doubt["measure"], doubt["number"] = at, numbers[0]
    for k, j in enumerate(run):
        doubts.append({
            **{key: None for key in doubt}, "kind": KIND,
            "detail": (f"{FIRST}'s file had no bar here and the original's barlines show one; "
                       f"this one was put in on a person's choice, as {SECOND} read it: "
                       f"{_say(b[j])}{_READ_AS}; the bars after it were renumbered and "
                       "nothing else was changed"),
            "page": doubt.get("page"), "part": doubt.get("part"), "measure": at + k,
            "number": numbers[k],
            "suggestions": [f"take this bar out again: {FIRST} did not write it"],
            "resolved": PUT_IN})
    said = f"bar {numbers[0]} was" if count == 1 else \
        f"bars {', '.join(str(n) for n in numbers[:-1])} and {numbers[-1]} were"
    return f"{said} put in from the second engine's reading", at, count
