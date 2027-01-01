"""The file's bars held against the bars a drawn page draws.

`ruled` lists the printed bars of every line of a drawn page and proves the
list by the bar numbers the page prints.  Here each is given the file's bar
it is, by where the first engine's own heads and rests for that bar stand,
and what the page certainly prints and the file has not is written in:

- **the count of a multi-bar rest** the file holds as one bar, as none, or as
  another number of bars, too many of them taken out again;
- **a bar of rest** the file has not;
- **two printed bars the file ran into one**, cut where the barline is drawn;
- **the time signature** at the head of a bar, where the file has another, none,
  or one the page does not print;
- **the notes of a bar at their printed values**, where the file's bar does not
  fill the metre drawn and those values do: the rests and gaps the first
  engine filled the bar up with go, and a note drawn with a small head is a
  grace note;
- **a sign that repeats the last N bars**: marked, on as many bars as it is
  drawn over.  What they repeat is offered, not written out.

Nothing is invented.  A printed bar with notes in it that the file has not is
an open doubt that names its place and nothing else, and a line is left alone
where its bars could not be proved or the file's could not be given to them
in one way only.  One part of one staff; a scan has no drawing and is not
touched.

A bar put in here is one the first engine's reading of the page has no token
for, and the second half of a bar cut in two is another.  Both carry an `id`
that says so (`witness.PUT_IN`), so that whoever lines the file up with that
reading afterwards -- the server, to show a bar on its scan -- steps over
them (`witness.printed_bars`).

Pure functions over a tree, the pages' readings (with boxes) and the lines.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import drawn, frame, missing_bars, repeat_signs, rhythm, ruled, vector, witness

KIND = frame.KIND
COUNTED = "rest count written as the original draws it"
NUMBER_READ = "a rest, as the original draws it: the notes were its number"
PUT_IN = "put in as the original draws it"
SIGN_PUT_IN = "put in as the original draws it: a bar-repeat sign, written out as the bar before"
SIGN_WRITTEN = "written out as the bar before: the original draws a bar-repeat sign in it"
CUT = "cut where the original draws the barline"
TIMED = "time signature written as the original draws it"
VALUED = "written at the printed note values"
MARKED = "repeat sign marked as the original draws it"
MARK_PUT = "rehearsal mark put on the bar the original draws it over, a bar made here"
#: The marks a drawn page's doubt says were not written (`drawn.place_rehearsal_marks`).
MARKS_LOST = re.compile(r"^rehearsal mark\(s\) (.+?) are drawn on this page|"
                        r"^the original draws \d+ rehearsal mark\(s\) \((.+?)\) and they are drawn over")
BROKEN = "line breaks written as the original draws them"
REPEAT = "multi-bar-repeat"
#: A printed-signature doubt about a time signature, as `two_engines` and `frame` write it.
TIME_SAID = re.compile(r"\d/\d+ time signature|changes the time to")
HEAD_UNREAD = "head-not-read"
#: The most spaces a strip between a clef and a repeat sign is wide; a bar is wider.
SLIVER = 4.0
SMALL = 0.85                # of the size of the bar's other heads: a grace note's
SOUNDS = ("note_", "rest_", "mRest", "multiRest")


@dataclass
class Placed:
    """A printed bar with the file's bar it is: `index` None where the file
    has none, `cut` 0 for the first (or only) printed bar of that file's bar,
    1 for the next."""

    line: ruled.Line
    bar: ruled.Bar
    page: int
    row: int                               # line of the page, from 0
    index: int | None = None
    cut: int = 0
    tokens: list[dict] = field(default_factory=list)
    before: int = 0                        # the file's bar it stands before, where it has none
    alone: bool = False                    # on a line the file holds nothing of (`_nothing_read`)


@dataclass
class Written:
    """What `as_printed` did.  `doubts` are the fields of each doubt, with
    `measure` an index into the file as it now stands.  `put_in` says where
    bars went in, in order: (index before, how many, page), those bars
    standing before the measure that had that index; a bar taken out is -1 at
    the index it had.  `whole` are the pages
    every line of which now holds the bars the page draws, `named` those
    every line of which was given its bars and each printed bar the file
    still lacks is named in its place by a doubt here, `timed` those of
    them where the metre drawn is known at every bar, `silent` the measures
    (as they now stand) the page draws with no note in them, `repeated` those
    under a sign that repeats several bars which hold nothing or the very bar
    they repeat, `signed` those that hold a one-bar sign written out here,
    `marked` (page, text) of each rehearsal mark put on a bar made here,
    `renewed` those under a one-bar sign written out again from a bar of
    slashes put in before them."""

    doubts: list[dict] = field(default_factory=list)
    put_in: list[tuple[int, int, int]] = field(default_factory=list)
    whole: set[int] = field(default_factory=set)
    timed: set[int] = field(default_factory=set)
    silent: set[int] = field(default_factory=set)
    repeated: set[int] = field(default_factory=set)
    named: set[int] = field(default_factory=set)
    signed: set[int] = field(default_factory=set)
    marked: set[tuple[int, str]] = field(default_factory=set)
    renewed: set[int] = field(default_factory=set)


def _middle(box: Sequence[float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _sounding(tokens: Sequence[dict]) -> list[dict]:
    return [t for t in tokens if "box" in t and witness._real(t) >= witness.REAL
            and str(witness._value(t, "cls") or "").startswith(SOUNDS)]


def _notes_drawn(bar: ruled.Bar, classes: Mapping[ruled.Key, str]) -> list[vector.Glyph]:
    return [g for g in bar.glyphs if classes.get(g.key, "").startswith("note")]


# ------------------------------------------------- which bar is which

def _file_lines(part: ET.Element, printed: Sequence[int]) -> list[list[int]]:
    measures = part.findall("measure")
    out: list[list[int]] = []
    last = -1
    for index in printed:
        # A bar put in at the head of a line has no token and is not among
        # `printed`, and the line's break is on it (2026-12-08: a rest put in
        # at the head of a line joined it to the line before, and no bar of
        # either was given its measure).
        if not out or any(measures[k].find("print") is not None
                          for k in range(max(last + 1, 0), index + 1)):
            out.append([])
        out[-1].append(index)
        last = index
    return out


def _line_of(tokens: Sequence[dict], lines: Sequence[ruled.Line]) -> int | None:
    """The drawn line most of these signs stand on."""
    votes = Counter()
    for token in _sounding(tokens):
        _x, y = _middle(token["box"])
        near = min(range(len(lines)), key=lambda k: abs(lines[k].y - y))
        if abs(lines[near].y - y) <= 8 * lines[near].space:
            votes[near] += 1
    return votes.most_common(1)[0][0] if votes else None


def _by_where(printed: Sequence[int], bars: Mapping[int, Sequence[dict]],
              lines: Sequence[ruled.Line], classes: Mapping[ruled.Key, str]
              ) -> list[list[int] | None] | None:
    """For a page the file holds as one line and the drawing as several: the
    file's bars of each drawn line, by the line their own heads and rests
    stand on in the first engine's reading, or None for a line that is not
    certain.  None for the page where those lines do not run top to bottom.

    Copisteria writes no line breaks where its barline count is not its
    measure count (`recognize.engines.mark_systems`), and a page with none
    could not be given to the drawing at all (2026-12-09: four works of the
    finding side's drawn pieces, six pages, and the owner's second part's
    page 2, where eight rests of several bars each stayed one bar).

    A bar nothing was seen in goes with its neighbours where both stand on
    one line, and with the first or last line at the page's ends.  Between
    two neighbouring lines, it is placed only where exactly one way of
    dealing it out lets both lines be given (`_give`); otherwise both lines
    are left out, and so are lines nothing stands on."""
    def where(tokens: Sequence[dict]) -> int | None:
        # A bar with no head or rest read stands where its closing barline was read.
        found = _line_of(tokens, lines)
        if found is None:
            closing = [{**t, "cls": {"v": "rest_"}} for t in tokens if "box" in t
                       and witness._real(t) >= witness.REAL
                       and str(witness._value(t, "cls") or "").startswith("barLine")]
            found = _line_of(closing, lines)
        return found

    on = [where(bars.get(index) or ()) for index in printed]
    known = [k for k in on if k is not None]
    if not known or known != sorted(known):
        return None
    groups: list[list[int] | None] = [[] for _ in lines]
    open_runs: list[tuple[int, int, list[int]]] = []      # (line before, line after, bars)
    at = 0
    while at < len(on):
        if on[at] is not None:
            groups[on[at]].append(printed[at])
            at += 1
            continue
        end = at
        while end < len(on) and on[end] is None:
            end += 1
        run = list(printed[at:end])
        left = on[at - 1] if at else (0 if on[end] == 0 else -1)
        right = on[end] if end < len(on) else (left if left == len(lines) - 1 else len(lines))
        if left == right:
            groups[left].extend(run)
        else:
            open_runs.append((left, right, run))
        at = end
    unsure: set[int] = set()
    touched = Counter(k for left, right, _run in open_runs for k in (left, right))
    for left, right, run in open_runs:
        if right != left + 1 or min(left, right) < 0 or right >= len(lines) \
                or touched[left] > 1 or touched[right] > 1:
            unsure.update(range(max(left, 0), min(right, len(lines) - 1) + 1))
            continue
        def fits(k: int, group: list[int]) -> bool:
            return bool(group) and lines[k].checked \
                and _give(lines[k], k, sorted(group), bars, classes) is not None

        ways = [cut for cut in range(len(run) + 1)
                if fits(left, groups[left] + run[:cut]) and fits(right, run[cut:] + groups[right])]
        if len(ways) != 1:
            unsure.update((left, right))
            continue
        groups[left] = sorted(groups[left] + run[:ways[0]])
        groups[right] = sorted(run[ways[0]:] + groups[right])
    return [None if k in unsure or not group else group for k, group in enumerate(groups)]


def _break_lines(part: ET.Element, measures: Sequence[ET.Element], spans: Sequence,
                 given: Sequence[tuple[ruled.Line, list[Placed] | None]], unbroken: set[int]
                 ) -> dict[int, tuple[int, int]]:
    """Write a line break at the head of each drawn line given its bars on a
    page the file held as one line (`unbroken`), and after its last bar: a
    line given holds exactly its own bars (`_give`), so the bar after it
    opens a later line whatever is known of that one.  A bar put in at a
    line's head later takes the break with it (`as_printed`).  page -> (index
    of the first bar broken, breaks written)."""
    out: dict[int, tuple[int, int]] = {}
    for span in spans:
        if span.page not in unbroken:
            continue
        first, end = span.first_measure, span.first_measure + span.measures
        # The bars a reading has a token for: a rest's later bars, written
        # in by an earlier step, are not, and a break never goes among them.
        printed = witness.printed_bars(part, first, span.measures)
        heads: set[int] = set()
        for line, placed in given:
            if line.page != span.page or not placed:
                continue
            indices = [p.index for p in placed if p.index is not None]
            head = placed[0].index if placed[0].index is not None else placed[0].before
            heads.add(head)
            if indices:
                heads.add(next((k for k in printed if k > max(indices)), end))
        heads = {k for k in heads if first < k < end}
        for k in sorted(heads):
            printing = measures[k].find("print")
            if printing is None:
                printing = ET.Element("print")
                measures[k].insert(0, printing)
            printing.set("new-system", "yes")
        if heads:
            out[span.page] = (min(heads), len(heads))
    return out


def _give(line: ruled.Line, row: int, indices: Sequence[int], bars: Mapping[int, Sequence[dict]],
          classes: Mapping[ruled.Key, str]) -> list[Placed] | None:
    """The printed bars of one line with the file's bars `indices` given to
    them; None where that cannot be done in one way."""
    out = [Placed(line, bar, line.page, row) for bar in line.bars]
    votes: list[Counter] = [Counter() for _ in out]
    for index in indices:
        for token in _sounding(bars.get(index) or ()):
            x, _y = _middle(token["box"])
            for k, bar in enumerate(line.bars):
                if bar.x0 <= x <= bar.x1:
                    votes[k][index] += 1
    for k, counted in enumerate(votes):
        if counted:
            out[k].index = counted.most_common(1)[0][0]
    given = [p.index for p in out if p.index is not None]
    if given != sorted(given):
        return None
    # A file's bar that stands over several printed ones: those have to be neighbours.
    for a, b in zip(out, out[1:]):
        if a.index is not None and a.index == b.index:
            b.cut = a.cut + 1
    if any(n > 1 for n in Counter(p.index for p in out
                                  if p.index is not None and not p.cut).values()):
        return None
    # The bars nothing was seen in lie between the others.
    at = 0
    while at < len(out):
        if out[at].index is not None:
            at += 1
            continue
        end = at
        while end < len(out) and out[end].index is None:
            end += 1
        low = out[at - 1].index if at else indices[0] - 1
        high = out[end].index if end < len(out) else indices[-1] + 1
        free = [i for i in indices if low < i < high]
        gap = out[at:end]
        if len(free) > len(gap):
            return None
        if 0 < len(free) < len(gap) and any(
                _notes_drawn(p.bar, classes) or p.bar.count != 1 for p in gap):
            return None                    # which of them is missing matters
        for placed, index in zip(reversed(gap), reversed(free)):
            placed.index = index
        at = end
    if {p.index for p in out if p.index is not None} != set(indices):
        return None
    following = indices[-1] + 1
    for placed in reversed(out):
        if placed.index is None:
            placed.before = following
        else:
            following = placed.index
            placed.tokens = [t for t in bars.get(placed.index) or () if "box" in t
                             and placed.bar.x0 <= _middle(t["box"])[0] <= placed.bar.x1]
    return out


def _without_sliver(line: ruled.Line, classes: Mapping[ruled.Key, str]) -> ruled.Line:
    """A line without the strip between its clef and a repeat sign printed
    after it, which is no bar: narrow, with no note or rest, and ended by a
    barline of two strokes."""
    if len(line.bars) < 2:
        return line
    first, second = line.bars[0], line.bars[1]
    if first.x1 - first.x0 > SLIVER * line.space or second.x0 <= first.x1 or any(
            classes.get(g.key, "").startswith(("note", "rest", "mRest", "mRpt", "multi"))
            for g in first.glyphs):
        return line
    return replace(line, bars=line.bars[1:])


def _as_held(placed: list[Placed], group: Sequence[int], measures: Sequence[ET.Element],
             end: int | None) -> list[Placed] | None:
    """The bars drawn on a line with every bar the file holds on it, up to
    `end`: one each, and as many as it says for a rest of several bars.  None
    where the two do not come out the same everywhere between two bars given."""
    if end is None or placed[0].index not in (None, group[0]):
        return None
    out, at = [], group[0]
    for one in placed:
        if at >= end or one.index not in (None, at):
            return None
        said = measures[at].findtext("attributes/measure-style/multiple-rest") or ""
        count = int(said) if said.isdigit() else 1
        if one.bar.count not in (None, count) or one.bar.count is None and count == 1:
            return None
        if one.index is None:
            # Nothing was read in it: it has to be a bar put in since.
            if at in group:
                return None
            one.index = at
        one.bar = replace(one.bar, count=count)
        out.append(one)
        at += count
    return out if at == end else None


def _rest_length(measure: ET.Element) -> int:
    said = measure.findtext("attributes/measure-style/multiple-rest") or ""
    return int(said) if said.isdigit() else 1


def _put_in_since(placed: list[Placed] | None, group: Sequence[int], measures: Sequence[ET.Element],
                  ends: tuple[int, int] | None, stray: set[int] | None = None) -> list[Placed] | None:
    """The printed bars nothing was read in, given the bars an earlier step
    put in for them (`witness.PUT_IN`): those have no token, so the reading's
    bars alone (`group`) make them look missing still.

    Between two bars given, the file's put-in bars have to be as many as the
    printed ones without a bar, and of their lengths; where they are fewer or
    more the line is not given, for which of them is there is not known.
    `ends` is where the file's line begins and ends; None where the file has
    no line breaks, and a put-in bar at either end could be the next line's.
    Of a run of one sign any bar may be the one put in, so where one stands in
    no gap the line is taken in order (`_in_order`), or not given; the bars
    that stand in none are then added to `stray`.

    (2027-01-01: bars of a repeat sign found by its ink and put in, and put
    in once more from the drawing: a part of 95 bars came to 107.)"""
    if placed is None:
        return None
    read = set(group)

    def put(index: int) -> bool:
        return 0 <= index < len(measures) and index not in read \
            and (measures[index].get("id") or "").startswith(witness.PUT_IN)

    at = 0
    while at < len(placed):
        if placed[at].index is not None:
            at += 1
            continue
        stop = at
        while stop < len(placed) and placed[stop].index is None:
            stop += 1
        gap = placed[at:stop]
        low = placed[at - 1].index + 1 if at else ends[0] if ends else None
        high = placed[stop].index if stop < len(placed) else ends[1] if ends else None
        if low is None or high is None:
            if put(group[0] - 1) if low is None else put(group[-1] + 1):
                return None
            at = stop
            continue
        free, k = [], low
        while k < high:
            if put(k):
                free.append(k)
                k += _rest_length(measures[k])
            else:
                k += 1
        if free:
            if len(free) != len(gap) or any(
                    one.bar.count not in (None, _rest_length(measures[k])) for one, k in zip(gap, free)):
                if stray is not None and ends:
                    stray.update(k for k in range(*ends) if put(k))
                return None
            for one, k in zip(gap, free):
                one.index = k
        at = stop
    left = {k for k in range(*ends) if put(k)} - {one.index for one in placed} if ends else set()
    # The end `reconcile` cut off a bar stands over the printed bar that one was read over as well.
    # (Taken for a stray it cost a line its drawing, and a part 16 bars of 2/2.)
    for one in placed:
        rest = _cut_by_reconcile(measures, one.index) if one.cut else None
        if rest is not None:
            left.discard(next(k for k, measure in enumerate(measures) if measure is rest))
    if not left:
        return placed
    known = _in_order(placed, measures, ends)
    if known is None and stray is not None:
        stray.update(left)
    return known


def strays(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
           layers: Mapping[int, vector.Layer],
           boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[int]:
    """The bars put in for a repeat sign by its ink that stand in no gap of
    their line as it is drawn, where the numbers prove the line's count.

    The ink says that a bar is there and the reading's barlines say after
    which; where the reading ran several together that place is a guess.  On a
    line of signs over two bars the guess got the wrong bar of the two, and
    the line, with one bar in the wrong place, could not be given to its
    drawing at all (2027-01-01).  Out they come, and the drawing puts in its
    own (`as_printed`).  Only bars that are the copy of another: a bar cut off
    another's end holds notes of its own."""
    from .sounding import copied

    parts = tree.getroot().findall("part")
    if len(parts) != 1 or len(witness._staves(tree)) != 1 or not layers:
        return []
    lines = ruled.lines_of(layers, boxes, [span.page for span in spans])
    found: set[int] = set()
    place(tree, spans, readings, lines, ruled.classes_of(layers, boxes), found)
    under = copied(parts[0].findall("measure"))
    return sorted(k for k in found if k in under)


