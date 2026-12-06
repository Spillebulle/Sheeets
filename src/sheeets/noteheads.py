"""Noteheads read off the page: the shape of each head the first engine boxed.

Copisteria, which writes the file, has no class for an x-notehead, so a drum
part from it is all round heads; until this the only witness to a cross was
Audiveris, copied where both engines put a note at the same time on the same
line (`two_engines.copy_noteheads`).  On the 14 unpitched pieces of the
engraved percussion set that left 124 of 1,439 crosses written round among
the notes counted right (`NOTES.md`, "Noteheads read off the page
(2026-11-14)").

But Copisteria's detector boxes every head it reads, and its reading says
which of its file's notes each box is.  So the head can be looked at.  A box
is the head and little else, and the shapes engraved for percussion differ in
where the ink is:

- an ordinary black head is an ellipse tilted up to the right: ink above and
  below its middle, two corners white;
- a cross is two strokes corner to corner: ink in all four corners, white
  above and below the middle (a publisher's thin strokes reach the corners
  less, but evenly);
- a triangle pointing down is inked across the top and hardly at the bottom;
- anything else black (a diamond, a triangle pointing sideways) is another
  shape.

Staff lines are taken out first (a row with ink on both sides of the box),
and only black heads are judged: a half or whole note on a line has the line
through its hole.  Measured on the 43 tuning pieces against their keys: of
heads paired with a key's note, 1,419 of 1,430 crosses read as crosses clean
and photocopied, no ordinary head of 14,606 / 14,647 as a cross, every
triangle and diamond as another shape.  On real paper ("Thin crosses and
triangles (2026-11-14)"): the fleet's drum-kit part's thin crosses (434 of
443) and triangles (538 of 561), looked at by eye; no ordinary head of three
parts read as either.

What is done with a shape is in `as_printed`, which has its own measurements.
Pure functions but `page_images`, which finds the files.
"""

from __future__ import annotations

import math
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

CROSS, ROUND, OTHER = "x", "normal", "other"
REPEATED = 3   # so many crosses on one line of a percussion staff are their own witness
TRIANGLE = "inverted triangle"     # MusicXML's name for a triangle with its point down

# The values printed with a black head.
BLACK = frozenset({"quarter", "eighth", "16th", "32nd", "64th", "128th"})

INK = 128             # darker than this is ink, on a page prepared for the engine
_LINE = 0.8           # a row this inked on both sides of the box is a staff line


def _fraction(ink: np.ndarray, mask: np.ndarray) -> float:
    return float(ink[mask].mean()) if mask.any() else math.nan


def features(page: np.ndarray, box: Sequence[float]) -> dict[str, float] | None:
    """Where the ink is inside a head's box, as fractions of each region, with
    the staff lines taken out; None for a box off the page or too small."""
    x1, y1, x2, y2 = box
    width = x2 - x1
    left, top, right, bottom = (int(round(v)) for v in box)
    height_px, width_px = page.shape[:2]
    if left < 0 or top < 0 or right > width_px or bottom > height_px \
            or right - left < 6 or bottom - top < 6:
        return None
    ink = page < INK
    core = ink[top:bottom, left:right]
    margin = max(2, int(round(width * .5)))
    before = ink[top:bottom, max(0, left - margin):max(0, left - 2)]
    after = ink[top:bottom, min(width_px, right + 2):min(width_px, right + margin)]
    if not before.size or not after.size:
        return None
    line = (before.mean(axis=1) > _LINE) & (after.mean(axis=1) > _LINE)
    rows, columns = core.shape
    y = ((np.arange(rows) + .5) / rows)[:, None] * np.ones((1, columns))
    x = np.ones((rows, 1)) * ((np.arange(columns) + .5) / columns)[None, :]
    kept = ~line[:, None] & np.ones_like(core)

    def part(mask):
        return _fraction(core, mask & kept)

    middle = abs(x - .5) < .12
    above, below = part(middle & (y < .3)), part(middle & (y > .7))
    notch = [v for v in (above, below) if not math.isnan(v)]
    return {
        "fill": part((x > .15) & (x < .85) & (y > .1) & (y < .9)),
        "centre": part((abs(x - .5) < .15) & (abs(y - .5) < .15)),
        "notch": sum(notch) / len(notch) if notch else math.nan,   # above and below the middle
        "tl": part((x < .3) & (y < .3)), "tr": part((x > .7) & (y < .3)),
        "bl": part((x < .3) & (y > .7)), "br": part((x > .7) & (y > .7)),
        "top": part((y >= .1) & (y < .35)), "bottom": part((y >= .65) & (y < .9)),
    }


