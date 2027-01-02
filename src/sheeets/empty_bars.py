"""Bars the reading holds nothing in, no note and no rest.

Copisteria leaves a bar empty (a measure with only a `<forward>`) where its
detector saw nothing.  On a page with bar-repeat signs such a bar was a doubt
already (`repeat_signs`); anywhere else nothing was said, and 2027-01-01 that
was some 190 bars of 35 pieces.  Most print a bar's rest that was not seen.
Some print the old signs for a rest of two, four or six bars, so bars are
missing; the rest may hold music.

So the picture is looked at again, in each such bar whose place is known:

- one whole rest hanging from its line, in the middle part of the bar and
  nothing else on the staff (`rest_signs.count`): a bar's rest is written in,
  and a doubt that only said the bar was empty is answered;
- the old signs for more bars than one: an open doubt with the count.  The
  bars are not put in: on a part of one staff `rest_counts` does that, and
  what is left here is a score's;
- a thick line with its number, short as it may be (`block`): a rest of that
  many bars is put in, on a reading of one staff;
- the one-bar repeat sign by its own shape (`repeat_shape`), after a bar with
  notes: written out as that bar and marked as a sign.  The steps before look
  for it only on a page where the engine saw one;
- a clef, and a repeat that opens right behind it (`headings`): no bar at all,
  and it is taken out;
- anything else, or a place that is not known: listed, in one open doubt for
  the part.

A bar under a repeat sign holds nothing by rights and is left alone.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Iterable, Mapping, Sequence

from types import SimpleNamespace

from . import barnum, places, repeat_shape, repeat_signs, rest_counts, rest_signs, witness
from .repeat_signs import UNREAD as SIGN_UNREAD

KIND = "nothing-read"
WRITTEN = "written-as-printed"
RESOLVED = "a bar's rest written in"
MIDDLE = (0.2, 0.8)      # of the clear part of a bar: where its rest stands
SIGNED = "written out as the bar before: the bar holds the bar-repeat sign by its shape"
HEADING = "taken out: a clef before a repeat that opens the line is no bar"
ROOM = 1.6               # spaces after a clef and its signatures: less holds no music
NARROW = 4.0             # spaces: a clef and what stands beside it, and no more
NOTE = 0.1               # a head the engine was this sure of is not looked past


def under_signs(part: ET.Element) -> set[int]:
    """The bars a bar-repeat sign stands for."""
    out: set[int] = set()
    on = False
    for index, measure in enumerate(part.findall("measure")):
        for sign in measure.iter("measure-repeat"):
            on = sign.get("type") == "start"
        if on:
            out.add(index)
    return out


def empty(part: ET.Element) -> list[int]:
    """The bars with no note and no rest that no sign accounts for.  A bar an
    earlier step named (`filled-`: a part shorter than the others) is its."""
    signs = under_signs(part)
    return [index for index, measure in enumerate(part.findall("measure"))
            if index not in signs and measure.find("note") is None
            and not (measure.get("id") or "").startswith("filled-")]


def look(gray, bar: places.Bar, tokens: Iterable[dict] = ()) -> tuple[int, tuple] | None:
    """(bars, box) of the rest the picture shows in a bar and nothing else;
    None where it shows anything else or nothing that can be told.  `tokens`:
    all the engine saw on the page, what it set aside as well."""
    space = bar.space
    boxed = [(witness._detected(t), t["box"], witness._confidence(t)) for t in tokens
             if isinstance(t, dict) and "box" in t
             and bar.x0 <= (t["box"][0] + t["box"][2]) / 2 <= bar.x1
             and bar.top - 4 * space <= (t["box"][1] + t["box"][3]) / 2 <= bar.bottom + 4 * space]
    if any(cls.startswith("note") and real >= NOTE for cls, _box, real in boxed):
        return None
    known = [box for cls, box, _real in boxed if cls.startswith(rest_signs.BESIDE)]
    found = rest_signs.count(gray, bar.x0 + 0.3 * space, bar.x1 - 0.3 * space,
                             bar.top, space, known, least=1)
    if found is None:
        return None
    count, box = found
    if count > 1 and not (_closed(gray, bar.x0, bar) or any(k[0] < bar.x0 + 3 * space for k in known)) \
            or count > 1 and not _closed(gray, bar.x1, bar):
        return None        # the box ends inside the bar: a sign of the rest may stand outside it
    clear = max([bar.x0, *(k[2] for k in known if k[2] < (bar.x0 + bar.x1) / 2)])
    at = ((box[0] + box[2]) / 2 - clear) / max(bar.x1 - clear, 1.0)
    return found if count > 1 or MIDDLE[0] <= at <= MIDDLE[1] else None


def block(gray, bar: places.Bar, tokens: Iterable[dict] = ()) -> tuple[int, tuple[int, int]] | None:
    """(count, (left, right)) of the thick line of a rest of many bars that
    stands in a bar with its number, and nothing else there.

    The staff's height is taken at the bar itself, and a little over and under
    it: on a bent photocopy a rest of 15 and one of 14, two spaces long, were
    a third of a space off the height of their line (2027-01-02)."""
    space = bar.space
    if any(witness._detected(t).startswith("note") and witness._confidence(t) >= NOTE
           for t in _inside(bar, tokens)):
        return None
    for off in (0.0, -0.1, 0.1, -0.2, 0.2):
        lines = [bar.top + (k + off) * space for k in range(5)]
        found = [one for one in barnum.multi_rests(gray, SimpleNamespace(lines=lines, space=space))
                 if one.x1 > bar.x0 and one.x0 < bar.x1]
        if len(found) == 1 and isinstance(found[0].count, int) and found[0].count >= 2:
            [one] = found
            known = [(one.x0, one.x1), *((t["box"][0], t["box"][2]) for t in _inside(bar, tokens)
                                         if witness._detected(t).startswith(("barLine", *rest_signs.BESIDE)))]
            return (one.count, known[0]) if _bare(gray, bar, off, known) else None
    return None


def _inside(bar: places.Bar, tokens: Iterable[dict]) -> list[dict]:
    return [t for t in tokens if isinstance(t, dict) and "box" in t
            and bar.x0 <= (t["box"][0] + t["box"][2]) / 2 <= bar.x1
            and bar.top - 4 * bar.space <= (t["box"][1] + t["box"][3]) / 2 <= bar.bottom + 4 * bar.space]


def _bare(gray, bar: places.Bar, off: float, known: Sequence[tuple[float, float]]) -> bool:
    """Nothing on the bar's staff but what stands from left to right in `known`."""
    import numpy as np

    space = bar.space
    x0, x1 = int(bar.x0 + 0.5 * space), int(bar.x1 - 0.5 * space)
    some = np.zeros(max(0, x1 - x0), dtype=bool)
    for k in range(4):
        y0, y1 = (int(round(bar.top + (k + off + part) * space)) for part in (0.25, 0.75))
        some |= (gray[y0:y1, x0:x1] < rest_signs.INK).mean(axis=0) > rest_signs.DIRT
    for left, right in known:
        some[max(0, int(left - 0.5 * space) - x0):max(0, int(right + 0.5 * space) - x0)] = False
    return bool(some.sum() <= 0.3 * space)