def _in_order(placed: list[Placed], measures: Sequence[ET.Element], ends: tuple[int, int]
              ) -> list[Placed] | None:
    """The printed bars of a line as the file's bars one after another, where
    they are as many and as long, and a printed bar that changes its bar gets
    one that holds the same; else None."""
    bars, k = [], ends[0]
    while k < ends[1]:
        bars.append(k)
        k += _rest_length(measures[k])
    if len(bars) != len(placed) or any(one.cut for one in placed):
        return None
    for one, k in zip(placed, bars):
        if one.bar.count not in (None, _rest_length(measures[k])) or one.index not in (None, k) \
                and repeat_signs._shape(measures[one.index].findall("note")) \
                != repeat_signs._shape(measures[k].findall("note")):
            return None
    for one, k in zip(placed, bars):
        one.index = k
    return placed


def _given(line: ruled.Line, row: int, group: Sequence[int] | None, bars: Mapping[int, Sequence[dict]],
           classes: Mapping[ruled.Key, str], part: ET.Element,
           ends: tuple[int, int] | None = None, stray: set[int] | None = None
           ) -> tuple[ruled.Line, list[Placed] | None]:
    """A drawn line with the file's bars `group` given to its printed ones.

    The line's count has to be proved.  The numbers printed at the lines do
    that (`Line.checked`).  Where the page prints none, the file does, if it
    holds exactly the bars drawn on the line, each with its own heads inside
    its own barlines: two readers that know nothing of each other.  A page
    that numbers its bars only in frames over the staff proved nothing before
    (2027-01-01: a part with a head missing in ten of its chords, each of them
    drawn, and the drawing not asked).

    With `ends`, where the file's line begins and the next one does, the file's bars may
    also be ones nothing was read in, put in since, and a rest of several bars
    whose count is not drawn in figures known here (`_as_held`)."""
    if not group:
        return line, None
    measures = part.findall("measure")
    if line.checked:
        return line, _put_in_since(_give(line, row, group, bars, classes), group, measures, ends, stray)
    line = _without_sliver(line, classes)
    placed = _give(line, row, group, bars, classes)
    if placed is None or any(one.cut for one in placed):
        return line, None
    if len(line.bars) != len(group) or any(bar.count != 1 for bar in line.bars):
        placed = _as_held(placed, group, measures, ends[1] if ends else None)
        if placed is None:
            return line, None
        line = replace(line, bars=[one.bar for one in placed])
    elif any(one.index is None for one in placed):
        return line, None
    number = measures[group[0]].get("number") or ""
    first = int(number) if number.isdigit() else group[0] + 1
    known = replace(line, first=first)
    for one in placed:
        one.line = known
    return known, placed


def _line_ends(measures: Sequence[ET.Element], group: Sequence[int], span) -> tuple[int, int]:
    """The first bar the file holds on a line, and the bar after the last: the
    next one with a line break, or the page's end."""
    end = span.first_measure + span.measures
    begin = next((k for k in range(group[0], span.first_measure, -1)
                  if measures[k].find("print") is not None), span.first_measure)
    return begin, next((k for k in range(group[-1] + 1, end)
                        if measures[k].find("print") is not None), end)


def place(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
          lines: Sequence[ruled.Line], classes: Mapping[ruled.Key, str], stray: set[int] | None = None
          ) -> list[tuple[ruled.Line, list[Placed] | None]]:
    """Every drawn line with its printed bars given to the file's bars, or
    None for one whose bars are not given: the page's count was not proved (`_given`),
    the page's reading does not line up with the file, or there is more than
    one way."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    measures = parts[0].findall("measure") if parts else []
    out: list[tuple[ruled.Line, list[Placed] | None]] = []
    for span in spans:
        mine = [line for line in lines if line.page == span.page]
        reading = readings.get(span.page)
        found = None
        if len(staves) == 1 and len(parts) == 1 and mine and reading:
            printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
            found = witness.tokens_by_bar(reading, 1, printed, witness.staves_on(staves, span))
        if not found:
            out += [(line, None) for line in mine]
            continue
        bars = {index: tokens for (_row, index), tokens in found.items()}
        held = _file_lines(parts[0], printed)
        if len(held) == 1 < len(mine):
            groups = _by_where(printed, bars, mine, classes)
            if groups is not None:
                page = [_given(line, k, group, bars, classes, parts[0])
                        for k, (line, group) in enumerate(zip(mine, groups))]
                out += _nothing_read(page, parts[0], span, printed, bars)
                continue
        on = [_line_of([t for i in group for t in bars.get(i) or ()], mine) for group in held]
        if len(held) == len(mine):         # a line with nothing seen on it is in its place
            on = [k if where is None else where for k, where in enumerate(on)]
        known = [where for where in on if where is not None]
        if known != sorted(set(known)):
            out += [(line, None) for line in mine]
            continue
        page = []
        for k, line in enumerate(mine):
            group = held[on.index(k)] if k in on else None
            page.append(_given(line, k, group, bars, classes, parts[0],
                               _line_ends(measures, group, span) if group else None, stray))
        out += _nothing_read(page, parts[0], span, printed, bars)
    return out


def _nothing_read(page: list[tuple[ruled.Line, list[Placed] | None]], part: ET.Element, span,
                  printed: Sequence[int], bars: Mapping[int, Sequence[dict]]
                  ) -> list[tuple[ruled.Line, list[Placed] | None]]:
    """A drawn line the first engine read nothing on, given its place: every
    printed bar of it a bar the file has none for (`Placed.alone`), standing
    before the first bar of the line after.

    Copisteria drops a whole staff now and then, and the ones it dropped on
    the finding side are lines of rests: a rest of 5 bars alone at the head
    of a page (the owner's third part, page 5, and its copy in the backup:
    every bar after it five low, the page's 60 measures not lined up), a bar
    of one note between rests of 7 and 8, a rest of 2 and a bar of slashes
    (another work).  Only where the line's count is proved by the printed
    numbers (`checked`), no bar of the file stands on it, and the lines either
    side of it are given (or it is first or last on its page) with no bar of
    the file between them that the line before does not account for.  What
    each printed bar then gets is `as_printed`'s, as for any bar the file has
    none for: a rest is put in with its count, a bar of notes is named in its
    place and nothing is invented."""
    lines = [line for line, _placed in page]
    measures = part.findall("measure")
    end = span.first_measure + span.measures
    for k, (line, placed) in enumerate(page):
        if placed is not None or not line.checked or not line.bars \
                or any(bar.count is None for bar in line.bars):
            continue
        if any(_line_of(bars.get(index) or (), lines) == k for index in printed):
            continue
        before = page[k - 1][1] if k else None
        after = page[k + 1][1] if k + 1 < len(page) else None
        if k and before is None or k + 1 < len(page) and after is None:
            continue
        # The last bar of the line before, and every bar of the file its rest covers.
        low = span.first_measure - 1
        if before is not None:
            last = max((p.index for p in before if p.index is not None), default=None)
            if last is None:
                continue
            low = last + int(measures[last].findtext("attributes/measure-style/multiple-rest") or 1) - 1
        high = end if after is None else after[0].index if after[0].index is not None else after[0].before
        # (Not before the file's first bar, which holds its divisions and clef.)
        if high != low + 1 or high == 0 or any(low < index < high for index in printed):
            continue
        page[k] = (line, [Placed(line, bar, line.page, k, before=high, alone=True) for bar in line.bars])
    return page


# --------------------------------------------------------------- writing a bar

def _rest_bar(length: int) -> ET.Element:
    """A measure that is a bar's rest and nothing else."""
    measure = ET.Element("measure")
    note = ET.SubElement(measure, "note")
    ET.SubElement(note, "rest", {"measure": "yes"})
    ET.SubElement(note, "duration").text = str(length)
    ET.SubElement(note, "voice").text = "1"
    return measure


def _set_count(measure: ET.Element, count: int) -> None:
    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, attributes)
    for style in attributes.findall("measure-style"):
        if style.find("multiple-rest") is not None:
            attributes.remove(style)
    ET.SubElement(ET.SubElement(attributes, "measure-style"), "multiple-rest").text = str(count)


