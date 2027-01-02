"""Bars of repeat signs on a scan that the reading has no bar for, and the
bars under a sign that repeats several.

Copisteria closes a bar with every barline up to the next thing it reads.
Where the bars that follow hold a repeat sign its detector saw too faintly,
they have nothing in them for it: their barlines are all put to the bar
before, and the bars are not in the file at all.  On the 153 allowed server
pieces 285 such bars hold a perfectly clear one-bar sign, on 38 pieces, and
every bar number after them is too low (`NOTES.md`, "Bars of repeat signs the
reading ran together").

The reading itself shows each such bar -- it kept the barline either side --
and the sign's own shape says what is in it (`repeat_shape`), so the bar is a
reading of the page and is put in, written out as the bar before it, as
Copisteria writes out a sign it keeps.  A bar between two kept barlines that
holds anything else, or nothing, is not put in: it stays with the
`missing-bars` doubt, and so does every bar after it in that run, since a
sign says "the bar before again" and that bar is not known.

The sign over two bars or more stands on a barline, half its bars either
side (`repeat_shape.across`); its bars are written out as those before them,
whether they are in the reading with nothing in them or not in it.

`slots` and `signs` read; `put_in` changes the tree and the doubts it is
given.  A bar put in carries an id that says no reading has it
(`witness.PUT_IN`).
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, replace
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import dropped_bars, missing_bars, repeat_ink, repeat_shape, repeat_signs, witness

KIND = "written-as-printed"
PUT = "a bar-repeat sign the reading had no bar for: put in, the bar before it again"
# Two barlines nearer than this many staff spaces are one double barline.
DOUBLE = 1.5
# The detector's confidence from which a box across a barline is its word for a
# sign of several bars: the barline through the strokes says the rest.  By hand
# they came at 0.47 and 0.51 (2027-01-02).
BOXED = 0.3
# So many sure signs on a page let one pass that has lost a dot to a staff line.
SURE = 3
# The bar of a sign is at most this many staff spaces long.
LONGEST = 20
# The barlines that end a repeat, by the detector's names for them.
ENDS = ("barLine_repeat_end", "barLine_repeat_both")
MUSIC = ("note", "rest", "mRest", "multiRest", "mRpt", "multiRpt")
PLACE = re.compile(r"put back the (\d+) bars? the original prints after bar (\w+):")
SHORT_LINE = re.compile(r"^page (\d+) system (\d+): (\d+) bar\(s\) the original has and the recognition does not")


@dataclass
class Slot:
    """One bar the page prints, between two barlines the reading kept."""
    page: int
    index: int              # the measure that holds it, or that it was run into
    after: int              # 0: that measure's own bar; 1, 2...: run into it, in order;
    #                         -1, -2...: before it, at the head of its line
    left: float
    right: tuple[float, float]
    top: float
    bottom: float
    things: tuple[str, ...]  # the families of what the reading kept in it
    opens: bool             # the first of its line
    ends: bool = False      # the barline after it ends a repeat


def _box(token: dict) -> list[float]:
    return token["box"]


def slots(reading: dict, bars: Mapping[tuple[int, int], list[dict]], page: int) -> list[Slot]:
    """The page's bars in order, on a part of one staff.  A measure whose
    barlines or contents cannot be told apart gives none, and neither does
    one with music between more than one pair of its barlines (bars of notes
    run together are not this module's).  A repeat sign is no music of its
    own here: one read among several run together hid them all (2027-01-01:
    five bars of six after a letter, the fourth one's sign read)."""
    clefs = [_box(t) for t in repeat_ink._tokens(reading)
             if "box" in t and witness._detected(t).startswith("clef")]
    kept = [_box(t) for t in repeat_ink._kept_barlines(reading)]
    out: list[Slot] = []
    before: list[tuple[float, float, float]] = []       # where each bar so far ends, and its line
    for (row, index), tokens in sorted(bars.items(), key=lambda kv: kv[0][1]):
        lines = sorted(_box(t) for t in repeat_ink._closing(tokens)
                       if witness._real(t) >= witness.REAL)
        if row or not lines or max(b[1] for b in lines) >= min(b[3] for b in lines):
            continue
        top, bottom = (float(np.median([b[k] for b in lines])) for k in (1, 3))
        space = (bottom - top) / 4
        ending = [_box(t) for t in tokens if "box" in t and witness._real(t) >= witness.REAL
                  and witness._detected(t) in ENDS]
        closes: list[list[float]] = []
        for box in lines:
            if closes and box[0] - closes[-1][1] < DOUBLE * space:
                closes[-1][1] = max(box[2], closes[-1][1])
            else:
                closes.append([box[0], box[2]])
        # The start of a repeat right behind the barline that ended the bar
        # before closes nothing (an end and a start side by side, 2027-01-02).
        if len(closes) > 1 and any(
                abs(closes[0][0] - x) < DOUBLE * space and min(bottom, low) - max(top, high) > 0.7 * (bottom - top)
                for x, high, low in before[-1:]):
            del closes[0]
        follows = any(x <= closes[0][1] and min(bottom, low) - max(top, high) > 0.7 * (bottom - top)
                      for x, high, low in before)
        before.append((closes[-1][1], top, bottom))
        level = [b for b in (*clefs, *kept) if not (b[3] < top or b[1] > bottom)]
        things = [(repeat_ink._family(t), (_box(t)[0] + _box(t)[2]) / 2) for t in tokens
                  if "box" in t and witness._real(t) >= witness.REAL
                  and repeat_ink._family(t) in MUSIC]
        held = [[name for name, x in things
                 if (k == 0 or x > closes[k - 1][0]) and (k == len(closes) - 1 or x <= closes[k][0])]
                for k in range(len(closes))]
        full = [k for k, names in enumerate(held) if set(names) - {"mRpt"}] \
            or [k for k, names in enumerate(held) if names]
        own = full[0] if full else 0
        if len(full) > 1 and set(held[full[1]]) - {"mRpt"}:
            continue
        opened = [b[2] for b in level if b[2] < closes[own][0] - space]
        left = closes[own - 1][1] if own else max(opened, default=None)
        if left is None:
            continue
        opens = not any(b[2] < closes[own][0] - space for b in level if b not in clefs)
        # A bar before its own, at the head of the line: after the clef.  Where
        # a bar of this line went before, the first barline is the start of a
        # repeat, and no bar stands before it (2027-01-01).
        heads = [b[2] for b in clefs if b in level and b[2] < closes[0][0] - space]
        begin = 0 if own and heads and not follows else own
        if begin < own:
            left = max(heads)
            opens = not any(b[2] < closes[0][0] - space for b in level if b not in clefs)
        # A sign over two bars in a measure with a barline through the sign:
        # the first of its bars is before that line (2027-01-02).
        elif own and not set(held[own]) - {"multiRpt"} and any(
                witness._detected(t) == "multiRpt" and "box" in t and witness._confidence(t) >= BOXED
                and _box(t)[0] < closes[own - 1][0] and closes[own - 1][1] < _box(t)[2] for t in tokens):
            opened = [b[2] for b in level if b[2] < closes[own - 1][0] - space]
            if opened:
                begin, left = own - 1, max(opened)
                opens = not any(b[2] < closes[begin][0] - space for b in level if b not in clefs)
        # A sign alone before the bar's own music, whatever the line began with.
        elif own and follows and held[own - 1] == ["mRpt"] and not any(held[:own - 1]):
            opened = [b[2] for b in level if b[2] < closes[own - 1][0] - space]
            if opened:
                begin, left, opens = own - 1, max(opened), False
        for k in range(begin, len(closes)):
            out.append(Slot(page, index, k - own, left, (closes[k][0], closes[k][1]), top, bottom,
                            tuple(held[k]), opens and k == begin,
                            any(closes[k][0] <= (b[0] + b[2]) / 2 <= closes[k][1] for b in ending)))
            left = closes[k][1]
    return out


def _same_line(a: Slot, b: Slot) -> bool:
    return a.page == b.page and b.left >= a.left \
        and min(a.bottom, b.bottom) - max(a.top, b.top) > 0.7 * (a.bottom - a.top)


def _boxed(reading: dict, line: tuple[float, float], top: float, bottom: float) -> bool:
    """The detector called something across this barline a sign of several bars."""
    return any(witness._detected(t) == "multiRpt" and "box" in t
               and witness._confidence(t) >= BOXED
               and t["box"][0] < line[0] and line[1] < t["box"][2]
               and not (t["box"][3] < top or t["box"][1] > bottom)
               for t in repeat_ink._tokens(reading))


def _bare(slot: Slot) -> bool:
    return not set(slot.things) & {"note", "rest", "mRest", "multiRest"}


def one_bar_signs(reading: dict, gray: np.ndarray, bars: Mapping[tuple[int, int], list[dict]]
                  ) -> tuple[dict, dict[tuple[int, int], list[dict]]]:
    """The reading and its bars with each one-bar sign the detector called a
    two-bar sign (`repeat_ink.one_bar`) under its own name, and without the
    barline it saw in the sign's stroke."""
    from . import rest_counts

    wrong = []
    for token in repeat_ink._tokens(reading):
        if witness._detected(token) != "multiRpt" or "box" not in token or witness._real(token) < witness.REAL:
            continue
        where = rest_counts.staff_of(reading, token["box"])
        if where is not None and repeat_ink.one_bar(gray, token["box"], where[0], where[0] + 4 * where[1]):
            wrong.append(token)
    if not wrong:
        return reading, dict(bars)

    def named(token: dict) -> dict | None:
        if any(token is one for one in wrong):
            return {**token, "cls": {**(token.get("cls") or {}), "v": "mRpt", "det": "mRpt"}}
        if "box" in token and witness._detected(token).startswith("barLine"):
            x, y = (_box(token)[0] + _box(token)[2]) / 2, (_box(token)[1] + _box(token)[3]) / 2
            if any(_box(one)[0] < x < _box(one)[2] and _box(one)[1] <= y <= _box(one)[3] for one in wrong):
                return None
        return token

    kept = {id(token): named(token) for token in repeat_ink._tokens(reading)}
    return ({**reading, "tokens": {k: kept.get(id(t), t) for k, t in (reading.get("tokens") or {}).items()
                                   if kept.get(id(t), t) is not None}},
            {at: [now for t in tokens for now in [kept[id(t)] if id(t) in kept else named(t)] if now is not None]
             for at, tokens in bars.items()})


def with_line_ends(gray: np.ndarray, found: Sequence[Slot]) -> list[Slot]:
    """`found` with the bar behind the last barline of each line, where the
    staff goes on to a line that ends it and holds the one-bar sign: the engine
    saw neither the sign nor the barline at the page's edge (2027-01-02)."""
    out: list[Slot] = []
    for k, slot in enumerate(found):
        out.append(slot)
        if k + 1 < len(found) and _same_line(slot, found[k + 1]) and found[k + 1].left > slot.left:
            continue
        space = (slot.bottom - slot.top) / 4
        begin = int(slot.right[1] + 2 * space)
        staff = gray[int(slot.top):int(slot.bottom) + 1, begin:int(slot.right[1] + LONGEST * space)] < repeat_shape.DARK
        if space < 4 or not staff.size:
            continue
        ends = np.nonzero(staff.mean(axis=0) >= 0.9)[0]
        if not len(ends):
            continue
        x = begin + int(ends[0])
        last = x + int(round(0.3 * space))
        behind = gray[int(slot.top):int(slot.bottom) + 1, last + int(round(0.5 * space)):last + int(round(2 * space))]
        if behind.size and (behind < repeat_shape.DARK).mean() > 0.02:      # the staff goes on: no end of a line
            continue
        if repeat_shape.find(gray, slot.right[1], x, slot.top, slot.bottom):
            out.append(Slot(slot.page, slot.index, slot.after + 1, slot.right[1], (float(x), float(last)),
                            slot.top, slot.bottom, (), False))
    return out


def signs(reading: dict, gray: np.ndarray, found: Sequence[Slot]
          ) -> tuple[list[tuple[int, int]], set[int]]:
    """In the page's bars: (the first bar's place in `found`, how many bars)
    of each sign that repeats several, and the places of the bars not in the
    reading that hold a one-bar sign."""
    longer: list[tuple[int, int]] = []
    taken: set[int] = set()
    for k, (a, b) in enumerate(zip(found, found[1:])):
        if not (_bare(a) and _bare(b) and _same_line(a, b)):
            continue
        count = repeat_shape.across(gray, a.right, a.left, b.right[0], a.top, a.bottom,
                                    _boxed(reading, a.right, a.top, a.bottom))
        if count is None or count % 2:
            continue
        first = k + 1 - count // 2
        under = range(first, first + count)
        if first < 0 or under[-1] >= len(found) or taken & set(under) \
                or not all(_bare(found[j]) and _same_line(found[first], found[j]) or j == first
                           for j in under):
            continue
        longer.append((first, count))
        taken |= set(under)
    sure = {k for k, slot in enumerate(found) if k not in taken and set(slot.things) <= {"mRpt"}
            and repeat_shape.find(gray, slot.left, slot.right[0], slot.top, slot.bottom)}
    if len(sure) >= SURE:
        sure |= {k for k, slot in enumerate(found) if slot.after and k not in taken | sure
                 and set(slot.things) <= {"mRpt"} and repeat_shape.find(
                     gray, slot.left, slot.right[0], slot.top, slot.bottom, one_dot=True)}
    single = {k for k in sure if found[k].after}
    return longer, single


def _holds_a_copy(measures: Sequence[ET.Element], index: int, number: int, start: int) -> bool:
    """The bar holds nothing, or only what Copisteria writes at a sign it saw:
    the nearest bar before it that holds anything, again."""
    here = repeat_signs._of_staff(measures[index], number)
    if not here:
        return True
    source = repeat_signs.before(list(measures), number, index, start)
    return source is not None and repeat_signs._shape(here) == repeat_signs._shape(
        repeat_signs._of_staff(measures[source], number))


def _plays(measure: ET.Element, number: int) -> bool:
    return any(n.find("rest") is None for n in repeat_signs._of_staff(measure, number))


def _counted(measure: ET.Element) -> bool:
    return measure.find("attributes/measure-style/multiple-rest") is not None


def put_in(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]],
           doubts: list) -> tuple[list, list[int], list[int], list[tuple[int, int]]]:
    """Put in the bars of one-bar signs the reading has no bar for, and write
    out the bars under each sign that repeats several, putting in those the
    reading lacks.  One part of one staff.  Returns the pages' spans as they
    now stand, the index each bar put in has now, those of them that hold a
    one-bar sign, and each longer sign's (first bar's index, how many bars).

    `doubts` is changed in place: every doubt keeps its bar, one is added for
    each run of bars put in, and what said the line was short is answered
    where the bars put in are as many as it said."""
    from .transcribe import Doubt

    nothing = (list(spans), [], [], [])
    staves = witness._staves(tree)
    if len(staves) != 1 or len(tree.getroot().findall("part")) != 1:
        return nothing
    part, number = staves[0]
    old = part.findall("measure")
    was = [m.get("number") for m in old]
    serial = 1 + max([int(text) for m in old for text in [(m.get("id") or "")[len(witness.PUT_IN):]]
                      if (m.get("id") or "").startswith(witness.PUT_IN) and text.isdigit()] or [0])
    fresh: list[ET.Element] = []
    single: list[ET.Element] = []
    longer: list[tuple[ET.Element, int]] = []
    said: list[tuple[int, ET.Element, list[ET.Element], str]] = []   # page, host, bars, how
    answered: list[tuple[int, ET.Element, int, list[ET.Element]]] = []
    counted: list[ET.Element] = []      # bars whose two-bar sign is a one-bar sign, and written
    of_page: dict[int, list[ET.Element]] = {}

    def new_after(measure: ET.Element, page: int) -> ET.Element:
        nonlocal serial
        made = ET.Element("measure", id=f"{witness.PUT_IN}{serial}")
        serial += 1
        part.insert(list(part).index(measure) + 1, made)
        fresh.append(made)
        of_page.setdefault(page, []).append(made)
        return made

    for span in spans:
        if span.page not in pages or not span.measures:
            continue
        reading, gray = pages[span.page]
        printed = witness.printed_bars(part, _at(part, old, span.first_measure), span.measures)
        bars = witness.tokens_by_bar(reading, 1, printed, witness.staves_on(staves, span))
        if not bars:
            continue
        now = part.findall("measure")
        was_two = {index for (_row, index), tokens in bars.items()
                   if any(witness._detected(t) == "multiRpt" for t in tokens)}
        reading, bars = one_bar_signs(reading, gray, bars)
        found = with_line_ends(gray, slots(reading, bars, span.page))
        long_signs, short_signs = signs(reading, gray, found)
        start_of = dict(long_signs)
        place: dict[int, ET.Element] = {k: now[slot.index] for k, slot in enumerate(found)
                                        if not slot.after}
        counted += [now[slot.index] for slot in found if not slot.after and slot.index in was_two
                    and set(slot.things) == {"mRpt"} and repeat_signs._of_staff(now[slot.index], number)
                    and _holds_a_copy(now, slot.index, number, 0)]
        first_here = now[_at(part, old, span.first_measure)]
        stopped: set[int] = set()           # measures one of whose bars was left out
        k = 0
        while k < len(found):
            slot = found[k]
            if k in start_of:
                count = start_of[k]
                if _write_longer(part, number, found, place, k, count, stopped, first_here,
                                 new_after, longer, said, answered):
                    k += count
                    continue
            if slot.after:
                host = place.get(k - 1)
                if k == 0 and slot.index:      # at the head of a page: the page before's last bar
                    host = now[slot.index - 1]
                if k not in short_signs or slot.index in stopped or host is None \
                        or _counted(host) or not _plays(host, number):
                    if slot.after > 0:
                        stopped.add(slot.index)
                else:
                    made = place[k] = new_after(host, span.page)
                    repeat_signs._copy_bar(made, host)
                    if slot.after < 0 and slot.index in was_two and "mRpt" in slot.things:
                        counted.append(now[slot.index])
                    if slot.after < 0:
                        _at_the_head(made, now[slot.index], slot.ends)
                    single.append(made)
                    if said and said[-1][2] and said[-1][2][-1] is host and said[-1][3] == PUT:
                        said[-1][2].append(made)
                    else:
                        said.append((span.page, host, [made], PUT))
            k += 1
    if not fresh and not longer:
        return nothing

    now = part.findall("measure")
    at = {id(m): k for k, m in enumerate(now)}
    moved = {k: at[id(m)] for k, m in enumerate(old)}
    put = sorted(at[id(m)] for m in fresh)
    if put:
        dropped_bars._renumber(now, set(put))
        _follow(doubts, was, [m.get("number") for m in now], moved)
    spans_now, before = [], 0
    for span in spans:
        more = len(of_page.get(span.page, ()))
        spans_now.append(replace(span, first_measure=span.first_measure + before,
                                 measures=span.measures + more))
        before += more
    for page, first, count, under in answered:
        _answer(doubts, part, page, now, at, first, count, under)
    _short_lines(doubts, now, at, of_page, spans_now)
    for doubt in doubts:
        if doubt.kind == repeat_ink.TWO and not doubt.resolved and doubt.measure in {at[id(m)] for m in counted}:
            doubt.resolved = repeat_ink.COUNTED
            doubt.detail += "; but the ink is the one-bar repeat sign, and its bar is the bar before it again"
            doubt.suggestions = []
    for page, host, made, resolved in said:
        numbers = [m.get("number") for m in made]
        named = f"bar {numbers[0]}" if len(numbers) == 1 else f"bars {numbers[0]} to {numbers[-1]}"
        doubts.append(Doubt(
            KIND, f"the original prints a bar-repeat sign in {named}, between barlines the first "
            f"engine saw, and the reading had no bar there: put in, written out as bar "
            f"{host.get('number')} again and marked with the sign.  The bars after were renumbered",
            page=page, part=part.get("id"), measure=at[id(made[0])], number=numbers[0],
            resolved=resolved))
    return spans_now, put, sorted(at[id(m)] for m in single), \
        sorted((at[id(m)], count) for m, count in longer)


