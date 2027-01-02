"""The numbers printed at the heads of the lines, held against the reading as it ends.

The bar numbers are used early (`reconcile`): a line that came back with fewer
bars than the page counts is said then.  Afterwards bars are put in, counts
are written and lines are broken anew, and nothing looked again.  So a doubt
said "14 bars too low" where the 14 had been put back, and four parts of one
piece were called settled while 2 to 4 of their bars were missing
(2027-01-01, found by the musician, not by any figure here).

This runs last.  From one numbered line to the next the page counts a number
of bars and the reading holds a number of bars, and there are two cases:

- they are the same: what was said of bars missing there is answered;
- they are not: one open doubt at the first bar of that stretch says how many
  bars are missing or too many, and the older ones there point to it.

Only differences are used, so a movement that begins again at 1 costs the one
step across it.  A number that disagrees with both its neighbours while they
agree with each other is a number misread, and is left out (`trusted`).
Nothing in the music is changed.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from typing import Mapping, Sequence

from . import begins_again

KIND = "bar-count"
AGREES = "the numbers the original prints at its lines are the reading's own here: no bar is missing"
SAID = "said by the doubt at the first bar of these lines"
_SYSTEM = re.compile(r"^page (\d+) system (\d+): ")
LACKING = "missing-bars"
_LINE = re.compile(r"\bin line (\d+) of page (\d+)")     # a bar lacking on one line, as `drawn_bars` says it
UNREAD = "rest-count-unread"
LENGTH = "rest-count-differs"
# A thick line the first engine has no sign for, as `rest_counts` says it.
_THICK = re.compile(r"^line (\d+) of this page shows a multi-bar rest")
MOST = 400           # a step of more bars than this between two lines is no count


@dataclass(frozen=True)
class Head:
    """A line of the original with its number, and its first bar in the file."""

    page: int
    row: int         # of the page, from 0
    at: int          # index of the bar
    number: int
    opens: bool = True       # the line's first bar; else a mark inside the line


@dataclass(frozen=True)
class Stretch:
    """From one numbered line up to the next."""

    first: Head
    last: Head
    end: bool = False            # `last` is the end of the part, no line

    @property
    def want(self) -> int:
        return self.last.number - self.first.number

    @property
    def held(self) -> int:
        return self.last.at - self.first.at

    @property
    def short(self) -> int:
        return self.want - self.held


def heads(part: ET.Element, spans: Sequence, numbers: Mapping[tuple[int, int], int],
          rows: Mapping[int, int]) -> list[Head]:
    """The numbered lines, in order.  `numbers` is (page, its line) -> number,
    `rows` how many lines each page was seen to have: a page the file gives
    another number of lines has none that can be told apart.

    Where the line's first bar carries a mark in a frame that is the bar's own
    number, that is its number, whatever was read at the line's head: of one
    part's five lines two were read as 1 and 31 under the frames of 11 and 34,
    and a part with every bar in its place was said to lack 18 (2027-01-01)."""
    lines = begins_again.lines_of(part, spans)
    held: dict[int, int] = {}
    for page, _row in lines:
        held[page] = held.get(page, 0) + 1
    measures = part.findall("measure")
    marks = ["".join("".join(mark.itertext()) for mark in m.iter("rehearsal")).strip() for m in measures]
    first = part.find("measure")
    pickup = first is not None and first.get("number") == "0"
    out = []
    for (page, row), at in sorted(lines.items(), key=lambda item: item[1]):
        number = numbers.get((page, row))
        if number is not None and marks[at].isdigit() and marks[at] == measures[at].get("number"):
            number = int(marks[at])
        if number is not None and rows.get(page) == held[page]:
            out.append(Head(page, row, at, 0 if pickup and at == 0 and number == 1 else number))
    return out


def framed(part: ET.Element, spans: Sequence) -> list[Head]:
    """The bars whose mark in a frame is the bar's own number, as `Head`s: many
    parts number their rehearsal marks so, and such a mark says where the
    reading stands as surely as a number at a line's head.  A mark that is not
    its bar's number may be no number of a bar, and says nothing."""
    lines = sorted((at, page, row) for (page, row), at in begins_again.lines_of(part, spans).items())
    out = []
    for at, measure in enumerate(part.findall("measure")):
        marks = ["".join(mark.itertext()).strip() for mark in measure.iter("rehearsal")]
        on = [line for line in lines if line[0] <= at]
        if on and len(marks) == 1 and marks[0].isdigit() and marks[0] == measure.get("number"):
            out.append(Head(on[-1][1], on[-1][2], at, int(marks[0]), on[-1][0] == at))
    return out


