"""Copisteria's own reading of the page, held against the file it wrote.

Where the second engine cannot read a page, nothing else checks that page's
bars.  Copisteria leaves a witness beside its MusicXML: `<page>.reading.json`,
every box its detector found on the page (merged), each with the class the
detector gave it, how sure the detector was, and whether its reading judged
the box to be there at all -- in the order it writes the bars, so each box
falls in a bar of its file (see `systems_from_reading`).  Three ways that
witness and the file disagree were measured to point at wrong bars and are
listed here; nothing in the file is changed.

Measured on 44 engraved percussion pieces (each clean and as a simulated
photocopy), 100 real piano systems and six real string-quartet pages, against
their answer keys, split in two halves by piece (2026-11-11).  Each check kept
had most of the bars it fired on wrong in every half of every kind of music.
Rejected, with the numbers in the tests and `NOTES.md`: a note value the
reading changed from the detector's, accidentals or dots seen and not written,
rests counted, a whole-bar or multi-bar rest seen where ordinary bars are
written, a bar with ink and nothing written, and any low confidence.

Pure functions over a tree and the readings; `readings` is the one that
touches files.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from .recognize.engines import opens_line, page_file, systems_from_reading

KIND = "detections-differ"

# A box the reading judged to be there; below this it was set aside.
REAL = 0.5
# A detector box worth calling "seen".
SEEN = 0.5

# The `id` of a measure the file has and the first engine's reading of the page
# has no bar for (`drawn_bars`): put in, or the second half of one cut in two.
PUT_IN = "not-read-"
# The `id` of a measure that is several bars of that reading: the thick line of
# one multi-bar rest read as bars of its own (`rest_counts._with_empties`).
# The number of bars comes after it.
READ_AS = "read-as-"

_TUPLET = re.compile(r"tuplet_(\d+)$")
# What is said of a tuplet the file writes where no figure was seen.
UNPRINTED = ("the reading writes a tuplet in this bar and copisteria saw no tuplet number or "
             "bracket printed in it")


def readings(folder: str | Path, spans: Sequence) -> dict[int, dict]:
    """page -> its `.reading.json`, for the pages that have one that parses."""
    out = {}
    for span in spans:
        path = page_file(Path(folder), span.page, ".reading.json")
        if path is None:
            continue
        try:
            reading = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(reading, dict):
            out[span.page] = _on_their_staves(reading, path)
    return out


def _on_their_staves(reading: dict, path: Path) -> dict:
    """`reading` with its notes on the staves they stand on, where beams go from
    one staff to another (`other_staff`, which needs each token's box)."""
    from . import other_staff, rhythm

    if not other_staff.may_be(reading):
        return reading
    found = sorted((path.parent.parent / "pages").glob(f"{path.name[:-len('.reading.json')]}.dets_*.json"),
                   key=lambda p: p.stat().st_mtime)
    try:
        return other_staff.measured(rhythm.boxed(reading, json.loads(found[-1].read_text(encoding="utf-8"))))
    except (IndexError, OSError, ValueError):
        return reading


def _value(token: dict, name: str):
    return (token.get(name) or {}).get("v") if isinstance(token.get(name), dict) else None


def _detected(token: dict) -> str:
    return (token.get("cls") or {}).get("det") or _value(token, "cls") or ""


def _real(token: dict) -> float:
    return float((token.get("real") or {}).get("p", 1.0))


def _confidence(token: dict) -> float:
    return float((token.get("real") or {}).get("det", 1.0))


def printed_bars(part: ET.Element, first: int, measures: int) -> list[int]:
    """The measure index of each bar the page prints, in a page's measures.

    MusicXML writes a rest of N bars as N measures, the first carrying
    `<multiple-rest>`; the page prints one bar, and so does the reading.  A
    measure the reading has no bar for (`PUT_IN`) is not one of them.
    """
    out, skip = [], 0
    for index, measure in enumerate(part.findall("measure")[first:first + measures], first):
        if skip:
            skip -= 1
            continue
        if not (measure.get("id") or "").startswith(PUT_IN):
            out.append(index)
        count = measure.findtext("attributes/measure-style/multiple-rest")
        if count and count.strip().isdigit():
            skip = max(int(count) - 1, 0)
    return out


def read_bars(part: ET.Element, first: int, measures: int) -> list[int]:
    """`printed_bars` as the first engine's reading has them: a bar it read
    as several (`READ_AS`) stands there that many times."""
    every = part.findall("measure")
    out: list[int] = []
    for index in printed_bars(part, first, measures):
        said = every[index].get("id") or ""
        many = said[len(READ_AS):].split("-")[0] if said.startswith(READ_AS) else ""
        out += [index] * max(int(many) if many.isdigit() else 1, 1)
    return out


def tokens_by_place(reading: dict, rows: Sequence[tuple[ET.Element, int]], bars: Sequence[int]
                    ) -> dict[tuple[int, int], list[dict]] | None:
    """`tokens_by_bar` with each bar's place in `bars` (`read_bars`) for its
    measure index, so that the several bars of one measure stay apart."""
    found = tokens_by_bar(reading, len(rows), range(len(bars)))
    if found is None:
        from . import lineup
        found = lineup.partly(reading, rows, bars, by_place=True)
    return found


def staves_on(staves: Sequence[tuple[ET.Element, int]], span) -> list[tuple[ET.Element, int]]:
    """The file's staves a page has: pages are joined from the top, so those
    of its first `span.parts` parts (`transcribe.join_pages`)."""
    parts: list[ET.Element] = []
    for part, _number in staves:
        if not any(part is known for known in parts):
            parts.append(part)
    count = getattr(span, "parts", 0) or len(parts)
    return [(part, number) for part, number in staves
            if any(part is known for known in parts[:count])]


def tokens_by_bar(reading: dict, staves: int, bars: Sequence[int],
                  written: Sequence[tuple[ET.Element, int]] | None = None
                  ) -> dict[tuple[int, int], list[dict]] | None:
    """(staff of the system from 0, measure index in the file) -> the tokens
    written after that bar's measure token.  `bars` is the measure index of
    each bar the page prints (`printed_bars`).  None when the reading's lines
    do not make up exactly that many bars -- unless `written` is given, the
    file's staves this page has (`staves_on`): then the part of the page that
    is certain is lined up (`lineup.partly`, which checks it against those
    staves' notes), and a printed bar missing from the answer is one nothing
    is known about."""
    systems = systems_from_reading(reading, staves)
    if not systems or sum(systems) != len(bars):
        if written:
            from . import lineup
            return lineup.partly(reading, written, bars)
        return None
    starts, at = [], 0
    for count in systems:
        starts.append(at)
        at += count
    out: dict[tuple[int, int], list[dict]] = {}
    line = bar = -1
    for token in (reading.get("tokens") or {}).values():
        if not isinstance(token, dict):
            continue
        if _value(token, "cls") == "measure":
            if opens_line(token) or line < 0:
                line, bar = line + 1, 0
            else:
                bar += 1
            out.setdefault((line % staves, bars[starts[line // staves] + bar]), [])
            continue
        if line >= 0:
            out[(line % staves, bars[starts[line // staves] + bar])].append(token)
    return out


def _staves(tree: ET.ElementTree) -> list[tuple[ET.Element, int]]:
    """Every staff top to bottom as (part, staff number in the part)."""
    out = []
    for part in tree.getroot().findall("part"):
        count = max([int(s.text) for s in part.iter("staves")
                     if (s.text or "").strip().isdigit()] or [1])
        out.extend((part, n) for n in range(1, count + 1))
    return out


def _say(values: Counter) -> str:
    def name(item):
        value, dots = item
        return ("double-dotted " if dots == 2 else "dotted " if dots == 1 else
                f"{dots}-dotted " if dots else "") + str(value)
    order = ["breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th", "128th"]
    ranked = sorted(values.items(), key=lambda kv: (
        order.index(kv[0][0]) if kv[0][0] in order else len(order), kv[0][1]))
    return ", ".join(f"{count} {name(item)}" for item, count in ranked)


def _check(written: list[ET.Element], tokens: list[dict]) -> list[tuple[str, list[str]]]:
    """(detail, suggestions) for each way this bar's reading and notes differ."""
    found = []
    # A tuplet bracket the detector saw and the reading set aside.  On the
    # keyed data every such bar was wrong (42 of 42 percussion, 1 of 1 piano).
    aside = sorted({int(m[1]) for t in tokens
                    for m in [_TUPLET.match(_detected(t))]
                    if m and _confidence(t) >= SEEN and _real(t) < REAL})
    if aside:
        found.append((
            "copisteria's detector saw a tuplet bracket marked "
            + " and ".join(str(n) for n in aside)
            + " in this bar and its reading set it aside; the bar's rhythm may be read wrong",
            []))
    # A bar written out from a bar-repeat sign: the reading holds the sign and
    # no note, and the file the bar before again.  Its notes were read in
    # that bar, not this one (all eight such bars of a photographed part were
    # listed as "written and not read"; `repeat_signs` says what they are).
    if not any(str(_value(t, "cls") or "").startswith("note_") and _real(t) >= REAL
               for t in tokens) and \
            any(_detected(t).split("_", 1)[0] in ("mRpt", "multiRpt") and _real(t) >= REAL
                for t in tokens):
        return found
    # A tuplet written where nothing was seen that prints one.
    if any(n.find("time-modification") is not None for n in written) and \
            not any(_detected(t).startswith("tuplet") for t in tokens):
        found.append((UNPRINTED, []))
    # The note values the reading kept against the notes the file writes.
    read = Counter((_value(t, "cls")[5:], int(_value(t, "dots") or 0)) for t in tokens
                   if str(_value(t, "cls") or "").startswith("note_") and _real(t) >= REAL)
    wrote = Counter((n.findtext("type") or "?", len(n.findall("dot"))) for n in written
                    if n.find("rest") is None)
    if read != wrote:
        lost, added = read - wrote, wrote - read
        detail = "copisteria's reading of the original has different notes here from what it wrote"
        if lost:
            detail += f": read and not written {_say(lost)}"
        if added:
            detail += ("; " if lost else ": ") + f"written and not read {_say(added)}"
        found.append((detail, [f"note values as read: {_say(read)}"] if read else []))
    return found


def reading_doubts(tree: ET.ElementTree, spans: Sequence,
                   readings: Mapping[int, dict]) -> list[dict]:
    """Each bar where Copisteria's reading of the page and its file disagree,
    as the fields of a doubt (kind, detail, page, part, staff, measure, number,
    suggestions).  `spans` are the pages as joined (page, first_measure,
    measures); a page with no reading, or whose reading does not hold exactly
    its bars, is not checked."""
    staves = _staves(tree)
    if not staves:
        return []
    out = []
    for span in spans:
        reading = readings.get(span.page)
        printed = printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = tokens_by_bar(reading, len(staves), printed,
                             staves_on(staves, span)) if reading else None
        if not bars:
            continue
        for (row, index), tokens in sorted(bars.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            part, number = staves[row]
            measures = part.findall("measure")
            if index >= len(measures):
                continue
            written = [n for n in measures[index].findall("note")
                       if (n.findtext("staff") or "1").strip() == str(number)]
            several = any(p is part and n > 1 for p, n in staves)
            for detail, suggestions in _check(written, tokens):
                out.append({"kind": KIND, "detail": detail, "page": span.page,
                            "part": part.get("id"), "staff": number if several else None,
                            "measure": index, "number": measures[index].get("number"),
                            "suggestions": suggestions})
    return out