def _close_after(first: ET.Element, last: ET.Element) -> None:
    """The barline that closes a rest of several bars stands after the last
    of them; the first engine wrote one bar and closed that."""
    if first is last or any(b.get("location", "right") == "right" for b in last.findall("barline")):
        return
    for barline in first.findall("barline"):
        if barline.get("location", "right") == "right":
            first.remove(barline)
            last.append(barline)


def _shorten(part: ET.Element, bars: Sequence[ET.Element], count: int) -> bool:
    """Take the bars after the first `count` out of a rest of several, and say
    whether that was done: not where one of them holds anything but its rest."""
    keep, extra = bars[:count], bars[count:]
    if any(child.tag not in ("note", "barline") for bar in extra for child in bar)             or not all(_silent(bar) for bar in bars):
        return False
    closing = [b for b in extra[-1].findall("barline") if b.get("location", "right") == "right"]
    if closing and not keep[-1].findall("barline"):
        keep[-1].extend(closing)
    for style in keep[0].findall("attributes/measure-style/multiple-rest"):
        if count > 1:
            style.text = str(count)
    if count == 1:
        for attributes in keep[0].findall("attributes"):
            for style in attributes.findall("measure-style"):
                if style.find("multiple-rest") is not None:
                    attributes.remove(style)
            if not len(attributes):
                keep[0].remove(attributes)
    later = part.findall("measure")
    last = 0
    for measure in later[later.index(extra[-1]) + 1:]:
        if (measure.get("number") or "").isdigit():
            number = int(measure.get("number"))
            if number < last:           # a movement counted from its own bar 1
                break
            last = number
            measure.set("number", str(number - len(extra)))
    for bar in extra:
        part.remove(bar)
    return True


def _silent(measure: ET.Element) -> bool:
    return all(note.find("rest") is not None for note in measure.findall("note"))


def _to_rest(measure: ET.Element, length: int) -> None:
    """The measure's time as one bar's rest; what else it holds stays."""
    at = None
    for k, child in enumerate(list(measure)):
        if child.tag in ("note", "backup", "forward"):
            at = k if at is None else at
            measure.remove(child)
    rest = _rest_bar(length)[0]
    if at is None:
        at = next((k for k, child in enumerate(measure) if child.tag == "barline"
                   and child.get("location", "right") == "right"), len(measure))
    measure.insert(at, rest)


def _to_gap(measure: ET.Element, length: int) -> None:
    """The measure's time as nothing at all, neither note nor rest."""
    _to_rest(measure, length)
    at = [child.tag for child in measure].index("note")
    measure.remove(measure[at])
    gap = ET.Element("forward")
    ET.SubElement(gap, "duration").text = str(length)
    measure.insert(at, gap)


@dataclass
class Event:
    """Heads of one column, or a rest: the tokens and the drawn characters,
    the printed value, and whether it is drawn small."""

    tokens: list[dict]
    value: str
    dots: int
    rest: bool = False
    grace: bool = False
    glyphs: list[vector.Glyph] = field(default_factory=list)
    hole: bool = False                     # a head drawn that no reading holds

    @property
    def played(self) -> bool:
        return not self.rest and not self.hole

    @property
    def length(self) -> Fraction:
        if self.grace:
            return Fraction(0)
        return frame._QUARTERS[self.value] * (2 - Fraction(1, 2 ** self.dots))


def _pair(placed: Placed, heads: Sequence[vector.Glyph]
          ) -> tuple[list[tuple[dict, vector.Glyph]], list[dict], list[vector.Glyph]]:
    """The head tokens of a printed bar each with the drawn head it lies on,
    the tokens on none, and the heads drawn that no token lies on."""
    space = placed.line.space
    free, pairs, loose = list(heads), [], []
    for token in _sounding(placed.tokens):
        if not str(witness._value(token, "cls") or "").startswith("note_"):
            continue
        x, y = _middle(token["box"])

        def away(g: vector.Glyph) -> float:
            return abs((g.x + g.right) / 2 - x) + abs(g.y - y)

        near = [g for g in free if abs((g.x + g.right) / 2 - x) <= 0.8 * space
                and abs(g.y - y) <= space]
        if not near:
            loose.append(token)
            continue
        glyph = min(near, key=away)
        free = [g for g in free if g is not glyph]
        pairs.append((token, glyph))
    return pairs, loose, free


def events(placed: Placed, classes: Mapping[ruled.Key, str], hole: str | None = None
           ) -> tuple[list[Event], list[vector.Glyph]] | None:
    """(a printed bar's heads and rests in the order they stand, one voice;
    the small heads drawn that the first engine did not read).

    The drawing is the witness that none is missing: every ordinary head the
    page draws in the bar has a token of the first engine's on it, and every
    token a drawn head under it.  A head's value is the first engine's;
    whether it is small, and every rest, are the drawing's.  None where that
    fails, or where two heads of one column have different values.

    With `hole`, a value, exactly one ordinary head may have no token, and
    stands there as an event of that length with no note."""
    space = placed.line.space
    heads = _notes_drawn(placed.bar, classes)
    usual = max((g.size for g in heads), default=0.0)
    pairs, loose, free = _pair(placed, heads)
    big = [g for g in free if g.size >= SMALL * usual]
    if loose or len(big) != (hole is not None):
        return None
    found: list[tuple[float, Event]] = [
        ((g.x + g.right) / 2, Event([], hole or "", 0, glyphs=[g], hole=True)) for g in big]
    free = [g for g in free if not any(g is o for o in big)]
    for token, glyph in pairs:
        value = str(witness._value(token, "cls") or "").split("_", 1)[-1]
        if value not in frame._QUARTERS:
            return None
        found.append(((glyph.x + glyph.right) / 2,
                      Event([token], value, int(witness._value(token, "dots") or 0),
                            grace=glyph.size < SMALL * usual, glyphs=[glyph])))
    for glyph in placed.bar.glyphs:
        name = classes.get(glyph.key, "")
        if not name.startswith(("rest", "mRest")):
            continue
        x, value = (glyph.x + glyph.right) / 2, name.split("_", 1)[-1]
        if value not in frame._QUARTERS:
            return None
        on = [t for t in _sounding(placed.tokens)
              if str(witness._value(t, "cls") or "").startswith("rest_")
              and abs(_middle(t["box"])[0] - x) <= 0.8 * space]
        found.append((x, Event([], value, int(witness._value(on[0], "dots") or 0) if on else 0,
                               rest=True, glyphs=[glyph])))
    out: list[tuple[float, Event]] = []
    for x, event in sorted(found, key=lambda one: one[0]):
        last = out[-1][1] if out else None
        if last is not None and event.played and last.played and last.grace == event.grace                 and x - out[-1][0] <= 0.5 * space:
            if (last.value, last.dots) != (event.value, event.dots):
                return None
            last.tokens += event.tokens
            last.glyphs += event.glyphs
            continue
        out.append((x, event))
    return [event for _x, event in out], free


def _groups(measure: ET.Element) -> list[tuple[list[ET.Element], list[ET.Element]]] | None:
    """A measure's notes as (what stood before it, its note and the notes of
    its chord), grace notes too, rests left out; None where it has a second
    voice with notes in it."""
    out: list[tuple[list[ET.Element], list[ET.Element]]] = []
    waiting: list[ET.Element] = []
    second = False
    for child in measure:
        if child.tag in ("print", "attributes", "barline"):
            if child.tag == "attributes" and out:
                return None
            continue
        if child.tag == "backup":
            second = True
        elif child.tag == "note" and child.find("rest") is None:
            if second:
                return None
            if child.find("chord") is not None and out:
                out[-1][1].append(child)
            else:
                out.append((waiting, [child]))
                waiting = []
        elif child.tag not in ("note", "forward"):
            waiting.append(child)
    out.append((waiting, []))              # what stood after the last note
    return out


def _fits(columns: Sequence[Event], groups: Sequence[tuple[list, list[ET.Element]]]) -> bool:
    """The page's columns and the file's notes are the same notes: as many,
    in the order they stand, each as far above the lowest."""
    drawn = [event for event in columns if event.played]
    if len(drawn) != len(groups) or any(len(e.tokens) != len(g[1])
                                        for e, g in zip(drawn, groups)):
        return False
    shifts = set()
    for event, (_before, notes) in zip(drawn, groups):
        places = sorted(rhythm._place(t) for t in event.tokens)
        heights = [rhythm._height(note) for note in notes]
        if any(h is None for h in heights):
            return False
        shifts.update(h - p for h, p in zip(sorted(heights), places))
    return len(shifts) <= 1


def _small(note: ET.Element, small: bool, ticks: int) -> None:
    """Make a note a grace note, or an ordinary one of `ticks`."""
    grace = note.find("grace")
    duration = note.find("duration")
    if small:
        if grace is None:
            note.insert(0, ET.Element("grace"))     # no slash: none was looked for
        if duration is not None:
            note.remove(duration)
        if grace is None:
            for beam in note.findall("beam"):
                note.remove(beam)
        return
    if grace is not None:
        note.remove(grace)
    rhythm._set(note, "duration", str(ticks), ("grace", "chord", "pitch", "unpitched", "rest"))


def _lay(measure: ET.Element, columns: Sequence[Event],
         groups: Sequence[tuple[list[ET.Element], list[ET.Element]]],
         after: Sequence[ET.Element], divisions: int) -> None:
    """Write the measure's time as `columns`, one after the other; `groups`
    are the file's notes for the columns that are not rests, `after` what
    stood behind the last of them."""
    head = [c for c in measure if c.tag in ("print", "attributes")
            or c.tag == "barline" and c.get("location") == "left"]
    tail = [c for c in measure if c.tag == "barline" and c.get("location") != "left"]
    body: list[ET.Element] = []
    notes = iter(groups)
    for event in columns:
        ticks = int(event.length * divisions)
        if event.hole:
            gap = ET.Element("forward")
            ET.SubElement(gap, "duration").text = str(ticks)
            body.append(gap)
            continue
        if event.rest:
            rest = ET.Element("note")
            ET.SubElement(rest, "rest")
            ET.SubElement(rest, "duration").text = str(ticks)
            ET.SubElement(rest, "voice").text = "1"
            ET.SubElement(rest, "type").text = event.value
            for _dot in range(event.dots):
                ET.SubElement(rest, "dot")
            body.append(rest)
            continue
        before, mine = next(notes)
        body.extend(before)
        for note in mine:
            _small(note, event.grace, ticks)
            body.append(note)
    body.extend(after)
    for child in list(measure):
        measure.remove(child)
    measure.extend([*head, *body, *tail])
    _mend_beams(measure)


def _mend_beams(measure: ET.Element) -> None:
    """Close up the beams of a bar some of whose notes have left them (a
    grace note, or a note now in another bar): each run begins, goes on and
    ends again, and a note left alone in one has none."""
    runs: dict[str, list[tuple[ET.Element, ET.Element]]] = {}

    def close(number: str) -> None:
        run = runs.pop(number, [])
        for k, (note, beam) in enumerate(run):
            if len(run) > 1:
                beam.text = "begin" if k == 0 else "end" if k == len(run) - 1 else "continue"
            elif number == "1" or note.find("beam[@number='1']") is None:
                note.remove(beam)
            else:
                beam.text = "forward hook" if beam.text == "begin" else "backward hook"

    for note in measure.findall("note"):
        for beam in note.findall("beam"):
            number, text = beam.get("number", "1"), (beam.text or "").strip()
            if text not in ("begin", "continue", "end"):
                continue
            if text == "begin":
                close(number)
            runs.setdefault(number, []).append((note, beam))
            if text == "end":
                close(number)
    for number in sorted(runs):
        close(number)


def _fills(measure: ET.Element, want: int) -> bool:
    """The measure is one voice of notes and rests that come to `want`."""
    return measure.find("backup") is None and measure.find("forward") is None \
        and sum(frame._ticks(n) for n in measure.findall("note") if frame._counts(n)) == want


def _rest_too_many(measure: ET.Element, placed: Placed, drawn_rests: int,
                   classes: Mapping[ruled.Key, str], want: int) -> bool:
    """Take out a rest at the end of a bar that the page does not draw: every
    head drawn is a note of the file, the file has one rest more than is
    drawn, it is the bar's last note or rest, and the bar is too long by
    exactly it."""
    _pairs, loose, free = _pair(placed, _notes_drawn(placed.bar, classes))
    notes = measure.findall("note")
    rests = [n for n in notes if n.find("rest") is not None]
    if loose or free or not notes or len(rests) != drawn_rests + 1 or notes[-1] is not rests[-1]             or len(notes) - len(rests) != len(_pairs):
        return False
    if not _fills(measure, want + frame._ticks(notes[-1])):
        return False
    measure.remove(notes[-1])
    return True


def _with_hole(placed: Placed, classes: Mapping[ruled.Key, str], metre: tuple[int, int]
               ) -> list[Event] | None:
    """The events of a bar one of whose ordinary heads no reading holds, that
    head a hole of the one value that the bar's other heads have and that
    fills the metre; None where there is no such value, or two."""
    length = Fraction(metre[0] * 4, metre[1])
    values = {str(witness._value(t, "cls") or "").split("_", 1)[-1]
              for t in _sounding(placed.tokens)
              if str(witness._value(t, "cls") or "").startswith("note_")}
    out = []
    for value in sorted(values & set(frame._QUARTERS)):
        read = events(placed, classes, value)
        if read is not None and sum(e.length for e in read[0]) == length:
            out.append(read[0])
    return out[0] if len(out) == 1 else None