def _closed(gray, x: float, bar: places.Bar) -> bool:
    """Whether a barline stands at an end of a bar's box."""
    reach = 0.8 * bar.space
    piece = gray[int(bar.top + 0.1 * bar.space):int(bar.bottom - 0.1 * bar.space),
                 max(0, int(x - reach)):int(x + reach) + 1]
    return bool(piece.size) and bool(((piece < rest_signs.INK).mean(axis=0) >= 0.9).any())


def _whole(thick: tuple, index: int, nothing: set[int], at: Mapping[tuple[int, int], tuple[int, places.Bar]],
           row: int, gray) -> tuple[int, int] | None:
    """(first bar, how many) of the reading's bars that the one printed bar
    with a thick line is: this one between two barlines, or this one and the
    empty one beside it where no barline stands between them (a bend in the
    staff lines was read as one).  None where its ends are not seen."""
    bar = at[row, index][1]

    def shut(x: float) -> bool:
        return any(_closed(gray, x, places.Bar(row, index, bar.x0, bar.x1, bar.top + off * bar.space,
                                               bar.bottom + off * bar.space)) for off in (0.0, -0.4, 0.4))

    left, right = shut(bar.x0), shut(bar.x1)
    if left and right:
        return index, 1
    beside = index - 1 if right else index + 1 if left else None
    if beside is None or beside not in nothing or (row, beside) not in at:
        return None
    page, other = at[row, beside]
    far, near = (other.x0, other.x1 - bar.x0) if beside < index else (other.x1, other.x0 - bar.x1)
    return (min(index, beside), 2) if page == at[row, index][0] and abs(near) < bar.space and shut(far) else None