def _at(part: ET.Element, old: Sequence[ET.Element], index: int) -> int:
    """Where the measure that had `index` before anything was put in is now."""
    if index >= len(old):
        return len(part.findall("measure"))
    return next(k for k, m in enumerate(part.findall("measure")) if m is old[index])


def _at_the_head(made: ET.Element, after: ET.Element, ends: bool) -> None:
    """A bar put in before the first the reading has on a line takes the
    line's break, and the repeat that ends with it: the reading had no bar for
    that sign to stand on."""
    for printing in after.findall("print"):
        after.remove(printing)
        made.insert(0, printing)
    if ends and made.find("barline/repeat[@direction='backward']") is None:
        line = ET.SubElement(made, "barline", {"location": "right"})
        ET.SubElement(line, "bar-style").text = "light-heavy"
        ET.SubElement(line, "repeat", {"direction": "backward"})


def _write_longer(part, number, found, place, k, count, stopped, first_here, new_after,
                  longer, said, answered) -> bool:
    """Write out the `count` bars under the sign whose first bar is `found[k]`
    as those before them; False, nothing changed, where one of them holds
    notes of its own or one of those before is not known."""
    measures = part.findall("measure")
    index = {id(m): i for i, m in enumerate(measures)}
    under = found[k:k + count]
    if any(slot.after and slot.index in stopped for slot in under):
        return False
    held = [place.get(j) for j in range(k, k + count)]
    if held[0] is None:
        # The first one was run into the bar before: that bar has to be here.
        before = place.get(k - 1)
        if before is None:
            return False
        end = index[id(before)] + 1
    else:
        end = index[id(held[0])]
    start = index[id(first_here)]
    if end < count or any(m is not None and (_counted(m) or not _holds_a_copy(
            measures, index[id(m)], number, start)) for m in held):
        return False
    repeated = measures[end - count:end]
    if any(not repeat_signs._of_staff(m, number) or _counted(m) for m in repeated) \
            or not any(_plays(m, number) for m in repeated):
        return False
    written, last = [], measures[end - 1]
    for offset, slot in enumerate(under):
        measure = held[offset]
        if measure is None:
            measure = place[k + offset] = new_after(last, slot.page)
        repeat_signs._copy_bar(measure, repeated[offset])
        written.append(measure)
        last = measure
    longer.append((written[0], count))
    answered.append((under[0].page, repeated[0], count, written))
    return True


