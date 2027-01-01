"""Octave lines and octave clefs held against the figure the original prints.

An octave line read wrongly moves every note under it, and nothing shows it:
the bars add up and the drawing is as tidy as before.  Copisteria's detector
has no class for a pedal mark it is sure of, and boxes "Ped." with its bracket
as `octave_8b`.  On the 155 pieces of the owner's server it did so 44 times,
with a "dim. - -" once, and not one real line under a staff was among them;
"tr" and a tie came back as `octave_8a`.  A clef with a 15 over it came back
with an 8 on every line, and a plain clef with a boxed letter over it or an
"mp." under it with an 8 (2027-01-01).

The figure is there to be looked at.  `line_of` says what stands at the head
of a line and whether the line is drawn solid, `figure_by` what number stands
over or under a clef.  `lines_as_printed` takes an octave line with another
sign than an 8 or a 15 out of the file and puts its notes back where they are
printed; where the sign is a pedal's, a pedal line stands in its place.
`clefs_as_read` names the clef tokens anew, for `frame.clefs_as_printed`.

Figures: `NOTES.md`, "Pedal marks read as octave lines".
"""

from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from typing import NamedTuple

import numpy as np

from . import digits, frame, noteheads, rhythm, waved, witness

UNDONE = "octave line taken out: the original prints no 8 there"
UNSURE = "octave-line-unsure"
#: Half the height of a staff space at least, for a piece to be a sign.
TALL = 0.6
#: How like an 8 (or a 1 and a 5) a sign has to be (`digits.classify`).
LIKE = 0.62
#: A solid line is this long at least, in spaces, and this much of the box.
SOLID, SHARE = 2.5, 0.4
#: A clef this sure is not questioned where no figure can be made out.
SURE = 0.75
INK = 160
SHIFTS = {"octave_8a": 1, "octave_8b": -1, "octave_15a": 2, "octave_15b": -2}
_CLEF = re.compile(r"(clef_[GFC]\d)_(8|15)([ab])$")
_PITCHED = re.compile(r"clef_[GFC]\d(_(8|15)[ab])?$")
#: As like a number made out at another clef of the page as this, and it is
#: the same number.
SAME = 0.7


class Seen(NamedTuple):
    """What stands at the head of a line: "8", "15", "other" (a sign that is
    no such number) or "" (nothing), and whether its line is solid."""

    sign: str
    solid: bool


def _pieces(ink: np.ndarray, least: float) -> list[tuple[int, int, int, int, np.ndarray]]:
    """(x0, y0, x1, y1, ink) of each piece at least `least` tall, left to right."""
    from scipy import ndimage

    labels, count = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    out = []
    for k, where in enumerate(ndimage.find_objects(labels), 1):
        y, x = where
        if y.stop - y.start >= least:
            out.append((x.start, y.start, x.stop, y.stop, labels[where] == k))
    return sorted(out, key=lambda p: p[0])


def _number(pieces: Sequence[tuple], space: float) -> str:
    """"8" or "15" where the first piece is that number's, "other" where it
    is some other sign, "" where there is none."""
    if not pieces:
        return ""
    first = pieces[0]
    digit, score, _margin = digits.classify(first[4])
    wide, tall = first[2] - first[0], first[3] - first[1]
    if digit == 8 and score >= LIKE and wide <= 1.1 * tall:
        return "8"
    if digit == 1 and score >= LIKE and len(pieces) > 1:
        after = pieces[1]
        if after[0] - first[2] <= 0.5 * space and digits.classify(after[4])[0] == 5:
            return "15"
    if 1.1 * tall < wide <= 2.2 * tall:             # the two run together
        halves = digits.pieces(np.where(first[4], 0, 255).astype(np.uint8))
        if len(halves) == 2 and [digits.classify(h)[0] for h in halves] == [1, 5]:
            return "15"
    if wide <= 0.5 * tall and len(pieces) > 1:      # "(8)", a line that goes on
        after = _number(pieces[1:], space)
        if after in ("8", "15"):
            return after
    return "other"


