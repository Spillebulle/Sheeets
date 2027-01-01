"""What a doubt lets a person choose between, drawn, and where its bar is on
the scan.

A doubt with a candidate used to be answered Right or Wrong: a judgement of
the file with the alternative out of sight.  Here each version of the bar is
engraved on its own -- the bar as the file has it, and the bar as it would be
if what the doubt offers were taken -- with the notes that differ marked in
each, so that the person picks the one that matches the page.

Two rules keep it honest:

* a candidate that can be taken is drawn from a copy of the file with the
  offer *applied by the function that takes it* (`offers.apply`), so the
  picture and the new version cannot disagree;
* nothing here decides anything.  A bar's box on the scan is where the first
  engine saw the bar, a drawing is a drawing; the answer is the person's.

Pure functions over trees and dictionaries; `app.py` reads the files, caches
the answer and serves it.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from .. import decisions, edits, many_bars, page_spans, streams, witness
from ..recognize.engines import opens_line, systems_from_reading
from . import offers, render

# Part of the cache key: change it when what is offered or drawn changes.  The
# drawing's own number is in it, so that a change to how pages are drawn
# (`render.LAYOUT`) draws the choices again too: 0.7.2 offered the other
# reading on more doubts and drew noteheads anew, and the owner was still
# served the choices kept from before it (2026-12-11).
DRAWN = f"7.{render.LAYOUT}"
# Part of the key where every bar is on the scan is kept under (`bar_boxes`,
# `fits`, `on_page`): change it when what they give changes.  It does not
# carry `render.LAYOUT`, which says nothing about the scan: with it, every
# release that drew pages anew worked every piece's boxes out again while
# devices were asking for everything at once (2026-12-11).
BOXES = "6"

FILE = "file"
# The words on each card.  "file" is always the first.
LABELS = {
    FILE: "In the reading",
    "second-engine-bar": "Second engine",
    "second-reading-bar": "Second reading",
    "rhythm-as-printed": "Rhythm as printed",
    "put-bar-in": "With the bar put in",
    "take-bar-out": "Without this bar",
    "repeat-previous-bar": "The bar before, again",
    "recorded-otherwise": "Written the other way",
    "heads-as-printed": "With the printed notehead",
}
# The children of <attributes>, in the order MusicXML wants them.
_ATTRIBUTES = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
               "staff-details", "transpose")
_NOTE_ID = re.compile(r'<g id="([^"]+)" class="')
# Verovio options for one bar on its own: as wide and as tall as the music.
_OPTIONS = {"adjustPageHeight": True, "adjustPageWidth": True, "breaks": "none",
            "pageMarginLeft": 30, "pageMarginRight": 30, "pageMarginTop": 30,
            "pageMarginBottom": 30, "header": "none", "footer": "none",
            "svgViewBox": True, "scale": 60}


# ----------------------------------------------------------- a bar on its own


def _part(tree: ET.ElementTree, part_id: str) -> ET.Element | None:
    return next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)


def in_force(measures: list[ET.Element], first: int) -> dict[tuple[str, str], ET.Element]:
    """What the bars before `first` leave standing: the last divisions, key,
    time, clef (of each staff) and so on stated in them."""
    held: dict[tuple[str, str], ET.Element] = {}
    for measure in measures[:first]:
        for attributes in measure.iter("attributes"):
            for child in attributes:
                if child.tag in _ATTRIBUTES:
                    held[(child.tag, child.get("number") or "")] = child
    return held


def _leading(measure: ET.Element) -> list[ET.Element]:
    """The <attributes> a measure opens with, before any of its music."""
    out = []
    for child in measure:
        if child.tag == "attributes":
            out.append(child)
        elif child.tag in ("note", "backup", "forward"):
            break
    return out


def _signatures(measure: ET.Element, divisions: int) -> tuple[list[tuple[ET.Element, tuple]], int]:
    """Each note and rest of a measure with what it is: (staff, when it
    starts, how long, pitch or "rest", notehead, grace, tremolo strokes), in
    whole-note-free units (quarters), so two readings written in different
    divisions compare.  An unpitched note is the pitch on its line, as the
    doubts compare them (`notes.unpitched_as_pitches`)."""
    out, at, last = [], 0, 0
    for child in measure:
        if child.tag == "attributes":
            stated = child.findtext("divisions")
            if stated and stated.strip().isdigit() and int(stated):
                divisions = int(stated)
        elif child.tag in ("backup", "forward"):
            step = int(float(child.findtext("duration") or 0))
            at += step if child.tag == "forward" else -step
        elif child.tag == "note":
            grace = child.find("grace") is not None
            length = 0 if grace else int(float(child.findtext("duration") or 0))
            onset = last if child.find("chord") is not None else at
            if child.find("chord") is None:
                at += length
            last = onset
            if child.find("rest") is not None:
                what: object = "rest"
            else:
                pitch, loose = child.find("pitch"), child.find("unpitched")
                if pitch is not None:
                    what = (pitch.findtext("step"), pitch.findtext("octave"),
                            float(pitch.findtext("alter") or 0))
                elif loose is not None:
                    what = (loose.findtext("display-step"), loose.findtext("display-octave"), 0.0)
                else:
                    what = "?"
            head = (child.findtext("notehead") or "").strip()
            tremolo = child.findtext("notations/ornaments/tremolo") or ""
            out.append((child, ((child.findtext("staff") or "1").strip(),
                                Fraction(onset, divisions), Fraction(length, divisions), what,
                                "" if head == "normal" else head, grace, tremolo.strip())))
    return out, divisions


def excerpt(tree: ET.ElementTree, part_id: str, first: int, last: int, prefix: str,
            number: str | None = None) -> tuple[str, list[tuple[str, int, tuple]]] | None:
    """Bars `first` to `last` of one part as a MusicXML file of their own,
    opening with the clef, key and time in force there, and every note and
    rest named: [(id, measure index, what it is)].  None where the part has
    no such bars.  `number` is drawn as the first bar's number in place of
    its own: another reading's bar is shown under the number the file's has,
    not the one that reading counted to."""
    part = _part(tree, part_id)
    measures = part.findall("measure") if part is not None else []
    first, last = max(first, 0), min(last, len(measures) - 1)
    if part is None or first > last:
        return None
    root = ET.Element("score-partwise", {"version": "3.1"})
    listed = ET.SubElement(ET.SubElement(root, "part-list"), "score-part", {"id": part_id})
    ET.SubElement(listed, "part-name")     # no name: it would be drawn beside every bar
    out = ET.SubElement(root, "part", {"id": part_id})
    held = in_force(measures, first)
    divisions = next((int(e.text) for (tag, _n), e in held.items()
                      if tag == "divisions" and (e.text or "").strip().isdigit()), 1) or 1
    named: list[tuple[str, int, tuple]] = []
    for index in range(first, last + 1):
        measure = copy.deepcopy(measures[index])
        measure.attrib.pop("width", None)
        if index == first and number is not None:
            measure.set("number", str(number))
        for child in list(measure):
            if child.tag == "print":
                measure.remove(child)
            elif child.tag == "attributes":
                for style in child.findall("measure-style"):
                    child.remove(style)     # a rest of N bars is one bar here
        if index == first:
            for attributes in _leading(measure):
                for child in attributes:
                    if child.tag in _ATTRIBUTES:
                        held[(child.tag, child.get("number") or "")] = child
                measure.remove(attributes)
            opening = ET.Element("attributes")
            if ("divisions", "") not in held:
                ET.SubElement(opening, "divisions").text = str(divisions)
            for (_tag, _number), child in sorted(
                    held.items(), key=lambda kv: (_ATTRIBUTES.index(kv[0][0]), kv[0][1])):
                opening.append(copy.deepcopy(child))
            measure.insert(0, opening)
        found, divisions = _signatures(measure, divisions)
        for note, what in found:
            name = f"{prefix}n{len(named)}"
            note.set("id", name)
            named.append((name, index, what))
        out.append(measure)
    _as_it_sounds(out)
    return ET.tostring(root, encoding="unicode"), named


def _as_it_sounds(part: ET.Element) -> None:
    """Give every note the sign it needs to be read as what it is.  A note
    the file has as a flat and prints without one was drawn like the page's
    natural, and the doubt about it looked like two pictures of one thing."""
    try:
        for measure, frame in zip(part.findall("measure"), edits.frames(part)):
            streams.accidentals(measure, frame)
    except Exception:            # a bar that cannot be followed is drawn as it is
        pass


def differing(mine: list[tuple], theirs: list[tuple]) -> tuple[set[str], set[str]]:
    """The notes of each of two bars that the other does not have: by what
    they are, counted, so one of two equal notes missing marks one."""
    def beyond(notes, others):
        left = Counter(what for _id, _m, what in others)
        out = set()
        for name, _measure, what in notes:
            if left[what]:
                left[what] -= 1
            else:
                out.add(name)
        return out
    return beyond(mine, theirs), beyond(theirs, mine)


def marked(svg: str, names: set[str]) -> str:
    """The drawing with the notes named given the class `differs`."""
    if not names:
        return svg
    return _NOTE_ID.sub(
        lambda m: f'<g id="{m.group(1)}" class="differs ' if m.group(1) in names else m.group(0),
        svg)


def draw(musicxml: str) -> str:
    """A few bars as one small SVG; "" where they cannot be drawn."""
    try:
        pages = render.draw_pages(musicxml, options=_OPTIONS)
    except Exception:
        return ""
    return pages[0] if pages else ""


# ------------------------------------------------------------- the choices


def choices(tree: ET.ElementTree, report: dict, index: int,
            second: ET.ElementTree | None = None, seen: dict | None = None,
            paired: tuple | None = None, own: ET.ElementTree | None = None,
            own_paired: tuple | None = None) -> list[dict]:
    """The versions of a doubt's bar a person can choose between; empty where
    the doubt has no alternative that can be drawn.

    Each is {"id", "label", "doubt", "take", "answer", "svg", "note",
    "differs"}: `take` true means choosing it takes what doubt number `doubt`
    offers (a new version); otherwise choosing it gives this doubt the answer
    `answer` -- "right" for the file's own bar, "suggestion" for a candidate
    that can be seen and not taken.  The first is always the file's.

    The offers of the other open doubts on the same bar are candidates too
    (a bar the engines read differently may also have a rhythm the page
    spells); each keeps the number of the doubt that offers it.  A doubt that
    is the record of something done is shown no other doubt's offers.

    `own` is the first engine's own second reading.  `paired` is
    `decisions.pairing(tree, second)` and `own_paired` the same of `own`, for
    a caller that asks about many doubts of one version.
    """
    doubts = [dict(d) for d in report.get("doubts", [])]
    if not 0 <= index < len(doubts):
        return []
    doubt = doubts[index]
    part_id, at = doubt.get("part"), doubt.get("measure")
    if not part_id or at is None:
        return []
    at = int(at)
    pages = report.get("pages") if isinstance(report.get("pages"), list) else []
    have = {offers.SECOND_READING: second, offers.PAGE_READINGS: seen,
            offers.OWN_SECOND_READING: own}

    # (doubt index, action): this doubt's own offer first, then its bar's others.
    wanted = []
    for i in [index] + ([] if doubt.get("resolved") else
                        [i for i in range(len(doubts)) if i != index]):
        other = doubts[i]
        if other.get("part") != part_id or other.get("measure") is None \
                or int(other["measure"]) != at:
            continue
        action = offers.offered(other)
        needs = offers.OFFERS.get(action) if action else None
        if action and (needs is None or have.get(needs) is not None) \
                and action not in [a for _i, a in wanted]:
            wanted.append((i, action))
    # The first engine's own other reading of the bar, for a doubt that offers
    # nothing of its own: a reading to choose where it has the bar otherwise
    # (`offers.other_reading`), and nothing where it has the same.
    besides = None
    if own is not None and offers.other_reading(doubt) \
            and "second-reading-bar" not in [a for _i, a in wanted]:
        besides = (index, "second-reading-bar")
        wanted.append(besides)

    # (id, doubt, take, note, tree, first, last, bars that are the difference
    # on the file's side, and on this side: None for "compare the notes";
    # the number to draw on the bar, where it is not its own)
    made: list[tuple] = []
    window = (at, at)
    for i, action in wanted:
        after, listed = copy.deepcopy(tree), [dict(d) for d in doubts]
        theirs, lined = (own, own_paired) if action == "second-reading-bar" else (second, paired)
        try:
            _said, moved = offers.apply(action, after, listed, i, pages,
                                        second=theirs, seen=seen, paired=lined)
        except decisions.Refused as refused:
            if i == index and action in ("second-engine-bar", "second-reading-bar"):
                shown = _seen_only(tree, theirs, part_id, at, index, str(refused), lined,
                                   doubt.get("number"), action)
                if shown:
                    made.append(shown)
            continue
        except Exception:
            continue        # a drawing is never a reason to fail the screen
        if moved is None:
            bars = len(many_bars.of(doubts[i]))
            made.append((action, i, True, f"This puts it in all {bars} bars." if bars > 1 else "", after, at, at, None, None, None))
        elif i == index:
            # A bar goes in or comes out: each side is drawn with the bars
            # round the place, and the bar itself is what differs.  Nothing
            # else is offered beside it: the other candidates are of one bar.
            where, by = moved
            before = max(where - 1, 0)
            if by > 0:
                window = (before, where)
                made = [(action, i, True, "", after, before, where + by,
                         set(), set(range(where, where + by)), None)]
            else:
                window = (before, where + 1)
                made = [(action, i, True, "", after, before, where, {where}, set(), None)]
            break
    if not made and doubt.get("kind") == "engines-differ" and not doubt.get("resolved") \
            and not offers.offered(doubt):
        shown = _seen_only(tree, second, part_id, at, index, "", paired, doubt.get("number"))
        if shown:
            made.append(shown)
    if not made:
        return []

    mine = excerpt(tree, part_id, window[0], window[1], "c0")
    if mine is None:
        return []
    out = [{"id": FILE, "label": LABELS[FILE], "doubt": index, "take": False,
            "answer": "right", "note": "", "differs": 0}]
    texts, marks = [mine[0]], [set()]
    for name, i, take, note, other, first, last, ours, theirs, number in made:
        drawn = excerpt(other, part_id, first, last, f"c{len(out)}", number)
        if drawn is None:
            continue
        if ours is None:
            a, b = differing(mine[1], drawn[1])
            if (not take or (i, name) == besides) and not a and not b:
                continue    # nothing a person could tell apart, and nothing to take
        else:
            a = {n for n, m, _w in mine[1] if m in ours}
            b = {n for n, m, _w in drawn[1] if m in theirs}
        marks[0] |= a
        texts.append(drawn[0])
        marks.append(b)
        out.append({"id": name, "label": LABELS.get(name, "Another reading"), "doubt": i,
                    "take": take, "answer": "taken" if take else "suggestion", "note": note,
                    "differs": len(b)})
    if len(out) < 2:
        return []
    out[0]["differs"] = len(marks[0])
    for choice, text, names in zip(out, texts, marks):
        choice["svg"] = marked(draw(text), names)
    return out


def _seen_only(tree: ET.ElementTree, second: ET.ElementTree | None, part_id: str, at: int,
               index: int, why: str, paired: tuple | None = None,
               number: str | None = None, action: str = "second-engine-bar") -> tuple | None:
    """The other reading's bar as its own file has it, for a bar that cannot
    be taken (it was read under another clef, key or time): to look at."""
    if second is None:
        return None
    try:
        found = decisions.other_bar(tree, second, part_id, at, paired)
    except Exception:
        found = None
    if found is None or _part(second, part_id) is None:
        return None
    note = why or "The other reading's bar cannot be taken as it is."
    return (action, index, False, note, second, found[0], found[0], None, None,
            number)


# ----------------------------------------------------- the bar on the scan


def bar_boxes(tree: ET.ElementTree, pages: list, seen: dict) -> dict[tuple[str, int], tuple]:
    """(part id, measure index) -> (page, x1, y1, x2, y2): where the first
    engine saw that bar, in pixels of the image it read, with room round the
    staff for what is printed above and below.  Only bars its reading lines up
    with the file's (`witness.tokens_by_bar`); the others have no box, and a
    bar with none is shown on its whole page."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    out: dict[tuple[str, int], tuple] = {}
    if not staves or not parts:
        return out
    for raw in pages:
        if not isinstance(raw, dict) or "page" not in raw:
            continue
        span = SimpleNamespace(**{"parts": 0, "first_measure": 0, "measures": 0, **raw})
        if raw.get("part"):
            mine = page_spans.view(tree, raw)
            staves, parts = witness._staves(mine), mine.getroot().findall("part")
        reading = seen.get(str(span.page)) or seen.get(span.page)
        if not isinstance(reading, dict):
            continue
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        try:
            found = _bar_tokens(reading, len(staves), printed, witness.staves_on(staves, span))
        except Exception:
            continue
        for (row, index), (measure, tokens) in found.items():
            if row >= len(staves):
                continue
            boxes = [t["box"] for t in tokens if len(t.get("box") or ()) == 4]
            staff = measure.get("box") if measure and len(measure.get("box") or ()) == 4 else None
            if staff is None and not boxes:
                continue
            every = boxes + ([staff] if staff else [])
            x1, y1 = min(b[0] for b in every), min(b[1] for b in every)
            x2, y2 = max(b[2] for b in every), max(b[3] for b in every)
            room = (staff[3] - staff[1]) if staff else (y2 - y1)
            box = (x1 - 0.3 * room, y1 - 0.9 * room, x2 + 0.3 * room, y2 + 0.9 * room)
            key = (staves[row][0].get("id", ""), index)
            if key in out:
                old = out[key]
                box = (min(old[1], box[0]), min(old[2], box[1]),
                       max(old[3], box[2]), max(old[4], box[3]))
            out[key] = (int(span.page), *box)
    return out