def shape(page: np.ndarray, box: Sequence[float], value: str) -> str | None:
    """`CROSS`, `ROUND`, `TRIANGLE` or `OTHER` for a black head (`value` its note value,
    "eighth", "16th", ...); None where the head is not judged: a hollow head,
    a box off the page, a region all staff line.

    The thresholds, on the 43 tuning pieces clean and photocopied: white
    above and below the middle (`notch`) is under 0.38 for 99 % of crosses
    and over 0.65 for 99 % of ordinary heads; a cross's corners are each over
    0.37 and its top right over 0.50, where a triangle pointing right has
    under 0.43 there (the last guard: without it 3 and 12 triangles were
    crosses).  An ordinary black head is over 0.85 filled; a diamond 0.73 to
    0.79, a triangle 0.68 to 0.81.

    A publisher's thin cross is a cross the second way: the middle above and
    below white (`notch` under 0.3), the centre inked, every corner over 0.2
    and none under half the fullest (thin strokes reach all four about
    evenly), and the top as inked as the bottom (within 0.2).  On the
    fleet's drum-kit part 434 of 443 crosses, which the first way read as
    another shape for corners of 0.29 to 0.55; no ordinary head, triangle
    or diamond of the tuning pieces, and none of the part's triangles.

    A triangle pointing down (`TRIANGLE`) has the top band at least 0.6
    inked, the bottom at most 0.4 and 0.3 less, and both top corners over
    0.45 (an ellipse tilted up to the right leaves its top left white).  No
    class for a triangle pointing up: no page here prints one.
    """
    if value not in BLACK:
        return None
    found = features(page, box)
    if found is None or any(math.isnan(v) for v in found.values()):
        return None
    corners = [found["tl"], found["tr"], found["bl"], found["br"]]
    if found["notch"] < .5 and found["centre"] >= .6 and min(corners) >= .3 \
            and found["tr"] >= .45:
        return CROSS
    if found["notch"] < .3 and found["centre"] >= .5 and min(corners) >= .2 \
            and min(corners) >= .5 * max(corners) \
            and abs(found["top"] - found["bottom"]) <= .2:
        return CROSS                      # thin strokes
    if found["notch"] >= .6 and found["fill"] >= .85:
        return ROUND
    if found["top"] >= .6 and found["bottom"] <= .4 and found["top"] - found["bottom"] >= .3 \
            and min(found["tl"], found["tr"]) >= .45:
        return TRIANGLE
    return OTHER


# ---------------------------------------------------------------- the rule

WRITTEN = "noteheads-as-printed"      # resolved: heads written as the page prints them
UNSURE = "notehead-differs"           # the page shows another head than the file has

_STEPS = "CDEFGAB"
_REAL = 0.5
# What comes before <notehead> in a <note>, in the order MusicXML requires.
_BEFORE = {"grace", "cue", "chord", "pitch", "rest", "unpitched", "duration", "tie",
           "instrument", "footnote", "level", "voice", "type", "dot", "accidental",
           "time-modification", "stem"}


def _value(token: dict, name: str):
    return (token.get(name) or {}).get("v") if isinstance(token.get(name), dict) else None


def _line(note: ET.Element) -> tuple[str, str] | None:
    """The line or space a note stands on, as the file names it."""
    for tag, step, octave in (("unpitched", "display-step", "display-octave"),
                              ("pitch", "step", "octave")):
        found = note.find(tag)
        if found is not None:
            s, o = (found.findtext(step) or "").strip(), (found.findtext(octave) or "").strip()
            return (s, o) if s in _STEPS and o.lstrip("-").isdigit() else None
    return None