def _follow(doubts: list, was: Sequence[str | None], now: Sequence[str | None],
            moved: Mapping[int, int]) -> None:
    """Every doubt at the bar it was about, by index, number and words."""
    told = {}
    if len(set(was)) == len(was) and all(dropped_bars._number(text) is not None for text in was):
        told = {text: now[moved[k]] for k, text in enumerate(was) if now[moved[k]] != text}
    dropped_bars.retell(doubts, told)
    for doubt in doubts:
        index = doubt.measure
        if index is None or index not in moved:
            continue
        doubt.measure = moved[index]
        if doubt.number == was[index]:
            doubt.number = now[moved[index]]


def _answer(doubts: list, part: ET.Element, page: int, now: Sequence[ET.Element],
            at: Mapping[int, int], first: ET.Element, count: int,
            under: Sequence[ET.Element]) -> None:
    """The doubts on the bars under a longer sign, answered by it; one is
    added where there was none."""
    from .transcribe import Doubt

    places = [at[id(m)] for m in under]
    repeated = now[at[id(first)]:at[id(first)] + count]
    before = f"bars {repeated[0].get('number')} to {repeated[-1].get('number')}"
    here = f"bars {under[0].get('number')} to {under[-1].get('number')}"
    detail = (f"the original prints a sign across the barline here that repeats {count} bars: "
              f"{here} are written out as {before} again, marked with the sign")
    resolved = f"written out as {before}, which the sign repeats"
    told = False
    for doubt in doubts:
        if doubt.kind in (repeat_ink.KIND, repeat_ink.TWO) and not doubt.resolved \
                and doubt.measure in places and doubt.part in (None, part.get("id")):
            doubt.detail += "; but " + detail
            doubt.suggestions, doubt.resolved, told = [], resolved, True
    if not told:
        doubts.append(Doubt(KIND, detail, page=page, part=part.get("id"), measure=places[0],
                            number=under[0].get("number"), resolved=resolved))


