"""A one-line staff, read off a page with four lines drawn round it, written
back on the one line it prints.

`render`'s `oneline` preparation draws a five-line staff round each single
line so that Copisteria can read it (`detect.single` finds them).  What comes
back is five-line music: every note on the drawn staff's middle line, under
whatever clef the reader guessed, since none is printed -- a treble clef and
B4 on two of the engraved one-line pieces, a bass clef and D3 on the third.
This writes it as the page prints it and as every one of the eight engraved
answer keys spells it: `<staff-lines>1</staff-lines>` under a percussion
clef, each note unpitched, its place counted from the middle line of the
drawn staff to E4 (MusicXML counts a staff's lines up from the bottom of five,
so the one line is the bottom line, E4 under a percussion clef).

It moves notes on the staff only by the lines that were drawn, never by what
is heard; a note a step off the drawn middle line stays a step off the one
line.  Clefs read inside the one-line stretch were read off drawn lines and
go.  Pure functions over the tree.
"""

from __future__ import annotations

import copy
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

ONE_LINE = "one-line-staff"

STEPS = "CDEFGAB"
LINE = 4 * 7 + STEPS.index("E")   # E4: the one line, under a percussion clef

# The pitch on a clef's own line, as a step count, and the line it sits on.
_CLEF_PITCH = {"G": 4 * 7 + STEPS.index("G"), "F": 3 * 7 + STEPS.index("F"),
               "C": 4 * 7 + STEPS.index("C"), "percussion": 4 * 7 + STEPS.index("G")}
_CLEF_LINE = {"G": 2, "F": 4, "C": 3, "percussion": 2}

# MusicXML's order inside <attributes>.
_ORDER = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol",
          "instruments", "clef", "staff-details", "transpose", "for-part", "directive",
          "measure-style"]


def middle_of(clef: ET.Element | None) -> int:
    """The step count of the middle line under `clef` (B4 when unknown)."""
    if clef is None:
        return 4 * 7 + STEPS.index("B")
    sign = (clef.findtext("sign") or "G").strip()
    if sign not in _CLEF_PITCH:
        sign = "G"
    try:
        line = int(clef.findtext("line") or _CLEF_LINE[sign])
    except ValueError:
        line = _CLEF_LINE[sign]
    try:
        octave = int(clef.findtext("clef-octave-change") or 0)
    except ValueError:
        octave = 0
    return _CLEF_PITCH[sign] + 2 * (3 - line) + 7 * octave


def _place(step: str, octave: str) -> int | None:
    try:
        return int(octave) * 7 + STEPS.index(step.strip().upper())
    except (ValueError, AttributeError):
        return None