def _shared(at: Mapping[tuple[int, int], tuple[int, places.Bar]]) -> set[tuple[int, int]]:
    """The bars of the file that stand where another one stands too: the
    original prints one bar there, and one of the two is not on it."""
    out: set[tuple[int, int]] = set()
    keys = sorted(at)
    for one, two in zip(keys, keys[1:]):
        (page, a), (other, b) = at[one], at[two]
        if one[0] == two[0] and page == other and abs(a.top - b.top) < a.space \
                and min(a.x1, b.x1) - max(a.x0, b.x0) > 0.5 * min(a.x1 - a.x0, b.x1 - b.x0):
            out |= {one, two}
    return out


def _rest(measure: ET.Element, duration: int, staves: int) -> None:
    """A bar's rest in each staff of a bar that holds nothing."""
    for node in [n for n in measure if n.tag in ("forward", "backup")]:
        measure.remove(node)
    at = next((k for k, n in enumerate(measure) if n.tag == "barline" and n.get("location") != "left"),
              len(measure))
    for staff in range(1, staves + 1):
        if staff > 1:
            back = ET.Element("backup")
            ET.SubElement(back, "duration").text = str(duration)
            measure.insert(at, back)
            at += 1
        note = ET.Element("note")
        ET.SubElement(note, "rest", measure="yes")
        ET.SubElement(note, "duration").text = str(duration)
        ET.SubElement(note, "voice").text = str(4 * (staff - 1) + 1)
        if staves > 1:
            ET.SubElement(note, "staff").text = str(staff)
        measure.insert(at, note)
        at += 1


def headings(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]) -> list[int]:
    """The bars that are no bars: nothing was read in them on any staff, the
    next one opens a repeat, and between the clef with its signatures and that
    repeat there is no room for music (`ROOM`)."""
    parts, staves = tree.getroot().findall("part"), witness._staves(tree)
    if not parts:
        return []
    nothing = set.intersection(*(set(empty(part)) for part in parts))
    measures = [part.findall("measure") for part in parts]
    opens = [k for k in sorted(nothing) if all(
        k + 1 < len(bars) and bars[k + 1].find("barline[@location='left']/repeat[@direction='forward']") is not None
        for bars in measures)]
    out = []
    for span in spans:
        mine = [k for k in opens if span.first_measure <= k < span.first_measure + span.measures]
        if not mine:
            continue
        tokens = (readings.get(span.page) or {}).get("tokens") or {}
        at = {(bar.row, bar.index): bar for bar in places.on_page(tree, span, readings.get(span.page))}
        for k in mine:
            said = [_no_room(at[row, k], tokens.values()) for row in range(len(staves)) if (row, k) in at]
            if True in said and False not in said:
                out.append(k)
    return out


def _no_room(bar: places.Bar, tokens: Iterable[dict]) -> bool | None:
    """Whether the bar's clef and signatures leave no room for music; None
    where no clef was seen in a bar too narrow for one."""
    signs = [t for t in _inside(bar, tokens) if witness._confidence(t) >= NOTE
             and witness._detected(t).startswith(("clef_", "keySig", "accid_", "meterSig"))]
    if not any(witness._detected(t).startswith("clef_") for t in signs):
        return None if bar.x1 - bar.x0 < NARROW * bar.space else False
    return bar.x1 - max(t["box"][2] for t in signs) < ROOM * bar.space


def without_headings(tree: ET.ElementTree, gone: Sequence[int]) -> None:
    """What the bars of `headings` state (clef, key, time) goes to the bar
    after each; they are then empty of everything (`decisions.remove_bar`)."""
    order = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef", "staff-details",
             "transpose", "directive", "measure-style")
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        for k in reversed(gone):
            states = measures[k].find("attributes")
            if states is None:
                continue
            into = measures[k + 1].find("attributes")
            if into is None:
                into = ET.Element("attributes")
                measures[k + 1].insert(1 if measures[k + 1].find("print") is not None else 0, into)
            has = {(node.tag, node.get("number")) for node in into}
            nodes = [*[node for node in states if (node.tag, node.get("number")) not in has], *into]
            for node in list(into):
                into.remove(node)
            into.extend(sorted(nodes, key=lambda n: order.index(n.tag) if n.tag in order else len(order)))
            measures[k].remove(states)