def printed(measures: Sequence[ET.Element]) -> list[int]:
    """How many bars the original prints before each bar of the file, a rest of
    several bars being one."""
    out, left = [0], 0
    for measure in measures:
        out.append(out[-1] + (left <= 0))
        text = measure.findtext("attributes/measure-style/multiple-rest") or ""
        left = int(text) - 1 if left <= 0 and text.strip().isdigit() else left - 1
    return out


#: What a step between two numbers is worth: one the reading agrees with, and
#: one it does not and that is possible.  Two that are possible and do not
#: agree are worth less than one over both that does.  Bars too many are much
#: rarer than bars missing: a number that makes a line too long and the next
#: too short is misread, unless it is only a bar or two (`FEW`).  The part's first number is the surest there is.
AGREED, POSSIBLE, TOO_MANY, OPENING = 2.5, 1.0, -0.3, 1.0
FEW = 2


def _step(a: Head, b: Head, bars: Sequence[int] | None) -> float | None:
    """What the step from one numbered line to another is worth, None where the
    numbers cannot both be right: a line cannot count far fewer bars than are
    printed on it.  One or two too few is no such thing -- a reading may have
    a bar too many -- and a smaller number is a movement that begins again."""
    want = b.number - a.number
    if want == b.at - a.at:
        return AGREED
    if want < 0:
        return 0.0
    there = bars[b.at] - bars[a.at] if bars is not None else 0
    if want == 0 or want > MOST or want < 0.75 * there - 1:
        return None
    over = b.at - a.at - want
    return POSSIBLE if over < 0 else 0.0 if over <= FEW else TOO_MANY


def trusted(found: Sequence[Head], bars: Sequence[int] | None = None) -> list[Head]:
    """The numbered lines without the numbers that the others deny: of all
    ways to go from number to number, the one whose steps are worth most.
    `bars` is `printed` of the file.

    24 was read as 2 and 11 as 1 on lines of ten and six bars, and the reading,
    right there, was said to hold seven bars too many and 17 too few
    (2027-01-02: five such pairs of questions on 56 scans)."""
    order = sorted(found, key=lambda head: head.at)
    best: list[tuple[float, int | None]] = []
    for k, head in enumerate(order):
        ways = [(best[j][0] + worth, j) for j in range(k)
                if order[j].at < head.at for worth in [_step(order[j], head, bars)] if worth is not None]
        best.append(max([(0.0 if k else OPENING, None), *ways], key=lambda way: (way[0], way[1] is not None, way[1] or 0)))
    if not best:
        return []
    k = max(range(len(best)), key=lambda k: (best[k][0], k))
    out = []
    while k is not None:
        out.append(order[k])
        k = best[k][1]
    return out[::-1]


def stretches(found: Sequence[Head], bars: int, end: int | None = None,
              measures: Sequence[ET.Element] | None = None) -> list[Stretch]:
    """`end` is the number of the part's last bar, where the original says."""
    line = trusted(found, printed(measures) if measures is not None else None)
    out = [Stretch(a, b) for a, b in zip(line, line[1:])
           if b.at > a.at and 0 < b.number - a.number <= MOST]
    if end is not None and line and end >= line[-1].number:
        last = line[-1]
        out.append(Stretch(last, Head(last.page, last.row, bars, end + 1), True))
    return out