def _spell(count: int) -> tuple[str, str]:
    return STEPS[count % 7], str(count // 7)


def _insert(attributes: ET.Element, element: ET.Element) -> None:
    """Put `element` in `attributes` where MusicXML's order wants it."""
    rank = _ORDER.index(element.tag) if element.tag in _ORDER else len(_ORDER)
    at = len(attributes)
    for k, child in enumerate(attributes):
        if (_ORDER.index(child.tag) if child.tag in _ORDER else len(_ORDER)) > rank:
            at = k
            break
    attributes.insert(at, element)


def _attributes(measure: ET.Element) -> ET.Element:
    found = measure.find("attributes")
    if found is not None:
        return found
    found = ET.Element("attributes")
    at = 0
    while at < len(measure) and measure[at].tag == "print":
        at += 1
    measure.insert(at, found)
    return found


def _staff_of(element: ET.Element) -> str:
    return (element.get("number") if element.tag in ("clef", "staff-details")
            else element.findtext("staff")) or "1"


def _set_staff(attributes: ET.Element, staff: str, staves: int, lines: int,
               clef: ET.Element | None) -> None:
    clef_out = ET.Element("clef")
    if clef is None:
        ET.SubElement(clef_out, "sign").text = "percussion"
        ET.SubElement(clef_out, "line").text = "2"
    else:
        for child in clef:
            clef_out.append(copy.deepcopy(child))
    details = ET.Element("staff-details")
    ET.SubElement(details, "staff-lines").text = str(lines)
    if staves > 1:
        clef_out.set("number", staff)
        details.set("number", staff)
    _insert(attributes, clef_out)
    _insert(attributes, details)


def _rows(tree: ET.ElementTree) -> list[tuple[int, str]]:
    """Every staff of the file top to bottom, as (part from 0, staff number)."""
    out = []
    for k, part in enumerate(tree.getroot().findall("part")):
        try:
            staves = int(part.findtext("measure/attributes/staves") or 1)
        except ValueError:
            staves = 1
        out.extend((k, str(n)) for n in range(1, staves + 1))
    return out


def _music(tokens: Sequence[dict]) -> list[dict]:
    boxed = [t for t in tokens if isinstance(t.get("box"), (list, tuple)) and len(t["box"]) == 4]
    music = [t for t in boxed if str((t.get("cls") or {}).get("v") or "").startswith(
        ("note", "rest", "mRest", "multiRest"))]
    return music or boxed


def on_stretch(tokens: Sequence[dict], stretches: Sequence) -> bool | None:
    """Whether the bar these tokens are in is printed on one of `stretches`
    (`detect.single.stretches`); None where no token of it has a box.

    A bar is where the middle of its notes and rests is: on a stretch when
    that is between the stretch's ends and within three spaces of its line.
    """
    music = _music(tokens)
    if not music:
        return None
    xs = sorted((t["box"][0] + t["box"][2]) / 2 for t in music)
    ys = sorted((t["box"][1] + t["box"][3]) / 2 for t in music)
    x, y = xs[len(xs) // 2], ys[len(ys) // 2]
    return any(s.x0 - s.space <= x <= s.x1 + s.space and abs(s.y_at(x) - y) <= 3 * s.space
               for s in stretches)


def stretch_bars(tree: ET.ElementTree, spans: Sequence, bars_of, stretches: Mapping[int, Sequence]
                 ) -> tuple[dict[int, dict[int, set[int]]], list[int]]:
    """(page -> staff row -> the measures printed on a one-line stretch, pages
    whose stretches could not be given their bars).

    `bars_of(span)` is the page's tokens by bar, {(staff row, measure index):
    tokens with boxes} (`witness.tokens_by_bar` over `rhythm.load`), or None
    where the page's reading does not line up with the file.  A bar none of
    whose tokens has a box is as the bar before it on its line, or the bar
    after; a rest of several bars is all its measures.
    """
    parts = tree.getroot().findall("part")
    rows = _rows(tree)
    found: dict[int, dict[int, set[int]]] = {}
    lost: list[int] = []
    for span in spans:
        some = stretches.get(span.page)
        if not some:
            continue
        bars = bars_of(span)
        if not bars:
            lost.append(span.page)
            continue
        end = span.first_measure + span.measures
        for row in sorted({row for row, _index in bars}):
            if row >= len(rows):
                continue
            measures = parts[rows[row][0]].findall("measure")
            printed = sorted(index for r, index in bars if r == row)
            said = {index: on_stretch(bars[(row, index)], some) for index in printed}
            # the lines of the page, in the file's own breaks
            lines: list[list[int]] = []
            for index in printed:
                fresh = index < len(measures) and measures[index].find("print") is not None
                if fresh or not lines:
                    lines.append([])
                lines[-1].append(index)
            for line in lines:
                known = None
                for index in line:
                    if said[index] is None:
                        said[index] = known
                    known = said[index]
                for index in reversed(line):
                    if said[index] is None:
                        said[index] = known
                    known = said[index]
            for k, index in enumerate(printed):
                if not said[index]:
                    continue
                after = printed[k + 1] if k + 1 < len(printed) else end
                found.setdefault(span.page, {}).setdefault(row, set()).update(
                    range(index, max(after, index + 1)))
    return found, lost


def _runs(indices) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for index in sorted(indices):
        if out and out[-1][1] == index - 1:
            out[-1][1] = index
        else:
            out.append([index, index])
    return [(a, b) for a, b in out]


def write(tree: ET.ElementTree, spans: Sequence, prepared: Mapping[int, int],
          stretches: Mapping[int, Mapping[int, set[int]]] | None = None) -> list[dict]:
    """Write the bars of the pages in `prepared` (page from 1 -> how many
    one-line staves were found on it) on one line, in place, and the bars in
    `stretches` (`stretch_bars`: on a page that has five-line staves too, the
    bars of each staff that are printed on one line); return one resolved
    doubt a page, as `Doubt` fields."""
    stretches = stretches or {}
    rows = _rows(tree)
    one: dict[tuple[int, str], set[int]] = {}
    for span in spans:
        if span.page in prepared:
            for row in rows:
                one.setdefault(row, set()).update(
                    range(span.first_measure, span.first_measure + span.measures))
    for page, by_row in stretches.items():
        if page in prepared:
            continue
        for row, indices in by_row.items():
            if row < len(rows):
                one.setdefault(rows[row], set()).update(indices)
    if not any(one.values()):
        return []
    for k, part in enumerate(tree.getroot().findall("part")):
        measures = part.findall("measure")
        clefs: dict[str, ET.Element] = {}
        staves = 1
        inside: dict[str, bool] = {}
        for index, measure in enumerate(measures):
            attributes = measure.find("attributes")
            read: dict[str, ET.Element] = {}
            if attributes is not None:
                try:
                    staves = int(attributes.findtext("staves") or staves)
                except ValueError:
                    pass
                for clef in attributes.findall("clef"):
                    read[_staff_of(clef)] = clef
            clefs.update(read)
            for number in range(1, staves + 1):
                staff = str(number)
                now = index in one.get((k, staff), ())
                if now:
                    for note in measure.findall("note"):
                        if _staff_of(note) == staff:
                            _move(note, middle_of(clefs.get(staff)))
                    attributes = measure.find("attributes")
                    if attributes is not None:
                        for old in [*attributes.findall("clef"),
                                    *attributes.findall("staff-details")]:
                            if _staff_of(old) == staff:
                                attributes.remove(old)
                        if not len(attributes):
                            measure.remove(attributes)
                    if not inside.get(staff):
                        _set_staff(_attributes(measure), staff, staves, 1, None)
                elif inside.get(staff):
                    target = _attributes(measure)
                    if staff not in read:
                        _set_staff(target, staff, staves, 5, clefs.get(staff))
                    _put_lines(target, staff, staves)
                inside[staff] = now
    out = [{"kind": ONE_LINE, "page": page,
            "detail": (("1 staff on this page prints" if count == 1 else
                        f"{count} staves on this page print") + " one line, which neither "
                       "engine reads; four lines were drawn round each for the reading, "
                       "and its notes are written back on the one line, moved by as many "
                       "steps as they sat from the drawn staff's middle line"),
            "resolved": "read with four lines drawn, written on one line",
            "suggestions": ["check each note is on the line, or above or below it, as printed"]}
           for page, count in sorted(prepared.items())]
    first = tree.getroot().find("part")
    numbers = [m.get("number") or str(i + 1)
               for i, m in enumerate(first.findall("measure"))] if first is not None else []
    for page in sorted(set(stretches) - set(prepared)):
        runs = sorted({run for indices in stretches[page].values() for run in _runs(indices)})
        runs = [(a, b) for a, b in runs if b < len(numbers)]
        if not runs:
            continue
        where = ", ".join(numbers[a] if a == b else f"{numbers[a]}-{numbers[b]}"
                          for a, b in runs)
        out.append({"kind": ONE_LINE, "page": page, "measure": runs[0][0],
                    "detail": (f"this page changes between five lines and one: bar(s) {where} "
                               "are printed on one line, which neither engine reads; four "
                               "lines were drawn round each stretch for the reading, and "
                               "its notes are written back on the one line, moved by as many "
                               "steps as they sat from the drawn staff's middle line"),
                    "resolved": "read with four lines drawn, written on one line",
                    "suggestions": ["check each note is on the line, or above or below it, "
                                    "as printed, and that the staff changes where the original's "
                                    "does"]})
    return out


def unplaced(pages: Sequence[int], stretches: Mapping[int, Sequence]) -> list[dict]:
    """An open doubt for each page whose one-line stretches were read with a
    staff drawn round them and could not be given their bars: the file writes
    them on five lines."""
    out = []
    for page in pages:
        count = len(stretches.get(page) or ())
        out.append({"kind": ONE_LINE, "page": page,
                    "detail": (f"{count} stretch(es) of staff on this page print one line and "
                               "were read with four lines drawn round each, but the reading "
                               "of the original does not line up with the reading's bars, so which "
                               "bars they are is not known: they are written on five lines"),
                    "suggestions": ["set those bars to a one-line staff by hand"]})
    return out


# ------------------------------------------- five lines as they were printed

def _extent(tokens: Sequence[dict]) -> tuple[float, float, float] | None:
    """(left, right, height on the page) of a bar's notes and rests."""
    music = _music(tokens)
    if not music:
        return None
    ys = sorted((t["box"][1] + t["box"][3]) / 2 for t in music)
    return (min(t["box"][0] for t in music), max(t["box"][2] for t in music), ys[len(ys) // 2])


def _leading(measure: ET.Element) -> list[ET.Element]:
    """The <attributes> a measure opens with, before any of its music."""
    out = []
    for child in measure:
        if child.tag == "attributes":
            out.append(child)
        elif child.tag != "print":
            break
    return out


_FRAME = ("divisions", "key", "time", "clef")


def _said(element: ET.Element) -> str:
    return "".join(ET.tostring(element, encoding="unicode").split())


def _frames(measures: Sequence[ET.Element]) -> list[tuple[tuple, str]]:
    """For each measure: (the divisions, key, time and clef in force once its
    opening attributes are read; whatever else those attributes state)."""
    state: dict[str, str] = {}
    out = []
    for measure in measures:
        leading = _leading(measure)
        rest = []
        for attributes in leading:
            for child in attributes:
                if child.tag in _FRAME:
                    state[child.tag] = _said(child)
                else:
                    rest.append(_said(child))
        out.append((tuple(state.get(tag) for tag in _FRAME), "".join(rest)))
        for attributes in measure.findall("attributes"):
            if not any(attributes is one for one in leading):
                for child in attributes:
                    if child.tag in _FRAME:
                        state[child.tag] = _said(child)
    return out


def _content(measure: ET.Element) -> list[ET.Element]:
    leading = _leading(measure)
    return [child for child in measure
            if child.tag != "print" and not any(child is one for one in leading)]


def _restated(content: list[ET.Element], theirs: str | None, ours: str | None
              ) -> list[ET.Element] | None:
    """`content` with its durations counted in our divisions instead of
    theirs (each joined file restates its own); None where they do not go."""
    try:
        a = int(ET.fromstring(theirs).text)
        b = int(ET.fromstring(ours).text)
    except (TypeError, ValueError, ET.ParseError):
        return None
    if a == b:
        return content
    for element in content:
        for duration in element.iter("duration"):
            try:
                scaled = int(duration.text) * b
            except (TypeError, ValueError):
                return None
            if scaled % a:
                return None
            duration.text = str(scaled // a)
    return content


def keep_as_printed(tree: ET.ElementTree, spans: Sequence, bars_of,
                    plain: ET.ElementTree, plain_spans: Sequence, plain_bars_of,
                    placed: Mapping[int, Mapping[int, set]], stretches: Mapping[int, Sequence]
                    ) -> dict[int, int]:
    """Write the five-line bars of a page with one-line stretches as the page
    reads with nothing drawn on it; {measure index in the file: in `plain`}
    for the bars whose music was changed by it.

    Lines drawn round a stretch change how the first engine reads bars
    nowhere near them (NOTES.md, "One-line staves on a real part": 11 five-line
    bars of 4 pages, 5 better and 6 worse, 5 of the 6 bars a person had marked
    right).  The drawing is ours and the page is the page: a bar that is not
    on a stretch is taken from `plain`, the same engine's reading of the same
    pages as printed, where that reading has one bar in the same place on the
    page (the notes and rests of the two overlap by six tenths of their
    width, level within a space and a half, and no other bar does), both
    files have the same clef, key and time in force there, and
    their opening attributes state nothing else that differs.  The bar keeps
    its number, its line break and its own opening attributes.  A file of one
    staff only; any other bar stays as read off the drawn page.
    """
    rows = _rows(tree)
    if len(rows) != 1 or len(_rows(plain)) != 1:
        return {}
    measures = tree.getroot().find("part").findall("measure")
    others = plain.getroot().find("part").findall("measure")
    frames, other_frames = _frames(measures), _frames(others)
    theirs = {span.page: span for span in plain_spans}
    changed: dict[int, int] = {}
    for span in spans:
        some = stretches.get(span.page)
        if not some or span.page not in theirs:
            continue
        bars, plain_bars = bars_of(span), plain_bars_of(theirs[span.page])
        if not bars or not plain_bars:
            continue
        space = some[0].space
        skip = (placed.get(span.page) or {}).get(0) or set()
        there = {index: _extent(tokens) for (row, index), tokens in plain_bars.items() if row == 0}
        there = {index: box for index, box in there.items() if box is not None}
        pairs: dict[int, int] = {}
        here = {index: _extent(tokens) for (row, index), tokens in bars.items() if row == 0}
        here = {index: box for index, box in here.items() if box is not None}
        for index, box in sorted(here.items()):
            if index in skip or index >= len(measures):
                continue
            fits = []
            for other, (left, right, level) in there.items():
                shared = min(box[1], right) - max(box[0], left)
                whole = max(box[1], right) - min(box[0], left)
                if abs(level - box[2]) <= 1.5 * space and whole > 0 and shared >= 0.6 * whole:
                    fits.append(other)
            if len(fits) != 1 or fits[0] >= len(others):
                continue
            # ... and it is no other bar of the file as well: one bar there
            # that the drawn page has as two would be written with its end twice
            left, right, level = there[fits[0]]
            if not any(abs(level - b[2]) <= 1.5 * space
                       and min(b[1], right) - max(b[0], left) > 0.2 * (b[1] - b[0])
                       for k, b in here.items() if k != index):
                pairs[index] = fits[0]
        taken = list(pairs.values())
        for index, other in pairs.items():
            if taken.count(other) != 1 or frames[index][0][1:] != other_frames[other][0][1:]                     or frames[index][1] != other_frames[other][1]:
                continue
            was = [_said(child) for child in _content(measures[index])]
            now = _restated([copy.deepcopy(child) for child in _content(others[other])],
                            other_frames[other][0][0], frames[index][0][0])
            if now is None:
                continue
            if was == [_said(child) for child in now]:
                continue
            for child in _content(measures[index]):
                measures[index].remove(child)
            measures[index].extend(now)
            changed[index] = other
    return changed


NO_KEY = "no key signature under the percussion clef"


def no_key_when_unpitched(tree: ET.ElementTree) -> list[dict]:
    """Where a part of one staff changes to a percussion clef and the file
    carries a key signature on from the pitched staff before it, state none
    at the clef, and state the old one again where a pitched clef comes back
    and the file states no key itself.  Returns a resolved doubt for each, as
    `Doubt` fields.

    A percussion clef is read off the page; a key signature is not printed
    beside one, and the two flats the file showed on the untuned lines of the
    first proofread part were the glockenspiel's, carried over because
    nothing ended them (seven remarks).  Only where every note under the clef
    is unpitched already, so that no note is respelled and nothing sounds
    different: the signature is all that changes.
    """
    out: list[dict] = []
    for part in tree.getroot().findall("part"):
        try:
            if int(part.findtext("measure/attributes/staves") or 1) != 1:
                continue
        except ValueError:
            continue
        measures = part.findall("measure")
        key: ET.Element | None = None      # the key in force
        held: ET.Element | None = None     # the key taken off at a percussion clef
        unpitched = False
        for index, measure in enumerate(measures):
            attributes = measure.find("attributes")
            stated = attributes.find("key") if attributes is not None else None
            clef = attributes.find("clef") if attributes is not None else None
            if clef is not None:
                now = (clef.findtext("sign") or "").strip() == "percussion"
                if now and not unpitched and stated is None and _fifths(key) \
                        and _all_unpitched(measures, index):
                    held = key
                    key = ET.Element("key")
                    ET.SubElement(key, "fifths").text = "0"
                    _insert(attributes, key)
                    out.append(_key_doubt(part, measure, index, _fifths(held), False))
                elif not now and unpitched and held is not None and stated is None \
                        and not _fifths(key):
                    key = copy.deepcopy(held)
                    _insert(attributes, key)
                    out.append(_key_doubt(part, measure, index, _fifths(held), True))
                if not now:
                    held = None
                unpitched = now
            if stated is not None:
                key = stated
                if unpitched and _fifths(stated):
                    held = None        # a key read under the clef: left alone
    return out


def _fifths(key: ET.Element | None) -> int:
    try:
        return int((key.findtext("fifths") if key is not None else "0") or 0)
    except ValueError:
        return 0


def _all_unpitched(measures: Sequence[ET.Element], first: int) -> bool:
    """No pitched note from `first` until the next clef that is not a
    percussion clef."""
    for index in range(first, len(measures)):
        clef = measures[index].find("attributes/clef")
        if index > first and clef is not None \
                and (clef.findtext("sign") or "").strip() != "percussion":
            return True
        if any(note.find("pitch") is not None for note in measures[index].findall("note")):
            return False
    return True


def _key_doubt(part: ET.Element, measure: ET.Element, index: int, fifths: int,
               back: bool) -> dict:
    was = f"{abs(fifths)} {'flat' if fifths < 0 else 'sharp'}{'s' if abs(fifths) != 1 else ''}"
    detail = (f"a pitched clef comes back here and the reading stated no key: the {was} it had "
              "before the percussion clef are stated again" if back else
              f"a percussion clef is read here and the reading carried {was} on from the staff "
              "before it; a percussion staff prints no key signature, and every note under "
              "the clef is unpitched, so none is written")
    return {"kind": "written-as-printed", "detail": detail, "part": part.get("id"),
            "measure": index, "number": measure.get("number"),
            "resolved": "key restated" if back else NO_KEY,
            "suggestions": [f"the reading had {was} here"]}


def _put_lines(attributes: ET.Element, staff: str, staves: int) -> None:
    """Five lines again after a one-line stretch, where the clef was read."""
    for details in attributes.findall("staff-details"):
        if staves == 1 or details.get("number") == staff:
            return
    details = ET.Element("staff-details")
    ET.SubElement(details, "staff-lines").text = "5"
    if staves > 1:
        details.set("number", staff)
    _insert(attributes, details)


def _move(note: ET.Element, middle: int) -> None:
    pitch = note.find("pitch")
    if pitch is not None:
        count = _place(pitch.findtext("step") or "", pitch.findtext("octave") or "")
        if count is None:
            return
        step, octave = _spell(LINE + count - middle)
        unpitched = ET.Element("unpitched")
        ET.SubElement(unpitched, "display-step").text = step
        ET.SubElement(unpitched, "display-octave").text = octave
        position = list(note).index(pitch)
        note.remove(pitch)
        note.insert(position, unpitched)
        for accidental in note.findall("accidental"):
            note.remove(accidental)
        return
    for holder in (note.find("unpitched"), note.find("rest")):
        if holder is None or holder.find("display-step") is None:
            continue
        count = _place(holder.findtext("display-step") or "",
                       holder.findtext("display-octave") or "")
        if count is None:
            continue
        step, octave = _spell(LINE + count - middle)
        holder.find("display-step").text = step
        if holder.find("display-octave") is not None:
            holder.find("display-octave").text = octave