def _heads_unread(placed: Placed, measure: ET.Element, classes: Mapping[ruled.Key, str],
                  metre: tuple[int, int], hole: Sequence[Event] | None
                  ) -> tuple[str, str, list[str]] | None:
    """What to say of a bar the page draws more heads in than the file has
    notes: (detail, "", suggestions), or None.  The head is as certain as
    anything on the page; what note it is no reading holds, so it is said and
    not written.  `hole` is the bar as drawn where its value is known."""
    heads = _notes_drawn(placed.bar, classes)
    _pairs, loose, free = _pair(placed, heads)
    notes = [n for n in measure.findall("note") if n.find("rest") is None]
    if loose or not free or len(free) != len(heads) - len(notes):
        return None
    usual = max(g.size for g in heads)
    ordered = sorted(heads, key=lambda g: g.x)
    what = ", ".join(("small head " if g.size < SMALL * usual else "head ") + str(k + 1)
                     for k, g in enumerate(ordered) if any(g is o for o in free))
    fixes = ["write the missing note in from the original"]
    if hole:
        at = Fraction(0)
        for event in hole:
            if event.hole:
                fixes = [f"write the missing note in from the original: {event.value} at beat "
                         f"{float(at) + 1:g}, with which the bar fills {metre[0]}/{metre[1]}"]
            at += event.length
    return (f"the original draws {len(heads)} heads in this bar and the reading has {len(notes)} "
            f"notes: {what} from the left, in the original's own drawing, has no note here.  No "
            "reading holds it, so nothing was put in", "", fixes)


def _small_heads(alike: Sequence[tuple[Sequence[Event], Sequence]]) -> None:
    """A small head has the shape of the big ones drawn with its character:
    `drawn.write_heads` names a head by its character and leaves grace notes
    alone, so a line of crosses had ordinary grace notes."""
    shapes: dict[ruled.Key, Counter] = {}
    for columns, groups in alike:
        for event, (_before, notes) in zip([e for e in columns if e.played], groups):
            if not event.grace and len(event.glyphs) == len(notes) == 1:
                shapes.setdefault(event.glyphs[0].key, Counter())[
                    (notes[0].findtext("notehead") or "normal").strip()] += 1
    for columns, groups in alike:
        for event, (_before, notes) in zip([e for e in columns if e.played], groups):
            if not event.grace or len(event.glyphs) != 1 or len(notes) != 1:
                continue
            counted = shapes.get(event.glyphs[0].key)
            if not counted:
                continue
            shape, n = counted.most_common(1)[0]
            if n >= 3 and n >= 0.9 * sum(counted.values()) and shape != "normal"                     and notes[0].find("notehead") is None:
                rhythm._set(notes[0], "notehead", shape,
                            (*rhythm._BEFORE_TIME, "time-modification", "stem"))


def _ticks_of(metre: tuple[int, int], divisions: int) -> int | None:
    ticks = Fraction(metre[0] * 4 * divisions, metre[1])
    return int(ticks) if ticks.denominator == 1 else None


def _holds(columns: Sequence[Event], divisions: int) -> bool:
    return bool(columns) and all((e.length * divisions).denominator == 1 for e in columns)


# ------------------------------------------------------------ the whole of it

def _bar_fields(page: int, part: ET.Element, measure: ET.Element | None, kind: str, detail: str,
                resolved: str = "", suggestions: Sequence[str] = ()) -> dict:
    """The fields of a doubt; `measure` is the element and is turned into its
    index and number when all the bars are in."""
    return {"page": page, "part": part.get("id"), "staff": None, "measure": measure,
            "number": None, "kind": kind, "detail": detail, "resolved": resolved,
            "suggestions": list(suggestions)}


def _metres(given: Sequence[tuple[ruled.Line, list[Placed] | None]]) -> dict[int, tuple[int, int]]:
    """id(printed bar) -> the metre the page has in force there."""
    out: dict[int, tuple[int, int]] = {}
    held: tuple[int, int] | None = None
    for line, _placed in given:
        for bar in line.bars:
            held = None if bar.unread else bar.metre or held
            if held is not None:
                out[id(bar)] = held
    return out


def _repeats(given: Sequence[tuple[ruled.Line, list[Placed] | None]],
             readings: Mapping[int, dict], digits: Mapping[ruled.Key, int],
             classes: Mapping[ruled.Key, str], layers: Mapping[int, vector.Layer]
             ) -> list[tuple[int, list[Placed]]]:
    """(N, its printed bars) of each sign that repeats the last N bars, N two
    or more: a sign the first engine's detector calls one (`multiRpt`), with
    N over it, across the middle of N printed bars with no note or rest
    drawn in them, after at least N bars of the same line or, where the sign
    opens its line, N single bars before it on that line and the ones before
    (2027-01-01: three server pieces open seven lines so, and each bar of
    them the reading lacked moved every later bar's number)."""
    out = []
    past: list[Placed] = []                               # the printed bars before this line
    for line, placed in given:
        behind, past = past, [*past, *placed] if placed else []
        layer, reading = layers.get(line.page), readings.get(line.page)
        if not placed or layer is None or not reading:
            continue
        for token in (reading.get("tokens") or {}).values():
            if not isinstance(token, dict) or "box" not in token \
                    or witness._detected(token).split("_", 1)[0] != "multiRpt" \
                    or witness._real(token) < witness.REAL:
                continue
            x, y = _middle(token["box"])
            if abs(y - line.y) > 2 * line.space:
                continue
            over = [g for g in layer.glyphs if g.key in digits
                    and abs((g.x + g.right) / 2 - x) <= 1.2 * line.space
                    and line.y - 7 * line.space <= g.y <= line.y - 2 * line.space]
            runs = ruled._numbers(over, digits, 0.6 * line.space)
            if len(runs) != 1 or runs[0][0] < 2:
                continue
            count = runs[0][0]
            mids = [(p.bar.x0 + p.bar.x1) / 2 for p in placed]
            if count % 2:
                inside = next((k for k, p in enumerate(placed) if p.bar.x0 < x < p.bar.x1), None)
                first = None if inside is None else inside - count // 2
            else:
                ends = [k for k, p in enumerate(placed) if abs(p.bar.x1 - x) <= 1.5 * line.space]
                first = ends[0] + 1 - count // 2 if ends else None
            if first is None or first < 0 or first + count > len(mids):
                continue
            if first < count:
                again = [*behind, *placed[:first]][-count:]
                if len(again) < count or any(p.bar.count != 1 for p in again):
                    continue
            mine = placed[first:first + count]
            if any(p.bar.count != 1 or any(
                    classes.get(g.key, "").startswith(("note", "rest", "mRest"))
                    for g in p.bar.glyphs) for p in mine):
                continue
            out.append((count, mine))
    return out


def _named(measures: Sequence[ET.Element]) -> str:
    first, last = measures[0].get("number"), measures[-1].get("number")
    return f"bar {first}" if first == last else f"bars {first}-{last}"


def _marks_to_head(was: ET.Element, fresh: ET.Element, line: ruled.Line,
                   placed: Sequence, layer: vector.Layer | None) -> None:
    """A rehearsal mark drawn over the head of a line is on the line's first
    bar (`drawn.bar_under`).  Where that bar is put in here, the mark the
    line's old first bar was given goes to it, if the page draws it short of
    the line's second barline (2026-12-08: the owner's second part had its
    mark 26 on bar 27 once the rest of bar 26 was put in)."""
    if layer is None:
        return
    space = line.space
    second = placed[1].bar.x0 if len(placed) > 1 else line.x1
    drawn_here = {m.text for m in drawn.rehearsal_marks(layer)
                  if line.top - 8 * space <= m.y <= line.top
                  and m.x < second - 2 * space - m.width / 2}
    at = sum(1 for child in fresh if child.tag in ("print", "attributes"))
    for direction in list(was.findall("direction")):
        if drawn._only(direction, "rehearsal") \
                and "".join(direction.itertext()).strip() in drawn_here:
            was.remove(direction)
            fresh.insert(at, direction)
            at += 1


def _bar_marked(mark: drawn.Mark, page: int,
                given: Sequence[tuple[ruled.Line, list[Placed] | None]]) -> Placed | None:
    """The printed bar a drawn rehearsal mark of `page` stands over, among
    the lines given their bars: the nearest line of that page whose top it
    is above by no more than eight staff spaces, and on it the bar whose left
    barline is within two staff spaces and half the box of the mark's middle;
    at the head of a line, its first bar, as `drawn.bar_under` takes it.
    None where the nearest such line was not given its bars."""
    rows = [(line, placed) for line, placed in given
            if line.page == page and line.top - 8 * line.space <= mark.y <= line.top]
    if not rows:
        return None
    line, placed = min(rows, key=lambda row: row[0].top - mark.y)
    if not placed:
        return None
    reach = 2 * line.space + mark.width / 2
    near = min(placed, key=lambda one: abs(one.bar.x0 - mark.x))
    if abs(near.bar.x0 - mark.x) <= reach:
        return near
    first = placed[0]
    if first.bar.x0 - 12 * line.space <= mark.x and mark.x - mark.width / 2 <= first.bar.x0 + 10 * line.space \
            and mark.x < first.bar.x1 - reach:
        return first
    return None