def _bar_tokens(reading: dict, staves: int, printed: list[int], written) -> dict:
    """(staff row, measure index) -> (its measure token or None, its other
    tokens), as `witness.tokens_by_bar` lines them up."""
    tokens = [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)]
    owner, current = {}, None
    for token in tokens:
        if witness._value(token, "cls") == "measure":
            current = token
        elif current is not None:
            owner[id(token)] = current
    systems = systems_from_reading(reading, staves)
    out: dict = {}
    if systems and sum(systems) == len(printed):
        # The whole page lines up: every bar's own measure token is known,
        # an empty bar's too (the walk is `witness.tokens_by_bar`'s).
        starts, at = [], 0
        for count in systems:
            starts.append(at)
            at += count
        line = bar = -1
        for token in tokens:
            if witness._value(token, "cls") == "measure":
                if opens_line(token) or line < 0:
                    line, bar = line + 1, 0
                else:
                    bar += 1
                out[(line % staves, printed[starts[line // staves] + bar])] = (token, [])
            elif line >= 0:
                out[(line % staves, printed[starts[line // staves] + bar])][1].append(token)
        return out
    found = witness.tokens_by_bar(reading, staves, printed, written) or {}
    for key, held in found.items():
        if held:
            out[key] = (owner.get(id(held[0])), held)
    return out


def on_page(box: tuple, size: tuple[float, float]) -> list[float] | None:
    """A box in pixels as fractions of its page (left, top, right, bottom),
    or None where it does not lie on a page of that size: the boxes are in
    pixels of the image the engine read, and a page it read at another size
    than the one assumed must not be shown a wrong place."""
    width, height = size
    if width <= 0 or height <= 0:
        return None
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1 or x1 > width or y1 > height:
        return None
    clip = lambda v: round(min(max(v, 0.0), 1.0), 4)   # noqa: E731
    return [clip(x1 / width), clip(y1 / height), clip(x2 / width), clip(y2 / height)]


def fits(boxes: list[tuple], size: tuple[float, float]) -> bool:
    """Whether a page's boxes can be pixels of a page this size: none past
    its edges, and the widest reaching past the middle (a page read at half
    the size assumed would put everything in one corner)."""
    width, height = size
    if not boxes or width <= 0 or height <= 0:
        return False
    return (max(b[2] for b in boxes) <= width * 1.03 and max(b[3] for b in boxes) <= height * 1.03
            and max(b[2] for b in boxes) >= width * 0.5)
