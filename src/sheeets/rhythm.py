"""A bar's rhythm, read again from the heads, beams and figures on the page.

Copisteria's writer times a bar from what its reader says of each note: an
onset and whether the note is part of a tuplet.  Where the page prints a
triplet's 3 on the first bar or two and then stops -- the usual way -- the
reader calls some of the later notes triplets and some not, and the writer
fits what it is given to the bar: twelve eighths in 4/4 come out as eight in
a row and four stacked on the last four, or with some at half a beat and some
at a third.  Every head is in the file, at the right place on the staff, with
the right note value; only the times are wrong.

What the detector saw is still beside the file (`.reading.json`, and the box
of every token in the page's `dets_*.json`): each notehead and rest with its
value and where it stands, each beam, each tuplet figure and bracket.  That is
enough to lay the bar out again without the reader's onsets:

- heads over one stem are a chord (the same x; a second is printed beside the
  stem, a head's width away), and the events of a voice follow each other
  from left to right;
- a group of events may be a triplet where its length, by two thirds, is a
  whole beat or a power of two of one and it starts on a multiple of that; a
  group with no figure over it must be notes of one value, an eighth or
  shorter;
- every figure or bracket the detector saw must stand over such a group;
- each voice must then fill the bar exactly, and in one way only.

Two things were added on 2026-11-14, from the engraved percussion (`NOTES.md`,
"Percussion: where the wrong notes are, and what was done"):

- a group the page **marks whole** is that group and nothing else (`marked`):
  one figure over the middle of the notes one run of beams ties -- all of
  them, evenly spaced, the beam ending where they do -- or of the events
  between a bracket's two ends.  Such a group may be five or seven in the
  time of four as well as a triplet; without the figure and the printed
  extent those ratios are what a triplet with a head missed looks like.
  A bar is rebuilt without these marks first, and what that writes stands;
  the marks only ever make an offer (`rebuild`);
- where the reader has two voices, one mostly stems up and one mostly stems
  down, a note's stem says which it is in (a kit staff: the reader puts some
  of the bass drum's notes among the cymbals).

Two more on the evening of 2026-11-14 (`NOTES.md`, "Snare parts, tuplet
numbers and rolls"), both read off the picture the detections were made on
(`load`):

- a roll's stroke across a stem (`strokes`): the detector takes it for one
  more beam, so where the value read is one step shorter than the beams
  counted at the stem's end, the head is laid out at the beams' value
  (`printed_value`), and a bar holding such a head that then fills in one way
  as plain notes or triplets is written in; every note whose head has a
  stroke is given a tremolo (`mark_rolls`);
- the number printed on a tuplet figure (`tupletnum`): a `MARKED` or
  `FIGURES` bar in which every tuplet has one number read over it, counting
  its notes in its shortest value, is marked `Rebuilt.counted` and its offer
  says so.  It is *not* written in: on the 45 engraved pieces it was 14
  better and 1 worse, but on the held-out set it was 0 better and 1 worse,
  and on the one real bar it fired on (the fleet) it was worse.

A bar that comes out differently from the file is one of five kinds
(`Rebuilt.how`), and `NOTES.md`, "A bar's rhythm, rebuilt from its heads and
beams (2026-11-13)", has what each did against the answer keys:

- `TRIPLETS`: a voice all of one value, all of it triplets, beamed so that no
  beam runs from inside one group of three into another.  Written in.
- `MARKED`: every tuplet of the bar is a group the page marks whole.  An
  offer, unless its printed numbers are read and count it (above).  On the
  43 engraved percussion pieces it was made on it is the key's bar in 15
  bars clean and 14 photocopied; on 20 pieces it had not seen, 2 bars
  better and 2 worse (a sextuplet with one value misread is five sixteenths
  under one beam and one figure).
- `PLAIN`: no triplet at all, the printed values fill the bar.  Written in
  where the file's own bar does not add up and the reader took no note of
  the bar for part of a tuplet; offered otherwise.
- `FIGURES`, `IMPLIED`: triplets among other notes, under figures or with
  none.  Offered; a `FIGURES` bar is written only where its numbers count it.

"Written in" moves no head and makes no note: each head is given the file's
note at the same place on the staff with the same value, and that note takes
the head's time.  If the heads and the file's notes do not pair off one for
one, nothing is done.  The change is a doubt, resolved, that says what the
file held; an offer is a doubt with the rebuilt bar as its suggestion
(`KIND`).  This is on the side of "set a thing to what the page prints": the
note values and the beams are readings, and nothing is put in because a count
wants it -- a bar the heads do not fill exactly is left as it was.

Pure functions over a tree and the readings; `load` is the one that touches
files.
"""

from __future__ import annotations

import copy
import json
import math

import numpy as np
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Collection, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import frame, witness
from . import notes as notes_mod

KIND = "rhythm-as-printed"          # an offer: the file is as it was
PLAIN = "written at the printed note values"
TRIPLETS = "triplets written in"
FIGURES = "triplets under the figures seen"
IMPLIED = "triplets nothing prints, among other notes"
MARKED = "tuplets the original marks whole"
ROLL_UNPLACED = "roll-not-written"
ROLLS = "rolls written in"

THIRD = Fraction(2, 3)
# What a tuplet the page marks whole may be: five or seven in the time of four,
# or three in the time of two.
_WHOLE = (Fraction(4, 5), Fraction(4, 7), Fraction(2, 3))
_STEPS = "CDEFGAB"
# How many ways of cutting a voice into triplets are tried before giving up.
_LIMIT = 20000


# ------------------------------------------------------------------ the page


def boxed(reading: dict, dets: Sequence[dict]) -> dict:
    """A copy of `reading` whose tokens carry the box (`box`, x1 y1 x2 y2) and
    stem direction (`stem`) of their detection.

    A token's key is its index in the page's list of detections.  One whose
    detection is of another class -- a measure, which has none, or a file
    from another run -- gets no box, and a bar holding a note without one is
    not rebuilt.
    """
    tokens = {}
    for key, token in (reading.get("tokens") or {}).items():
        if isinstance(token, dict):
            token = dict(token)
            found = dets[int(key)] if str(key).isdigit() and int(key) < len(dets) else None
            if witness._detected(token).startswith("octave_") and (
                    not isinstance(found, dict) or found.get("cls") != witness._detected(token)):
                # A faint one's key is a few places off its detection: the
                # only one of its class and confidence is it (`octave_ink`).
                same = [d for d in dets if isinstance(d, dict)
                        and d.get("cls") == witness._detected(token)
                        and abs(float(d.get("conf", -1)) - witness._confidence(token)) < 0.002]
                found = same[0] if len(same) == 1 else found
            if isinstance(found, dict) and found.get("cls") == witness._detected(token) \
                    and len(found.get("xyxy") or ()) == 4:
                token["box"] = list(found["xyxy"])
                stem = (found.get("attrs") or {}).get("stem_dir")
                token["stem"] = stem if stem in ("up", "down") else None
        tokens[key] = token
    return {**reading, "tokens": tokens}