def _marks_to_bars(part: ET.Element, given: Sequence[tuple[ruled.Line, list[Placed] | None]],
                   of_bar: Mapping[int, ET.Element], old: Mapping[int, int],
                   page_of: Mapping[int, int], spans: Sequence,
                   layers: Mapping[int, vector.Layer]) -> tuple[list[dict], set[tuple[int, str]]]:
    """A rehearsal mark the page draws over a bar put in or cut off here, put
    on that bar.  The marks are placed (`drawn.place_rehearsal_marks`, and the
    words of a PDF's own text, `staff_text`) before this step gives the page
    its bars, so a mark over a bar the file did not have then was not
    written, or was written on the bar it had been run into (2026-12-09:
    rehearsal D over a rest of 11 cut off a bar of notes, on the bar of notes;
    a boxed 42 over a rest of 8 put in, not written).  Only a mark whose text
    is drawn once on its page, over a printed bar given a bar made here, and
    only where the bar keeps the page's marks in their drawn order.  Returns
    the fields of a resolved doubt per mark moved or put in, and (page, text)
    of each."""
    measures = list(part.findall("measure"))
    order = {id(m): k for k, m in enumerate(measures)}

    def page_of_measure(measure: ET.Element) -> int | None:
        if id(measure) in page_of:
            return page_of[id(measure)]
        k = old.get(id(measure))
        return next((span.page for span in spans
                     if k is not None and span.first_measure <= k < span.first_measure + span.measures),
                    None)

    def held(measure: ET.Element) -> list[ET.Element]:
        return [d for d in measure.findall("direction") if drawn._only(d, "rehearsal")]

    out: list[dict] = []
    moved: set[tuple[int, str]] = set()
    for page in sorted({line.page for line, placed in given if placed}):
        layer = layers.get(page)
        if layer is None:
            continue
        marks = drawn.rehearsal_marks(layer)
        texts = Counter(mark.text for mark in marks)
        mine = [m for m in measures if page_of_measure(m) == page]
        where: dict[str, ET.Element] = {}             # text -> the measure of the page holding it
        for measure in mine:
            for direction in held(measure):
                where.setdefault("".join(direction.itertext()).strip(), measure)
        tops = sorted(line.top for line, _placed in given if line.page == page)

        def row_of(mark: drawn.Mark) -> float:
            """The top of the line a mark stands over: the first at or below it."""
            return next((top for top in tops if top >= mark.y), mark.y)

        marks.sort(key=lambda mark: (row_of(mark), mark.x))
        drawn_order = []                              # (mark, its printed bar, its measure)
        for mark in marks:
            one = _bar_marked(mark, page, given) if texts[mark.text] == 1 else None
            target = of_bar.get(id(one.bar)) if one is not None else None
            drawn_order.append((mark, one, target))
        for k, (mark, one, target) in enumerate(drawn_order):
            if target is None or id(target) in old and not one.cut:
                continue                              # a bar the file had: placed before
            had = where.get(mark.text)
            if had is target:
                continue
            # Between the marks either side of it on the page, as the file holds them.
            before = [where.get(m.text) for m, _o, _t in drawn_order[:k] if texts[m.text] == 1]
            after = [where.get(m.text) for m, _o, _t in drawn_order[k + 1:] if texts[m.text] == 1]
            at = order[id(target)]
            if any(m is not None and m is not had and order[id(m)] >= at for m in before) \
                    or any(m is not None and m is not had and order[id(m)] <= at for m in after):
                continue
            if had is not None:
                for direction in held(had):
                    if "".join(direction.itertext()).strip() == mark.text:
                        had.remove(direction)
            spot = 1 + max((k for k, child in enumerate(target) if child.tag in ("print", "attributes")),
                           default=-1)
            target.insert(spot, drawn._rehearsal(mark.text, mark.round))
            where[mark.text] = target
            moved.add((page, mark.text))
            out.append(_bar_fields(
                page, part, target, drawn.MARKS,
                f"rehearsal mark {mark.text}: the original draws it over this bar, which "
                + ("was cut off the bar before it here" if one.cut else "was put in here")
                + ("; it had been written on @was" if had is not None else "; it had not been written")
                + ", and is written on this bar", MARK_PUT))
            if had is not None:
                out[-1]["was"] = had
    return out, moved


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               layers: Mapping[int, vector.Layer],
               boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
               pictures: Mapping[int, object] | None = None) -> Written:
    """Write what the pages draw and the file has not (see the module) into
    `tree`, in place.  `pictures`, the pages the boxes are on, are looked at
    for the slashes of a bar the file has not."""
    from . import dropped_bars, slashes
    from . import notes as notes_mod

    parts = tree.getroot().findall("part")
    if len(parts) != 1 or len(witness._staves(tree)) != 1 or not layers:
        return Written()
    part = parts[0]
    lines = ruled.lines_of(layers, boxes, [span.page for span in spans])
    digits = ruled.digits(layers, boxes)
    classes = ruled.classes_of(layers, boxes)
    unbroken = {span.page for span in spans
                if len(_file_lines(part, range(span.first_measure,
                                               span.first_measure + span.measures))) == 1}
    given = place(tree, spans, readings, lines, classes)
    metres = _metres(given)
    repeats = _repeats(given, readings, digits, classes, layers)
    measures = part.findall("measure")
    clefs = {bar.source: bar.clef for staff in notes_mod.staves(tree) for bar in staff.bars}
    renewed: list[ET.Element] = []                        # bars of slashes put in, and their repeats
    broke = _break_lines(part, measures, spans, given, unbroken)
    old = {id(m): k for k, m in enumerate(measures)}
    divisions = frame._divisions([part])[0]
    in_force: list[tuple[int, int] | None] = []
    for measure in measures:
        _node, stated = frame._stated(measure)
        in_force.append(stated or (in_force[-1] if in_force else None))
    want: dict[int, tuple[int, int]] = {}                 # id(measure) -> the page's metre
    shown: set[int] = set()                               # where the page prints it
    doubts: list[dict] = []
    alike: list[tuple[list[Event], list]] = []            # bars whose notes are the heads drawn
    whole = {span.page for span in spans if span.page in layers}
    unsaid: set[int] = set()                              # pages where a bar was left and not said
    short: dict[int, list[ET.Element]] = {}               # id of a first bar -> its bars
    of_bar: dict[int, ET.Element] = {}                    # id(printed bar) -> its measure
    taken_out: list[tuple[int, int, int]] = []            # as `Written.put_in`, of bars gone
    serial = 1 + max([int(text) for m in measures
                      for text in [(m.get("id") or "")[len(witness.PUT_IN):]]
                      if (m.get("id") or "").startswith(witness.PUT_IN) and text.isdigit()] or [0])

    def mark(measure: ET.Element) -> None:
        nonlocal serial
        measure.set("id", f"{witness.PUT_IN}{serial}")
        serial += 1

    for page, (first, count) in sorted(broke.items()):
        doubts.append(_bar_fields(
            page, part, measures[first], KIND,
            f"the first engine wrote no line breaks on page {page}; {count} written where the "
            "original's lines begin, each line holding the bars whose heads and rests the reading "
            "has on it", BROKEN))
    drawing: dict = {}                                    # what `confirm` reads, once, where needed
    page_of: dict[int, int] = {}                          # id(bar put in) -> its page
    signed: set[int] = set()                              # ids of bars put in for a one-bar sign
    silent: list[ET.Element] = []                         # drawn with no note in them

    def put(fresh: Sequence[ET.Element], before: int) -> None:
        """Put bars in before the measure that had index `before`."""
        page_of.update((id(measure), line.page) for measure in fresh)
        if before < len(measures):
            at = list(part).index(measures[before])
        else:
            at = len(part)
        for k, measure in enumerate(fresh):
            part.insert(at + k, measure)

    for line, placed in given:
        if placed is None:
            whole.discard(line.page)
            unsaid.add(line.page)
            continue
        where = f"line {placed[0].row + 1} of page {line.page}"
        for k, one in enumerate(placed):
            metre = metres.get(id(one.bar))
            index = one.index
            # A bar put in stands behind the one before it, in its divisions.
            near = max(one.before - 1, 0) if index is None else index
            step = divisions[near]
            metre_here = metre or in_force[near]
            ticks = _ticks_of(metre_here or (4, 4), step)
            notes = _notes_drawn(one.bar, classes)
            rests = [g for g in one.bar.glyphs
                     if classes.get(g.key, "").startswith(("rest", "mRest"))]
            empty = len(rests) == 1 and not notes \
                and classes[rests[0].key].startswith(("rest_whole", "mRest"))
            # The sign on one line is another character, seen too seldom to have a name.
            if not notes and not rests:
                seen = _sounding(one.tokens)
                empty = len(seen) == 1 and str(witness._value(seen[0], "cls")).startswith("mRest_")
            number = line.first + sum(p.bar.count for p in placed[:k])
            if index is None:
                repeated = any(one is p for _n, mine in repeats for p in mine)
                count = one.bar.count
                source = None if notes or rests or repeated or one.bar.metre \
                    or not _one_bar_sign(one, classes) else \
                    _bar_before(part, measures, one.before)
                if source is not None:
                    fresh_bar = ET.Element("measure")
                    repeat_signs._copy_bar(fresh_bar, source)
                    mark(fresh_bar)
                    if metre:
                        want[id(fresh_bar)] = metre
                    if k == 0:                  # the line's break moves to it
                        _line_head(measures, one, fresh_bar, placed, layers)
                    put([fresh_bar], one.before)
                    of_bar[id(one.bar)] = fresh_bar
                    signed.add(id(fresh_bar))
                    doubts.append(_bar_fields(
                        line.page, part, fresh_bar, KIND,
                        f"a bar-repeat sign: the original draws it in {where} (bar {number} as the "
                        f"original counts) and the reading had no bar there; put in, written out as the "
                        "bar before it (@bars of the reading), and marked with the sign.  The barlines "
                        "are drawn in the original, and the bar numbers the original prints add up with "
                        "it", SIGN_PUT_IN))
                    doubts[-1]["bars"] = [source]
                    continue
                beats = 0 if notes or rests or repeated or not metre_here or count != 1 else \
                    _slashes_in(one, boxes.get(line.page) or (), (pictures or {}).get(line.page))
                value = Fraction(4 * metre_here[0], metre_here[1] * beats) if beats else None
                if value in slashes._VALUES:
                    beside = one.before if any(p.index == one.before for p in placed) else near
                    fresh_bar = _rest_bar(ticks)
                    if slashes._written(fresh_bar, beats, value, step, clefs.get(beside)):
                        mark(fresh_bar)
                        if metre:
                            want[id(fresh_bar)] = metre
                        if one.bar.metre:
                            shown.add(id(fresh_bar))
                        if k == 0:
                            _line_head(measures, one, fresh_bar, placed, layers)
                        put([fresh_bar], one.before)
                        of_bar[id(one.bar)] = fresh_bar
                        renewed.append(fresh_bar)
                        doubts.append(_bar_fields(
                            line.page, part, fresh_bar, KIND,
                            f"the original prints {beats} rhythm slashes and nothing else (keep playing, "
                            f"a beat each) in bar {number} as it counts, in {where}, and the reading had "
                            "no bar there; put in.  The barlines are drawn in the original, and the bar "
                            "numbers the original prints add up with it", PUT_IN))
                        continue
                if notes or ticks is None or not (one.bar.line or count > 1 or empty or repeated):
                    whole.discard(line.page)
                    doubts.append(_bar_fields(
                        line.page, part, measures[min(one.before, len(measures) - 1)], missing_bars.KIND,
                        f"the original draws {len(line.bars)} bars in {where}, and the reading has none "
                        f"for number {k + 1} of them (bar {number} as the original counts): "
                        + (f"{len(notes)} note(s) are drawn in it that no reading holds in a bar "
                           "of its own" if notes else "what stands in it is not known")
                        + ".  Nothing was put in, so the bars after it are numbered too low",
                        suggestions=["put the bar in by hand from the original"]))
                    continue
                fresh = [_rest_bar(ticks) for _ in range(count)]
                if repeated:
                    for measure in fresh:
                        _to_gap(measure, ticks)
                if count > 1:
                    _set_count(fresh[0], count)
                for measure in fresh:
                    mark(measure)
                    if metre:
                        want[id(measure)] = metre
                if one.bar.metre:
                    shown.add(id(fresh[0]))
                if k == 0:                      # the line's break moves to it
                    _line_head(measures, one, fresh[0], placed, layers)
                put(fresh, one.before)
                of_bar[id(one.bar)] = fresh[0]
                short[id(fresh[0])] = fresh
                if not repeated:
                    what = f"a rest of {count} bars" if count > 1 else "a bar of rest"
                    doubts.append(_bar_fields(
                        line.page, part, fresh[0], KIND,
                        f"{what}: the original draws it in {where} and the reading had no bar there; "
                        "put in.  The barlines"
                        + (", the thick line and the number over it" if count > 1 else "")
                        + " are drawn in the original, and the bar numbers the original prints add up "
                          "with it"
                        + ("; no bar of the reading stands on this line" if one.alone else ""), PUT_IN))
                continue
            measure = measures[index]
            if not one.cut and _no_repeat(measure, one, layers[line.page], classes):
                doubts.append(_bar_fields(
                    line.page, part, measure, KIND,
                    "the reading opened a repeat at this bar and the original draws no thick line of a "
                    "repeat sign at its head: the repeat is taken out", drawn.REPEAT_NOT_DRAWN))
            if one.cut:
                continue                   # cut off below, with the bar it was read in
            of_bar[id(one.bar)] = measure
            if metre:
                want[id(measure)] = metre
            if one.bar.metre:
                shown.add(id(measure))
            if (empty or one.bar.count > 1) and not notes and _silent(measure):
                silent.append(measure)
            over = [p for p in placed if p.index == index]
            if len(over) > 1 and _silent(measure) and all(_rest_only(p, classes) for p in over) \
                    and int(measure.findtext("attributes/measure-style/multiple-rest") or 1) == 1:
                # Printed bars of rest only, the first engine's one bar of rest
                # for all of them (a rest of 2, a change of time, a rest of 3):
                # cut where the barlines are drawn, each its own count.
                held_metre, groups_of = metre or in_force[index], []
                for p in over:
                    held_metre = metres.get(id(p.bar)) or held_metre
                    groups_of.append((p, held_metre, _ticks_of(held_metre or (4, 4), step)))
                if all(t is not None for _p, _m, t in groups_of):
                    _to_rest(measure, groups_of[0][2])
                    fresh, firsts = [], [measure]
                    for k, (p, held_metre, t) in enumerate(groups_of):
                        mine = [measure] if k == 0 else []
                        mine += [_rest_bar(t) for _ in range(p.bar.count - len(mine))]
                        if k:
                            mark(mine[0])
                            firsts.append(mine[0])
                        if p.bar.count > 1:
                            _set_count(mine[0], p.bar.count)
                        for m in mine:
                            if held_metre:
                                want[id(m)] = held_metre
                        if p.bar.metre:
                            shown.add(id(mine[0]))
                        of_bar[id(p.bar)] = mine[0]
                        fresh += mine[1:] if k == 0 else mine
                    _close_after(measure, fresh[-1])
                    put(fresh, index + 1)
                    short[id(measure)] = [measure, *fresh]
                    counts = ", ".join(str(p.bar.count) for p in over)
                    doubts.append(_bar_fields(
                        line.page, part, measure, KIND,
                        f"the original draws {len(over)} bars of rest here, in {where} (rests of "
                        f"{counts} bar(s)), and the reading held them as one bar of rest: cut where the "
                        "barlines are drawn, each with the count drawn over it.  The bar numbers the "
                        "original prints add up with it", CUT))
                    continue
            after = _cut_by_reconcile(measures, index) if len(over) == 2 else None
            if after is not None:
                # A rest the first engine ran into the bar after it, already
                # cut where the barline is by `reconcile` (round s8): the
                # reading holds both in one bar, and the bar after the rest's
                # is the second drawn bar.
                of_bar[id(over[1].bar)] = after
                if metres.get(id(over[1].bar)):
                    want[id(after)] = metres[id(over[1].bar)]
                if over[1].bar.metre:
                    shown.add(id(after))
                continue
            if len(over) > 1:
                cut = _cut(measure, over, metres, divisions[index], classes)
                drawn_whole = False
                if cut is None and _sure_of(tree, spans, layers, boxes, over, metres, drawing):
                    cut, drawn_whole = _cut(measure, over, metres, divisions[index], classes, timed=False), True
                aside = _rests_aside(measure, over, metres, divisions[index], classes) if cut is None else None
                if aside is not None:
                    # The rests are certain though the bar of notes is not.
                    at_notes, groups_of = aside
                    shown.discard(id(measure))
                    for p, mine in zip(over, groups_of):
                        for m in mine:
                            if m is not measure:
                                mark(m)
                            want[id(m)] = metres[id(p.bar)]
                        of_bar[id(p.bar)] = mine[0]
                        if p.bar.metre:
                            shown.add(id(mine[0]))
                        if mine[0] is not measure:
                            short[id(mine[0])] = mine
                    lead = [m for mine in groups_of[:at_notes] for m in mine]
                    tail = [m for mine in groups_of[at_notes + 1:] for m in mine]
                    if lead and over[0] is placed[0]:
                        _marks_to_head(measure, lead[0], line, placed, layers.get(line.page))
                    put(lead, index)
                    put(tail, index + 1)
                    counts = " and ".join(f"a rest of {p.bar.count} bars" if p.bar.count > 1 else "a bar of rest"
                                          for k, p in enumerate(over) if k != at_notes)
                    doubts.append(_bar_fields(
                        line.page, part, groups_of[0 if lead else -1][0], KIND,
                        f"the original draws {counts} here, in {where}, and the reading had run it into the "
                        f"bar of notes {'after' if lead else 'before'} it: cut where the barline is drawn, and "
                        "written with the count drawn over it.  The bar numbers the original prints add up "
                        "with it", CUT))
                    here = over[at_notes]
                    drawn_heads, read_heads = len(_notes_drawn(here.bar, classes)), sum(
                        1 for n in measure.findall("note") if n.find("rest") is None)
                    doubts.append(_bar_fields(
                        line.page, part, measure, "bar-count",
                        f"this bar's notes were read in the bar of the rest {'before' if lead else 'after'} it "
                        f"({where}): the original draws {drawn_heads} head(s) in this bar and the reading had "
                        f"{read_heads} of them, put here at the beat they were read at",
                        suggestions=["enter the notes of this bar from the original"]))
                    continue
                if cut is None:
                    whole.discard(line.page)
                    doubts.append(_bar_fields(
                        line.page, part, measure, missing_bars.KIND,
                        f"the original draws {len(over)} bars here, in {where}, and the reading holds "
                        "them as one; its notes could not be given to them one for one, so it "
                        "was not cut and the bars after it are numbered too low",
                        suggestions=[f"cut this bar into {len(over)} at the barlines drawn"]))
                    continue
                fresh_bars = [m for mine, _rest in cut for m in mine][1:]
                put(fresh_bars, index + 1)
                for (mine, _rest), other in zip(cut, over):
                    for fresh in mine:
                        if fresh is not measure:
                            mark(fresh)
                        if metres.get(id(other.bar)):
                            want[id(fresh)] = metres[id(other.bar)]
                    of_bar[id(other.bar)] = mine[0]
                    if other.bar.metre:
                        shown.add(id(mine[0]))
                short[id(measure)] = [measure, *fresh_bars]
                rested = [(other, mine) for other, (mine, rest) in zip(over, cut) if rest]
                for other, (mine, rest) in zip(over, cut):
                    if not rest:
                        alike.append((events(other, classes)[0], _groups(mine[0])[:-1]))
                doubts.append(_bar_fields(
                    line.page, part, measure, KIND,
                    f"the original draws {len(over)} bars here, in {where}, and the reading held their "
                    "notes as one bar: cut where the barline is drawn, each note in the bar its "
                    "head stands in, at its printed value; none was added or left out"
                    + ("".join(
                        f"; {'a rest of %d bars' % other.bar.count if other.bar.count > 1 else 'a bar of rest'}"
                        " is drawn in its own bar there and written so" for other, _mine in rested)
                       + (", the rests the reading held in that bar giving way to it" if rested else ""))
                    + ("; the original's own drawing reads each of them whole and each fills the metre "
                       "it draws, so each is then written as drawn" if drawn_whole else ""), CUT))
                continue
            held = int(measure.findtext("attributes/measure-style/multiple-rest") or 1)
            if held > one.bar.count and not notes and _silent(measure)                     and (empty or one.bar.count > 1)                     and _shorten(part, measures[index:index + held], one.bar.count):
                taken_out += [(k, -1, line.page) for k in range(index + one.bar.count, index + held)]
                doubts.append(_bar_fields(
                    line.page, part, measure, KIND,
                    (f"a rest of {one.bar.count} bars" if one.bar.count > 1 else "one bar of rest")
                    + f": the original draws it in {where} and the reading held a rest of {held}; "
                    f"{held - one.bar.count} bar(s) of rest taken out.  The bar numbers the original "
                    "prints add up with it", COUNTED))
                held = one.bar.count
            if one.bar.count > 1 and one.bar.line and not notes and held == 1 and not _silent(measure) \
                    and ticks is not None:
                # The number over the rest, touching the staff, read as a chord.
                was = rhythm._say(rhythm._as_written(measure, 1, step))
                _to_rest(measure, ticks)
                doubts.append(_bar_fields(
                    line.page, part, measure, KIND,
                    f"the original draws a rest of {one.bar.count} bars here, in {where}, and no note; "
                    f"the reading held {was}, read where the rest's number stands.  The bar numbers "
                    "the original prints add up with the rest", NUMBER_READ))
            if one.bar.count > 1 and not notes and _silent(measure) and ticks is not None:
                if held < one.bar.count and (held > 1 or len(measure.findall("note")) <= 1):
                    if held == 1:
                        _to_rest(measure, ticks)
                    extra = [_rest_bar(ticks) for _ in range(one.bar.count - held)]
                    for rest in extra:
                        if metre:
                            want[id(rest)] = metre
                    _set_count(measure, one.bar.count)
                    _close_after(measure, extra[-1])
                    put(extra, index + held)
                    short[id(measure)] = [*measures[index:index + held], *extra]
                    doubts.append(_bar_fields(
                        line.page, part, measure, KIND,
                        f"a rest of {one.bar.count} bars: the original draws one bar here, in "
                        f"{where}, with {one.bar.count} over it, and the reading held "
                        + ("one" if held == 1 else f"a rest of {held}")
                        + f"; {len(extra)} bar(s) added.  The bar numbers the original prints add "
                          "up with it", COUNTED,
                        ["one bar of rest, as the first engine wrote it"] if held == 1 else []))
                elif held > one.bar.count:
                    whole.discard(line.page)
                    unsaid.add(line.page)
                elif held > 1:
                    _close_after(measure, measures[index + held - 1])
                for rest in measures[index:index + held]:
                    if metre:
                        want[id(rest)] = metre
                continue
            if held > 1:
                whole.discard(line.page)
                unsaid.add(line.page)
                continue
            if not notes and not rests and not one.bar.metre and not measure.findall("note") \
                    and _one_bar_sign(one, classes):
                # The first engine wrote the bar and nothing in it: the sign
                # its detector saw and its reading set aside.
                source = _bar_before(part, measures, index)
                if source is not None:
                    repeat_signs._copy_bar(measure, source)
                    signed.add(id(measure))
                    doubts.append(_bar_fields(
                        line.page, part, measure, KIND,
                        f"a bar-repeat sign: the original draws it in {where} (bar {number} as the "
                        f"original counts) and the reading held the bar empty; written out as the bar "
                        "before it (@bars of the reading), and marked with the sign", SIGN_WRITTEN))
                    doubts[-1]["bars"] = [source]
                continue
            if metre is None or ticks is None:
                continue
            if empty and _silent(measure):
                if not _fills(measure, ticks) or len(measure.findall("note")) != 1:
                    _to_rest(measure, ticks)
                continue
            read = events(one, classes)
            groups = _groups(measure)
            hole = _with_hole(one, classes, metre) if read is None else None
            said = _heads_unread(one, measure, classes, metre, hole)
            if said:
                doubts.append(_bar_fields(line.page, part, measure, HEAD_UNREAD, *said))
                if hole:
                    read = hole, []
            if read is not None and groups is not None and _fits(read[0], groups[:-1]):
                alike.append((read[0], groups[:-1]))
            if _fills(measure, ticks):
                continue
            if _rest_too_many(measure, one, len(rests), classes, ticks):
                doubts.append(_bar_fields(
                    line.page, part, measure, KIND,
                    f"the original draws {metre[0]}/{metre[1]} here and the reading's bar was longer by "
                    f"a rest at its end; the original draws {len(rests)} rest(s) in it and the reading "
                    f"had {len(rests) + 1}.  The last is taken out and the bar fills the metre",
                    VALUED))
                continue
            if read is None or groups is None:
                continue
            columns, lost = read
            if not _holds(columns, step) or sum(e.length for e in columns) * step != ticks \
                    or not _fits(columns, groups[:-1]):
                continue
            was = rhythm._say(rhythm._as_written(measure, 1, step))
            _lay(measure, columns, groups[:-1], groups[-1][0], step)
            small = sum(1 for e in columns if e.grace)
            gap = any(e.hole for e in columns)
            doubts.append(_bar_fields(
                line.page, part, measure, KIND,
                f"the original draws {metre[0]}/{metre[1]} here and the reading's bar did not fill it; "
                "its heads and rests, at their printed values in the order they stand, do "
                "exactly, and each note of the reading is written so"
                + (", with a gap where a head is drawn that no reading holds" if gap else "")
                + (f" ({small} of them small heads: grace notes)" if small else "")
                + f".  The reading held {was}", VALUED))
    whole -= _still_short(part, given, of_bar)
    _small_heads(alike)
    repeats_again = _repeat_again(given, of_bar, renewed, classes)
    doubts.extend(_write_times(part, want, shown, in_force, old, spans))
    _mark_repeats(part, repeats, of_bar, doubts, divisions, want)
    _mark_signs(part, signed)
    marked, moved = _marks_to_bars(part, given, of_bar, old, page_of, spans, layers)
    doubts.extend(marked)
    now = part.findall("measure")
    added = {k for k, m in enumerate(now) if id(m) not in old}
    put_in: list[tuple[int, int, int]] = []
    if added:
        dropped_bars._renumber(now, added)
        for k in sorted(added):
            last = next((old[id(m)] for m in reversed(now[:k]) if id(m) in old), -1)
            before = last + 1
            page = page_of[id(now[k])]
            if put_in and put_in[-1][0] == before and put_in[-1][2] == page:
                put_in[-1] = (before, put_in[-1][1] + 1, page)
            else:
                put_in.append((before, 1, page))
    at = {id(m): k for k, m in enumerate(now)}
    for fields in doubts:
        measure = fields["measure"]
        fields["measure"], fields["number"] = at[id(measure)], measure.get("number")
        if "bars" in fields:
            fields["detail"] = fields["detail"].replace("@bars", _named(fields.pop("bars")))
        if "was" in fields:
            fields["detail"] = fields["detail"].replace("@was", _named([fields.pop("was")]))
        if "again" in fields:
            fields["suggestions"] = [fix.replace("@bars", _named(fields["again"]))
                                     for fix in fields["suggestions"]]
            fields.pop("again")
    timed = {page for page in whole
             if all(id(bar) in metres for line in lines if line.page == page for bar in line.bars)}
    for _count, mine in repeats:
        silent += [of_bar[id(p.bar)] for p in mine if id(p.bar) in of_bar]
    repeated = set()
    for count, mine in repeats:
        for placed in mine:
            k = at.get(id(of_bar.get(id(placed.bar))), -1)
            if k >= count and (_silent(now[k]) or _plays(now[k]) == _plays(now[k - count])):
                repeated.add(k)
    named = {span.page for span in spans if span.page in layers and span.page not in unsaid
             and any(line.page == span.page for line in lines)} - whole
    return Written(doubts, sorted(put_in + taken_out), whole, timed, {at[id(m)] for m in silent}, repeated,
                   named, {at[id(m)] for m in now if id(m) in signed}, moved,
                   {at[id(m)] for m in repeats_again})