def _all(part: ET.Element, spans: Sequence, numbers: Mapping[tuple[int, int], int],
         rows: Mapping[int, int], end: int | None) -> list[Stretch]:
    """The stretches from the numbers at the lines and the marks that are numbers."""
    at_lines = heads(part, spans, numbers, rows)
    here = {head.at for head in at_lines}
    marks = [head for head in framed(part, spans) if head.at not in here]
    measures = part.findall("measure")
    return stretches([*at_lines, *marks], len(measures), end, measures)


def _named(stretch: Stretch) -> str:
    a, b = stretch.first, stretch.last
    lines = f"line {a.row + 1} of page {a.page}"
    if stretch.end:
        return f"from {lines} to the end"
    if (b.page, b.row) not in ((a.page, a.row), (a.page, a.row + 1)):
        lines += f" to line {b.row + 1} of page {b.page}"
    return f"in {lines}"


def _within(stretch: Stretch, page: int, row: int) -> bool:
    a, b = stretch.first, stretch.last
    return (a.page, a.row) <= (page, row) and (stretch.end or (page, row) < (b.page, b.row))


def _joined(right: Sequence[Stretch]) -> list[Stretch]:
    """The stretches that agree, one after another as one, from a line's start:
    what is said of a line is answered only where all of it agrees."""
    out: list[Stretch] = []
    for one in right:
        if out and out[-1].last == one.first:
            out[-1] = Stretch(out[-1].first, one.last, one.end)
        else:
            out.append(one)
    return [one if one.first.opens else Stretch(replace(one.first, row=one.first.row + 1), one.last, one.end)
            for one in out]


def _rests(measures: Sequence[ET.Element], stretch: Stretch) -> bool:
    """Whether the bars of a stretch hold a rest of several bars."""
    return any(measure.find("attributes/measure-style/multiple-rest") is not None
               for measure in measures[stretch.first.at:stretch.last.at])


def _whole_page(found: Sequence[Stretch], part_lines: Mapping[tuple[int, int], int], page: int) -> bool:
    """Whether every line of a page lies in a stretch of `found`."""
    rows = [row for p, row in part_lines if p == page]
    return bool(rows) and all(any(_within(s, page, row) for s in found) for row in rows)


def too_long(tree: ET.ElementTree, spans: Sequence, numbers: Mapping[tuple[int, int], int],
             rows: Mapping[int, int], end: int | None = None) -> list[tuple[int, int, int]]:
    """(first bar, the bar after the last, how many too many) of each stretch
    that holds more bars than the original counts."""
    part = tree.getroot().find("part")
    if part is None or not numbers:
        return []
    found = _all(part, spans, numbers, rows, end)
    return [(s.first.at, s.last.at, -s.short) for s in found if s.short < 0]


