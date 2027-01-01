"""The signs and words that say where to go on: segno, coda, D.S., D.C., Fine.

They are few on a page and each changes the order the whole piece is played
in, so none may be wrong in silence.  Two things were (2027-01-01): the first
engine calls a rehearsal number in a circle a coda and a count over a rest a
segno (48 in one score, 39 on 18 other pieces), and the small signs of a
percussion part it does not see at all, while the words beside them ("Dal
Segno") were left in a page's list of unread texts.

* A sign the engine wrote is held against the sign's own shape (`likeness`,
  free fonts' outlines in `jump_shapes`).  One that is something else is taken
  out, and that is said (`as_printed`).
* The page is searched for the two shapes.  A coda is an oval cut in four: its
  four white fields are what nothing else over a staff has.  A segno is an S
  with a stroke through it and a dot on either side.  One the reading lacks is
  written where the original has another sign or word that sends a player on,
  and is asked about where it stands alone.
* Words are known by their letters (`order`): there are few of them.
* A "Dal Segno" with no segno before it, or a "To Coda" with no coda after it,
  is said (`unanswered`): it would be played from the beginning.
"""

from __future__ import annotations

import base64
import re
from functools import lru_cache
from typing import Any, Iterable, Mapping, NamedTuple, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import digits, witness

KIND = "playing-order"
SIGNS = ("segno", "coda")
CLASS = {"repeatMark_segno": "segno", "repeatMark_coda": "coda"}
DARK = 140
# The likeness of the signs looked at on 162 pages.  Codas 0.75 (copied by
# hand, photographed) to 0.95, each with its four fields; numbers in a circle
# 0.1 to 0.62, a count over a rest up to 0.82, all with two at most.  Segnos
# 0.76 to 0.82; counts up to 0.75.
FIELDS, CODA, SEGNO = 3, 0.70, 0.76
# The same for one nothing but its shape speaks for.
CODA_ALONE, SEGNO_ALONE = 0.80, 0.80
SMALL, LARGE, OVER = 1.1, 5.0, 9.0          # staff spaces: its height, and how far over the staff


@lru_cache(maxsize=1)
def _known() -> list[tuple[str, np.ndarray]]:
    from .jump_shapes import SHAPES

    size = digits.SIZE
    return [(name, digits._vector(np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))
                                  [:size * size].reshape(size, size)).ravel())
            for _font, name, packed in SHAPES]


class Like(NamedTuple):
    segno: float
    coda: float
    fields: int                             # white fields closed in by ink

    def sign(self, segno: float = SEGNO, coda: float = CODA) -> str | None:
        if self.fields >= FIELDS and self.coda >= coda:
            return "coda"
        if self.segno >= segno and self.segno > self.coda:
            return "segno"
        return None


def likeness(ink: np.ndarray) -> Like:
    """How like each sign some ink (True where dark) is."""
    from scipy import ndimage

    vector = digits._vector(digits.shape_of(ink)).ravel()
    best = {"segno": -1.0, "coda": -1.0}
    for name, known in _known():
        best[name] = max(best[name], float(vector @ known))
    labels, _n = ndimage.label(~np.pad(ink, 2))
    fields = sum(1 for size in np.bincount(labels.ravel())[1:] if size >= 3) - 1
    return Like(best["segno"], best["coda"], max(0, fields))


class Seen(NamedTuple):
    sign: str
    box: tuple[float, float, float, float]
    like: Like