def _slashes_in(one: Placed, boxes: Sequence[tuple[str, Sequence[float]]], picture) -> int:
    """How many rhythm slashes a printed bar holds and nothing else
    (`slashes.beats`), looked for after the clef, key, time and repeat at its
    head; 0 where it holds anything else, or there is no picture."""
    from . import noteheads, slashes

    if picture is None:
        return 0
    line, left, right = one.line, one.bar.x0, one.bar.x1
    on = sorted((box for cls, box in boxes
                 if cls.startswith((*slashes._OPENING, "barLine", "repeat"))
                 and line.top - line.space < (box[1] + box[3]) / 2 < line.bottom + line.space
                 and one.bar.x0 - line.space < (box[0] + box[2]) / 2 < one.bar.x1 + line.space),
                key=lambda box: box[0])
    for box in on:
        if box[0] <= left + 3 * line.space and box[2] < (one.bar.x0 + one.bar.x1) / 2 + line.space:
            left = max(left, box[2])
    for box in reversed(on):
        if box[2] >= right - 2 * line.space and box[0] > left + 3 * line.space:
            right = min(right, box[0])
    return len(slashes.beats(noteheads._picture(picture), left, right, line.top, line.bottom))


def _repeat_again(given: Sequence[tuple[ruled.Line, list[Placed] | None]],
                  of_bar: Mapping[int, ET.Element], fresh: Sequence[ET.Element],
                  classes: Mapping[ruled.Key, str]) -> list[ET.Element]:
    """The bars under one-bar signs that follow a bar of slashes put in
    (`fresh`), written out from it: they held the bar before it, which was the
    nearest the reading had.  Returns them."""
    changed, out, last = {id(m) for m in fresh}, [], None
    for _line, placed in given:
        if placed is None:
            last = None
            continue
        for one in placed:
            measure = of_bar.get(id(one.bar))
            if measure is None:
                last = None
                continue
            if last is not None and id(last) in changed and id(measure) not in changed \
                    and _one_bar_sign(one, classes) \
                    and measure.find("attributes/measure-style/multiple-rest") is None:
                repeat_signs._copy_bar(measure, last)
                changed.add(id(measure))
                out.append(measure)
            last = measure
    return out


