"""A rest of many bars the first engine ran into the bar of music beside it.

Copisteria closes a bar with every barline up to the next thing it reads.  A
rest of many bars whose thick line its detector does not take for a sign is
nothing to it, so the barline between that rest and the music goes to the
music's bar, and the rest is in no bar at all: the notes are right, the bar
adds up, and eight bars are gone without a word (`NOTES.md`, "Rests run into
the bar beside them").

The reading kept the barline between them, so the bar can be taken apart as it
is printed: cells between barlines (`rest_cells`), exactly one of them music
and the others rests, one at least a thick line.  The rests are put in beside
the bar, which keeps every note it has.

What has to hold, or nothing is written:

* one part of one staff, five lines, and the page's bars line up;
* the file's bar holds as many heads as the page prints in the music's cell,
  so the notes are that cell's and no rest was read as one;
* nothing but rests is left over past the metre's length (the engine's own
  trace of the long rest, often hidden), and that is what goes;
* no bar was put in on that side already (`witness.PUT_IN`): where the PDF
  draws its music, `drawn_bars` has been here first and knows better.

Where the cells say there is such a rest and one of these fails, it is said.
Run after `drawn_bars`, with its way of telling everyone which bars moved.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Callable, Mapping, Sequence

from . import rest_cells, rest_counts, witness

REAL = witness.REAL
#: What the doubt of a page's missing bars says of their number.
SHORT_BY = re.compile(r"about (\d+) bars? of this page may be missing")
#: A rest said earlier to have no sign, and the line it stands on.
ON_LINE = re.compile(r"line (\d+) of this page shows a multi-bar rest")
HELD_AS_ONE = "the reading holds them as one"
ANSWERED = "the rest is in the reading now, as a rest of its own"


@dataclass(frozen=True)
class Found:
    """One bar of the reading that is music and rests."""

    page: int
    line: int                       # of the page, from 1
    measure: int
    rests_before: tuple[int | None, ...]    # each rest's count, None unread
    rests_after: tuple[int | None, ...]
    heads: int
    music: int                      # which cell is the music's, from 0
    signs: tuple[frozenset, ...]    # per cell, which of time, key, clef stand in it
    ends: tuple[str, ...]           # per cell, the barline it ends with, as the engine calls it
    edges: tuple[float, ...]        # the x of each cell's two sides, one more than cells
    staff: tuple[float, float] = (0.0, 0.0)     # top line and space, as it stands there


def _cls(token: dict) -> str:
    return rest_cells._cls(token)


def _x(token: dict) -> float:
    return rest_cells._middle(token)[0]


_SIGNS = {"meterSig": "time", "keySig": "key", "clef": "clef"}


def of_bar(tokens: Sequence[dict], left: float, top: float, space: float,
           thick: Sequence[tuple[float, float]], read: Callable) -> dict | None:
    """The cells of a bar that is one cell of music and the rest rests, one of
    them a thick line: {"before", "after" (counts), "heads", "signs", "ends",
    "edges"}; None for any other bar."""
    edges = [x for x in rest_cells.barlines(tokens, space, top) if x > left + space]
    if len(edges) < 2:
        return None
    sure = [t for t in tokens if "box" in t and witness._real(t) >= REAL]
    lines = [t for t in sure if _cls(t).startswith("barLine")]
    cells: list[tuple[list | None, int]] = []
    sides = [left, *edges]
    for a, b in zip(sides, edges):
        here = [t for t in tokens if "box" in t and a < _x(t) < b - 0.01
                and not _cls(t).startswith("barLine")]
        closing = [t for t in lines if abs(_x(t) - b) <= 1.5 * space]
        found = rest_cells.of_bar([*here, *closing], a, top, space, thick, read)
        heads = sum(1 for t in here if _cls(t).startswith("note_") and witness._real(t) >= REAL)
        if found is None and not heads:
            return None
        cells.append((found, heads))
    music = [k for k, (found, _heads) in enumerate(cells) if found is None]
    rests = [cell for found, _heads in cells for cell in found or ()]
    if len(music) != 1 or not any(cell.thick for cell in rests):
        return None
    at = music[0]

    def signs(a, b):
        return frozenset(name for t in sure for start, name in _SIGNS.items()
                         if _cls(t).startswith(start) and a < _x(t) < b)

    def end(b):
        near = [t for t in lines if abs(_x(t) - b) <= 1.5 * space]
        return _cls(max(near, key=witness._real)) if near else ""

    return {"before": tuple(c.count for found, _h in cells[:at] for c in found),
            "after": tuple(c.count for found, _h in cells[at + 1:] for c in found),
            "heads": cells[at][1], "music": at, "signs": tuple(signs(a, b) for a, b in zip(sides, edges)),
            "ends": tuple(end(b) for b in edges), "edges": tuple(sides)}


def _thick(gray, top: float, space: float, left: float, right: float
           ) -> list[tuple[int, int, float]]:
    """(left, right, middle row) of each thick line of a staff: as
    `barnum.thick_bars` sees them, and followed where the page is not flat."""
    from . import barnum

    flat = [(a, b, top + 2 * space) for a, b in barnum.thick_bars(gray, SimpleNamespace(
        lines=[top + k * space for k in range(5)], space=space))]
    out = rest_cells.followed(gray, left, right, top, space)
    return sorted(out + [one for one in flat
                         if not any(a <= one[1] and one[0] <= b for a, b, _y in out)])


def found(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
          pictures: Mapping, read: Callable, leave: Sequence[int] = ()) -> list[Found]:
    """Every such bar of a file of one staff.  `leave`: pages to pass over."""
    staves = witness._staves(tree)
    if len(staves) != 1 or len(tree.getroot().findall("part")) != 1:
        return []
    out = []
    for span in spans:
        reading, gray = readings.get(span.page), pictures.get(span.page)
        if not reading or gray is None or getattr(gray, "ndim", 0) != 2 or span.page in leave:
            continue
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, 1, printed, witness.staves_on(staves, span)) or {}
        rows = rest_counts.lines_of(reading)
        for line in rest_counts._lines_of_bars(bars, 0):
            where = rest_cells.staff([t for index in line for t in bars[(0, index)]])
            if where is None:
                continue
            top, space = where
            if space < 4:
                continue
            others = [(t, t + 4 * s) for t, s, *_ in rows if abs(t - top) > 2 * s]
            number, edge = next(((k, row[2]) for k, row in enumerate(rows, 1)
                                 if abs(row[0] - top) <= 2 * space), (0, 0.0))
            # the line's own beginning: where a rest opens it, nothing may be boxed before the barline
            left = min([t["box"][0] for t in bars[(0, line[0])] if "box" in t]
                       + ([edge] if number else []),
                       default=0.0)
            ends = [t["box"][2] for index in line for t in bars[(0, index)] if "box" in t]
            ink = _thick(gray, top, space, left, max(ends, default=left))

            def number_of(box):
                """Over the line as it stands there, not as the staff does elsewhere."""
                y = next((y for a, b, y in ink if a <= (box[0] + box[2]) / 2 <= b), top + 2 * space)
                return read(gray, box, y - 2 * space, space, others=others)

            for index in line:
                tokens = bars[(0, index)]
                one = of_bar(tokens, left, top, space, [(a, b) for a, b, _y in ink], number_of) \
                    if ink else None
                if one:
                    out.append(Found(span.page, number, index, one["before"], one["after"],
                                     one["heads"], one["music"], one["signs"], one["ends"], one["edges"],
                                     (top, space)))
                left = rest_cells.end_of(tokens, left, rest_cells.barlines(tokens, space, top))
    return out


def _is_rest(note: ET.Element) -> bool:
    return note.find("rest") is not None


def _surplus(measure: ET.Element, length: int) -> list[ET.Element] | None:
    """The rests of `measure` past its metre's `length`, which are what the
    engine made of the long rest beside it; [] where the bar is not too long,
    None where something else is over."""
    timed = [n for n in measure if n.tag in ("note", "backup", "forward")]
    total, longest = 0, 0
    for node in timed:
        if node.tag == "note" and (node.find("chord") is not None or node.find("grace") is not None):
            continue
        step = int(float(node.findtext("duration") or 0))
        total += -step if node.tag == "backup" else step
        longest = max(longest, total)
    if longest <= length:
        return []
    if any(node.tag != "note" for node in timed):
        return None
    over = longest - length
    for side in (timed[::-1], timed):           # after the music, or before it
        taken, sum_ = [], 0
        for node in side:
            if sum_ >= over or not _is_rest(node):
                break
            taken.append(node)
            sum_ += int(float(node.findtext("duration") or 0))
        if sum_ == over:
            return taken
    return None


def _rest_bars(counts: Sequence[int | None], duration: int, voice: str
               ) -> tuple[list[ET.Element], list[ET.Element]]:
    """The measures of the rests, and the first of each, which has its count."""
    out, heads = [], []
    for count in counts:
        for k in range(count or 1):
            measure = ET.Element("measure")
            if k == 0 and (count or 1) > 1:
                style = ET.SubElement(ET.SubElement(measure, "attributes"), "measure-style")
                ET.SubElement(style, "multiple-rest").text = str(count)
            note = ET.SubElement(measure, "note")
            ET.SubElement(note, "rest").set("measure", "yes")
            ET.SubElement(note, "duration").text = str(duration)
            ET.SubElement(note, "voice").text = voice
            out.append(measure)
            if k == 0:
                heads.append(measure)
    return out, heads


def _attributes(measure: ET.Element) -> ET.Element:
    """The attributes `measure` opens with, made where it has none."""
    for node in measure:
        if node.tag == "attributes":
            return node
        if node.tag in ("note", "backup", "forward"):
            break
    made = ET.Element("attributes")
    measure.insert(1 if measure.find("print") is not None else 0, made)
    return made


_ORDER = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
          "staff-details", "transpose", "directive", "measure-style")


def _give(measure: ET.Element, nodes: Sequence[ET.Element]) -> None:
    if not nodes:
        return
    into = _attributes(measure)
    into.extend(nodes)
    into[:] = sorted(into, key=lambda n: _ORDER.index(n.tag) if n.tag in _ORDER else 99)


def _take(measure: ET.Element, names) -> list[ET.Element]:
    """The attributes of these names `measure` opens with, taken out of it."""
    out = []
    for node in list(measure):
        if node.tag in ("note", "backup", "forward"):
            break
        if node.tag == "attributes":
            for child in list(node):
                if child.tag in names:
                    node.remove(child)
                    out.append(child)
            if not len(node):
                measure.remove(node)
    return out


def _style(end: str) -> str | None:
    """The barline the engine saw, where it is one the file writes."""
    if "double" in end:
        return "light-light"
    return "light-heavy" if "final" in end else None


def _ends(music: ET.Element, last: ET.Element, between: str) -> None:
    """The right barline of the bar that held both is the last bar's, and the
    music ends with the one the engine saw between them."""
    lines = [b for b in music.findall("barline") if b.get("location", "right") == "right"]
    if "repeat" in between:
        return                                  # the repeat sign is the music's own
    for line in lines:
        music.remove(line)
        last.append(line)
    if _style(between):
        line = ET.SubElement(music, "barline", location="right")
        ET.SubElement(line, "bar-style").text = _style(between)


def _word(direction: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(direction.itertext())).strip()


def _sort_directions(one: Found, music: ET.Element, before: ET.Element | None,
                     after: ET.Element | None, items: Sequence[dict],
                     moved: list[tuple[dict, ET.Element]]) -> bool:
    """Words and rehearsal marks over the rest go with it: where the words'
    own place on the page is known by that, two marks one to each side.
    False where a lone mark's side is not known."""
    at = one.music
    lo, hi = one.edges[at], one.edges[at + 1]
    known = True
    marks = [d for d in music.findall("direction") if d.find("direction-type/rehearsal") is not None]
    for direction in music.findall("direction"):
        text = _word(direction)
        place = next((i for i in items if i.get("measure") == one.measure and i.get("box")
                      and re.sub(r"\s+", " ", str(i.get("text") or "")).strip() == text and text), None)
        rest = None
        if place is not None:
            x = place["box"][0]
            rest = before if x < lo - 1 and before is not None else \
                after if x > hi and after is not None else None
            if rest is not None:
                moved.append((place, rest))
        elif direction in marks:
            if len(marks) == 2 and (before is None) != (after is None):
                rest = before if before is not None and direction is marks[0] else \
                    after if after is not None and direction is marks[1] else None
            else:
                known = False
        elif direction.find("direction-type/metronome") is not None and before is not None \
                and one.measure == 0:
            rest = before                       # the piece's own tempo stands at its first bar
        if rest is not None:
            music.remove(direction)
            rest.insert(next((k for k, n in enumerate(rest) if n.tag == "note"), 0), direction)
    return known