def _each_place(suggestions: Sequence[str], now: Sequence[ET.Element], made: Sequence[ET.Element]) -> bool:
    """Whether every place bars were said to be missing at has as many put in.

    The bars of a page are counted by its barlines level with the clefs, and
    one missed there is one bar too few asked for: a line lacking two signs
    was said to lack one, and with both of them in the question stayed open."""
    places = [PLACE.match(text) for text in suggestions if text.startswith("put back")]
    if not places or not all(places):
        return False
    new, numbers = {id(m) for m in made}, [m.get("number") for m in now]
    for told in places:
        if numbers.count(told[2]) != 1:
            return False
        after = numbers.index(told[2]) + 1
        if sum(1 for _ in itertools.takewhile(lambda m: id(m) in new, now[after:])) < int(told[1]):
            return False
    return True


def _short_lines(doubts: list, now: Sequence[ET.Element], at: Mapping[int, int],
                 of_page: Mapping[int, Sequence[ET.Element]], spans: Sequence) -> None:
    """What said a line or a page was so many bars short, told of the bars put
    in since, and answered where they are as many."""
    lines: dict[int, tuple[int, int]] = {}
    for span in spans:
        line = 0
        for index in range(span.first_measure, span.first_measure + span.measures):
            if index > span.first_measure and any(
                    p.get("new-system") == "yes" or p.get("new-page") == "yes"
                    for p in now[index].findall("print")):
                line += 1
            lines[index] = (span.page, line + 1)
    for doubt in doubts:
        if doubt.resolved:
            continue
        if doubt.kind == "bar-count":
            told = SHORT_LINE.match(doubt.detail)
            if not told:
                continue
            page, line, short = (int(told[k]) for k in (1, 2, 3))
            made = [m for m in of_page.get(page, ()) if lines[at[id(m)]] == (page, line)]
        elif doubt.kind == missing_bars.KIND:
            told = dropped_bars.SHORT.search(doubt.detail)
            made = list(of_page.get(doubt.page, ()))
            short = int(told[1]) if told else None
        else:
            continue
        if not made or short is None:
            continue
        numbers = ", ".join(m.get("number") for m in sorted(made, key=lambda m: at[id(m)]))
        doubt.detail += (f"; {len(made)} put in since, each a bar-repeat sign the original "
                         f"prints there: bar {numbers}")
        if len(made) == short or len(made) > short and _each_place(doubt.suggestions, now, made):
            doubt.resolved = f"{len(made)} bar(s) put in, each a bar-repeat sign the original prints"
            doubt.suggestions = []