def held(tree: ET.ElementTree, spans: Sequence, numbers: Mapping[tuple[int, int], int],
         rows: Mapping[int, int], doubts: list, end: int | None = None) -> list[dict]:
    """Answer the older doubts about bars that the numbers settle, in place,
    and the fields of a new one for each stretch they do not."""
    parts = tree.getroot().findall("part")
    if not parts or not numbers:
        return []
    measures = parts[0].findall("measure")
    lines = begins_again.lines_of(parts[0], spans)
    found = _all(parts[0], spans, numbers, rows, end)
    right, wrong = _joined([s for s in found if not s.short]), [s for s in found if s.short]
    for doubt in doubts:
        system = _SYSTEM.match(doubt.detail or "") if doubt.kind == KIND else None
        if system is not None:
            where = int(system[1]), int(system[2]) - 1
            if any(_within(s, *where) for s in right):
                answer = AGREES
            elif any(_within(s, *where) for s in wrong) and "nothing was put in" in doubt.detail:
                answer = SAID
            else:
                continue
            if answer == SAID or not doubt.resolved:
                doubt.resolved, doubt.suggestions = answer, []
        elif doubt.kind == LACKING and doubt.page:
            one = _LINE.search(doubt.detail or "")
            if one is not None:
                if not doubt.resolved and any(_within(s, int(one[2]), int(one[1]) - 1) for s in right):
                    doubt.resolved, doubt.suggestions = AGREES, []
            elif not doubt.resolved and _whole_page(right, lines, doubt.page):
                doubt.resolved, doubt.suggestions = AGREES, []
            elif doubt.resolved and any(s.short > 0 and s.first.page <= doubt.page <= s.last.page for s in wrong):
                doubt.resolved = SAID
        elif doubt.kind == UNREAD and doubt.page and not doubt.resolved and doubt.measure is None:
            # A rest with no sign of its own, whose bars were written in by
            # another way since (2027-01-01: two such doubts on a line that
            # held its rest and all its bars).
            thick = _THICK.match(doubt.detail or "")
            if thick is not None and any(_within(s, doubt.page, int(thick[1]) - 1) and _rests(measures, s)
                                         for s in right):
                doubt.resolved, doubt.suggestions = AGREES, []
        elif doubt.kind == LENGTH and doubt.cause and not doubt.resolved and doubt.measure is not None \
                and any(s.first.at <= doubt.measure < s.last.at for s in right):
            doubt.resolved, doubt.suggestions, doubt.cause = AGREES, [], None
    out = []
    for stretch in wrong:
        # The one rest of the stretch whose count was not read may be all that
        # is short: what it would then count is offered, and not written.
        unread = [d for d in doubts if d.kind == UNREAD and not d.resolved and d.measure is not None
                  and stretch.first.at <= d.measure < stretch.last.at]
        if stretch.short > 0 and len(unread) == 1 and "one bar of rest" in (unread[0].detail or ""):
            count = stretch.short + 1
            unread[0].suggestions = [f"a rest of {count} bars"]
            unread[0].detail += f"; the numbers printed at the lines leave room for a rest of {count} bars here"
        many = abs(stretch.short)
        bar = f"{many} bar{'' if many == 1 else 's'}"
        first = stretch.first
        what = ("the part's last bar is" if stretch.end else "the next number is")
        last = stretch.last.number - (1 if stretch.end else 0)
        out.append({
            "kind": KIND, "page": first.page, "part": parts[0].get("id"), "measure": first.at,
            "number": measures[first.at].get("number"), "resolved": "",
            "detail": f"{_named(stretch)} the original counts {stretch.want} bar(s) (it numbers the first "
                      f"{first.number}, and {what} {last}) and the reading holds {stretch.held}: {bar} "
                      + ("missing" if stretch.short > 0 else "too many")
                      + f", so the bars after are numbered {many} too {'low' if stretch.short > 0 else 'high'}",
            "suggestions": [f"find the {bar} on the original and put "
                            f"{'it' if many == 1 else 'them'} in" if stretch.short > 0 else
                            f"find the {bar} the original does not have and take "
                            f"{'it' if many == 1 else 'them'} out"]})
    return out


#: The most spaces a staff goes on past its last barline where no bar is left open.
UNCLOSED = 2.0


def from_drawing(lines: Sequence, staves: int = 1) -> tuple[dict[tuple[int, int], int], dict[int, int], int | None]:
    """(the numbers, the lines of each page, the last bar's number) of a drawn
    original's lines (`ruled.lines_of`), its first staff's."""
    numbers, rows = {}, {}
    last = None
    for line in lines:
        k = rows.get(line.page, 0)
        rows[line.page] = k + 1
        if k % staves:
            continue
        number = line.number if line.number is not None else line.first
        if number is not None:
            numbers[(line.page, k // staves)] = number
        # A last bar with no barline after it is not among the line's bars, and
        # the staff goes on past them (2027-01-01: three parts of one book said
        # to hold a bar too many, "to the end").
        whole = line.checked and line.x1 - line.bars[-1].x1 <= UNCLOSED * line.space
        last = line.first + sum(bar.count for bar in line.bars) - 1 if whole else None
    return numbers, {page: count // staves for page, count in rows.items() if not count % staves}, last