def _still_short(part: ET.Element, given: Sequence[tuple[ruled.Line, list[Placed] | None]],
                 of_bar: Mapping[int, ET.Element]) -> set[int]:
    """The pages where the file, as it now stands, does not hold as many bars
    from one printed bar to the next as the drawing counts.

    Every printed bar having a bar of the file is not enough: a rest of three
    whose number the engine read as notes was one bar with everything of the
    page "there", and four parts of one piece were called settled 2 to 4 bars
    short (2027-01-01)."""
    now = part.findall("measure")
    at = {id(measure): k for k, measure in enumerate(now)}
    short = set()
    along = [(line, one, at.get(id(of_bar.get(id(one.bar))))) for line, placed in given for one in placed or ()]
    for (line, one, here), (_line, after, there) in zip(along, along[1:]):
        if None in (here, there) or one.bar.count is None \
                or one.line.first is None or after.line.first is None:
            continue
        # two lines with one between them that was not given say nothing here
        if after.line is not one.line and after.line.first != one.line.first + sum(
                bar.count or 0 for bar in one.line.bars):
            continue
        if there - here != one.bar.count:
            short.add(line.page)
    if along and along[-1][2] is not None and given[-1][1] is not None \
            and len(now) - along[-1][2] != (along[-1][1].bar.count or 1):
        short.add(along[-1][0].page)
    return short


def _line_head(measures: Sequence[ET.Element], one: Placed, fresh: ET.Element,
               placed: Sequence[Placed], layers: Mapping[int, vector.Layer]) -> None:
    """The first printed bar of a line, put in: it takes the line's break.
    On a line the file holds nothing of (`Placed.alone`) the bar it stands
    before opens the next line or page and keeps a break of its own; the
    first line of a page takes the page's break from it."""
    after = measures[one.before] if one.before < len(measures) else None
    if not one.alone:
        if after is not None:
            for at, node in enumerate(after.findall("print")):
                after.remove(node)
                fresh.insert(at, node)
            _marks_to_head(after, fresh, one.line, placed, layers.get(one.line.page))
        return
    if one.row == 0 and after is not None:
        for at, node in enumerate(after.findall("print")):
            after.remove(node)
            fresh.insert(at, node)
    if fresh.find("print") is None:
        fresh.insert(0, ET.Element("print", {"new-system": "yes"}))
    if after is not None and after.find("print") is None:
        after.insert(0, ET.Element("print", {"new-system": "yes"}))


def _cut_by_reconcile(measures: Sequence[ET.Element], index: int) -> ET.Element | None:
    """The bar `reconcile` cut off the rest at `index`, where it did: the
    measure after the rest's own measures, marked as one the reading has no
    bar for (`reconcile.CUT_OFF`)."""
    from .reconcile import CUT_OFF

    held = measures[index].findtext("attributes/measure-style/multiple-rest") or ""
    at = index + max(int(held) if held.strip().isdigit() else 1, 1)
    if at < len(measures) and (measures[at].get("id") or "").startswith(CUT_OFF):
        return measures[at]
    return None


def _plays(measure: ET.Element) -> list[tuple]:
    return [(note.find("chord") is not None, note.findtext("type"), len(note.findall("dot")),
             *[(n.text or "").strip() for tag in ("pitch", "unpitched")
               for node in note.findall(tag) for n in node])
            for note in measure.findall("note")]


def shifted(index: int, put_in: Sequence[tuple[int, int, int]]) -> int:
    """Where the measure that had this index stands now."""
    return index + sum(count for before, count, _page in put_in if before <= index)


def move(doubts: Sequence, put_in: Sequence[tuple[int, int, int]], was: Sequence[str],
         now: Sequence[str]) -> None:
    """Every doubt keeps its bar, and what it says of a bar by its number is
    said of that bar still.  `was` and `now` are the bars' numbers before and
    after."""
    from . import dropped_bars

    told = {}
    if len(set(was)) == len(was) and all(number.isdigit() for number in was):
        told = {number: now[shifted(k, put_in)] for k, number in enumerate(was)}
    dropped_bars.retell(doubts, told)
    for doubt in doubts:
        if doubt.measure is None or not 0 <= doubt.measure < len(was):
            continue
        index, doubt.measure = doubt.measure, shifted(doubt.measure, put_in)
        if doubt.number == was[index]:
            doubt.number = now[doubt.measure]


def settle(doubts: Sequence, written: Written) -> None:
    """Mark the doubts the drawing has answered: what was said of missing
    bars, unread counts and time signatures on a page that now holds every
    bar and every metre it draws, and of an empty bar the page draws empty."""
    from . import slashes

    for doubt in doubts:
        if doubt.resolved:
            continue
        if doubt.kind == drawn.MARKS and written.marked:
            named = MARKS_LOST.search(doubt.detail or "")
            if named and all((doubt.page, text) in written.marked
                             for text in (named.group(1) or named.group(2)).split()):
                doubt.resolved = MARK_PUT
            continue
        if doubt.page in written.whole and doubt.kind in (
                "bar-count", "rest-count-unread", "rest-count-differs", missing_bars.KIND):
            doubt.resolved = "the reading now holds every bar the original draws here"
        elif doubt.page in written.named and doubt.kind in ("bar-count", missing_bars.KIND):
            # A page's count of bars missing, said again bar by bar: every
            # line was given its bars, so each bar still missing has a doubt
            # of its own at its place (2026-12-09: on one finding piece the
            # drawing named 3 bars of a line and the page-wide doubts stayed).
            doubt.resolved = ("each bar the original draws here and the reading lacks is said at its "
                              "place by a doubt of its own")
        elif doubt.page in written.timed and doubt.kind == frame.PRINTED \
                and TIME_SAID.search(doubt.detail):
            doubt.resolved = "the reading's time signatures are the ones the original draws"
        elif doubt.measure in written.silent and doubt.kind == "repeat-sign-unread":
            doubt.resolved = "what the original draws in this bar is written"
        elif doubt.measure in written.signed and doubt.kind == "repeat-sign-unread":
            doubt.resolved = SIGN_WRITTEN
        elif doubt.measure in written.silent and doubt.kind == "two-bar-repeat" and any(
                fields["kind"] == REPEAT for fields in written.doubts):
            doubt.resolved = "the sign is marked over every bar it is drawn over"
        elif doubt.measure in written.renewed and doubt.kind in slashes._OF_NOTES:
            doubt.resolved = "the bar is under a sign that repeats the bar before, and that is slashes"
            doubt.suggestions = []
        elif doubt.measure in written.repeated and doubt.kind in (
                "engines-differ", "second-reading-differs") and any(
                fields["kind"] == REPEAT for fields in written.doubts):
            # One reading wrote the sign out and the other left the bar empty,
            # as it is printed: they do not differ about the music.
            doubt.resolved = "the bar is under a sign that repeats the bars before"


def _no_repeat(measure: ET.Element, placed: Placed, layer: vector.Layer,
               classes: Mapping[ruled.Key, str]) -> bool:
    """Take out a repeat the file opens at a bar where the page draws no thick
    upright between a space before the bar and its first note.
    (`drawn.clefs_read_as_repeats` does it where its reading of that bar saw
    the sign faintly; a bar taken from another reading of the page has no
    sighting there at all.)"""
    opening = [b for b in measure.findall("barline")
               if b.find("repeat") is not None and b.find("repeat").get("direction") == "forward"]
    if not opening:
        return False
    line = placed.line
    first = min((g.x for g in placed.bar.glyphs
                 if classes.get(g.key, "").startswith(("note", "rest"))), default=placed.bar.x1)
    if any(placed.bar.x0 - 2 * line.space <= x <= first and top < line.bottom and line.top < bottom
           for x, top, bottom in drawn._thick_uprights(layer, line.space)):
        return False
    for barline in opening:
        measure.remove(barline)
    return True


def _rest_only(placed: Placed, classes: Mapping[ruled.Key, str]) -> bool:
    """A printed bar that holds no note: a rest of several bars, or one whole
    bar's rest."""
    if _notes_drawn(placed.bar, classes):
        return False
    rests = [g for g in placed.bar.glyphs if classes.get(g.key, "").startswith(("rest", "mRest"))]
    if placed.bar.count > 1:
        return all(classes[g.key].startswith(("rest_whole", "mRest")) for g in rests)
    return len(rests) == 1 and classes[rests[0].key].startswith(("rest_whole", "mRest"))


def _one_bar_sign(placed: Placed, classes: Mapping[ruled.Key, str]) -> bool:
    """A printed bar that holds a sign to play the bar before again and
    nothing else that is played: a character the detector boxes as that sign
    (`mRpt`) standing on the staff wholly inside the bar, and no note, rest or
    sign over several bars.  (A sign over two bars stands across a barline.)"""
    bar, line = placed.bar, placed.line
    if bar.count != 1 or bar.line:
        return False
    if any(classes.get(g.key, "").startswith(("note", "rest", "mRest", "multiRpt")) for g in bar.glyphs):
        return False
    signs = sorted(g.x for g in bar.glyphs if classes.get(g.key, "").startswith("mRpt")
                   and bar.x0 < g.x and g.right < bar.x1 and abs(g.y - line.y) <= 2.5 * line.space)
    # One sign: several apart are beat repeats, which the detector boxes as the
    # same class (NOTES, "Bar-repeat signs") and which do not repeat the bar.
    return bool(signs) and signs[-1] - signs[0] <= 1.5 * line.space


def _bar_before(part: ET.Element, measures: Sequence[ET.Element], before: int) -> ET.Element | None:
    """The bar a sign put in before the file's measure `before` (an index
    into `measures`, the file as it was) repeats: the nearest bar before it,
    as the file now stands, that holds anything, where that is a bar of notes
    and no rest of several bars; None otherwise.  A sign after a bar of rest
    is not written out (`repeat_signs.fill` asks the same).  The bar before
    may be on the page before: a sign at the head of a page plays the last
    bar of the one before (one finding piece opens three lines of a page so;
    Copisteria, which reads a page at a time, looks no further than its page)."""
    now = part.findall("measure")
    at = now.index(measures[before]) if before < len(measures) else len(now)
    for k in range(at - 1, -1, -1):
        held = now[k]
        if not held.findall("note"):
            continue
        if _silent(held) or held.find("attributes/measure-style/multiple-rest") is not None:
            return None
        return held
    return None


def _mark_signs(part: ET.Element, signed: set[int]) -> None:
    """`<measure-repeat>` on the bars put in for a one-bar sign: a run opened
    on its first bar, unless it is already inside a run the file has, and
    closed on the bar after its last, as `repeat_signs.mark` writes them."""
    if not signed:
        return
    now = part.findall("measure")
    inside = False
    for k, measure in enumerate(now):
        kinds = [node.get("type") for node in measure.findall("attributes/measure-style/measure-repeat")]
        mine = id(measure) in signed
        if mine:
            # A run the file had closed here goes on through this bar.
            for attributes in measure.findall("attributes"):
                for style in attributes.findall("measure-style"):
                    for node in style.findall("measure-repeat"):
                        if node.get("type") == "stop":
                            style.remove(node)
                    if not len(style):
                        attributes.remove(style)
            if not inside:
                style = ET.SubElement(repeat_signs._style(measure), "measure-style")
                ET.SubElement(style, "measure-repeat", type="start").text = "1"
                inside = True
            if k + 1 < len(now) and id(now[k + 1]) not in signed:
                after = now[k + 1]
                held = [node.get("type") for node in after.findall("attributes/measure-style/measure-repeat")]
                if not held:
                    style = ET.SubElement(repeat_signs._style(after), "measure-style")
                    ET.SubElement(style, "measure-repeat", type="stop")
            continue
        if "stop" in kinds:
            inside = False
        if "start" in kinds:
            inside = True


def _sure_of(tree: ET.ElementTree, spans: Sequence, layers: Mapping[int, vector.Layer],
             boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]], over: Sequence[Placed],
             metres: Mapping[int, tuple[int, int]], drawing: dict) -> bool:
    """Whether the page's own drawing reads every one of these printed bars
    whole and each fills the metre the page has in force there in one way
    (`confirm.read_bar`, `confirm.lay`), with its tuplets and its grace notes.
    The first engine's values are not asked: the owner's second part ran a
    bar of drags inside triplets into the next bar, of rests in 6/4, and the
    first engine's values filled neither (triplets counted as plain eighths,
    a dotted quarter rest read with two dots).  `drawing` keeps what is read."""
    from . import confirm

    if "printed" not in drawing:
        try:
            drawing["printed"] = confirm.read(tree, spans, layers, boxes, every=True).get(0, [])
        except Exception:   # a page the drawing cannot be read on is sure of nothing
            drawing["printed"] = []
    for placed in over:
        line, bar, metre = placed.line, placed.bar, metres.get(id(placed.bar))
        near = 0.5 * line.space
        one = next((o for o in drawing["printed"] if o.number == line.page and o.line is not None
                    and o.bar is not None and abs(o.line.y - line.y) <= near
                    and abs(o.bar.x0 - bar.x0) <= near and abs(o.bar.x1 - bar.x1) <= near), None)
        if one is None or one.page is None or one.why or one.turns or one.count != 1 \
                or metre is None or one.metre != metre or not one.page.events:
            return False
        if confirm.lay(one.page.events, one.page.numbers, Fraction(metre[0] * 4, metre[1]),
                       one.page.space) is None:
            return False
    return True