def load(readings: str | Path, pages: str | Path, spans: Sequence) -> dict[int, dict]:
    """page -> its reading with boxes (`boxed`), for the pages that have both
    a reading and the detections it was made from (the file of the same name:
    `page001-deskew.reading.json` and `page001-deskew.dets_*.json`)."""
    from . import other_staff
    from .recognize.engines import page_file

    out = {}
    for span in spans:
        path = page_file(Path(readings), span.page, ".reading.json")
        if path is None:
            continue
        stem = path.name[:-len(".reading.json")]
        found = sorted(Path(pages).glob(f"{stem}.dets_*.json"),
                       key=lambda p: p.stat().st_mtime)
        if not found:
            continue
        try:
            reading = json.loads(path.read_text(encoding="utf-8"))
            dets = json.loads(found[-1].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(reading, dict) and isinstance(dets, list):
            out[span.page] = other_staff.measured(boxed(reading, dets))
            picture = found[-1].parent / f"{stem}.png"
            if picture.exists():
                from PIL import Image

                gray = np.asarray(Image.open(picture).convert("L"))
                rolled(out[span.page], gray < 128, gray)
                numbered(out[span.page], gray)
                from . import tuplet_brackets

                tuplet_brackets.mark(out[span.page], gray < 128)
    return out


def numbered(reading: dict, gray) -> None:
    """Each tuplet figure (`tupletNum`) of `reading` (tokens with boxes) gets
    `number`, the 3, 5, 6 or 7 printed in its box of the grey page `gray`,
    where one is read (`tupletnum.read`).  In place."""
    from . import tupletnum

    tokens = [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)]
    widths = sorted(t["box"][2] - t["box"][0] for t in tokens if "box" in t
                    and str(witness._value(t, "cls") or "").startswith("note_"))
    head = widths[len(widths) // 2] if widths else None
    for token in tokens:
        if "box" in token and witness._detected(token) == "tupletNum" \
                and witness._real(token) >= witness.REAL:
            number = tupletnum.read(gray, token["box"], head)
            if number is not None:
                token["number"] = number


def rolled(reading: dict, ink, gray=None) -> None:
    """Each head of `reading` (tokens with boxes) whose stem is found in
    `ink`, the page the detections were made on (True where it is dark),
    gets `roll`: [strokes across the stem, beams at its end]
    (`strokes.across`).  A whole note, which has no stem, gets one where
    strokes stand over or under it (`strokes.over_whole`).  In place.

    The detector names no stem direction for a head of a chord (`<na>`, all
    64 halves of one page), so there it is looked for in the ink
    (`strokes.direction`): until 2027-01-01 no chord was ever given a roll,
    and nothing said so.  Three strokes seen that way were printed on 46
    chords of 46 with a key; of five scanned chords with one or two, two or
    three were, so fewer than three is `faint_roll`, asked and not written.

    Given the grey page too, each head is shown to a second reader
    (`roll_net.settled`), which overrules the count where it is sure; a z
    across the stem is `buzz` beside a `roll` of one."""
    from . import roll_net, strokes

    heads = [t for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and "box" in t
             and str(witness._value(t, "cls") or "").startswith("note_")
             and witness._real(t) >= witness.REAL and witness._value(t, "grace") in (None, "none")]
    space = float(np.median([t["box"][3] - t["box"][1] for t in heads])) if heads else 0.0
    for token in heads:
        if witness._value(token, "cls") == "note_whole":
            w = token["box"][2] - token["box"][0]
            others = [h["box"] for h in heads if h is not token
                      and abs(_x(h) - _x(token)) < 1.6 * w]
            found = strokes.over_whole(ink, token["box"], space, others)
            if found:
                token["roll"] = [found, 0]
            continue
        w = token["box"][2] - token["box"][0]
        others = [h["box"] for h in heads if h is not token and abs(_x(h) - _x(token)) < 0.5 * w]
        stem = token.get("stem")
        named = stem in ("up", "down")
        if not named:
            stem = strokes.direction(ink, token["box"], others)
        try:
            found = strokes.across(ink, token["box"], stem, others)
        except (IndexError, ValueError):
            found = None
        if found is not None:
            token["roll"] = list(found)
            if not named and 1 <= found[0] < 3:
                token["roll"], token["faint_roll"] = [0, found[1]], found[0]
    for token in heads if gray is not None else ():
        had = token.get("roll") or [0, 0]
        said = roll_net.settled(token.get("faint_roll") or had[0], gray, token["box"], space)
        if said is not None:
            token.pop("faint_roll", None)
            token["roll"] = [1 if said == roll_net.BUZZ else said, had[1]]
            if said == roll_net.BUZZ:
                token["buzz"] = True


# ---------------------------------------------------------------- the layout


@dataclass
class Event:
    """A chord or a rest: what stands at one place in a voice."""

    kind: str                       # "note" or "rest"
    value: str                      # "eighth", "16th", ...
    dots: int
    heads: list[dict]               # the tokens: a chord's heads, or the rest
    x: float
    voice: int
    stem: str | None = None
    beam: int | None = None         # which beam of the bar it hangs from
    bunch: int | None = None        # the notes one run of beams ties together
    reach: tuple[float, float] | None = None    # from where to where those beams run

    @property
    def printed(self) -> Fraction:
        return frame._QUARTERS[self.value] * (2 - Fraction(1, 2 ** self.dots))


@dataclass
class Placed:
    """An event with the time the rebuild gives it, in quarters."""

    kind: str
    value: str
    dots: int
    heads: list[dict]
    onset: Fraction
    length: Fraction
    ratio: Fraction                 # 1, 2/3 in a triplet, 4/5 or 4/7 in a group marked whole
    group: tuple[int, int] | None   # the triplet group it is in: first and last event


@dataclass
class Rebuilt:
    voices: list[list[Placed]] = field(default_factory=list)
    how: str = PLAIN
    rolls: int = 0                  # heads laid out at the value a roll's beams give
    counted: bool = False           # every tuplet's printed number is the count under it


def _x(token: dict) -> float:
    return (token["box"][0] + token["box"][2]) / 2


def _y(token: dict) -> float:
    return (token["box"][1] + token["box"][3]) / 2


def _place(token: dict) -> int:
    return witness._value(token, "pos") or 0


def layout(tokens: Sequence[dict]) -> tuple[list[Event], list[float], float] | None:
    """The bar's chords and rests from left to right, the x of each tuplet
    figure or bracket seen, and the width of a notehead.  None when a note has
    no box or no known value.

    A head the reading set aside and a grace note are not events.  A figure is
    a `tupletNum` the reading kept or a `tuplet_N` bracket the detector saw at
    0.5 or more, kept or not: a bracket set aside marks a bar whose rhythm was
    read wrong (`witness`: 42 of 42).
    """
    sounding = [t for t in tokens
                if str(witness._value(t, "cls") or "").startswith(("note_", "rest_"))
                and witness._real(t) >= witness.REAL
                and witness._value(t, "grace") in (None, "none")]
    if not sounding or any("box" not in t for t in sounding):
        return None
    widths = sorted(t["box"][2] - t["box"][0] for t in sounding
                    if witness._value(t, "cls").startswith("note_"))
    if not widths:
        return None
    width = widths[len(widths) // 2]

    columns: list[Event] = []
    for token in sorted(sounding, key=_x):
        kind, value = witness._value(token, "cls").split("_", 1)
        if value not in frame._QUARTERS:
            return None
        value = printed_value(token, value)
        dots = int(witness._value(token, "dots") or 0)
        stem = token.get("stem")
        host = None
        if kind == "note":
            for column in reversed(columns):
                if _x(token) - column.x > 0.45 * width:
                    break
                if column.kind == "note" and (column.value, column.dots) == (value, dots) \
                        and not (column.stem and stem and column.stem != stem):
                    host = column
                    break
        if host is not None:
            host.heads.append(token)
        else:
            columns.append(Event(kind, value, dots, [token], _x(token),
                                 int(witness._value(token, "voice") or 1), stem))

    def beside(a: Event, b: Event) -> bool:
        """`a` is the head of `b`'s chord printed on the other side of the stem."""
        return a.kind == b.kind == "note" and (a.value, a.dots) == (b.value, b.dots) \
            and not (a.stem and b.stem and a.stem != b.stem) \
            and 0.55 * width <= abs(a.x - b.x) <= 1.25 * width \
            and any(abs(_place(p) - _place(q)) == 1 for p in a.heads for q in b.heads)

    gone: set[int] = set()
    for k, column in enumerate(columns):
        if k in gone:
            continue
        near = [j for j in (k - 1, k + 1) if 0 <= j < len(columns) and j not in gone
                and beside(column, columns[j]) and len(columns[j].heads) >= len(column.heads)]
        if not near:
            continue
        j = min(near, key=lambda j: abs(columns[j].x - column.x))
        if len(columns[j].heads) == len(column.heads) and j < k:
            continue                # two columns alike are joined once, from the left one
        columns[j].heads.extend(column.heads)
        gone.add(k)
    events = [c for k, c in enumerate(columns) if k not in gone]
    for event in events:
        xs = sorted(_x(t) for t in event.heads)
        event.x = xs[len(xs) // 2]
    events.sort(key=lambda e: e.x)

    # Where the reader has two voices, one mostly stems up and the other
    # mostly stems down, a note's stem says which of them it is in.
    stems: dict[int, Counter] = {}
    for event in events:
        if event.kind == "note" and event.stem:
            stems.setdefault(event.voice, Counter())[event.stem] += 1
    if len(stems) == 2 and len({e.voice for e in events}) == 2:
        (one, a), (two, b) = stems.items()
        if (a["up"] != a["down"] and b["up"] != b["down"]
                and (a["up"] > a["down"]) != (b["up"] > b["down"])):
            side = {"up": one if a["up"] > a["down"] else two,
                    "down": two if a["up"] > a["down"] else one}
            for event in events:
                if event.kind == "note" and event.stem:
                    event.voice = side[event.stem]

    beams = [t for t in tokens if witness._detected(t) == "beam" and "box" in t
             and witness._real(t) >= witness.REAL]
    for event in events:
        if event.kind != "note" or event.printed >= 1:
            continue
        ys = [_y(t) for t in event.heads]
        best = None
        for index, beam in enumerate(beams):
            left, top, right, bottom = beam["box"]
            if not left - width <= event.x <= right + width:
                continue
            if event.stem == "up" and top > min(ys) or event.stem == "down" and bottom < max(ys):
                continue            # a beam is on the stem's side of the heads
            reach = min(min(abs(top - y), abs(bottom - y)) for y in ys)
            if best is None or reach < best[0]:
                best = (reach, index)
        event.beam = best[1] if best else None
    hung: dict[int, list[Event]] = {}
    for event in events:
        if event.beam is not None:
            hung.setdefault(event.beam, []).append(event)
    for group in hung.values():     # one beam, one voice: that of most of its notes
        voice = Counter(e.voice for e in group).most_common(1)[0][0]
        for event in group:
            event.voice = voice
    # Notes tied by beams, however many beams lie over them: two notes under
    # one beam are in one bunch, and so on along the row.
    reach: dict[int, list[int]] = {}
    for index, beam in enumerate(beams):
        left, top, right, bottom = beam["box"]
        for k, event in enumerate(events):
            if event.kind != "note" or event.printed >= 1 \
                    or not left - 0.75 * width <= event.x <= right + 0.75 * width:
                continue
            ys = [_y(t) for t in event.heads]
            if event.stem == "up" and top > min(ys) or event.stem == "down" and bottom < max(ys):
                continue
            reach.setdefault(index, []).append(k)
    for index, ks in reach.items():
        if len(ks) < 2:
            continue
        left, _top, right, _bottom = beams[index]["box"]
        ids = {events[k].bunch for k in ks if events[k].bunch is not None}
        name = min(ids) if ids else min(ks)
        for event in events:
            if event.bunch in ids:
                event.bunch = name
        for k in ks:
            events[k].bunch = name
        tied = [e for e in events if e.bunch == name]
        ends = [e.reach for e in tied if e.reach] + [(left, right)]
        for event in tied:
            event.reach = (min(a for a, _b in ends), max(b for _a, b in ends))

    figures = [_x(t) for t in tokens if "box" in t and (
        witness._detected(t) == "tupletNum" and witness._real(t) >= witness.REAL
        or witness._TUPLET.match(witness._detected(t))
        and witness._confidence(t) >= witness.SEEN)]
    return events, figures, width


def printed_value(token: dict, value: str) -> str:
    """The value a head is printed at.  Where a roll's stroke crosses its
    stem (`roll`, from `rolled`) and the value read is one step shorter than
    the beams counted at the stem's end give, the beams' value: the detector
    took the stroke for a beam.  Otherwise the value read."""
    from .strokes import BEAMED

    roll = token.get("roll") or (0, 0)
    if roll[0] < 1 or roll[1] not in BEAMED or value not in frame._QUARTERS:
        return value
    printed = BEAMED[roll[1]]
    if frame._QUARTERS[value] * 2 == frame._QUARTERS[printed]:
        return printed
    return value


def brackets(tokens: Sequence[dict]) -> list[tuple[float, float]]:
    """(left x, right x) of each bracket the detector may have seen both ends
    of: a right end (`spanEnd_br`, `spanEnd_tr`) with each left end of the
    same side of the staff since the right end before it.  More than the
    page has where a stray end was seen; `marked` keeps the ones that hold a
    tuplet."""
    ends = sorted(((_x(t), witness._detected(t)[8:]) for t in tokens
                   if witness._detected(t).startswith("spanEnd_") and "box" in t
                   and witness._real(t) >= witness.REAL), key=lambda e: e[0])
    out = []
    open_: dict[str, list[float]] = {}
    for x, side in ends:
        if side.endswith("l"):
            open_.setdefault(side[0], []).append(x)
        elif side.endswith("r"):
            out.extend((left, x) for left in open_.pop(side[0], []))
    return out


def marked(voice: Sequence[Event], figures: Sequence[float],
           spans: Sequence[tuple[float, float]], width: float
           ) -> dict[tuple[int, int], Fraction]:
    """(first, last) event of each group of the voice the page marks whole as
    a tuplet -- three in the time of two, five or seven in the time of four --
    and the length it takes.

    Marked whole: one figure stands over its middle and its extent is printed -- the
    notes one run of beams ties, all of them and no other, evenly
    spaced, the beam ending where they do; or the events from one end of a
    bracket to the other.  Its printed length is three halves, or five or
    seven fourths, of a power of two of quarters; three events are only ever
    a triplet (a value misread among them makes "five thirty-seconds" of two
    sixteenths and a thirty-second: timpani-06, five bars under brackets, and
    a bar under a beam on the first held-out set).  Without the figure such a group is what a triplet with a head
    missed looks like (`NOTES.md`, 2026-11-13: invented on three pieces,
    right nowhere).
    """
    def length(first: int, last: int) -> Fraction | None:
        total = sum((e.printed for e in voice[first:last + 1]), Fraction(0))
        span = Fraction(1, 64)
        while span * 2 < total:
            span *= 2
        return span if span / total in _WHOLE else None

    def three(first: int, last: int, span: Fraction) -> bool:
        """Three events that are not a triplet at the values read: a triplet
        with a value misread, whatever the sum says."""
        total = sum((e.printed for e in voice[first:last + 1]), Fraction(0))
        return last - first < 3 and span / total != THIRD

    def figured(left: float, right: float) -> bool:
        """A figure stands at the middle of the group, and no second one."""
        over = sorted(x for x in figures if left - 0.8 * width <= x <= right + 0.8 * width)
        if not over or over[-1] - over[0] > width:      # the number and its bracket: one
            return False
        return abs(over[0] - (left + right) / 2) <= 1.5 * width

    def inner(first: int, last: int) -> bool:
        """The figure stands over three equal notes in the group, clearly
        nearer their middle than the group's: an eighth and a triplet of
        sixteenths under one beam, no five in the time of four."""
        left, right = voice[first].x, voice[last].x
        over = [x for x in figures if left - 0.8 * width <= x <= right + 0.8 * width]
        if len(over) != 1:
            return False
        off = abs(over[0] - (left + right) / 2)
        return any(len({e.printed for e in voice[k:k + 3]}) == 1
                   and abs(over[0] - (voice[k].x + voice[k + 2].x) / 2) < off - 0.25 * width
                   for k in range(first, last - 1)) if last - first > 2 else False

    out: dict[tuple[int, int], Fraction] = {}
    bunches: dict[int, list[int]] = {}
    for k, event in enumerate(voice):
        if event.bunch is not None:
            bunches.setdefault(event.bunch, []).append(k)
    for ks in bunches.values():
        first, last = ks[0], ks[-1]
        if ks != list(range(first, last + 1)) or len(ks) < 3:
            continue
        gaps = [b.x - a.x for a, b in zip(voice[first:last], voice[first + 1:last + 1])]
        if max(gaps) > 1.5 * min(gaps):
            continue
        left, right = voice[first].reach or (voice[first].x, voice[last].x)
        # A beam ends at a stem: half a head right of an up-stem note's middle,
        # half a head left of a down-stem one's.
        early = 0.1 if voice[first].stem == "up" else 1.1
        late = 0.1 if voice[last].stem == "down" else 1.1
        if left < voice[first].x - early * width or right > voice[last].x + late * width:
            continue                # the beam runs on: a head under it was not read
        span = length(first, last)
        if span is not None and not three(first, last, span) and not inner(first, last) \
                and figured(voice[first].x, voice[last].x):
            out[(first, last)] = span
    for left, right in spans:
        ks = [k for k, event in enumerate(voice)
              if left - 0.6 * width <= event.x <= right + 0.6 * width]
        if not ks or ks != list(range(ks[0], ks[-1] + 1)):
            continue
        first, last = ks[0], ks[-1]
        if abs(voice[first].x - left) > width or abs(voice[last].x - right) > width:
            continue
        span = length(first, last)
        if span is not None and not three(first, last, span) and figured(left, right):
            out[(first, last)] = span
    return {group: span for group, span in out.items()
            if not any(other != group and other[0] <= group[1] and group[0] <= other[1]
                       for other in out)}


# --------------------------------------------------------------- the timing


def _power_of_two(value: Fraction) -> bool:
    n, d = value.numerator, value.denominator
    return n > 0 and n & (n - 1) == 0 and d & (d - 1) == 0


def _under(voice: Sequence[Event], first: int, last: int, figures: Sequence[float],
           width: float) -> bool:
    """A figure stands over the events from `first` to `last`."""
    return any(voice[first].x - 0.8 * width <= x <= voice[last].x + 0.8 * width
               for x in figures)


def timings(voice: Sequence[Event], length: Fraction, figures: Sequence[float],
            width: float, whole: Mapping[tuple[int, int], Fraction] | None = None
            ) -> list[list[tuple[int, int] | None]] | None:
    """Every way the voice fills `length`: for each, the triplet group each
    event is in (first and last event), or None for an event at its printed
    value.  None when there are too many ways to try.

    A triplet group is consecutive events whose printed length, by two
    thirds, is a power of two of quarters, starting on a multiple of that
    length.  With no figure over it, it is notes and rests of one value, an
    eighth or shorter.  `whole` are the groups the page marks whole
    (`marked`) with the length each takes: such a group is that and nothing
    else, from a multiple of its length, and no triplet runs into it.
    """
    whole = whole or {}
    starts = {first: (last, span) for (first, last), span in whole.items()}
    count = len(voice)
    printed = [e.printed for e in voice]
    left = [Fraction(0)] * (count + 1)
    for i in range(count - 1, -1, -1):
        left[i] = left[i + 1] + printed[i]
    found: list[list[tuple[int, int] | None]] = []
    seen: set[tuple] = set()
    tried = [0]

    def go(i: int, at: Fraction, groups: list) -> None:
        tried[0] += 1
        if tried[0] > _LIMIT:
            return
        if i == count:
            key = tuple(None if g is None else whole[g] if g in whole and whole[g] * 3
                        != sum(printed[g[0]:g[1] + 1], Fraction(0)) * 2 else True for g in groups)
            if at == length and key not in seen:
                seen.add(key)
                found.append(groups)
            return
        if at >= length or at + left[i] * min(THIRD, *_WHOLE) > length:
            return
        if i in starts:             # marked whole: it is that or the bar is not read
            last, span = starts[i]
            if not at % span:
                go(last + 1, at + span, groups + [(i, last)] * (last - i + 1))
            return
        go(i + 1, at + printed[i], groups + [None])
        total = printed[i]
        for j in range(i + 1, min([first for first in starts if first > i] or [count])):
            total += printed[j]
            span = total * THIRD
            if not _power_of_two(span) or at % span:
                continue
            if not _under(voice, i, j, figures, width) and (
                    len(set(printed[i:j + 1])) != 1 or printed[i] > Fraction(1, 2)):
                continue
            go(j + 1, at + span, groups + [(i, j)] * (j - i + 1))

    go(0, Fraction(0), [])
    return None if tried[0] > _LIMIT else found


def _uniform(voice: Sequence[Event], groups: Sequence) -> bool:
    """All of one value, an eighth or shorter, all of it triplets, and no beam
    running from inside one group of three into another.  A rest beside a
    beam completes the beam's group."""
    if any(g is None for g in groups) or len(voice) % 3:
        return False
    if len({e.printed for e in voice}) != 1 or voice[0].printed > Fraction(1, 2):
        return False
    hung: dict[int, list[int]] = {}
    for k, event in enumerate(voice):
        if event.beam is not None:
            hung.setdefault(event.beam, []).append(k)
    for ks in hung.values():
        low, high = min(ks), max(ks)
        if low // 3 == high // 3:
            continue
        while low % 3 and voice[low - 1].kind == "rest":
            low -= 1
        while high % 3 != 2 and voice[high + 1].kind == "rest":
            high += 1
        if low % 3 or high % 3 != 2:
            return False
    return bool(hung)


def rebuild(tokens: Sequence[dict], length: Fraction) -> Rebuilt | None:
    """The bar laid out from its tokens (with boxes) so that every voice fills
    `length` quarters, when there is exactly one way that holds every figure
    seen.  None otherwise: nothing is chosen between two ways.

    Twice: first without the groups the page marks whole, and what that finds
    to write (`TRIPLETS`, `PLAIN`) stands as it is; only then with them, where
    a bar comes out `MARKED` or `FIGURES`, which are offers.  A mark never
    makes a bar that is written."""
    first = _rebuild(tokens, length, False)
    if first is not None and first.how in (TRIPLETS, PLAIN):
        return first
    second = _rebuild(tokens, length, True)
    return second if second is not None else first


def _rebuild(tokens: Sequence[dict], length: Fraction, marks: bool) -> Rebuilt | None:
    found = layout(tokens)
    if found is None:
        return None
    events, figures, width = found
    voices: dict[int, list[Event]] = {}
    for event in events:
        voices.setdefault(event.voice, []).append(event)
    order = sorted(voices)
    spans = brackets(tokens)
    groups_whole: dict[int, dict[tuple[int, int], Fraction]] = {}
    ways = []
    for number in order:
        voice = voices[number]
        if any(b.x - a.x < 0.3 * width for a, b in zip(voice, voice[1:])):
            return None             # two things at one place in one voice
        groups_whole[number] = marked(voice, figures, spans, width) if marks else {}
        fits = timings(voice, length, figures, width, groups_whole[number])
        if not fits:
            return None
        ways.append(fits)
    whole = [combo for combo in product(*ways)
             if all(any(_under(voices[n], g[0], g[1], [x], width)
                        for n, groups in zip(order, combo) for g in set(groups) if g)
                    for x in figures)]
    if len(whole) != 1:
        return None
    out = Rebuilt()
    kinds = set()
    for number, groups in zip(order, whole[0]):
        voice, at, placed = voices[number], Fraction(0), []
        taken = {group: groups_whole[number][group] / sum(
            (e.printed for e in voice[group[0]:group[1] + 1]), Fraction(0))
            for group in set(groups) if group in groups_whole[number]}
        for event, group in zip(voice, groups):
            ratio = taken.get(group, THIRD) if group else Fraction(1)
            placed.append(Placed(event.kind, event.value, event.dots, event.heads, at,
                                 event.printed * ratio, ratio, group))
            at += event.printed * ratio
        out.voices.append(placed)
        if not any(groups):
            continue
        if taken and all(group in taken for group in set(groups) if group):
            kinds.add(MARKED)
        elif taken:
            kinds.add(FIGURES)
        elif _uniform(voice, groups):
            kinds.add(TRIPLETS)
        elif all(_under(voice, g[0], g[1], figures, width) for g in set(groups) if g):
            kinds.add(FIGURES)
        else:
            kinds.add(IMPLIED)
    out.how = next((how for how in (IMPLIED, FIGURES, MARKED, TRIPLETS) if how in kinds), PLAIN)
    out.counted = _counted(tokens, [voices[n] for n in order], whole[0], out, width)
    out.rolls = sum(1 for voice in out.voices for placed in voice if placed.kind == "note"
                    for token in placed.heads
                    if str(witness._value(token, "cls") or "")[5:] != placed.value)
    return out


def _counted(tokens: Sequence[dict], voices: Sequence[Sequence[Event]], ways: Sequence,
             out: Rebuilt, width: float) -> bool:
    """Every tuplet group of the rebuilt bar has one number read over it
    (`numbered`), and that number counts the group's notes and rests in its
    shortest value -- six sixteenths' worth under a 6 -- in a ratio the
    rebuild gave it (a 6 is two threes); and every number read in the bar
    stands over a group.  A number the page prints is the second witness to
    how many notes a tuplet holds, which the values read alone are not: one
    value misread inside a sextuplet makes a five."""
    numbers = [(_x(t), t["number"]) for t in tokens if "box" in t and t.get("number")]
    if not numbers:
        return False
    used: set[int] = set()
    seen = False
    for voice, groups, placed in zip(voices, ways, out.voices):
        for group in sorted({g for g in groups if g}):
            first, last = group
            seen = True
            over = [k for k, (x, _n) in enumerate(numbers)
                    if voice[first].x - 0.8 * width <= x <= voice[last].x + 0.8 * width]
            said = {numbers[k][1] for k in over}
            if len(said) != 1:
                return False
            used.update(over)
            number = said.pop()
            values = [e.printed for e in voice[first:last + 1]]
            count = sum(values, Fraction(0)) / min(values)
            actual = placed[first].ratio.denominator
            if count != number or number % actual or not _power_of_two(
                    Fraction(number // actual)):
                return False
    return seen and len(used) == len(numbers)


# ---------------------------------------------------------------- the file


def _height(note: ET.Element) -> int | None:
    """Where a note stands on the staff, in steps (an octave is seven)."""
    pitch = note.find("pitch")
    if pitch is None:
        pitch = note.find("unpitched")
    if pitch is None:
        return None
    step = (pitch.findtext("step") or pitch.findtext("display-step") or "").strip()
    octave = (pitch.findtext("octave") or pitch.findtext("display-octave") or "").strip()
    if step not in _STEPS or not octave.lstrip("-").isdigit():
        return None
    return int(octave) * 7 + _STEPS.index(step)


def fit(rebuilt: Rebuilt, sounding: Sequence[ET.Element]) -> dict[int, ET.Element] | None:
    """id(head token) -> the file's note for it: the note at the same place on
    the staff with the same value and dots, in the order they are written.
    None unless heads and notes pair off one for one.

    The places are compared from the lowest note of each side, so the clef
    the file has the staff under does not come into it.
    """
    heads = [(token, placed) for voice in rebuilt.voices for placed in voice
             if placed.kind == "note" for token in placed.heads]
    heights = [_height(note) for note in sounding]
    if not heads or len(heads) != len(sounding) or any(h is None for h in heights):
        return None
    shift = min(heights) - min(_place(token) for token, _placed in heads)
    pool: dict[tuple, list[ET.Element]] = {}
    for note, height in zip(sounding, heights):
        pool.setdefault((height - shift, (note.findtext("type") or "").strip(),
                         len(note.findall("dot"))), []).append(note)
    out = {}
    for token, placed in heads:
        written = str(witness._value(token, "cls") or "")[5:] or placed.value
        have = pool.get((_place(token), written, placed.dots))
        if not have:
            return None
        out[id(token)] = have.pop(0)
    return out


def _mine(note: ET.Element, number: int) -> bool:
    return (note.findtext("staff") or "1").strip() == str(number)


def _as_written(measure: ET.Element, number: int, divisions: int) -> list[tuple]:
    """(onset, length, pitch) in quarters of each sounding note of the staff."""
    out = []
    cursor = last = 0
    for element in measure:
        if element.tag == "note":
            if element.find("grace") is not None:
                continue
            chord = element.find("chord") is not None
            ticks = frame._ticks(element)
            if element.find("rest") is None and _mine(element, number):
                out.append((Fraction(last if chord else cursor, divisions),
                            Fraction(ticks, divisions), notes_mod._pitch(element)))
            if not chord:
                last = cursor
                cursor += ticks
        elif element.tag == "backup":
            cursor = max(0, cursor - frame._ticks(element))
        elif element.tag == "forward":
            cursor += frame._ticks(element)
    return out


def _say(events: Sequence[tuple]) -> str:
    return " ".join(f"{pitch}@{float(onset):g}+{float(length):g}"
                    for onset, length, pitch in sorted(events, key=lambda e: e[:2])) or "(empty)"


def _adds_up(measure: ET.Element, number: int, want: int) -> bool:
    """Every voice of the staff fills the bar, with no gap in it."""
    runs, _backs = frame._voices(measure)
    held = [run for run in runs
            if any(e.tag == "note" and _mine(e, number) for e in run)]
    return bool(held) and all(
        all(e.tag == "note" for e in run)
        and sum(frame._ticks(e) for e in run if frame._counts(e)) == want for run in held)


def _runs(measure: ET.Element) -> tuple[list[ET.Element], list[list[ET.Element]],
                                         list[ET.Element]]:
    """A measure as what opens it, its voices -- a new one after each
    `<backup>` to the bar's start -- and its closing barlines."""
    head: list[ET.Element] = []
    tail: list[ET.Element] = []
    runs: list[list[ET.Element]] = [[]]
    cursor, begun = 0, False
    for element in measure:
        if element.tag == "barline":
            (tail if begun or element.get("location") != "left" else head).append(element)
        elif not begun and element.tag in ("print", "attributes"):
            head.append(element)
        elif element.tag == "backup" and frame._ticks(element) >= cursor:
            begun, cursor = True, 0
            runs.append([])
        else:
            begun = True
            if element.tag == "note" and frame._counts(element) or element.tag == "forward":
                cursor += frame._ticks(element)
            elif element.tag == "backup":
                cursor -= frame._ticks(element)
            runs[-1].append(element)
    return head, runs, tail


def _advance(run: Sequence[ET.Element]) -> int:
    cursor = 0
    for element in run:
        if element.tag == "note" and frame._counts(element) or element.tag == "forward":
            cursor += frame._ticks(element)
        elif element.tag == "backup":
            cursor -= frame._ticks(element)
    return cursor


def _step_back(ticks: int) -> ET.Element:
    back = ET.Element("backup")
    ET.SubElement(back, "duration").text = str(ticks)
    return back


def _set(note: ET.Element, tag: str, text: str | None, after: Sequence[str]) -> None:
    """Make `note` hold one `tag` child with `text` (none when `text` is
    None), placed after the last of the children named in `after`."""
    for old in note.findall(tag):
        note.remove(old)
    if text is None:
        return
    node = ET.Element(tag)
    node.text = text
    at = max([k + 1 for k, child in enumerate(note) if child.tag in after] or [0])
    note.insert(at, node)


_BEFORE_TIME = ("grace", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument",
                "voice", "type", "dot", "accidental")


def _dress(note: ET.Element, placed: Placed, divisions: int, voice: str | None,
           chord: bool, bracket: str | None) -> None:
    """Give a note of the file the time, voice and tuplet of its event."""
    for old in note.findall("chord"):
        note.remove(old)
    if chord:
        note.insert(0, ET.Element("chord"))
    _set(note, "duration", str(int(placed.length * divisions)),
         ("grace", "chord", "pitch", "unpitched", "rest"))
    if placed.kind == "note" and (note.findtext("type") or "").strip() != placed.value:
        _set(note, "type", placed.value, ("grace", "chord", "pitch", "unpitched", "rest",
                                          "duration", "tie", "instrument", "voice"))
    if voice is not None:
        _set(note, "voice", voice, ("grace", "chord", "pitch", "unpitched", "rest", "duration",
                                    "tie", "instrument"))
    for old in note.findall("beam"):    # they joined the notes as they stood before
        note.remove(old)
    for old in note.findall("time-modification"):
        note.remove(old)
    for notations in note.findall("notations"):
        for mark in notations.findall("tuplet"):
            notations.remove(mark)
        if len(notations) == 0:
            note.remove(notations)
    if placed.ratio != 1:
        node = ET.Element("time-modification")
        ET.SubElement(node, "actual-notes").text = str(placed.ratio.denominator)
        ET.SubElement(node, "normal-notes").text = str(placed.ratio.numerator)
        at = max([k + 1 for k, child in enumerate(note) if child.tag in _BEFORE_TIME] or [0])
        note.insert(at, node)
    if bracket:
        notations = note.find("notations")
        if notations is None:
            notations = ET.Element("notations")
            at = next((k for k, child in enumerate(note) if child.tag in ("lyric", "play")),
                      len(note))
            note.insert(at, notations)
        notations.insert(0, ET.Element("tuplet", {"type": bracket}))


def rewrite(measure: ET.Element, number: int, rebuilt: Rebuilt,
            notes: Mapping[int, ET.Element], divisions: int, apply: bool = True) -> bool:
    """Write the staff's notes at the times of `rebuilt`, in place.  False,
    and nothing changed, where the measure cannot be taken apart safely: a
    voice that holds notes of this staff and another, a clef inside one of
    the staff's voices, a grace note on the staff, or a time the divisions
    cannot hold.  With `apply` false it is only tried.

    Only the notes of this staff move.  Each voice of another staff stands as
    it was, with the way back between voices measured again; a direction that
    stood among the staff's notes is put before the first note at or after
    its time.  A rest the rebuild has and the file does not is made; a rest
    of the file's the page does not have goes.
    """
    head, runs, tail = _runs(measure)
    ours = []
    for run in runs:
        staff_notes = [e for e in run if e.tag == "note" and _mine(e, number)]
        if not staff_notes:
            continue
        if any(e.tag == "note" and not _mine(e, number) for e in run) \
                or any(e.tag == "attributes" for e in run) \
                or any(e.find("grace") is not None for e in staff_notes):
            return False
        ours.append(run)
    if not ours:
        return False
    if not apply:
        return True
    if any((p.length * divisions).denominator != 1 for voice in rebuilt.voices for p in voice):
        return False

    labels: list[str] = []
    rests: dict[tuple, list[ET.Element]] = {}
    stood: list[tuple[int, ET.Element]] = []    # directions and the like, with their time
    has_staff = False
    for run in ours:
        cursor = 0
        for element in run:
            if element.tag == "note":
                has_staff = has_staff or element.find("staff") is not None
                label = (element.findtext("voice") or "").strip()
                if label and label not in labels:
                    labels.append(label)
                if element.find("rest") is not None:
                    rests.setdefault(((element.findtext("type") or "").strip(),
                                      len(element.findall("dot"))), []).append(element)
                if frame._counts(element):
                    cursor += frame._ticks(element)
            elif element.tag == "forward":
                cursor += frame._ticks(element)
            elif element.tag == "backup":
                cursor = max(0, cursor - frame._ticks(element))
            else:
                stood.append((cursor, element))
    spare = max([int(label) for label in labels if label.isdigit()] or [0])
    want = 0
    body: list[ET.Element] = []
    for index, voice in enumerate(rebuilt.voices):
        if index:
            body.append(_step_back(want))
        if index < len(labels):
            label = labels[index]
        elif labels:
            spare += 1
            label = str(spare)
        else:
            label = None
        for k, placed in enumerate(voice):
            at = int(placed.onset * divisions)
            while index == 0 and stood and stood[0][0] <= at:
                body.append(stood.pop(0)[1])
            bracket = None
            if placed.group is not None:
                bracket = "start" if k == placed.group[0] else \
                    "stop" if k == placed.group[1] else None
            if placed.kind == "rest":
                have = rests.get((placed.value, placed.dots))
                rest = have.pop(0) if have else ET.Element("note")
                if len(rest) == 0:
                    ET.SubElement(rest, "rest")
                    ET.SubElement(rest, "type").text = placed.value
                    for _dot in range(placed.dots):
                        ET.SubElement(rest, "dot")
                    if has_staff:
                        ET.SubElement(rest, "staff").text = str(number)
                else:
                    rest.find("rest").attrib.pop("measure", None)
                _dress(rest, placed, divisions, label, False, bracket)
                body.append(rest)
                continue
            for h, token in enumerate(placed.heads):
                note = notes[id(token)]
                _dress(note, placed, divisions, label, h > 0, bracket if h == 0 else None)
                body.append(note)
        if index == 0:
            body.extend(element for _at, element in stood)
            stood = []
        want = int(sum((p.length for p in voice), Fraction(0)) * divisions)

    fresh: list[ET.Element] = list(head)
    behind = 0
    written = False
    for run in runs:
        if not run:
            continue
        if any(run is own for own in ours):
            if written:
                continue
            part, written = body, True
        else:
            part = run
        if behind:
            fresh.append(_step_back(behind))
        fresh.extend(part)
        behind = _advance(part)
    fresh.extend(tail)
    for child in list(measure):
        measure.remove(child)
    measure.extend(fresh)
    return True


def _restate(tree: ET.ElementTree, factor: int) -> None:
    """Every part in divisions `factor` times as fine, exactly."""
    from .recognize.movements import _common_divisions, _rescale

    target = _common_divisions([tree.getroot()]) * factor
    for part in tree.getroot().findall("part"):
        _rescale(part, target)


@dataclass
class _Bar:
    """One staff's bar that the page spells differently from the file."""

    page: int
    part: ET.Element
    number: int                     # the staff within the part
    several: bool                   # the part has more staves than this one
    index: int
    measure: ET.Element
    length: Fraction
    rebuilt: Rebuilt
    notes: dict[int, ET.Element]
    was: list[tuple]
    now: list[tuple]
    tuplet_read: bool               # the reader took a note of the bar for part of a tuplet


def _differing(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]):
    """Each staff's bar whose rebuild (`rebuild`, paired with the file's notes
    by `fit`) puts a note at another time than the file has it, in the order
    of the file.  Made one at a time, so a caller may change the tree between
    them."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return
    measures = [part.findall("measure") for part in parts]
    metres: list[list] = []
    for p, part in enumerate(parts):
        held, here = None, []
        for k, measure in enumerate(measures[p]):
            _node, stated = frame._stated(measure)
            if stated is None and held is None and p and k < len(metres[0]):
                stated = metres[0][k]   # a part that states no time is in the first part's
            held = stated or held
            here.append(held)
        metres.append(here)
    for span in spans:
        reading = readings.get(span.page)
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)) if reading else None
        if not bars:
            continue
        for (row, index), tokens in sorted(bars.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            part, number = staves[row]
            p = parts.index(part)
            if index >= len(measures[p]) or metres[p][index] is None:
                continue
            measure = measures[p][index]
            length = Fraction(metres[p][index][0] * 4, metres[p][index][1])
            rebuilt = rebuild(tokens, length)
            if rebuilt is None:
                continue
            paired = fit(rebuilt, [n for n in measure.findall("note") if _mine(n, number)
                                   and n.find("rest") is None and n.find("grace") is None])
            if paired is None:
                continue
            was = _as_written(measure, number, _divisions(part, index))
            now = [(placed.onset, placed.length, notes_mod._pitch(paired[id(token)]))
                   for voice in rebuilt.voices for placed in voice if placed.kind == "note"
                   for token in placed.heads]
            if Counter(was) != Counter(now):
                yield _Bar(span.page, part, number,
                           sum(1 for which, _n in staves if which is part) > 1,
                           index, measure, length, rebuilt, paired, was, now,
                           any((t.get("tup") or {}).get("v") not in (None, "none")
                               for t in tokens if str(witness._value(t, "cls") or "")
                               .startswith(("note_", "rest_"))))


def _divisions(part: ET.Element, index: int) -> int:
    """The divisions in force at a measure of the part."""
    held = 1
    for measure in part.findall("measure")[:index + 1]:
        text = measure.findtext("attributes/divisions")
        if text and text.strip().isdigit() and int(text) > 0:
            held = int(text)
    return held


def _write(tree: ET.ElementTree, bar: _Bar) -> bool:
    """The rebuilt bar into the file, the divisions restated first where they
    cannot hold its times.  False, and nothing changed, where `rewrite` will
    not take the measure apart."""
    divisions = _divisions(bar.part, bar.index)
    if not rewrite(bar.measure, bar.number, bar.rebuilt, bar.notes, divisions, apply=False):
        return False
    factor = math.lcm(*[(placed.length * divisions).denominator
                        for voice in bar.rebuilt.voices for placed in voice])
    if factor > 1:
        _restate(tree, factor)
        divisions = _divisions(bar.part, bar.index)
    return rewrite(bar.measure, bar.number, bar.rebuilt, bar.notes, divisions)


def as_read(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
            agreed: Collection[tuple[str, int, int]] = ()) -> list[dict]:
    """Hold every bar of the file against the rhythm its heads, beams and
    figures spell (see the module), write in what was measured to be right
    and offer the rest.  Changes `tree`; returns each bar as the fields of a
    doubt (kind, detail, page, part, staff, measure, number, suggestions,
    resolved).  `readings` are the pages' readings with boxes (`load`); a
    page with none, or whose reading does not hold exactly its bars, is left
    alone.

    `agreed` is (part id, staff number, measure index) of the bars a second
    engine read note for note as the file has them
    (`two_engines.agreed_bars`).  Printed values are not written into such a
    bar: it is offered.  A bar that does not add up and that two engines
    wrote alike is two readers against the heads; of 21 real piano bars the
    printed values were written into, the one the engines agreed on was made
    worse (`NOTES.md`, "The older rules, held to a second witness").

    A tuplet the reader took part of a bar for, where the original prints no
    figure and the heads of one voice at their printed values fill the bar exactly
    with as many times as the file has: the printed values are written too.
    A real triplet with its number left out overfills the bar at those
    values.  24 such bars on five of the owner's parts, each looked at or
    held against the drawing, were all printed so (2027-01-02); one more,
    a triplet whose two first heads the rebuild took for a chord, is what
    the count of times is for.
    """
    out: list[dict] = []
    for bar in _differing(tree, spans, readings):
        doubt = {"page": bar.page, "part": bar.part.get("id"),
                 "staff": bar.number if bar.several else None, "measure": bar.index,
                 "number": bar.measure.get("number"), "suggestions": [], "resolved": ""}
        how = bar.rebuilt.how
        want = bar.length * _divisions(bar.part, bar.index)
        short = how == PLAIN and not bar.tuplet_read and not (
            want.denominator == 1 and _adds_up(bar.measure, bar.number, int(want)))
        alike = short and (bar.part.get("id"), bar.number, bar.index) in agreed
        mistaken = how == PLAIN and bar.tuplet_read and len(bar.rebuilt.voices) == 1 \
            and len({note[0] for note in bar.was}) == len({note[0] for note in bar.now}) \
            and (bar.part.get("id"), bar.number, bar.index) not in agreed
        sure = how == TRIPLETS or short and not alike or mistaken \
            or bool(bar.rebuilt.rolls) and how in (PLAIN, TRIPLETS)
        if sure and _write(tree, bar):
            doubt.update(
                kind=frame.KIND, resolved=how,
                detail=("the notes of this bar are of one value and beamed in threes, and at "
                        "their printed values they overfill the bar by half: they are written "
                        "as triplets, each note of the reading at the time its head stands at"
                        if how == TRIPLETS else
                        "the reading had a tuplet here where the original prints no number and no "
                        "bracket; the heads copisteria saw, at their printed values in the order "
                        "they stand, fill the bar exactly, and each note is written at its head's time"
                        if mistaken else
                        "this bar did not add up as copisteria wrote it; the heads it saw, at "
                        "their printed values in the order they stand, fill the bar exactly, "
                        "and each note of the reading is written at its head's time")
                + (f"; {bar.rebuilt.rolls} of the heads have a roll's stroke across the stem, "
                   "which was read as a beam, and are written at the value their beams give"
                   if bar.rebuilt.rolls else "")
                + f".  The reading held {_say(bar.was)}")
        else:
            why = {TRIPLETS: "as triplets beamed in threes",
                   MARKED: "with a tuplet under each figure whose beam or bracket marks its "
                           "group whole",
                   PLAIN: "at their printed values, with no tuplet",
                   FIGURES: "with a triplet under each tuplet figure seen",
                   IMPLIED: "with triplets no figure prints"}[how]
            doubt.update(
                kind=KIND,
                detail="the heads, beams and figures copisteria saw in this bar fill it "
                       f"exactly in one way, {why}, and the reading has the same notes at other "
                       "times; nothing was changed"
                       + ("; the number printed on each tuplet figure, read off the original, "
                          "counts the notes under it" if bar.rebuilt.counted
                          and how in (MARKED, FIGURES) else "")
                       + (": the bar does not add up as it is, and the second engine read "
                          "it note for note as the reading has it" if alike else ""),
                suggestions=[f"as the heads stand: {_say(bar.now)}"])
        out.append(doubt)
    out.extend(mark_rolls(tree, spans, readings))
    from . import tuplet_brackets

    out.extend(tuplet_brackets.as_printed(tree, spans, readings))
    return out


def _columns(heads: Sequence[dict]) -> list[list[dict]]:
    """Heads standing at one x, left to right; each column low to high."""
    out: list[list[dict]] = []
    for token in sorted(heads, key=_x):
        w = token["box"][2] - token["box"][0]
        if out and _x(token) - _x(out[-1][0]) <= 0.45 * w:
            out[-1].append(token)
        else:
            out.append([token])
    return [sorted(column, key=_place) for column in out]


def _timed(measure: ET.Element, number: int) -> list[tuple[int, int | None, ET.Element]]:
    """(onset in divisions, place on the staff, note) of each sounding note of
    the staff, grace notes apart, in the order they sound."""
    out = []
    cursor = last = 0
    for element in measure:
        if element.tag == "note":
            if element.find("grace") is not None:
                continue
            chord = element.find("chord") is not None
            if element.find("rest") is None and _mine(element, number):
                out.append((last if chord else cursor, _height(element), element))
            if not chord:
                last = cursor
                cursor += frame._ticks(element)
        elif element.tag == "backup":
            cursor = max(0, cursor - frame._ticks(element))
        elif element.tag == "forward":
            cursor += frame._ticks(element)
    return sorted(out, key=lambda t: (t[0], t[1] if t[1] is not None else 0))


def _tremolo(note: ET.Element, strokes: int) -> None:
    """Write a roll of so many strokes on `note`; 0 is a z (a buzz roll)."""
    notations = note.find("notations")
    if notations is None:
        notations = ET.Element("notations")
        at = next((k for k, child in enumerate(note) if child.tag in ("lyric", "play")),
                  len(note))
        note.insert(at, notations)
    ornaments = notations.find("ornaments")
    if ornaments is None:
        ornaments = ET.SubElement(notations, "ornaments")
    kind = "single" if strokes else "unmeasured"
    ET.SubElement(ornaments, "tremolo", {"type": kind}).text = str(min(strokes, 4))


def _chord_of(measure: ET.Element, note: ET.Element) -> list[ET.Element]:
    """The notes of `note`'s chord, the first of them first."""
    notes = measure.findall("note")
    first = next(k for k, n in enumerate(notes) if n is note)
    while first and notes[first].find("chord") is not None:
        first -= 1
    last = first + 1
    while last < len(notes) and notes[last].find("chord") is not None:
        last += 1
    return notes[first:last]


def mark_rolls(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict]
               ) -> list[dict]:
    """A single tremolo, with as many strokes as were seen, on each note of
    the file whose head has a roll's stroke across its stem, or over or
    under it where it is a whole note (`roll`, from `rolled`).  Changes
    `tree`; returns one resolved doubt a bar marked, and an open one
    (`ROLL_UNPLACED`) for a bar or a page whose strokes were seen and could not
    be given to a note.  A chord is rolled once and gets one, on its first
    note, as MusicXML writes it.

    A bar's heads and the file's notes are paired in order -- the heads'
    columns left to right against the notes' onsets, each low to high --
    only where they are as many, chord for chord, at the same places on the
    staff.  Otherwise the bar is not marked.  On the 43 engraved percussion
    pieces (`NOTES.md`, "Snare parts, tuplet numbers and rolls"): of the 74
    rolled notes the count holds right, 60 came out rolled clean and 62 of 79
    photocopied, and no note without a roll in the key was given one."""
    out: list[dict] = []
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return out
    for span in spans:
        reading = readings.get(span.page)
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)) if reading else None
        seen = sum(1 for t in ((reading or {}).get("tokens") or {}).values()
                   if isinstance(t, dict) and "box" in t and (t.get("roll") or (0,))[0] >= 1
                   and witness._real(t) >= witness.REAL)
        placed = sum(1 for tokens in (bars or {}).values() for t in tokens
                     if "box" in t and (t.get("roll") or (0,))[0] >= 1
                     and witness._real(t) >= witness.REAL)
        if seen > placed:
            out.append({"page": span.page, "part": None, "staff": None, "measure": None,
                        "number": None, "kind": ROLL_UNPLACED, "resolved": "",
                        "suggestions": ["mark the rolled notes of this page by hand"],
                        "detail": f"{seen - placed} note{'s' if seen - placed > 1 else ''} on "
                                  "this page carry a roll's strokes, in bars where "
                                  "what was seen on the original could not be lined up with the reading's; no "
                                  "tremolo was written for them"})
        for (row, index), tokens in sorted((bars or {}).items(),
                                           key=lambda kv: (kv[0][1], kv[0][0])):
            heads = [t for t in tokens if "box" in t
                     and str(witness._value(t, "cls") or "").startswith("note_")
                     and witness._real(t) >= witness.REAL
                     and witness._value(t, "grace") in (None, "none")]
            rolls = sum(1 for t in heads if (t.get("roll") or (0,))[0] >= 1)
            if not rolls and not any(t.get("faint_roll") for t in heads):
                continue
            part, number = staves[row]
            measures = part.findall("measure")
            if index >= len(measures):
                continue
            several = sum(1 for which, _n in staves if which is part) > 1
            unpaired = {"page": span.page, "part": part.get("id"),
                        "staff": number if several else None, "measure": index,
                        "number": measures[index].get("number"), "kind": ROLL_UNPLACED,
                        "resolved": "",
                        "suggestions": ["mark the rolled notes of this bar by hand"],
                        "detail": f"{rolls} note{'s' if rolls > 1 else ''} of this bar carry a "
                                  "roll's stroke across the stem on the original, and the bar's "
                                  "heads could not be paired one for one with the reading's notes "
                                  "(another number of notes, or at other places on the staff); "
                                  "no tremolo was written"}
            timed = _timed(measures[index], number)
            if len(timed) != len(heads) or any(h is None for _a, h, _n in timed):
                out.extend([unpaired] if rolls else [])
                continue
            columns = _columns(heads)
            onsets = sorted({at for at, _h, _n in timed})
            if [len(c) for c in columns] != [sum(1 for t in timed if t[0] == at)
                                             for at in onsets]:
                out.extend([unpaired] if rolls else [])
                continue
            ordered = [t for column in columns for t in column]
            shift = min(h for _a, h, _n in timed) - min(_place(t) for t in ordered)
            if any(h - shift != _place(t) for (_a, h, _n), t in zip(timed, ordered)):
                out.extend([unpaired] if rolls else [])
                continue
            marked, faint = 0, set()
            sure = {at for (at, _h, _n), t in zip(timed, ordered)
                    if (t.get("roll") or (0,))[0] >= 1}
            for (at, _h, note), token in zip(timed, ordered):
                count = (token.get("roll") or (0,))[0]
                chord = _chord_of(measures[index], note)
                if token.get("faint_roll") and at not in sure and all(
                        n.find("notations/ornaments/tremolo") is None for n in chord):
                    faint.add(at)
                if count >= 1 and all(n.find("notations/ornaments/tremolo") is None
                                      for n in chord):
                    _tremolo(chord[0], 0 if token.get("buzz") else count)
                    marked += 1
            if faint:
                out.append({**unpaired,
                            "detail": f"{'a chord' if len(faint) == 1 else 'chords'} of this bar "
                                      "may carry a roll's strokes on the original: fewer than "
                                      "three were seen across the stem, too few to be sure of; "
                                      "no tremolo was written",
                            "suggestions": ["mark the chord as a roll by hand, if it is one"]})
            if marked:
                out.append({"page": span.page, "part": part.get("id"),
                            "staff": number if several else None, "measure": index,
                            "number": measures[index].get("number"), "suggestions": [],
                            "kind": frame.KIND, "resolved": ROLLS,
                            "detail": f"{marked} note{'s' if marked > 1 else ''} of this bar "
                                      "carry a roll's strokes on the original "
                                      "(neither engine reads one), and each is written with a "
                                      "tremolo of as many strokes as were seen"})
    return out


def take(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
         part_id: str, measure: int, staff: int | None = None) -> str:
    """A person's choice of the rebuilt bar (a `KIND` doubt's suggestion): it
    is written into `tree`, in place, whatever kind of rebuild it is.  Returns
    a sentence saying what was done; raises `decisions.Refused` with one
    saying why not.  The server has no action for this yet.
    """
    from .decisions import Refused

    for bar in _differing(tree, spans, readings):
        if bar.part.get("id") != part_id or bar.index != measure \
                or staff is not None and bar.number != staff:
            continue
        if not _write(tree, bar):
            raise Refused("This bar's notes cannot be moved on their own: a grace note, a "
                          "clef inside the bar, or a voice shared with another staff.")
        return (f"bar {bar.measure.get('number') or measure + 1} now holds its notes at the "
                "times the heads and beams on the original spell")
    raise Refused("The original spells no other rhythm for this bar than the reading has.")