def _height(line: tuple[str, str] | None) -> int | None:
    return None if line is None else int(line[1]) * 7 + _STEPS.index(line[0])


def _head(note: ET.Element) -> str:
    return (note.findtext("notehead") or "").strip().lower() or ROUND


def _ticks(element: ET.Element) -> int:
    text = (element.findtext("duration") or "").strip()
    try:
        return int(float(text)) if text else 0
    except ValueError:
        return 0


def _staff_notes(measure: ET.Element, number: int, divisions: int) -> list[tuple]:
    """(onset in quarters, note) of each sounding note of one staff, in order."""
    out, cursor, last = [], 0, 0
    for element in measure:
        if element.tag == "note":
            if element.find("grace") is not None:
                continue
            chord = element.find("chord") is not None
            onset = last if chord else cursor
            if element.find("rest") is None and \
                    (element.findtext("staff") or "1").strip() == str(number):
                out.append((Fraction(onset, divisions), element))
            if not chord:
                last, cursor = cursor, cursor + _ticks(element)
        elif element.tag == "backup":
            cursor = max(cursor - _ticks(element), 0)
        elif element.tag == "forward":
            cursor += _ticks(element)
    return out


def _divisions(part: ET.Element) -> list[int]:
    out, held = [], 1
    for measure in part.findall("measure"):
        text = measure.findtext("attributes/divisions")
        if text and text.strip().isdigit() and int(text) > 0:
            held = int(text)
        out.append(held)
    return out


def pair(tokens: Sequence[dict], placed: Sequence[tuple]) -> list[tuple[dict, tuple]] | None:
    """Each head the reader kept in a bar with the file's note it is: the
    heads stand on exactly the lines of the notes, as many on each (counted
    from the lowest of each side, so the clef does not come into it), and
    on a line they pair in order, left to right and by onset.  None if not."""
    heads = [t for t in tokens if str(_value(t, "cls") or "").startswith("note_")
             and float((t.get("real") or {}).get("p", 1.0)) >= _REAL
             and _value(t, "grace") in (None, "none")]
    heights = [_height(_line(note)) for _onset, note in placed]
    if not heads or len(heads) != len(placed) or any(h is None for h in heights) \
            or any("box" not in t for t in heads):
        return None
    places = [int(_value(t, "pos") or 0) for t in heads]
    shift = min(heights) - min(places)
    if Counter(places) != Counter(h - shift for h in heights):
        return None
    out = []
    for place in sorted(set(places)):
        mine = sorted((t for t, p in zip(heads, places) if p == place),
                      key=lambda t: (t["box"][0] + t["box"][2]) / 2)
        theirs = sorted((n for n, h in zip(placed, heights) if h - shift == place),
                        key=lambda n: n[0])
        out.extend(zip(mine, theirs))
    return out


def _lines_with(tree: ET.ElementTree, wanted: str) -> dict[int, set]:
    """Staff (top to bottom, from 0) -> the lines on which some note has that head."""
    from . import witness

    out: dict[int, set] = {}
    for row, (part, number) in enumerate(witness._staves(tree)):
        for measure in part.findall("measure"):
            for note in measure.findall("note"):
                if note.find("rest") is None and _head(note) == wanted \
                        and (note.findtext("staff") or "1").strip() == str(number):
                    out.setdefault(row, set()).add(_line(note))
    return out


def _set_head(note: ET.Element, wanted: str) -> None:
    found = note.find("notehead")
    if found is None:
        found = ET.Element("notehead")
        note.insert(sum(1 for child in note if child.tag in _BEFORE), found)
    found.text = wanted


def _say(heads: Sequence[tuple]) -> str:
    return ", ".join(f"{line[0]}{line[1]}@{float(onset):g}" for onset, line in heads)