def _signed(part: ET.Element, index: int) -> None:
    """Mark the bar as a one-bar repeat sign, in one run with the signs beside
    it (`repeat_signs.mark` writes whole runs at once)."""
    measures = part.findall("measure")

    def leave_out(measure: ET.Element, kind: str) -> bool:
        for states in measure.findall("attributes"):
            for style in states.findall("measure-style"):
                node = style.find("measure-repeat")
                if node is not None and node.get("type") == kind and (node.text or "1").strip() in ("", "1"):
                    states.remove(style)
                    return True
        return False

    def add(measure: ET.Element, kind: str) -> None:
        style = ET.SubElement(repeat_signs._style(measure), "measure-style")
        node = ET.SubElement(style, "measure-repeat", type=kind)
        if kind == "start":
            node.text = "1"

    run = next((node for bar in reversed(measures[:index]) for node in bar.iter("measure-repeat")), None)
    joins = run is not None and run.get("type") == "start" and (run.text or "1").strip() == "1"
    if not (joins and leave_out(measures[index], "stop")):
        add(measures[index], "start")
    if index + 1 < len(measures) and not leave_out(measures[index + 1], "start"):
        add(measures[index + 1], "stop")


def _repeats(part: ET.Element, index: int) -> bool:
    """Whether a sign in this bar can only repeat the bar before it: that one
    has notes, and nothing is stated between them."""
    measures = part.findall("measure")
    if not index or any(node.tag != "measure-style" for node in measures[index].iterfind("attributes/*")):
        return False
    return any(note.find("rest") is None for note in measures[index - 1].findall("note"))


def put_in(tree: ET.ElementTree, blocks: Sequence[tuple[int, int, int, int]]) -> list[tuple[int, int, int]]:
    """The rests of many bars `as_printed` found put in, in place: (first bar,
    count, empty bars of the reading it stands for, page) each.  Returns what
    was put in as `drawn_bars.move` wants it."""
    from . import dropped_bars

    out = []
    for part in tree.getroot().findall("part"):
        measures, durations, fresh = part.findall("measure"), rest_counts._bar_durations(part), []
        for index, count, held, _page in sorted(blocks, reverse=True):
            _rest(measures[index], durations[index], 1)
            fresh += rest_counts._make(part, measures[index], count - held + 1)
            measures[index].find("attributes/measure-style/multiple-rest").text = str(count)
            for k in range(index + 1, index + held):
                _rest(measures[k], durations[k], 1)
        ids, now = {id(m) for m in fresh}, part.findall("measure")
        dropped_bars._renumber(now, {k for k, m in enumerate(now) if id(m) in ids})
    for index, count, held, page in sorted(blocks):
        out.append((index + 1, count - held, page))
    return out