def over_an_edge(mark, one: Found) -> int | None:
    """Which cell of a bar taken apart a boxed letter stands over the start
    of, as `drawn.bar_under` measures it; None where over none, or where the
    letter is another line's."""
    top, space = one.staff
    if not top - 12 * space < mark.y < top + space:
        return None
    reach = 2 * space + mark.width / 2
    near = min(range(len(one.edges) - 1), key=lambda k: abs(one.edges[k] - mark.x))
    return near if abs(one.edges[near] - mark.x) <= reach else None


def _letters(measure: ET.Element) -> list[tuple[ET.Element, str]]:
    return [(d, _word(d)) for d in measure.findall("direction")
            if d.find("direction-type/rehearsal") is not None]


def _own_marks(measure: ET.Element, marks: Sequence) -> list:
    held = {text for _d, text in _letters(measure)}
    found = [mark for mark in marks if mark.text in held]
    return found if len(found) == len(held) else [SimpleNamespace(x=0.0, y=-1e9, width=0.0)]


def _put_marks(now: Sequence[ET.Element], cells: Sequence[tuple[Found, list[ET.Element]]],
               marks: Mapping[int, Sequence]) -> None:
    """Each boxed letter that stands over the start of a bar taken apart, on
    that bar: letters were put on their bars before there was a bar there
    (four letters of three server scans, refused as standing over no known
    bar; a mark stands most of all where a long rest ends).  Nothing where
    the letters would not then ascend through the piece."""
    from . import drawn

    want: dict[str, ET.Element] = {}
    for one, bars in cells:
        for mark in marks.get(one.page) or ():
            at = over_an_edge(mark, one)
            if at is not None:
                want[mark.text] = bars[at]
    held = {text: (measure, d) for measure in now for d, text in _letters(measure)}
    order = {id(m): k for k, m in enumerate(now)}
    after = {text: order[id(measure)] for text, (measure, _d) in held.items()}
    after.update((text, order[id(bar)]) for text, bar in want.items())
    ranked = sorted(after, key=drawn._rank)
    if any(after[b] <= after[a] for a, b in zip(ranked, ranked[1:])):
        return
    for text, bar in want.items():
        was, direction = held.get(text, (None, None))
        if was is bar:
            continue
        if was is not None:
            was.remove(direction)
        at = max((k + 1 for k, n in enumerate(bar) if n.tag in ("print", "attributes")), default=0)
        bar.insert(at, drawn._rehearsal(text))


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               pictures: Mapping, read: Callable | None = None, leave: Sequence[int] = (),
               items: Sequence[dict] = (), marks: Callable[[], Mapping[int, Sequence]] | None = None
               ) -> tuple[list[dict], list[tuple[int, int, int]], list[Found]]:
    """Put the rests in beside their bars.  Returns the doubts (their
    `measure` as the file now stands), (index of the measure the bars went
    before, how many, page) for each side that was given some, as
    `drawn_bars.Written.put_in`, and what was written.  `items`, the words
    beside the staff, are moved here.  `marks`: the boxed letters found in the
    pictures, page by page (`drawn.letters_in_picture`); each that stands over
    the start of one of the bars taken apart is put on it.  Asked for only
    where there is such a bar."""
    from . import drawn_bars, dropped_bars

    seen = found(tree, spans, readings, pictures, read or rest_counts.count_over, leave)
    if not seen:
        return [], [], []
    boxed = marks() if marks is not None else {}
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    durations = rest_counts._bar_durations(part)
    fresh: list[ET.Element] = []
    put: list[tuple[int, int, int]] = []
    done: list[Found] = []
    said: list[tuple[Found, ET.Element, str]] = []      # (what, the measure it is said of, how)
    moved_words: list[tuple[dict, ET.Element]] = []     # words that went to a rest with their bar
    cells: list[tuple[Found, list[ET.Element]]] = []    # the bar that begins at each of its edges
    serial = 1

    def ours(index: int) -> bool:
        return 0 <= index < len(measures) and (measures[index].get("id") or "").startswith(witness.PUT_IN)

    for one in seen:
        measure = measures[one.measure]
        before, after = one.rests_before, one.rests_after
        if before and ours(one.measure - 1):
            before = ()
        if after and ours(one.measure + 1):
            after = ()
        if not before and not after:
            continue
        if rest_counts._held(measure) is not None:
            continue
        notes = [n for n in measure.findall("note") if not _is_rest(n)]
        surplus = _surplus(measure, durations[one.measure]) if len(notes) == one.heads else None
        if surplus is None:
            said.append((one, measure, ""))
            continue
        for node in surplus:
            measure.remove(node)
        voice = next((n.findtext("voice") for n in notes if n.findtext("voice")), "1")
        at = one.music
        first = last = None
        rests: list[tuple[ET.Element, int | None, str]] = []
        if before:
            own = one.signs[at]
            moved = _take(measure, {"divisions", "key", "time", "clef", "staves"} - own)
            length = durations[one.measure]
            if "time" in own and one.measure:
                length = durations[one.measure - 1]
            bars, heads = _rest_bars(before, length, voice)
            first = bars[0]
            rests += zip(heads, before, ["after"] * len(heads))
            _give(first, moved)
            page = measure.find("print")
            if page is not None:
                measure.remove(page)
                first.insert(0, page)
            if _style(one.ends[at - 1]):
                line = ET.SubElement(bars[-1], "barline", location="right")
                ET.SubElement(line, "bar-style").text = _style(one.ends[at - 1])
                if _style(one.ends[-1]) is None and not after:      # the file had it after the music
                    for b in measure.findall("barline"):
                        if b.get("location", "right") == "right" and b.find("repeat") is None \
                                and b.findtext("bar-style") == _style(one.ends[at - 1]):
                            measure.remove(b)
            where = list(part).index(measure)
            for k, bar in enumerate(bars):
                part.insert(where + k, bar)
            fresh += bars
            put.append((one.measure, len(bars), one.page))
        if after:
            length, follows = durations[one.measure], one.measure + 1
            moved = []
            if one.signs[at + 1] and follows < len(measures) and not ours(follows):
                moved = _take(measures[follows], one.signs[at + 1])
                if any(n.tag == "time" for n in moved):
                    length = durations[follows]
            bars, heads = _rest_bars(after, length, voice)
            last = bars[0]
            rests += zip(heads, after, ["before"] * len(heads))
            _give(last, moved)
            _ends(measure, bars[-1], one.ends[at])
            where = list(part).index(measure) + 1
            for k, bar in enumerate(bars):
                part.insert(where + k, bar)
            fresh += bars
            put.append((follows, len(bars), one.page))
        known = _sort_directions(one, measure, first, last, items, moved_words)
        done.append(one)
        sides = [side for _head, _count, side in rests]
        if len(rests) == len(one.edges) - 2 and sides.count("after") == at:
            heads = [head for head, _count, _side in rests]
            cells.append((one, [*heads[:at], measure, *heads[at:]]))
            known = known or all(over_an_edge(mark, one) is not None
                                 for mark in _own_marks(measure, boxed.get(one.page) or ()))
        for head, count, side in rests:
            # the reading has no bar for it: whoever lines the two up steps over it
            head.set("id", f"{witness.PUT_IN}beside-{serial}")
            serial += 1
            said.append((one, head, f"{count or 0}{'?' if isinstance(count, rest_counts.ByOne) else ''}:{side}:{'' if known else 'mark'}"))
    now = part.findall("measure")
    order = {id(m): k for k, m in enumerate(now)}
    _put_marks(now, cells, boxed)
    if fresh:
        dropped_bars._renumber(now, {order[id(m)] for m in fresh})
        for item in items:
            if isinstance(item.get("measure"), int):
                item["measure"] = drawn_bars.shifted(item["measure"], put)
        for item, bar in moved_words:
            item["measure"] = order[id(bar)]
    return [_doubt(one, measure, order[id(measure)], how, part.get("id"))
            for one, measure, how in said], put, done