def page_images(readings: str | Path, pages: str | Path, spans: Sequence) -> dict[int, Path]:
    """page -> the picture its reading's boxes are in (`page001-deskew.png`
    beside `page001-deskew.dets_*.json`), where there is one."""
    from .recognize.engines import page_file

    out = {}
    for span in spans:
        found = page_file(Path(readings), span.page, ".reading.json")
        if found is None:
            continue
        image = Path(pages) / (found.name[:-len(".reading.json")] + ".png")
        if image.exists():
            out[span.page] = image
    return out


def _picture(image) -> np.ndarray:
    if isinstance(image, np.ndarray):
        return image
    from PIL import Image

    with Image.open(image) as picture:
        return np.asarray(picture.convert("L"))


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               images: Mapping[int, object], other: ET.ElementTree | None = None
               ) -> list[dict]:
    """Write each cross or triangle the page prints that a second witness confirms, and
    list what else the page shows that the file does not.  Changes `tree`
    (the `<notehead>` of a note, nothing else); returns each bar as the
    fields of a doubt.  `readings` are the pages' readings with boxes
    (`rhythm.load`), `images` the pictures they were read from (an array or
    a file), `other` the second engine's file or None.

    A cross the reader sees is written where the note is not one already and

    - the second engine read a cross on that line of that staff anywhere in
      the piece, or
    - the staff is a percussion staff and some other note on that line of it
      is a cross in the file as it stood before this, or
    - no second engine has read the page, the staff is a percussion staff and
      the page shows `REPEATED` crosses or more on that line of it.  Without
      this a photocopied drum kit read by the first engine alone, which has
      no cross of its own, came out with every head round (2026-12-04).

    Measured on the 43 tuning pieces (finished files, `NOTES.md`): 58 heads
    clean and 60 photocopied written, every one whose note the key has a
    cross there (55 and 56 more crosses right, 6 of them over a diamond the
    second engine had put on a cross); the 62 and 65 that fail the guard
    were crosses too (a snare part's cross-sticks on its snare line, a
    bass-drum part's cymbal), and are listed as doubts.  A round head the
    file has as a cross, and on a percussion staff a black head of another
    shape where the file has a round one, are listed; neither is changed.
    (A head the file has as a cross is not said to be another shape: thin
    printed crosses read that way, 131 false alarms on a drum-kit part.)  No head changed on the generated
    pieces or on 200 real piano systems.

    A triangle pointing down is treated as a cross is, with the second
    engine's (or the file's) `inverted triangle` on that line as the
    witness; unconfirmed, on a percussion staff, it is a doubt that names
    it and offers it.  No engraved set prints one (LilyPond draws the key's
    `inverted triangle` round), so nothing here changed on them; on the
    drum-kit part 538 triangles became a doubt that says "triangle" in place
    of "neither ordinary nor a cross", and its thin crosses, read as crosses
    now, gave 295 crosses written (every one looked at in a sample of 64
    was a cross).
    """
    from . import notes as notes_mod
    from . import witness

    staves = witness._staves(tree)
    if not staves:
        return []
    clefs = [[bar.clef for bar in staff.bars] for staff in notes_mod.staves(tree)]
    mine = {head: _lines_with(tree, head) for head in (CROSS, TRIANGLE)}
    theirs: dict[str, dict[int, set]] = {CROSS: {}, TRIANGLE: {}}
    if other is not None:
        for head in theirs:
            found = _lines_with(other, head)
            if len(witness._staves(other)) == len(staves):
                theirs[head] = found
            elif len(staves) == 1 and found:   # one staff the second engine split in parts
                theirs[head] = {0: set().union(*found.values())}
    divisions = {id(part): _divisions(part) for part, _n in staves}
    looked: list[tuple] = []
    repeated: dict[tuple, int] = {}   # crosses seen per staff and line of percussion
    for span in spans:
        reading, image = readings.get(span.page), images.get(span.page)
        if not reading or image is None:
            continue
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span))
        if not bars:
            continue
        page = _picture(image)
        for (row, index), tokens in sorted(bars.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            part, number = staves[row]
            measures = part.findall("measure")
            if index >= len(measures):
                continue
            measure = measures[index]
            paired = pair(tokens, _staff_notes(measure, number, divisions[id(part)][index]))
            if not paired:
                continue
            percussion = index < len(clefs[row]) and clefs[row][index] == "percussion"
            heads = [(shape(page, token["box"], str(_value(token, "cls"))[5:]), onset, note)
                     for token, (onset, note) in paired]
            looked.append((span, row, index, percussion, heads))
            for seen, _onset, note in heads:
                if seen == CROSS and percussion:
                    repeated[row, _line(note)] = repeated.get((row, _line(note)), 0) + 1
    out: list[dict] = []
    for span, row, index, percussion, heads in looked:
        part, number = staves[row]
        measure = part.findall("measure")[index]
        written: dict[str, list] = {CROSS: [], TRIANGLE: []}
        held = []
        unsure: dict[str, list] = {CROSS: [], ROUND: [], OTHER: [], TRIANGLE: []}
        for seen, onset, note in heads:
            now, line = _head(note), _line(note)
            if seen in (CROSS, TRIANGLE) and now != seen:
                if (line in theirs[seen].get(row, ())
                        or percussion and line in mine[seen].get(row, ())
                        or percussion and other is None and seen == CROSS
                        and repeated.get((row, line), 0) >= REPEATED):
                    _set_head(note, seen)
                    written[seen].append((onset, line))
                    held.append(now)
                elif seen == CROSS or percussion:
                    unsure[seen].append((onset, line))
            elif seen == ROUND and now == CROSS:
                unsure[ROUND].append((onset, line))
            elif seen == OTHER and percussion and now == ROUND:
                unsure[OTHER].append((onset, line))
        several = sum(1 for p, _n in staves if p is part) > 1
        where = {"page": span.page, "part": part.get("id"),
                 "staff": number if several else None, "measure": index,
                 "number": measure.get("number")}
        if any(written.values()):
            was = " and ".join(sorted(set(held)))
            names = [name for head, name in ((CROSS, "crosses"), (TRIANGLE, "triangles"))
                     if written[head]]
            printed = "; and ".join(
                f"{len(written[head])} {name} notehead(s)"
                + (f" at {_say(written[head])}" if len(names) > 1 else "")
                for head, name in ((CROSS, "cross"), (TRIANGLE, "triangle (point down)"))
                if written[head])
            at = "" if len(names) > 1 else f", at {_say(written[CROSS] or written[TRIANGLE])}"
            out.append({**where, "kind": WRITTEN, "suggestions": [],
                        "resolved": f"{' and '.join(names)} written as the original prints them",
                        "detail": f"the original prints {printed} here "
                                  f"that the reading had as {was} heads{at}; "
                                  f"written as {' and '.join(names)}, " + (
                                      "the original showing them on that line again and again"
                                      if other is None else
                                      "the second engine or the staff's other notes on that "
                                      f"line having {' and '.join(names)} too")})
        said, offered = [], []
        if unsure[CROSS]:
            said.append("the original prints a cross notehead that nothing else here "
                        f"confirms at {_say(unsure[CROSS])}")
            offered.append(f"x at {_say(unsure[CROSS])}")
        if unsure[ROUND]:
            said.append("the original prints an ordinary head where the reading has a cross "
                        f"at {_say(unsure[ROUND])}")
            offered.append(f"normal at {_say(unsure[ROUND])}")
        if unsure[TRIANGLE]:
            said.append("the original prints a triangle notehead, point down, that nothing "
                        f"else here confirms at {_say(unsure[TRIANGLE])}")
            offered.append(f"{TRIANGLE} at {_say(unsure[TRIANGLE])}")
        if unsure[OTHER]:
            said.append("the original prints a black head that is neither ordinary nor a "
                        f"cross at {_say(unsure[OTHER])}")
        if said:
            out.append({**where, "kind": UNSURE, "suggestions": offered, "resolved": "",
                        "detail": "; ".join(said) + "; the reading was not changed"})
    return out