def _with_dots(labels: np.ndarray, boxes: list, k: int) -> np.ndarray:
    """A piece of ink with the small pieces at its sides: a segno's dots."""
    ys, xs = boxes[k]
    tall, wide = ys.stop - ys.start, xs.stop - xs.start
    x0, x1 = max(0, xs.start - wide // 3), min(labels.shape[1], xs.stop + wide // 3)
    there = labels[ys, x0:x1]
    keep = there == k + 1
    for other in np.unique(there):
        if other in (0, k + 1):
            continue
        oy, ox = boxes[other - 1]
        if oy.stop - oy.start < 0.3 * tall and ox.stop - ox.start < 0.4 * wide \
                and ox.start >= x0 and ox.stop <= x1 and oy.start >= ys.start and oy.stop <= ys.stop:
            keep |= there == other
    return keep


def search(gray: np.ndarray, staves: Sequence[tuple[float, float]]) -> list[Seen]:
    """Every segno and coda over a staff of a page, by its shape alone."""
    from scipy import ndimage

    if not staves:
        return []
    space = float(np.median([(bottom - top) / 4 for top, bottom in staves])) or 1.0
    labels, _n = ndimage.label(gray < DARK, structure=np.ones((3, 3), dtype=int))
    boxes = ndimage.find_objects(labels)
    out = []
    for k, (ys, xs) in enumerate(boxes):
        tall, wide = ys.stop - ys.start, xs.stop - xs.start
        if not (SMALL * space < tall < LARGE * space and 0.6 * tall < wide < 1.3 * tall):
            continue
        middle = (ys.start + ys.stop) / 2
        if not any(0 < top - middle < OVER * space for top, _bottom in staves):
            continue
        ink = labels[ys, xs] == k + 1
        if not 0.08 < ink.mean() < 0.65:
            continue
        like = likeness(ink)
        sign = like.sign(segno=2.0, coda=CODA_ALONE)
        if sign is None and like.segno > 0.6 and like.fields < FIELDS:
            whole = _with_dots(labels, boxes, k)
            if whole.shape[1] > wide and whole[:, :1].size:
                like = likeness(whole)
                sign = like.sign(segno=SEGNO_ALONE, coda=2.0)
        if sign is not None:
            out.append(Seen(sign, (xs.start, ys.start, xs.stop, ys.stop), like))
    return out


def at_box(gray: np.ndarray, box: Sequence[float]) -> Like:
    """How like the signs the ink in an engine's box is: its largest piece, or
    all the pieces that have their middle in it, whichever is more like one."""
    from scipy import ndimage

    x0, y0, x1, y1 = box
    more = 0.35 * max(x1 - x0, y1 - y0)
    left, top = int(max(0, x0 - more)), int(max(0, y0 - more))
    labels, n = ndimage.label(gray[top:int(y1 + more), left:int(x1 + more)] < DARK,
                              structure=np.ones((3, 3), dtype=int))
    boxes = ndimage.find_objects(labels)
    mine = [k for k, (ys, xs) in enumerate(boxes)
            if x0 <= (xs.start + xs.stop) / 2 + left <= x1 and y0 <= (ys.start + ys.stop) / 2 + top <= y1]
    if not mine:
        return Like(-1.0, -1.0, 0)
    largest = max(mine, key=lambda k: int((labels[boxes[k]] == k + 1).sum()))
    tries = [np.isin(labels, [k + 1 for k in mine]), labels[boxes[largest]] == largest + 1,
             _with_dots(labels, boxes, largest)]
    found = [likeness(ink) for ink in tries]
    return next((like for like in found if like.sign() is not None), max(found, key=lambda l: max(l[:2])))


# ------------------------------------------------------------------ the words

_ORDERS = [
    (re.compile(r"(?:to|al) coda(?: (?:2nd|second|last) time(?: only)?)?"), "to-coda"),
    (re.compile(r"(?:dal segno|d ?s)(?: al? (?:coda|fine))?"), "dal-segno"),
    (re.compile(r"(?:da capo|d ?c)(?: al? (?:coda|fine))?"), "da-capo"),
    (re.compile(r"(?:al )?fine"), "fine"), (re.compile(r"coda"), "coda"), (re.compile(r"segno"), "segno")]
_ANY = re.compile(r"\b(?:coda|segno|fine|da capo|d ?s al|d ?c al|d s|d c)\b")


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def order(text: str) -> str | None:
    """Which order a line of words is, where it is one and nothing else."""
    said = _plain(text)
    return next((name for pattern, name in _ORDERS if pattern.fullmatch(said)), None)


def speaks_of(text: str) -> bool:
    """Whether words read off a page have to do with the playing order."""
    return _ANY.search(_plain(text)) is not None


def cleaned(text: str) -> str | None:
    """A line read off a picture without the sign before or after it, which
    comes back as a figure or a letter ("4 Coda"); None where what is left is
    no order whole, or is too short to be sure of."""
    words = text.split()
    for first, last in ((0, 0), (1, 0), (0, 1)):
        part = words[first:len(words) - last]
        if (first and len(words[0]) > 2) or (last and len(words[-1]) > 2) or not part:
            continue
        said = " ".join(part)
        if order(said) is not None and sum(c.isalpha() for c in said) >= 4:
            return said
    return None


# -------------------------------------------------------------- in the reading


def _meet(a: Sequence[float], b: Sequence[float]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _written(measure: ET.Element, sign: str) -> list[ET.Element]:
    return [d for d in measure.findall("direction") if d.find(f"direction-type/{sign}") is not None]


def _take_out(measure: ET.Element, sign: str) -> None:
    for direction in _written(measure, sign):
        for kind in list(direction.findall("direction-type")):
            if kind.find(sign) is not None:
                direction.remove(kind)
        for sound in direction.findall("sound"):
            sound.attrib.pop(sign, None)
        if direction.find("direction-type") is None:
            measure.remove(direction)


def _put_in(measure: ET.Element, sign: str) -> None:
    made = ET.Element("direction", {"placement": "above"})
    ET.SubElement(ET.SubElement(made, "direction-type"), sign)
    ET.SubElement(made, "sound", {sign: sign})
    children = list(measure)
    at = next((k for k, c in enumerate(children) if c.tag in ("note", "forward", "backup", "direction")), len(children))
    measure.insert(at, made)


def _orders(part: ET.Element) -> list[tuple[int, str]]:
    """(bar, what it says) of every sign and word of a part, in order."""
    out = []
    for index, measure in enumerate(part.findall("measure")):
        for sign in SIGNS:
            out += [(index, sign)] * bool(_written(measure, sign))
        for words in measure.iterfind("direction/direction-type/words"):
            said = order(words.text or "")
            if said is not None and (index, said) not in out:
                out.append((index, said))
    return out


def _bars(part: ET.Element, which: Iterable[int]) -> str:
    bars = part.findall("measure")
    named = [bars[k].get("number") or str(k + 1) for k in sorted(set(which))]
    return ("bar " if len(named) == 1 else "bars ") + ", ".join(named)


def _doubt(part: ET.Element, which: Iterable[int], page: int | None, detail: str,
           suggestions: Sequence[str] = (), resolved: str = "") -> dict[str, Any]:
    first = min(which)
    return {"kind": KIND, "page": page, "part": part.get("id"), "measure": first,
            "number": part.findall("measure")[first].get("number"), "detail": detail,
            "suggestions": list(suggestions), "resolved": resolved}


def unread(page: int, part: ET.Element, measure: int, text: str, placement: str) -> dict[str, Any]:
    """The doubt for words about the playing order that were not surely read."""
    return {**_doubt(part, [measure], page,
                     f"the original has \u201c{text}\u201d, or nearly that, {placement} the staff here: it says where to go on "
                     f"from, and it was not read surely enough to write", [f"write in {text!r}"]),
            "text": text, "written": False, "placement": placement}


def as_printed(tree: ET.ElementTree, spans: Sequence, pictures: Mapping[int, tuple[dict, np.ndarray]]
               ) -> tuple[list[dict[str, Any]], set[tuple[str, int]]]:
    """The segnos and codas of a reading set to what the original shows:
    (what was done or is in doubt, the bars (part, bar) of the signs that are
    in doubt).  `pictures` are `repeat_ink.load`'s."""
    from . import staff_text

    staves = witness._staves(tree)
    wrong: dict[tuple[str, str], list[tuple[int, int]]] = {}
    unsure: dict[tuple[str, str], list[tuple[int, int]]] = {}
    lacks: dict[tuple[str, str], list[tuple[int, int]]] = {}
    parts = {part.get("id"): part for part in tree.getroot().findall("part")}
    for span in spans:
        held = pictures.get(span.page)
        here = range(span.first_measure, span.first_measure + span.measures)
        on = witness.staves_on(staves, span)
        mine = list(dict.fromkeys(part for part, _number in on))
        if held is None:
            for part in mine:
                bars = part.findall("measure")
                for index in here:
                    for sign in SIGNS:
                        if index < len(bars) and _written(bars[index], sign):
                            unsure.setdefault((part.get("id"), sign), []).append((index, span.page))
            continue
        reading, gray = held
        bars_seen = staff_text.bars_of(tree, span, reading)
        rows = sorted({(round(b.box[1], 1), round(b.box[3], 1)) for b in bars_seen})
        drawn = search(gray, rows)
        boxes: dict[str, list[tuple[tuple[str, int] | None, bool]]] = {}     # sign -> (its bar, whether it is one)
        for bar in bars_seen:
            for token in bar.tokens:
                sign = CLASS.get(str(staff_text._value(token, "cls") or ""))
                box = staff_text._box(token) if sign else None
                if box is None:
                    continue
                known = bar.measure is not None and bar.row is not None and bar.row < len(on)
                boxes.setdefault(sign, []).append((
                    (on[bar.row][0].get("id"), bar.measure) if known else None,
                    at_box(gray, box).sign() == sign or any(one.sign == sign and _meet(one.box, box) for one in drawn)))
        for part in mine:
            bars = part.findall("measure")
            for index in here:
                for sign in SIGNS:
                    if index >= len(bars) or not _written(bars[index], sign):
                        continue
                    every = boxes.get(sign, [])
                    # Which box a sign of the reading came from is known by its
                    # bar, or where all the page's boxes say the same.
                    its = [good for bar, good in every if bar == (part.get("id"), index)] or [good for _bar, good in every]
                    if its and all(its):
                        continue
                    which = wrong if its and not any(its) else unsure
                    which.setdefault((part.get("id"), sign), []).append((index, span.page))
        for seen in drawn:
            line = staff_text.Printed(text=seen.sign, box=tuple(float(v) for v in seen.box), size=0.0)
            row, above, _gap = staff_text.staff_near(line, rows, over=True)
            bar = staff_text.bar_at(line, rows[row], bars_seen, rehearsal=True) if row is not None and above else None
            if bar is None or bar.measure is None or bar.row is None or bar.row >= len(on):
                continue
            part = on[bar.row][0]
            bars = part.findall("measure")
            near = [k for k in (bar.measure - 1, bar.measure, bar.measure + 1) if 0 <= k < len(bars)]
            if any(_written(bars[k], seen.sign) and (k, span.page) not in wrong.get((part.get("id"), seen.sign), [])
                   for k in near):
                continue
            # Printed once over the whole system: the first part has it.
            lacks.setdefault((part.get("id"), seen.sign), []).append((bar.measure, span.page))
    out = []
    for (name, sign), found in wrong.items():
        part = parts[name]
        for index, _page in found:
            _take_out(part.findall("measure")[index], sign)
        bars = [index for index, _page in found]
        out.append(_doubt(part, bars, found[0][1],
                          f"a {sign} was read at {_bars(part, bars)}, and what the original has there does not have that sign's "
                          f"shape (most often a number, in a circle or over a rest): taken out",
                          resolved="set to what the original shows"))
    for (name, sign), found in lacks.items():
        part = parts[name]
        bars = sorted({index for index, _page in found})
        measures = part.findall("measure")
        sends = {said for _bar, said in _orders(part)} | {s for (n, s) in lacks if n == name}
        needed = {"segno": {"dal-segno"}, "coda": {"to-coda", "dal-segno", "da-capo"}}[sign]
        # (a coda sign stands twice: where the player leaves and where they go on)
        twice = sign == "coda" and len(bars) + sum(said == "coda" and at not in bars for at, said in _orders(part)) > 1
        if sends & needed or twice:
            for index in bars:
                _put_in(measures[index], sign)
            out.append(_doubt(part, bars, found[0][1], f"a {sign} the original has at {_bars(part, bars)} had been missed: "
                              f"written in by its shape", resolved="written as the original prints it"))
        else:
            out.append(_doubt(part, bars, found[0][1],
                              f"what the original has over {_bars(part, bars)} has the shape of a {sign}, and nothing else in "
                              f"this part says to go there: it was not written", [f"write a {sign} there"]))
    for (name, sign), found in unsure.items():
        part = parts[name]
        bars = [index for index, _page in found]
        out.append(_doubt(part, bars, found[0][1],
                          f"a {sign} was read at {_bars(part, bars)}, and where it stands on the original could not be found "
                          f"again: see whether it is there"))
    return out, {(name, index) for (name, _sign), found in unsure.items() for index, _page in found}


def unended(tree: ET.ElementTree, page_of=lambda measure: None) -> list[dict[str, Any]]:
    """A repeat that opens and that no later sign ends before the next opens,
    or before the last bar.  No page prints that: one of its signs is lost,
    or the one that opens it is none (2027-01-01: 15 times in 11 readings of
    real pieces, and none of them said).  Once for a score's parts."""
    out, told = [], set()
    for part in tree.getroot().findall("part"):
        measures, opened = part.findall("measure"), None
        ends = []
        for index, measure in enumerate(measures):
            if measure.find("barline/repeat[@direction='forward']") is not None:
                if opened is not None:
                    ends.append((opened, index))
                opened = index
            if measure.find("barline/repeat[@direction='backward']") is not None:
                opened = None
        if opened is not None:
            ends.append((opened, None))
        for first, again in ends:
            if (first, again) in told:
                continue
            told.add((first, again))
            before = "the next one opens at " + _bars(part, [again]) if again is not None else "the last bar"
            out.append(_doubt(part, [first], page_of(first),
                              f"a repeat opens at {_bars(part, [first])} and the reading has no end of it before {before}: "
                              f"the sign that ends it was not read, or no repeat opens here; these bars are played once",
                              ["write the end of the repeat where it stands, or take this sign out"]))
    return out


#: The most bars a bracket over an ending is taken to run on to its repeat.
LONGEST = 16
_FIRST = re.compile(r"^\W*1\s*(?:[.,:]|st\b)", re.I)


def _brackets(measures: Sequence[ET.Element]) -> list[list]:
    """[first bar, last bar, its numbers] of each bracket; no numbers where
    the engine saw a bracket and could not name what stands in it ("x")."""
    out: list[list] = []
    for index, measure in enumerate(measures):
        for side in ("left", "right"):
            for line in measure.findall("barline"):
                for ending in line.findall("ending") if line.get("location", "right") == side else ():
                    if ending.get("type") == "start":
                        out.append([index, index, [int(n) for n in re.findall(r"\d+", ending.get("number") or "")]])
                    elif out:
                        out[-1][1] = index
    return out


def _clear(measures: Sequence[ET.Element]) -> None:
    for measure in measures:
        for line in measure.findall("barline"):
            for ending in line.findall("ending"):
                line.remove(ending)
            if not len(line) and not line.attrib.keys() - {"location"}:
                measure.remove(line)


def _bracket(measures: Sequence[ET.Element], first: int, last: int, numbers: Sequence[int]) -> None:
    from . import signs

    _clear(measures[first:last + 1])
    said = ",".join(map(str, numbers)) or "x"
    for index, side, kind in ((first, "left", "start"), (last, "right", "stop")):
        signs._into(signs._barline(measures[index], side), ET.Element("ending", {"number": said, "type": kind}))


def corners(tree: ET.ElementTree, spans: Sequence, pictures: Mapping[int, tuple[dict, np.ndarray]]
            ) -> dict[tuple[str, int], int]:
    """(part, bar) the engine gave a bracket -> the bar it begins at, where
    those differ: the corner of a bracket is printed a little before its
    barline, and the engine took the bar the corner stands over (2027-01-01: a
    rest of five bars went to the first time alone on one part, a bar of notes
    on another).  The barline nearest the corner is the bracket's."""
    from . import staff_text

    staves = witness._staves(tree)
    out: dict[tuple[str, int], int] = {}
    for span in spans:
        if span.page not in pictures:
            continue
        on = witness.staves_on(staves, span)
        seen = [bar for bar in staff_text.bars_of(tree, span, pictures[span.page][0])
                if bar.measure is not None and bar.row is not None and bar.row < len(on)]
        for bar in seen:
            for token in bar.tokens:
                box = staff_text._box(token) if str(staff_text._value(token, "cls") or "").startswith("ending") else None
                if box is None:
                    continue
                line = [other for other in seen if other.row == bar.row
                        and other.box[1] < bar.box[3] and bar.box[1] < other.box[3]]
                nearest = min(line, key=lambda other: abs(other.box[0] - box[0]))
                if nearest.measure > bar.measure:
                    out[(on[bar.row][0].get("id"), bar.measure)] = nearest.measure
    return out


def brackets(tree: ET.ElementTree, page_of=lambda measure: None,
             begins: Mapping[tuple[str, int], int] | None = None) -> list[dict[str, Any]]:
    """The brackets over first and second endings made whole, and said where
    they cannot be.

    The first engine writes each over one bar, whatever it is printed over:
    of 72 first brackets in the readings of real pieces 32 stopped short of
    their repeat, and the bars between were played both times; nine had a
    number it has no name for ("1-3.", "1.-2.", "1st", "1.Hus."), which it
    writes "x", and no player plays such a bar at all (2027-01-01).

    * A first bracket ends at its repeat sign: it is written on to the next
      one, past no repeat that opens and no other bracket.
    * It begins at the barline nearest its corner (`begins`, from `corners`).
    * One with no number is every time before the bracket that follows its
      repeat, or the time after the one before it.
    * A second bracket after a repeat with no first one is given it where the
      words in a bar before say "1.".
    What is left over is one question for each bracket."""
    parts = [(part, part.findall("measure")) for part in tree.getroot().findall("part")]
    back, opens = (
        {k for _part, measures in parts for k, m in enumerate(measures)
         if m.find(f"barline/repeat[@direction='{way}']") is not None} for way in ("backward", "forward"))
    out, told = [], set()
    for part, measures in parts:
        moved: set[int] = set()
        found = _brackets(measures)
        for one in found:
            first = (begins or {}).get((part.get("id"), one[0]), one[0])
            if one[0] < first and not any(first == other[0] for other in found) and not back & set(range(one[0], first)):
                was = one[:2]
                one[:2] = [first, max(first, one[1])]
                _clear(measures[was[0]:was[1] + 1])
                _bracket(measures, *one)
                moved.add(first)
        starts = {first for first, _last, _numbers in found}

        def repeat_of(first: int) -> int | None:
            for k in range(first, min(first + LONGEST, len(measures))):
                if k > first and (k in opens or k in starts):
                    return None
                if k in back:
                    return k
            return None

        def say(which: Sequence[int], detail: str, suggestion: str = "", resolved: str = "") -> None:
            if (which[0], which[-1]) not in told:
                told.add((which[0], which[-1]))
                out.append(_doubt(part, which, page_of(which[0]), detail, [suggestion] if suggestion else [], resolved))

        for i, one in enumerate(found):
            first, last, numbers = one
            end, before = repeat_of(first), found[i - 1] if i else None
            after = found[i + 1] if i + 1 < len(found) and end is not None and found[i + 1][0] == end + 1 else None
            guessed = False
            if not numbers:
                if before is not None and first - 1 in back and before[1] >= first - 1 and before[2]:
                    numbers = [max(before[2]) + 1]
                elif after is not None and after[2] and min(after[2]) > 1:
                    numbers = list(range(1, min(after[2])))
                else:
                    numbers, guessed = [1], after is None
            if 1 in numbers and end is not None and end > last:
                last = end
            if [first, last, numbers] != one or first in moved:
                was = one[:2]
                _bracket(measures, first, last, numbers)
                found[i] = [first, last, numbers]
                span = _bars(part, sorted({first, last}))
                if guessed:
                    say([first, last], f"the original has a bracket over {span} and the number in it was not read: written as the "
                        "first time's, and no bracket for another time was read after it",
                        "set the number of this bracket, and the bracket after it")
                    continue
                say([first, last], f"the bracket over {span} is time {', '.join(map(str, numbers))}"
                    + (" and runs to its repeat sign" if [first, last] != was else ""), "", "set to what the original shows")
            if 1 in numbers and end is None:
                say([first], f"a bracket for the first time stands at {_bars(part, [first])} and no end of a repeat was read "
                    "after it: these bars are played once", "write the end of the repeat where it stands")
            elif 1 in numbers and after is None:
                say([first], f"a bracket for the first time stands at {_bars(part, [first])} and none for the second was read "
                    "after its repeat", "write the second bracket where it stands")
            elif numbers and min(numbers) > 1 and first - 1 in back and not any(a <= first - 1 <= z for a, z, _n in found):
                begun = None
                for k in range(first - 1, max(-1, first - 1 - LONGEST), -1):
                    if k < first - 1 and k in back or k in starts:
                        break
                    if any(_FIRST.match((words.text or "").strip()) for words in measures[k].iterfind(
                            "direction/direction-type/words")):
                        begun = k
                        break
                    if k in opens:
                        break
                if begun is not None and min(numbers) == 2:
                    _bracket(measures, begun, first - 1, [1])
                    say([begun, first - 1], f"the bracket of the first time written over {_bars(part, sorted({begun, first - 1}))}: "
                        "the words there begin with its number, and the second one follows the repeat", "",
                        "set to what the original shows")
                else:
                    say([first], f"a bracket for time {', '.join(map(str, numbers))} stands at {_bars(part, [first])} and none for the "
                        "time before it was read: the bars that belong to that time alone are played every time",
                        "write the first bracket where it stands")
    return out


def unanswered(tree: ET.ElementTree, page_of=lambda measure: None, asked: Iterable[tuple[str, int]] = ()
               ) -> list[dict[str, Any]]:
    """A word that sends a player to a sign the reading does not have, and a
    sign nothing sends a player to.  Played as it is, the piece goes back to
    its beginning, never comes to its coda, or is played once straight
    through.  One doubt a part for each; `asked` are the bars (part, bar) a
    doubt already asks about a sign."""
    asked = set(asked)
    said = {part: _orders(part) for part in tree.getroot().findall("part")}
    every = sorted({one for orders in said.values() for one in orders})
    signs = {(index, sign) for part in said for index, measure in enumerate(part.findall("measure"))
             for sign in SIGNS if _written(measure, sign)}
    found: dict[tuple[str, str], tuple[ET.Element, list[int]]] = {}
    told = set()
    for part, orders in said.items():
        for index, what in orders:
            lost = (what == "dal-segno" and not any(sign == "segno" and at <= index for at, sign in signs)
                    or what == "to-coda" and not any(sign == "coda" and at > index for at, sign in signs)
                    or what == "segno" and not any(w == "dal-segno" and at >= index for at, w in every)
                    or what == "coda" and not any(w in ("to-coda", "dal-segno", "da-capo") and at != index for at, w in every))
            if lost and (part.get("id"), index) not in asked and (index, what) not in told:
                told.add((index, what))                   # a score has it over one staff, or over each
                found.setdefault((part.get("id"), what), (part, []))[1].append(index)
    out = []
    for (_name, what), (part, bars) in found.items():
        where = _bars(part, bars)
        words = [at for at, sign in every if sign == "coda" and at > bars[0] and at < len(part.findall("measure"))]
        detail, suggestion = {
            "dal-segno": (f"the original says at {where} to go back to the sign (segno), and the reading has no such sign before it: "
                          f"until it is written, this is played from the beginning", "write the segno where it stands"),
            "to-coda": (f"the original says at {where} to go on to the coda, and the reading has no coda sign after it"
                        + (f" (the word stands at {_bars(part, words[:1])})" if words else "")
                        + ": until it is written, the music is played straight on", "write the coda where it stands"),
            "segno": (f"a segno stands at {where}, and nothing that was read after it says to go back to it (D.S., Dal Segno): the "
                      f"music is played straight on", "write the D.S. where it stands"),
            "coda": (f"a coda stands at {where}, and nothing that was read says to go to it (To Coda, D.S., D.C.): the music is "
                     f"played straight on", "write the To Coda where it stands")}[what]
        out.append(_doubt(part, bars, page_of(bars[0]), detail, [suggestion]))
    return out