def _doubt(one: Found, measure: ET.Element, index: int, how: str, part: str | None) -> dict:
    base = {"page": one.page, "part": part, "staff": None, "measure": index,
            "number": measure.get("number")}
    if not how:
        counts = [c for c in (*one.rests_before, *one.rests_after)]
        rests = " and ".join(f"a rest of {c} bars" if c else "a rest of many bars whose number was "
                             "not read" for c in counts)
        side = "before" if one.rests_before else "after"
        return {**base, "kind": rest_counts.UNREAD, "resolved": "",
                "suggestions": [f"{rests} {side} this bar"],
                "detail": f"the original prints {rests} {side} the music of this bar, in line "
                          f"{one.line} of page {one.page}, and the first engine ran it into the "
                          "bar; the bar's notes are not the ones printed there, so it was not "
                          "taken apart and the bars after it are numbered too low"}
    count, side, mark = how.split(":")
    by_one, count = count.endswith("?"), count.rstrip("?")
    look = "  The rehearsal mark was left on the bar of music: look which of the two it stands over" \
        if mark else ""
    if count == "0":
        return {**base, "kind": rest_counts.UNREAD, "resolved": "",
                "suggestions": ["set the rest's length to the number the original prints"],
                "detail": "the original prints a multi-bar rest here (a thick line across the "
                          f"staff), {'right before' if side == 'after' else 'right after'} a bar of "
                          "music the first engine had run it into, and its number could not be "
                          "read; the reading has one bar of rest, so every bar after this one is "
                          "numbered too low by the rest's length less one" + look}
    beside = "the bar after it" if side == "after" else "the bar before it"
    what = f"a rest of {count} bars" if int(count) > 1 else "a bar of rest"
    return rest_counts.asked({**base, "kind": rest_counts.KIND, "resolved": rest_counts.RESOLVED,
            "suggestions": ["no rest here, as the first engine wrote it"],
            "detail": f"{what}: the original prints it between two barlines of its own, and the "
                      f"first engine had run it into {beside}, whose notes are as they were.  "
                      "Nothing else checks the number: look at it" + look}, rest_counts.ByOne(count) if by_one else None)