def line_of(page: np.ndarray, box: Sequence[float], space: float) -> Seen:
    """What the ink of an octave line's box shows.  `page` is grey."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    room = int(round(0.3 * space))
    top, bottom = max(0, y0 - room), y1 + room
    body = page[top:bottom, max(0, x0):x1] < INK
    if not body.size:
        return Seen("", False)
    long = max(SOLID * space, SHARE * (x1 - x0))
    solid = any(_run(row) >= long for row in body)
    # the sign: the first few spaces, without the line that runs on from it
    head = page[top:bottom, max(0, x0 - room):x0 + int(4 * space)] < INK
    head = head.copy()
    for row in head:
        if _run(row) >= 1.6 * space:
            row[:] = _without_runs(row, 1.6 * space)
    return Seen(_number(_pieces(head, TALL * space), space), solid)


def _edges(row: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    step = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
    return np.nonzero(step == 1)[0], np.nonzero(step == -1)[0]


def _run(row: np.ndarray) -> int:
    begin, end = _edges(row)
    return int((end - begin).max()) if begin.size else 0


def _without_runs(row: np.ndarray, least: float) -> np.ndarray:
    out = row.copy()
    for a, b in zip(*_edges(row)):
        if b - a >= least:
            out[a:b] = False
    return out


def figure_by(page: np.ndarray, box: Sequence[float], top: float, foot: float,
              over: bool, space: float) -> str:
    """The number over (`over`) or under a clef whose staff runs from `top`
    to `foot`: "8", "15", or "" where none can be made out."""
    return _figure_at(page, box, top, foot, over, space)[0]


def _figure_at(page: np.ndarray, box: Sequence[float], top: float, foot: float,
               over: bool, space: float) -> tuple[str, tuple[int, int, int, int] | None]:
    """`figure_by`, and where on the page the number stands."""
    x0, x1 = box[0] - 0.2 * space, box[2] + 0.4 * space
    if over:
        y0, y1 = top - 4 * space, top - 0.6 * space
    else:
        y0, y1 = foot + 0.6 * space, foot + 4 * space
    y0, y1, x0, x1 = (max(0, int(round(v))) for v in (y0, y1, x0, x1))
    crop = page[y0:y1, x0:x1] < INK
    if not crop.size:
        return "", None
    middle = (box[0] + box[2]) / 2 - x0
    near = [p for p in (_cut_free(p, over, space) for p in _pieces(crop, TALL * space))
            if p[3] - p[1] <= 1.7 * space and p[1] > 0 and p[3] < crop.shape[0]
            and p[0] - 1.2 * space <= middle <= p[2] + 1.2 * space]
    for k, piece in enumerate(near):
        # a bar number may stand beside it: the number has to be the clef's
        found = _number(near[k:], space)
        if found in ("8", "15"):
            own = near[k:k + len(found)]
            return found, (x0 + min(p[0] for p in own), y0 + min(p[1] for p in own),
                           x0 + max(p[2] for p in own), y0 + max(p[3] for p in own))
    return "", None


def _alike(page: np.ndarray, model: np.ndarray, x: float, y: float, space: float) -> float:
    """How like `model` (grey) the page is with its corner near (x, y): the
    best correlation within half a space."""
    best, room = 0.0, max(1, int(round(0.5 * space)))
    high, wide = model.shape
    want = model - model.mean()
    size = float(np.sqrt((want * want).sum()))
    for a in range(int(round(y)) - room, int(round(y)) + room + 1):
        for b in range(int(round(x)) - room, int(round(x)) + room + 1):
            if a < 0 or b < 0:
                continue
            here = page[a:a + high, b:b + wide]
            if here.shape != model.shape:
                continue
            have = here - here.mean()
            power = float(np.sqrt((have * have).sum()))
            if size and power:
                best = max(best, float((want * have).sum()) / (size * power))
    return best


def _same_figure(page: np.ndarray, clefs: Sequence[tuple], space: float) -> dict[int, str]:
    """`id` of each clef token whose number was not made out -> the number,
    where the ink at that place is the ink of a number made out at another
    clef of the page.  `clefs`: (token, staff, number, its place or None)."""
    gray = page.astype(np.float32)
    out = {}
    for token, staff, found, _at in clefs:
        if found:
            continue
        likes: dict[str, float] = {}
        for other, ground, number, at in clefs:
            if at is None or _plain(other)[:2] != _plain(token)[:2]:
                continue
            x0, y0, x1, y1 = at
            like = _alike(gray, gray[y0:y1, x0:x1],
                          x0 + (_middle_of(token) - _middle_of(other)),
                          y0 + (staff[0] - ground[0]), space)
            likes[number] = max(like, likes.get(number, 0.0))
        if likes:
            number = max(likes, key=lambda n: likes[n])
            token["like"] = round(likes[number], 2)
            if likes[number] >= SAME:
                out[id(token)] = number
    return out


def _plain(token: dict) -> str:
    return witness._detected(token).split("_")[1]


def _middle_of(token: dict) -> float:
    return (token["box"][0] + token["box"][2]) / 2


def _cut_free(piece: tuple, over: bool, space: float) -> tuple:
    """A piece as tall as no number is a number that touches its clef: the
    end of it away from the clef, cut at the thinnest row by it."""
    x0, y0, _x1, y1, ink = piece
    if y1 - y0 <= 1.7 * space:
        return piece
    a, b = int(0.8 * space), int(1.5 * space)
    rows = ink.sum(axis=1)
    thin = (rows if over else rows[::-1])[a:b]
    at = a + int(np.nonzero(thin <= thin.min() + 1)[0][-1])     # the last: a 5 is thin too
    own = np.zeros_like(ink)
    own[slice(None, at) if over else slice(len(ink) - at, None)] = \
        ink[slice(None, at) if over else slice(len(ink) - at, None)]
    ys, xs = np.nonzero(own)
    if not ys.size:
        return piece
    return (x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1,
            y0 + int(ys.max()) + 1, own[ys.min():ys.max() + 1, xs.min():xs.max() + 1])


def _space(page: np.ndarray, reading: dict) -> float | None:
    heads = waved._heads(reading)
    return waved._space(page, heads) if heads else None


def _staff(token: dict, reading: dict, space: float) -> tuple[float, float] | None:
    """(top, bottom line) of the staff a clef stands on: by the barlines of
    the page as tall as a staff beside it, or else by the heads."""
    x0, y0, x1, y1 = token["box"]
    beside = []
    for other in reading["tokens"].values():
        if isinstance(other, dict) and "box" in other \
                and str(witness._value(other, "cls") or "").startswith("barLine_") \
                and witness._real(other) >= witness.REAL:
            _a, top, _b, foot = other["box"]
            if abs(foot - top - 4 * space) <= 0.8 * space \
                    and min(foot, y1) - max(top, y0) >= 0.7 * (foot - top):
                beside.append((top, foot))
    if not beside:
        beside = [(foot - 4 * space, foot) for foot in
                  (waved._foot(t, space) for t in waved._heads(reading))
                  if y0 - 0.5 * space <= foot - 2 * space <= y1 + 0.5 * space]
    if not beside:
        return None
    return sorted(beside)[len(beside) // 2]


def clefs_as_read(reading: dict, page: np.ndarray) -> int:
    """Name each octave clef of a page by the number the original prints at
    it; how many were named anew.  One the detector itself was not sure of,
    with no number to be made out, is a plain clef.  A clef whose number was
    made out carries it (`figure`).  In place.

    A number too damaged to make out on its own is held against the numbers
    made out at the page's other clefs (`_same_figure`), at a clef the
    detector took for a plain one too: on three damaged pictures of one
    page's kind seven lines of eighteen had lost a 15 or got an 8 for it, and
    stood one or two octaves wrong without a word (2027-01-02)."""
    every = [t for t in reading["tokens"].values() if isinstance(t, dict) and "box" in t
             and _PITCHED.match(witness._detected(t))]
    clefs = [t for t in every if _CLEF.match(witness._detected(t))]
    space = _space(page, reading) if clefs else None
    if not space:
        return 0
    seen = []
    for token in every:
        staff = _staff(token, reading, space)
        if staff is None:
            continue
        match = _CLEF.match(witness._detected(token))
        found, at = _figure_at(page, token["box"], *staff, match[3] == "a", space) \
            if match else ("", None)
        seen.append((token, staff, found, at))
    same = _same_figure(page, seen, space)
    sides = {match[3] for token, _staff_, found, _at in seen if found
             for match in [_CLEF.match(witness._detected(token))]}
    changed = 0
    for token, _ground, found, _at in seen:
        match = _CLEF.match(witness._detected(token))
        found = found or same.get(id(token), "")
        if found:
            token["figure"] = found
        if match is None and not (found and len(sides) == 1):
            continue
        if match and found == match[2]:
            continue
        plain = match[1] if match else witness._detected(token)
        if found:
            name = f"{plain}_{found}{match[3] if match else min(sides)}"
        elif witness._confidence(token) < SURE:
            name = plain
        else:
            continue
        token["cls"] = {**token["cls"], "v": name, "det": name}
        changed += 1
    return changed


def boxes_as_read(seen: dict[int, list], readings: Mapping[int, dict],
                  images: Mapping[int, object]) -> dict[int, list]:
    """The detector's (class, box) by page, without the octave lines that are
    none in print and with each octave clef named by its number."""
    out = dict(seen)
    for number, boxes in seen.items():
        reading, image = readings.get(number), images.get(number)
        if not reading or image is None or not any(
                name.startswith("octave_") or _CLEF.match(name) for name, _box in boxes):
            continue
        page = noteheads._picture(image)
        clefs_as_read(reading, page)
        space = _space(page, reading)
        now = {tuple(t["box"]): witness._detected(t) for t in reading["tokens"].values()
               if isinstance(t, dict) and "box" in t and "clef_" in witness._detected(t)}
        out[number] = [
            (now.get(tuple(box), name) if _CLEF.match(name) else name, box)
            for name, box in boxes
            if not (space and name in SHIFTS and not _printed(line_of(page, box, space)))]
    return out


def _octaves(token: dict) -> int:
    return SHIFTS.get(str(witness._value(token, "cls") or ""), 0)


def _covers(token: dict, head: dict, space: float) -> bool:
    """As Copisteria's writer has it: a note is under a line from a space
    before its box to a space after."""
    return token["box"][0] - space <= waved._middle(head) <= token["box"][2] + space


def _shift_before(measure: ET.Element, note: ET.Element, number: int) -> ET.Element | None:
    at = list(measure).index(note)
    for element in reversed(list(measure)[:at]):
        if element.tag == "direction" and _mine(element, number):
            node = element.find("direction-type/octave-shift")
            if node is not None and node.get("type") in ("up", "down"):
                return element
        elif element.tag == "note" and element.find("grace") is None:
            return None
    return None


def _shift_after(measure: ET.Element, note: ET.Element, number: int) -> ET.Element | None:
    at = list(measure).index(note)
    for element in list(measure)[at + 1:]:
        if element.tag == "direction" and _mine(element, number):
            node = element.find("direction-type/octave-shift")
            if node is not None and node.get("type") == "stop":
                return element
        elif element.tag == "note" and element.find("chord") is None:
            return None
    return None


def _mine(direction: ET.Element, number: int) -> bool:
    return (direction.findtext("staff") or "1").strip() == str(number)


def _has_pedal(measures: Sequence[ET.Element], number: int) -> bool:
    return any(_mine(d, number) for m in measures for d in m.findall("direction")
               if d.find("direction-type/pedal") is not None)


def _pedalled(direction: ET.Element, kind: str) -> None:
    holder = direction.find("direction-type")
    for child in list(holder):
        holder.remove(child)
    ET.SubElement(holder, "pedal", {"type": kind, "line": "yes"})
    direction.set("placement", "below")


def lines_as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
                     images: Mapping[int, object]) -> list[dict]:
    """Take each octave line out of the file that the original prints as
    something else, and put its notes back.  Changes `tree`; returns the
    fields of a resolved doubt a bar where that begins, and of an open one
    where the bar could not be lined up."""
    staves = witness._staves(tree)
    if not staves or tree.getroot().find(".//octave-shift") is None:
        return []
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    out: list[dict] = []
    for span in spans:
        reading, image = readings.get(span.page), images.get(span.page)
        if not reading or image is None or not any(
                _octaves(t) for t in reading["tokens"].values() if isinstance(t, dict)):
            continue
        page = noteheads._picture(image)
        space = _space(page, reading)
        bars = space and witness.tokens_by_bar(
            reading, len(staves), witness.printed_bars(
                staves[0][0], span.first_measure, span.measures),
            witness.staves_on(staves, span))
        if not bars:
            out += _unlined(reading, page, space, _lines_begun(staves, span), span.page)
            continue
        for row, (part, number) in enumerate(staves):
            mine = {i: tokens for (r, i), tokens in bars.items() if r == row}
            lines = [(i, t) for i, tokens in sorted(mine.items()) for t in tokens
                     if _octaves(t) and "box" in t]
            for _begun, token in lines:
                token["line"] = _line_of(token, mine, space)
            for begun, token in lines:
                out += _one(token, begun, lines, mine, part, number, divisions[id(part)],
                            page, space, span, sum(1 for p, _n in staves if p is part) > 1)
                # what is undone no longer moves the notes of the next one
    return out


def _lines_begun(staves: Sequence, span) -> list[tuple]:
    """(part, staff, several, measures, index) of each octave line that
    begins on a page of the file."""
    out = []
    for part, number in staves:
        measures = part.findall("measure")
        several = sum(1 for p, _n in staves if p is part) > 1
        for index in range(span.first_measure,
                           min(span.first_measure + span.measures, len(measures))):
            out += [(part, number, several, measures, index)
                    for d in measures[index].findall("direction") if _mine(d, number)
                    for node in d.findall("direction-type/octave-shift")
                    if node.get("type") in ("up", "down")]
    return out


def _printed(seen: Seen) -> bool:
    """Whether what was seen leaves the line an octave line."""
    return seen.sign in ("8", "15") or not seen.sign and not seen.solid


def _unlined(reading: dict, page: np.ndarray, space: float | None, lines: Sequence[tuple],
             number_of_page: int) -> list[dict]:
    """A page whose bars could not be lined up: where no octave sign on it is
    one in print, every line the file has there is taken out."""
    signs = [t for t in reading["tokens"].values()
             if isinstance(t, dict) and _octaves(t) and witness._real(t) >= witness.REAL]
    if not space or not signs or any("box" not in t for t in signs):
        return []
    seen = [line_of(page, t["box"], space) for t in signs]
    if any(_printed(one) for one in seen):
        return []
    out = []
    for part, number, several, measures, index in lines:
        count = waved._octave_undone(part, index, number)
        out.append(_said(part, number, several, measures, index, number_of_page, count,
                         all(one.solid for one in seen)) if count else
                   _open(part, number, several, measures, index, number_of_page))
    return out


def _one(token: dict, begun: int, lines: Sequence[tuple[int, dict]], bars: Mapping[int, list],
         part: ET.Element, number: int, divisions: Sequence[int], page: np.ndarray, space: float,
         span, several: bool) -> list[dict]:
    seen = line_of(page, token["box"], space)
    inside = waved._heads({"tokens": dict(enumerate(bars[begun]))})
    on_staff = False
    if inside:
        foot = float(np.median([waved._foot(t, space) for t in inside]))
        y = (token["box"][1] + token["box"][3]) / 2
        on_staff = foot - 4 * space <= y <= foot
    if not on_staff and _printed(seen):
        return []
    measures = part.findall("measure")
    by = _octaves(token)
    found = []
    for index in sorted(bars):
        heads = waved._heads({"tokens": dict(enumerate(bars[index]))})
        under = [h for h in heads if _level(h, token, space) and _covers(token, h, space)]
        if not under or index >= len(measures):
            continue
        placed = noteheads._staff_notes(measures[index], number, divisions[index])
        raised = [dict(h, pos={"v": rhythm._place(h) + 7 * sum(
            _octaves(t) for _i, t in lines if not t.get("undone") and _level(h, t, space)
            and _covers(t, h, space)), "p": 1.0}) for h in heads]
        paired = noteheads.pair(raised, placed)
        if not paired:          # by the file's own line, where it is plain which
            count = waved._octave_undone(part, begun, number) if begun < len(measures) else 0
            if count:
                token["undone"] = True
                return [_said(part, number, several, measures, begun, span.page, count,
                              by < 0 and seen.solid)]
            return [_open(part, number, several, measures, index, span.page)]
        which = {id(r) for r, h in zip(raised, heads) if any(h is u for u in under)}
        found += [(index, onset, note) for t, (onset, note) in paired if id(t) in which]
    if not found:
        return []
    found.sort(key=lambda one: one[:2])
    first, last = found[0], found[-1]
    head = waved._leader(measures[first[0]], first[2])
    tail = waved._leader(measures[last[0]], last[2])
    start = _shift_before(measures[first[0]], head, number)
    notes = measures[last[0]].findall("note")
    at = notes.index(tail)
    while at + 1 < len(notes) and notes[at + 1].find("chord") is not None:
        at += 1
    stop = _shift_after(measures[last[0]], notes[at], number)
    if start is None or stop is None:
        return [_open(part, number, several, measures, first[0], span.page)]
    for index, _onset, note in found:
        for one in (note, *_graces(measures[index], note)):
            octave = one.find("pitch/octave")
            if octave is not None:
                octave.text = str(int(octave.text) - by)
    token["undone"] = True
    pedal = by < 0 and seen.solid
    if pedal and not _has_pedal(measures[first[0]:last[0] + 1], number):
        _pedalled(start, "start")
        _pedalled(stop, "stop")
    else:
        measures[first[0]].remove(start)
        measures[last[0]].remove(stop)
    return [_said(part, number, several, measures, first[0], span.page, len(found), pedal)]


def _said(part, number, several, measures, index, page, count, pedal) -> dict:
    return {"kind": frame.KIND, "page": page, "part": part.get("id"),
            "staff": number if several else None, "measure": index,
            "number": measures[index].get("number"), "suggestions": [], "resolved": UNDONE,
            "detail": "the first engine read an octave line here; the original prints "
                      + ("a pedal mark" if pedal else "no 8 or 15 at its head")
                      + f", and {count} note(s) are back in the octave they are printed in"}


def _line_of(token: dict, bars: Mapping[int, list], space: float) -> float | None:
    """The bottom line of the staff an octave sign belongs to: of those with a
    note at the sign's place across the page, the nearest, a sign of an octave
    up (and a trill's wave) measured from over its staff, one of an octave down
    (and a pedal) from under it.  Between two lines of music set close a sign
    is within reach of both (2027-01-01: a wave over bar 264 took in the note
    above it in bar 255).  The bar the engine filed it under is no guide: it
    can be lines away."""
    y = (token["box"][1] + token["box"][3]) / 2
    feet = [waved._foot(h, space) for tokens in bars.values()
            for h in waved._heads({"tokens": dict(enumerate(tokens))}) if _covers(token, h, space)]
    up = _octaves(token) > 0
    return min(feet, key=lambda foot: abs(foot - (4 * space if up else 0) - y), default=None)


def _level(head: dict, token: dict, space: float) -> bool:
    """A head of the line of music the sign belongs to (`_line_of`); where
    that is not known, one within nine spaces of the sign."""
    foot = waved._foot(head, space)
    if token.get("line") is not None:
        return abs(foot - token["line"]) <= 4 * space
    y = (token["box"][1] + token["box"][3]) / 2
    return foot - 13 * space <= y <= foot + 9 * space


def _graces(measure: ET.Element, note: ET.Element) -> list[ET.Element]:
    """The grace notes straight before a note."""
    notes = measure.findall("note")
    at = notes.index(note) - 1
    out = []
    while at >= 0 and notes[at].find("grace") is not None:
        out.append(notes[at])
        at -= 1
    return out


def _open(part, number, several, measures, index, page) -> dict:
    return {"kind": UNSURE, "page": page, "part": part.get("id"),
            "staff": number if several else None, "measure": index,
            "number": measures[index].get("number"), "resolved": "",
            "detail": "the reading plays notes from this bar on an octave from where they are "
                      "written, and the original prints no 8 or 15 there; the bar could not be "
                      "lined up with what was seen, so nothing was changed",
            "suggestions": ["take the octave line out and put its notes back an octave"]}


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: dict[int, dict],
               images: Mapping[int, object]) -> list[dict]:
    """`lines_as_printed`, and the readings' octave clefs named as the
    original prints them (`clefs_as_read`) for what follows."""
    out = lines_as_printed(tree, spans, readings, images)
    for span in spans:
        reading, image = readings.get(span.page), images.get(span.page)
        if reading and image is not None and any(
                _CLEF.match(witness._detected(t)) for t in reading["tokens"].values()
                if isinstance(t, dict)):
            clefs_as_read(reading, noteheads._picture(image))
    return out