def _cut(measure: ET.Element, over: Sequence[Placed], metres: Mapping[int, tuple[int, int]],
         divisions: int, classes: Mapping[ruled.Key, str], timed: bool = True
         ) -> list[tuple[list[ET.Element], bool]] | None:
    """Cut a measure that holds the notes of several printed bars into those
    bars: the measures of each printed bar in turn, the first of the first
    the measure itself, each with whether it was written as a rest drawn in
    a bar of its own (below).  None, and nothing changed, unless the file's notes
    are the heads drawn, one for one, and every printed bar's fill the metre
    drawn.  Without `timed` the last is not asked (`_sure_of` has asked the
    drawing instead): the notes go to their bars at the first engine's
    printed values with no tuplet, and each bar is written as drawn
    afterwards (`drawn_whole`).

    A printed bar that holds a rest and nothing else (`_rest_only`: a rest of
    several bars under its count, or one bar's whole rest) takes none of the
    file's notes and is written as that many bars of rest; whatever rests the
    file held for it go, as every rest of a bar cut here is written from the
    drawing.  The first engine runs such a rest into the bar of notes beside
    it as a rest of one bar's length, hidden or not, or drops it altogether
    (2026-12-09: four works of the finding side's drawn pieces, the owner's
    third part among them, where it was the one bar short)."""
    groups = _groups(measure)
    read = [events(placed, classes) for placed in over]

    def fills(placed: Placed, found) -> bool:
        metre = metres.get(id(placed.bar))
        return found is not None and not found[1] and metre is not None \
            and sum(e.length for e in found[0]) == Fraction(metre[0] * 4, metre[1])

    # A whole rest that fills its metre at its own value is laid as any rest.
    resting = [_rest_only(placed, classes) and not (placed.bar.count == 1 and fills(placed, found))
               for placed, found in zip(over, read)]
    if all(resting) or any(resting) and not timed:
        return None
    read = [None if rest else found for found, rest in zip(read, resting)]
    if groups is None or any(not rest and (found is None or found[1])
                             for rest, found in zip(resting, read)):
        return None
    columns = [[] if found is None else found[0] for found in read]
    if not all(_holds(c, divisions) for c, rest in zip(columns, resting) if not rest):
        return None
    if not _fits([event for c in columns for event in c], groups[:-1]):
        return None
    for placed, c, rest in zip(over, columns, resting):
        metre = metres.get(id(placed.bar))
        if metre is None:
            return None
        if rest and _ticks_of(metre, divisions) is None:
            return None
        if not rest and timed and sum(e.length for e in c) != Fraction(metre[0] * 4, metre[1]):
            return None
    notes, after = groups[:-1], groups[-1][0]
    if not timed:
        for _before, mine in notes:
            for note in mine:
                for node in note.findall("time-modification"):
                    note.remove(node)
                for held in note.findall("notations"):
                    for node in held.findall("tuplet"):
                        held.remove(node)
    closing = [c for c in measure if c.tag == "barline" and c.get("location") != "left"]
    for node in closing:
        measure.remove(node)
    held = sum(1 for n in measure.findall("note") if n.find("rest") is not None
               and n.find("notations/fermata") is not None) if not timed else 0
    # What stood after the last note goes with the last bar that has notes.
    last = max(k for k, rest in enumerate(resting) if not rest)
    out, at = [], 0
    for k, c in enumerate(columns):
        count = sum(1 for e in c if e.played)
        target = measure if k == 0 else ET.Element("measure")
        _lay(target, c, notes[at:at + count], after if k == last else [], divisions)
        mine = [target]
        if resting[k]:
            ticks = _ticks_of(metres[id(over[k].bar)], divisions)
            _to_rest(target, ticks)
            mine += [_rest_bar(ticks) for _ in range(over[k].bar.count - 1)]
            if over[k].bar.count > 1:
                _set_count(target, over[k].bar.count)
        else:
            held = _rest_fermatas(target, c, over[k], classes, held)
        at += count
        out.append((mine, resting[k]))
    out[-1][0][-1].extend(closing)
    return out


def _rests_aside(measure: ET.Element, over: Sequence[Placed], metres: Mapping[int, tuple[int, int]],
                 divisions: int, classes: Mapping[ruled.Key, str]
                 ) -> tuple[int, list[list[ET.Element]]] | None:
    """The rests cut off a bar of notes the first engine ran them into, where
    the notes cannot be told one for one (`_cut` refused): every printed bar
    but one is a rest and nothing else, so what the file's measure holds can
    only be of that one.  The measure stays the bar of notes, each at the beat
    it was read at, its time otherwise empty.  (Which of the printed bars it
    is, the measures of each); None, and nothing changed, where it is more.

    Refused, the whole rest was missing: six places in one piece of four
    parts, up to 12 bars each, and every bar after them numbered too low
    (2027-01-01)."""
    of_notes = [k for k, placed in enumerate(over) if not _rest_only(placed, classes)]
    ticks = [_ticks_of(metres[id(p.bar)], divisions) if id(p.bar) in metres else None for p in over]
    if len(of_notes) != 1 or len(over) < 2 or None in ticks \
            or not _notes_drawn(over[of_notes[0]].bar, classes):
        return None
    which, length = of_notes[0], ticks[of_notes[0]]
    at = last = 0
    sounding: list[tuple[int, int, list[ET.Element]]] = []     # from, to, what stood before it and its notes
    waiting: list[ET.Element] = []
    opening: list[ET.Element] = []
    for child in list(measure):
        ticks_here = int(float(child.findtext("duration") or 0))
        if child.tag in ("print", "attributes") or child.tag == "barline" and child.get("location") == "left":
            if sounding:
                return None
            opening.append(child)
        elif child.tag == "backup":
            at -= ticks_here
        elif child.tag == "forward":
            at += ticks_here
        elif child.tag == "note" and child.find("rest") is None:
            if child.find("chord") is not None and sounding:
                sounding[-1][2].append(child)
                continue
            last, at = at, at + ticks_here
            sounding.append((last, at, [*waiting, child]))
            waiting = []
        elif child.tag == "note":
            at += ticks_here
        elif child.tag != "barline":
            waiting.append(child)
    sounding.sort(key=lambda one: one[0])
    off = sounding[0][0] // length * length if sounding else 0       # notes after the rest, a bar on
    if any(a[1] > b[0] for a, b in zip(sounding, sounding[1:])) or sounding and sounding[-1][1] - off > length:
        return None
    closing = [c for c in measure if c.tag == "barline" and c.get("location") != "left"]
    for child in list(measure):
        measure.remove(child)

    def gap(ticks_empty: int) -> None:
        if ticks_empty > 0:
            ET.SubElement(ET.SubElement(measure, "forward"), "duration").text = str(ticks_empty)

    groups = []
    for k, placed in enumerate(over):
        if k == which:
            groups.append([measure])
            continue
        mine = [_rest_bar(ticks[k]) for _ in range(placed.bar.count)]
        if placed.bar.count > 1:
            _set_count(mine[0], placed.bar.count)
        groups.append(mine)
    for k, node in enumerate(opening):
        target = groups[0][0]
        if node.tag == "attributes" and target.find("attributes") is not None:
            held = target.find("attributes")
            for j, child in enumerate(node):
                held.insert(j, child)
        else:
            target.insert(k, node)
    here = off
    for begins, ends, nodes in sounding:
        gap(begins - here)
        measure.extend(nodes)
        here = ends
    gap(off + length - here)
    measure.extend(waiting)
    groups[-1][-1].extend(closing)
    return which, groups


def _rest_fermatas(measure: ET.Element, columns: Sequence[Event], placed: Placed,
                   classes: Mapping[ruled.Key, str], most: int) -> int:
    """The fermatas the file's rests carried, on the rests `_lay` wrote anew
    that a fermata is drawn over, at most as many as there were; returns how
    many are left.  The owner's second part lost the one over bar 599's rests
    when the bar it was run into was cut."""
    space = placed.line.space
    marks = [g for g in placed.bar.glyphs if classes.get(g.key) == "fermata"]
    rests = iter(n for n in measure.findall("note") if n.find("rest") is not None)
    for event in columns:
        if not event.rest:
            continue
        rest = next(rests, None)
        if rest is None or not most or not event.glyphs:
            continue
        x = (event.glyphs[0].x + event.glyphs[0].right) / 2
        if any(abs((g.x + g.right) / 2 - x) <= 1.2 * space for g in marks):
            notations = rest.find("notations")
            notations = notations if notations is not None else ET.SubElement(rest, "notations")
            ET.SubElement(notations, "fermata", {"type": "upright"})
            most -= 1
    return most


def _write_times(part: ET.Element, want: Mapping[int, tuple[int, int]], shown: set[int],
                 was: Sequence[tuple[int, int] | None], old: Mapping[int, int],
                 spans: Sequence) -> list[dict]:
    """State the page's metre at every bar it is known for, and the file's own
    at every other, with a `<time>` only where it changes: printed where the
    page prints it, hidden elsewhere.  One doubt for each stretch of changes
    on a page."""
    held: tuple[int, int] | None = None
    changed: dict[int, list[tuple[ET.Element, str]]] = {}
    again: dict[int, list[tuple[ET.Element, str]]] = {}
    before: tuple[int, int] | None = None                  # what the file had in force

    def page_of(index: int | None) -> int | None:
        return next((s.page for s in spans if index is not None
                     and s.first_measure <= index < s.first_measure + s.measures), None)

    for measure in part.findall("measure"):
        index = old.get(id(measure))
        if index is not None:
            before = was[index]
        metre = want.get(id(measure)) or before
        node, stated = frame._stated(measure)
        printed = id(measure) in shown
        differs = id(measure) in want and metre != before
        if metre is None or stated is None and node is not None:
            held = stated or held
            continue
        if metre == held and node is not None and not printed and id(measure) in want \
                and node.get("print-object") != "no" and index != 0:
            _take_time_out(measure)
        elif metre == stated and (not printed or node.get("print-object") != "no"):
            pass
        elif metre != held or stated is not None and stated != metre or printed and node is None:
            if metre == held and not differs:
                again.setdefault(page_of(index), []).append((measure, f"{metre[0]}/{metre[1]}"))
            frame._write_time(measure, metre, printed or stated is not None)
            node = measure.find("attributes/time")
            if printed:
                node.attrib.pop("print-object", None)
        elif printed and node is not None:
            node.attrib.pop("print-object", None)
        held = metre
        if differs:
            changed.setdefault(page_of(index), []).append((measure, f"{metre[0]}/{metre[1]}"))
    changed.pop(None, None)
    again.pop(None, None)
    out = []
    for page, found in again.items():
        out.append(_bar_fields(
            page, part, found[0][0], KIND,
            f"the original draws the time signature already in force again at {len(found)} bar(s), "
            "this the first (" + ", ".join(text for _m, text in found)
            + "), and the reading had none there; written.  No bar's length changes", TIMED))
    for page, found in changed.items():
        said = [(m, text) for m, text in found if id(m) in shown] or found[:1]
        out.append(_bar_fields(
            page, part, said[0][0], KIND,
            f"{len(found)} bar(s) of this page were in another metre than the original draws; the "
            "time signatures are set to the ones drawn in the original: "
            + ", ".join(text for _m, text in said), TIMED))
    return out


def _take_time_out(measure: ET.Element) -> None:
    attributes = measure.find("attributes")
    for node in attributes.findall("time"):
        attributes.remove(node)
    if not len(attributes):
        measure.remove(attributes)


def _mark_repeats(part: ET.Element, repeats: Sequence[tuple[int, list[Placed]]],
                  of_bar: Mapping[int, ET.Element], doubts: list[dict],
                  divisions: Sequence[int], want: Mapping[int, tuple[int, int]]) -> None:
    """`<measure-repeat>` over the bars of each sign that repeats N bars."""
    now = part.findall("measure")
    at = {id(m): k for k, m in enumerate(now)}
    for count, mine in repeats:
        bars = [of_bar.get(id(placed.bar)) for placed in mine]
        if any(bar is None for bar in bars):
            continue
        first = at[id(bars[0])]
        if [at[id(bar)] for bar in bars] != list(range(first, first + count)) or first < count:
            continue
        if any(node.get("type") == "start" and (node.text or "").strip() == str(count)
               for node in bars[0].iter("measure-repeat")):
            continue                                       # marked, and said, by its ink (`sign_bars`)
        repeated = now[first - count:first]
        # One of them may hold the first engine's copy of the bar it repeats.
        # It stays: it is what that bar sounds, and a proofreader passed it.
        held = [k for k, bar in enumerate(bars) if not _silent(bar)]

        def style(measure: ET.Element, kind: str, text: str | None) -> None:
            attributes = measure.find("attributes")
            if attributes is None:
                attributes = ET.Element("attributes")
                measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, attributes)
            node = ET.SubElement(ET.SubElement(attributes, "measure-style"),
                                 "measure-repeat", {"type": kind})
            if text:
                node.set("slashes", text)
                node.text = text

        style(bars[0], "start", str(count))
        if first + count < len(now):
            style(now[first + count], "stop", None)
        fields = _bar_fields(
            mine[0].page, part, bars[0], REPEAT,
            f"the original draws a sign with {count} over it here, across @bars: the {count} bars "
            f"before are played again.  The {count} bars are in the reading, marked with the sign"
            + (f"; {len(bars) - len(held)} of them hold nothing and the other what the first "
               "engine wrote there" if held else " and hold nothing")
            + ".  They are not written out",
            resolved="the sign is marked as the original prints it",
            suggestions=["write @bars out again in them"])
        fields["bars"], fields["again"] = bars, repeated
        doubts.append(fields)