def settle(doubts: Sequence, done: Sequence[Found], put: Sequence[tuple[int, int, int]]) -> None:
    """What was said before of these rests is answered: that a line shows a
    rest with no sign, that a page is so many bars short and these are as
    many, that two printed bars are held as one.  The doubts' bars have been
    moved already.

    A count alone answers only what names no place: a page one bar short "at
    the end of line 8" was settled by a rest that came in on line 1, and the bar
    stayed lost with nothing said (2027-01-01)."""
    from . import drawn_bars

    for page in {one.page for one in done}:
        here = [one for one in done if one.page == page]
        cells = sum(len(one.rests_before) + len(one.rests_after) for one in here)
        at = {drawn_bars.shifted(one.measure, put) for one in here}
        lines = [one.line for one in here]
        for doubt in doubts:
            if doubt.resolved or doubt.page != page:
                continue
            text = doubt.detail or ""
            line, short = ON_LINE.search(text), SHORT_BY.search(text)
            named = {int(number) for number in re.findall(r"\bline (\d+)", text)}
            if short and named and not named & set(lines):
                continue
            if line and int(line[1]) in lines or short and int(short[1]) == cells \
                    or HELD_AS_ONE in text and doubt.measure in at:
                doubt.resolved = ANSWERED


def not_said(doubts: Sequence, fields: Sequence[dict]) -> list[dict]:
    """`fields` without the rests left as they were on a line that is said
    already to show one the first engine has no sign for."""
    lines = {(d.page, int(m[1])) for d in doubts if not d.resolved
             for m in [ON_LINE.search(d.detail or "")] if m}
    out = []
    for one in fields:
        here = re.search(r"in line (\d+) of page (\d+)", one["detail"])
        if here is None or (int(here[2]), int(here[1])) not in lines:
            out.append(one)
    return out