def _named(part: ET.Element, bars: Sequence[int]) -> str:
    measures = part.findall("measure")
    numbers = [measures[k].get("number") or str(k + 1) for k in bars]
    return ("bar " if len(numbers) == 1 else "bars ") + ", ".join(numbers)


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               images: Mapping[int, object], doubts: list,
               blocks: list[tuple[int, int, int, int]] | None = None) -> list[dict]:
    """Write in the bar's rests and repeat signs the pictures show, answer the
    doubts about those bars, in place, and return the fields of the doubts
    that say what was written and what is still unknown.  `blocks` is given
    the rests of many bars, for `put_in`."""
    staves = witness._staves(tree)
    parts = []
    for part, _number in staves:
        if not any(part is p for p in parts):
            parts.append(part)
    wanted = {id(part): empty(part) for part in parts}
    if not any(wanted.values()):
        return []
    at: dict[tuple[int, int], tuple[int, places.Bar]] = {}
    for span in spans:
        inside = range(span.first_measure, span.first_measure + span.measures)
        if images.get(span.page) is None or not any(k in inside for bars in wanted.values() for k in bars):
            continue
        for bar in places.on_page(tree, span, readings.get(span.page)):
            at[(bar.row, bar.index)] = (span.page, bar)
    for key in _shared(at):
        del at[key]
    page_of = {k: span.page for span in spans
               for k in range(span.first_measure, span.first_measure + span.measures)}
    out: list[dict] = []
    for part in parts:
        bars = wanted[id(part)]
        if not bars:
            continue
        name, measures = part.get("id"), part.findall("measure")
        rows = [row for row, (p, _n) in enumerate(staves) if p is part]
        durations = rest_counts._bar_durations(part)
        rested, signed, left = [], [], []
        row = rows[0]
        for index in bars:
            if any(first <= index < first + held for first, _c, held, _p in blocks or ()):
                continue
            seen = [at.get((row, index)) for row in rows]
            found = [look(images[one[0]], one[1], (readings[one[0]].get("tokens") or {}).values()) if one else None for one in seen]
            counts = {one[0] for one in found if one}
            if None in found or len(counts) != 1:
                if len(rows) > 1 or seen[0] is None:
                    left.append(index)
                    continue
                page, bar = seen[0]
                tokens = (readings[page].get("tokens") or {}).values()
                if _repeats(part, index) and repeat_shape.find(
                        images[page], bar.x0, bar.x1, bar.top, bar.bottom) is not None and not any(
                        witness._detected(t).startswith(("note", "rest", "multiRest")) and witness._confidence(t) >= NOTE
                        for t in _inside(bar, tokens)):
                    repeat_signs._copy_bar(measures[index], measures[index - 1])
                    _signed(part, index)
                    signed.append(index)
                    continue
                thick = block(images[page], bar, tokens) if len(staves) == 1 and blocks is not None else None
                whole = _whole(thick, index, set(bars), at, row, images[page]) if thick else None
                if whole is None:
                    left.append(index)
                    continue
                first, held = whole
                left = [k for k in left if k != first]
                blocks.append((first, int(thick[0]), held, page))
                out.append(rest_counts.asked({
                    "kind": rest_counts.KIND, "page": page, "part": name, "measure": first,
                    "number": measures[first].get("number"), "resolved": rest_counts.RESOLVED,
                    "detail": f"a rest of {int(thick[0])} bars: the original prints one bar with {int(thick[0])} over "
                              "or under it and nothing was read there; the count was read off the original and "
                              "written in.  Nothing else checks the number: look at it",
                    "suggestions": []}, thick[0]))
            elif counts == {1}:
                _rest(measures[index], durations[index], len(rows))
                rested.append(index)
            else:
                [count] = counts
                out.append({
                    "kind": rest_counts.UNREAD, "page": page_of.get(index), "part": name,
                    "measure": index, "number": measures[index].get("number"), "resolved": "",
                    "detail": f"the original prints a rest of {count} bars here, in the old signs, and the "
                              "reading has one bar with nothing in it: the bars after it are numbered "
                              f"{count - 1} too low",
                    "suggestions": [f"a rest of {count} bars"]})
        for doubt in doubts:
            if doubt.kind == SIGN_UNREAD and not doubt.resolved and doubt.measure in rested \
                    and doubt.part in (None, name):
                doubt.resolved = RESOLVED
            if doubt.kind == SIGN_UNREAD and not doubt.resolved and doubt.measure in signed \
                    and doubt.part in (None, name):
                doubt.resolved = SIGNED
        if signed:
            out += [{**said, "detail": said["detail"].replace("as an engine read it", "known by its shape")}
                    for said in repeat_signs.written_doubts(tree, spans, [(row, k) for k in signed], 1, False)]
        open_on = {doubt.measure for doubt in doubts if doubt.measure is not None and not doubt.resolved
                   and doubt.part in (None, name)}
        left = [index for index in left if index not in open_on]
        if rested:
            out.append({
                "kind": WRITTEN, "page": page_of.get(rested[0]), "part": name, "measure": rested[0],
                "number": measures[rested[0]].get("number"), "resolved": RESOLVED,
                "detail": f"{_named(part, rested)}: the original prints a bar's rest and nothing was read "
                          "there; the rest is written in", "suggestions": []})
        if left:
            out.append({
                "kind": KIND, "page": page_of.get(left[0]), "part": name, "measure": left[0],
                "number": measures[left[0]].get("number"), "resolved": "",
                "detail": f"nothing was read in {_named(part, left)}, no note and no rest: what the "
                          "original prints there is not known",
                "suggestions": ["look at each of them on the original: music, a rest or nothing"]})
    return out


def answer_counted(tree: ET.ElementTree, doubts: Iterable) -> int:
    """Close the questions that say nothing was read in a bar where a rest of
    several bars has been written in since, its number read off the original
    (five such were still asked on 56 scans, 2027-01-02).  How many."""
    bars = {part.get("id"): part.findall("measure") for part in tree.getroot().findall("part")}
    closed = 0
    for doubt in doubts:
        if doubt.kind != SIGN_UNREAD or doubt.resolved or doubt.measure is None \
                or not doubt.detail.startswith("nothing was read"):
            continue
        measures = bars.get(doubt.part) or next(iter(bars.values()), [])
        if not 0 <= doubt.measure < len(measures):
            continue
        count = measures[doubt.measure].findtext("attributes/measure-style/multiple-rest")
        if count:
            doubt.detail += f"; a rest of {count} bars is printed here, and it was written in"
            doubt.suggestions, doubt.resolved = [], rest_counts.RESOLVED
            closed += 1
    return closed
