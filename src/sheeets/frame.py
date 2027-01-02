"""The frame a bar is written in, set to what the page prints.

Copisteria's writer does not always write what its own reader saw.  It
settles the metre a page opens in by how well the bars fit, and it fits a bar
to its metre by putting gaps between the notes or making a tuplet of them.
So a page that prints 7/8, seen by the detector on every staff, can come back
as 4/4 with a gap in every bar and each note after the gap in the wrong
place; and a bar of plain sixteenths can come back with three of them a
triplet nothing on the page prints.  Both are frames, not notes: every note
value in the file is the one that was read.

Three things are put right here, and only on the page's own evidence
(`NOTES.md`, "The frame: time, clefs, tuplets and the main reading
(2026-11-12)", has every count):

- **The time signature.**  Where every staff of a system has a time signature
  the detector saw and the file is in another metre, the file is set to the
  page's from that bar until the page prints another.  If the two metres are
  of different lengths the bars have to agree: more than half of those with
  notes must add up to the printed metre once their gaps are out, and those
  that do are closed up.  Otherwise nothing is changed and
  `two_engines.printed_signature_doubts` lists it as it always did.
- **A tuplet nothing prints.**  Where the file writes a tuplet in a bar in
  which no tuplet number or bracket was detected at any confidence, and the
  notes at their printed values with no gap fill the bar exactly, they are
  written plain.
- **A clef.**  Where the detector saw a clef at the edge of a bar and the
  file has the staff under another, the clef is set and the notes are moved
  to the same places on the staff under it (`clefs_as_printed`).

A printed time signature, a printed clef and a printed note value are
readings, so this is on the side of "set a thing to what the page prints";
nothing is put in because a count wants it, and a bar the arithmetic does not
close exactly is left as it was.  Every change is returned as the fields of a
doubt, resolved.  One thing is only listed: a clef with an octave figure,
which the detector has been seen to take for another (`octave_clef_doubts`).

Pure functions over a tree and the readings (`witness.readings` loads them).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import witness

KIND = "written-as-printed"
PRINTED = "printed-signature"      # the kind `two_engines` lists signatures under
SET_TIME = "set to the time signature the original prints"
CLOSED_UP = "gaps taken out"
PLAIN = "tuplet taken out"
SET_KEY = "set to the key signature the original prints"

_TIME = re.compile(r"meterSig_(\d+)_(\d+)$")
_FAINT = ("faint",)                 # a signature the detector hardly saw (`printed_metres`)
_QUARTERS = {"long": Fraction(16), "breve": Fraction(8), "whole": Fraction(4),
             "half": Fraction(2), "quarter": Fraction(1), "eighth": Fraction(1, 2),
             "16th": Fraction(1, 4), "32nd": Fraction(1, 8), "64th": Fraction(1, 16),
             "128th": Fraction(1, 32)}

Metre = tuple[int, int]
Clef = tuple[str, int, int]        # sign, line, octaves up

MOVED = "clef set and the notes moved under it"
OCTAVE_CLEF = "octave-clef"        # a clef with an 8 or a 15 on it: a doubt, nothing changed
_CLEF = re.compile(r"clef_([GFC])(\d)(?:_(8|15)([ab]))?$")
# octave * 7 + step of the middle line under each clef: how far a note moves
# when the same place on the staff is read under another.
_MIDDLE = {("G", 2): 34, ("G", 1): 36, ("F", 4): 22, ("F", 3): 24, ("F", 5): 20,
           ("C", 1): 32, ("C", 2): 30, ("C", 3): 28, ("C", 4): 26, ("C", 5): 24}
PERCUSSION: Clef = ("percussion", 2, 0)     # a place on its staff is named as under a treble clef
_SURE = 0.9                        # and is the page's between two bars only where it was seen so well
_STEPS = "CDEFGAB"
_SHARPS, _FLATS = "FCGDAEB", "BEADGCF"


def _text(metre: Metre) -> str:
    return f"{metre[0]}/{metre[1]}"


def _length(metre: Metre) -> Fraction:
    return Fraction(metre[0], metre[1])


def _sounds(token: dict) -> bool:
    return witness._detected(token).startswith(("note", "rest"))


def _holds(token: dict) -> bool:
    """A token that is the bar's music: a note or rest, or the sign of a
    whole-bar or multi-bar rest (`mRest_measure`, `multiRest`), which
    `_sounds` does not count.  A signature before it is the bar's own.  The
    rest's sign only where the reader kept it (`witness.REAL`): a
    `multiRest` boxed at 0.33 that the reader put at 0.31, in front of a
    line's double barline, made the 4/4 after that barline fall between the
    bar's music, and a 4/4 the file needed was lost (one picture)."""
    if _sounds(token):
        return True
    return witness._detected(token).startswith(("mRest", "multiRest")) \
        and witness._real(token) >= witness.REAL


def _off_staff(token: dict, bars: Mapping[tuple[int, int], list[dict]], row: int, index: int
               ) -> bool:
    """A time signature that stands level with none of the barlines of its
    own bar and the bars beside it is not on the staff: a real scan's circled
    rehearsal number over a rest was boxed `meterSig_2_2` at 0.81 (another
    at 0.50).  Only where the token and some barline have boxes (`rhythm.boxed`);
    otherwise it is the staff's, as before."""
    box = token.get("box")
    if not box:
        return False
    lines = [t["box"] for i in (index - 1, index, index + 1) for t in bars.get((row, i), ())
             if t.get("box") and witness._detected(t).startswith("barLine")]
    return bool(lines) and not any(_level(box, line) for line in lines)


def _at_the_head(token: dict, tokens: Sequence[dict]) -> bool | None:
    """Whether a signature in a bar nothing else was read in stands at the
    bar's head, by its place: four staff spaces and more before the barline
    that ends it.  None where the places are not known.

    A thick rest the detector did not see left a 2/4 and a 4/4 alone in their
    bars, and the time was "not known" from there on (2027-01-02)."""
    ends = [t["box"] for t in tokens if "box" in t and witness._detected(t).startswith("barLine")
            and witness._real(t) >= witness.REAL]
    if "box" not in token or not ends:
        return None
    last = max(ends, key=lambda box: box[2])
    return last[0] - token["box"][2] >= last[3] - last[1] or None


def printed_metres(bars: Mapping[tuple[int, int], list[dict]], staves: int,
                   printed: Sequence[int] | None = None, end: int | None = None
                   ) -> dict[int, Metre | None]:
    """measure index -> the metre the page prints from that bar on, from the
    time signatures the detector saw there; None where they do not say one
    thing on every staff.

    A signature before a bar's first note is that bar's; after its last, the
    next bar's -- that is how a change at a line break is announced.  Between
    notes it is not a signature.  In a bar with nothing else read it is the
    bar's own unless the next bar opens with the same one.  The sign of a
    whole-bar or multi-bar rest counts as the bar's music here (`_holds`):
    counted as nothing, every signature over such a rest was "unknown" and
    the time was not set from there on (the clean pictures of the backup's
    drawn pieces, 2026-12-10: 10 of the 25 changes the detector saw at 0.5
    or more and the file did not have; `NOTES.md`, "The scan campaign, round
    s4").  A signature the detector hardly saw (under `witness.SEEN`) that
    the reader kept says that something is printed there, so the metre from
    there is not known: ignored, the metre before it was carried over it,
    and once bars of rest were set that carried 4/4 over a 6/4 and 6/8 over
    a 9/8 the writer had right (both boxed at 0.49).  Where a signature
    surely seen says the same bar's metre, it stands: a line's 4/4 seen at
    0.88 after the line before and at 0.21 at its own head was a 4/4 the
    file needed (one picture, written before and lost when the faint one
    made the bar unknown).

    "The next bar" is the next printed bar (`printed`, the measure index of
    each bar the page prints) or, after the page's last, `end`: a multi-bar
    rest is several measures of the file, and a 5/8 printed after one at the
    foot of a page was put on the rest's second measure, which made the
    rest's six other bars 5/8 (one picture, 2026-12-10).  Without them it is
    the next measure, as before.
    """
    following = sorted(set(printed)) if printed is not None else None

    def next_of(index: int) -> int:
        if following is None:
            return index + 1
        later = [i for i in following if i > index]
        return later[0] if later else (end if end is not None else index + 1)

    said: dict[int, list[tuple[int, Metre | None]]] = {}
    bare = []
    for (row, index), tokens in bars.items():
        sounding = [k for k, token in enumerate(tokens) if _holds(token)]
        # A barline before all that sounds: two printed bars were read as one,
        # and nothing was seen in the first.
        inner = next((k for k, token in enumerate(tokens[:sounding[0]] if sounding else ())
                      if witness._detected(token).startswith("barLine") and witness._real(token) >= witness.REAL
                      and any(_TIME.match(witness._detected(t)) for t in tokens[:k])), None)
        for at, token in enumerate(tokens):
            match = _TIME.match(witness._detected(token))
            if not match or witness._real(token) < witness.REAL or _off_staff(token, bars, row, index):
                continue
            # Hardly seen, it is still a signature printed there: what the
            # page prints from there on is not known, unless a signature
            # surely seen says it for the same bar.
            metre = (int(match[1]), int(match[2])) \
                if witness._confidence(token) >= witness.SEEN else _FAINT
            if inner is not None and inner < at < sounding[0]:
                bare.append((row, next_of(index), metre, False))    # the second one's: unknown from there
            elif not sounding:
                bare.append((row, index, metre, _at_the_head(token, tokens)))
            elif at < sounding[0]:
                said.setdefault(index, []).append((row, metre))
            elif at > sounding[-1]:
                said.setdefault(next_of(index), []).append((row, metre))
            else:
                said.setdefault(index, []).append((row, None))
    for row, index, metre, own in bare:
        if own:
            said.setdefault(index, []).append((row, metre))
        elif (row, metre) not in said.get(next_of(index), []) and not (own is False and said.get(index)):
            said.setdefault(index, []).append((row, _FAINT if metre is _FAINT else None))
    out: dict[int, Metre | None] = {}
    for index, sightings in said.items():
        sightings = [(row, metre) for row, metre in sightings if metre is not _FAINT] or [(-1, None)]
        metres = {metre for _row, metre in sightings}
        rows = {row for row, _metre in sightings}
        out[index] = metres.pop() if len(metres) == 1 and None not in metres \
            and len(rows) == staves else None
    return out


def _ticks(element: ET.Element) -> int:
    try:
        return int(element.findtext("duration") or 0)
    except ValueError:
        return 0


def _counts(note: ET.Element) -> bool:
    return note.find("chord") is None and note.find("grace") is None


def _printed_value(note: ET.Element, divisions: int) -> int | None:
    """A note's length by its printed value and dots alone, in divisions."""
    value = _QUARTERS.get((note.findtext("type") or "").strip())
    if value is None:
        return None
    ticks = value * (2 - Fraction(1, 2 ** len(note.findall("dot")))) * divisions
    return int(ticks) if ticks.denominator == 1 else None


def _voices(measure: ET.Element) -> tuple[list[list[ET.Element]], list[ET.Element]]:
    """The measure's notes, gaps and steps back as the voices they were
    written in -- a new one after each `<backup>` to the bar's start -- and
    those backups."""
    runs: list[list[ET.Element]] = [[]]
    backs: list[ET.Element] = []
    cursor = 0
    for element in measure:
        if element.tag == "note":
            if _counts(element):
                cursor += _ticks(element)
            runs[-1].append(element)
        elif element.tag == "forward":
            cursor += _ticks(element)
            runs[-1].append(element)
        elif element.tag == "backup":
            if _ticks(element) >= cursor:
                backs.append(element)
                runs.append([])
                cursor = 0
            else:
                cursor -= _ticks(element)
                runs[-1].append(element)
    return runs, backs


def _lone_bar_rest(measure: ET.Element) -> bool:
    """A measure that is one whole-bar rest and nothing else.  A bar of rests
    and gaps closed up is said as gaps taken out, as before (one engraved
    marimba bar; the file the same either way)."""
    counted = [n for n in measure.findall("note") if _counts(n)]
    return len(counted) == 1 and counted[0].find("rest") is not None \
        and counted[0].find("rest").get("measure") == "yes" and measure.find("forward") is None


def _filler(note: ET.Element) -> bool:
    """A rest the writer hid and gave no value: it fills a voice up to the
    metre the writer believed in, and nothing like it was read."""
    return note.find("rest") is not None and note.get("print-object") == "no" and note.find("type") is None


def close_up(measure: ET.Element, divisions: int, metre: Metre,
             plain: Sequence[str] = (), apply: bool = True) -> str:
    """Take the gaps out of a measure when every voice then adds up to `metre`
    exactly; on the staves named in `plain`, with every tuplet written at its
    notes' printed values too.  Returns what was done (`CLOSED_UP`, `PLAIN`),
    or "" when the measure is as it was: nothing to take out, or a voice that
    does not then add up.  With `apply` false the measure is only tried.
    """
    want = _length(metre) * 4 * divisions
    if want.denominator != 1:
        return ""
    want = int(want)
    runs, backs = _voices(measure)
    plan = []
    gaps_out = tuplets_out = stretched = False
    for run in runs:
        notes = [e for e in run if e.tag == "note"]
        gaps = [e for e in run if e.tag != "note"]
        # A 4/8 taken for a 3/8: the last note was laid over the rest before
        # it and a hidden rest put behind (2027-01-02).
        filled = [n for n in notes if _filler(n)]
        if gaps and filled and sum(_ticks(n) for n in notes if _counts(n)) != want:
            notes, gaps = [n for n in notes if n not in filled], gaps + filled
        if not notes:
            if gaps:
                return ""
            continue
        counted = [n for n in notes if _counts(n)]
        rest = counted[0].find("rest") if len(counted) == 1 else None
        if rest is not None and rest.get("measure") == "yes" and not gaps:
            stretched = stretched or _ticks(counted[0]) != want
            plan.append((notes, gaps, {id(counted[0]): want}, False))
            continue
        untuple = bool(plain) and {(n.findtext("staff") or "1").strip() for n in notes} \
            <= set(plain) and any(n.find("time-modification") is not None for n in notes)
        fresh: dict[int, int] = {}
        total = 0
        for note in notes:
            ticks = _ticks(note)
            if untuple and note.find("time-modification") is not None \
                    and note.find("grace") is None:
                value = _printed_value(note, divisions)
                if value is None:
                    return ""
                fresh[id(note)] = ticks = value
            if _counts(note):
                total += ticks
        if total != want:
            return ""
        gaps_out = gaps_out or bool(gaps)
        tuplets_out = tuplets_out or untuple
        plan.append((notes, gaps, fresh, untuple))
    if not (gaps_out or tuplets_out or stretched) or (plain and not tuplets_out):
        return ""
    if apply:
        for notes, gaps, fresh, untuple in plan:
            for gap in gaps:
                measure.remove(gap)
            for note in notes:
                if id(note) in fresh:
                    note.find("duration").text = str(fresh[id(note)])
                if untuple and note.find("time-modification") is not None:
                    note.remove(note.find("time-modification"))
                    for notations in note.findall("notations"):
                        for mark in notations.findall("tuplet"):
                            notations.remove(mark)
                        if len(notations) == 0:
                            note.remove(notations)
        for back in backs:
            back.find("duration").text = str(want)
    return PLAIN if tuplets_out else CLOSED_UP


def _adds_up(measure: ET.Element, divisions: int, metre: Metre) -> bool:
    """Every voice of the measure fills `metre` exactly, with no gap in it."""
    want = _length(metre) * 4 * divisions
    runs, _backs = _voices(measure)
    voices = [run for run in runs if run]
    return bool(voices) and all(
        all(e.tag == "note" for e in run)
        and sum(_ticks(n) for n in run if _counts(n)) == want for run in voices)


def _stated(measure: ET.Element) -> tuple[ET.Element | None, Metre | None]:
    node = measure.find("attributes/time")
    if node is None:
        return None, None
    try:
        return node, (int(node.findtext("beats")), int(node.findtext("beat-type")))
    except (TypeError, ValueError):
        return node, None


def _write_time(measure: ET.Element, metre: Metre, shown: bool) -> None:
    node, _ = _stated(measure)
    if node is not None:
        for child in list(node):
            node.remove(child)
        node.attrib.pop("symbol", None)
        if shown:
            node.attrib.pop("print-object", None)
    else:
        attributes = measure.find("attributes")
        if attributes is None:
            attributes = ET.Element("attributes")
            measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, attributes)
        node = ET.Element("time")
        if not shown:
            node.set("print-object", "no")
        at = max([k + 1 for k, child in enumerate(attributes)
                  if child.tag in ("divisions", "key")] or [0])
        attributes.insert(at, node)
    ET.SubElement(node, "beats").text = str(metre[0])
    ET.SubElement(node, "beat-type").text = str(metre[1])


def _divisions(parts: list[ET.Element]) -> list[list[int]]:
    """Per part, the divisions in force at each measure."""
    out = []
    for part in parts:
        held, here = 1, []
        for measure in part.findall("measure"):
            text = measure.findtext("attributes/divisions")
            if text and text.strip().isdigit() and int(text) > 0:
                held = int(text)
            here.append(held)
        out.append(here)
    return out


def as_printed(tree: ET.ElementTree, spans: Sequence,
               readings: Mapping[int, dict]) -> list[dict]:
    """Set the file's time signatures to the ones the page prints and take out
    the gaps and tuplets the writer put in to fit a bar to a metre (see the
    module).  Changes `tree`; returns each change as the fields of a doubt
    (kind, detail, page, part, staff, measure, number, suggestions, resolved).
    `spans` are the pages as joined; a page with no reading, or whose reading
    does not hold exactly its bars, is left alone.
    """
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return []
    measures = [part.findall("measure") for part in parts]
    count = min(len(m) for m in measures)
    divisions = _divisions(parts)
    numbers = [m.get("number") for m in measures[0]]

    # What the file says, what the page says, and where the page was read.
    file_metre: list[Metre | None] = [None] * count
    page_metre: list[Metre | None] = [None] * count
    sighted: dict[int, Metre | None] = {}
    tokens: dict[tuple[int, int], list[dict]] = {}
    page_of: dict[int, int] = {}
    held_file: Metre | None = None
    held_page: Metre | None = None
    for span in spans:
        reading = readings.get(span.page)
        printed = witness.printed_bars(parts[0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)) if reading else None
        seen = printed_metres(bars, len(staves), printed,
                              span.first_measure + span.measures) if bars else {}
        # a printed bar the reading was not lined up with: what it prints was not seen
        unread = {i for i in printed if any((row, i) not in bars for row in range(len(staves)))} \
            if bars else set()
        if not bars:
            held_page = None
        else:
            tokens.update(bars)
            sighted.update(seen)
        for index in range(span.first_measure, min(span.first_measure + span.measures, count)):
            page_of[index] = span.page
            _node, stated = _stated(measures[0][index])
            if stated:
                held_file = stated
            if index in unread:
                held_page = None
            if index in seen:
                held_page = seen[index]
            file_metre[index], page_metre[index] = held_file, held_page

    out: list[dict] = []

    def say(kind, index, detail, resolved, part=None):
        out.append({"kind": kind, "detail": detail, "page": page_of.get(index), "part": part,
                    "staff": None, "measure": index, "number": numbers[index],
                    "suggestions": [], "resolved": resolved})

    def has_notes(p: int, index: int) -> bool:
        return any(n.find("rest") is None for n in measures[p][index].findall("note"))

    # Stretches where the page prints one metre and the file is in another.
    wanted: list[Metre | None] = list(file_metre)
    index = 0
    while index < count:
        have, want = file_metre[index], page_metre[index]
        if have is None or want is None or have == want:
            index += 1
            continue
        end = index
        while end + 1 < count and (file_metre[end + 1], page_metre[end + 1]) == (have, want) \
                and end + 1 not in sighted:
            end += 1
        stretch = range(index, end + 1)
        if _length(have) != _length(want):
            def fits(p: int, i: int) -> bool:
                return bool(close_up(measures[p][i], divisions[p][i], want, apply=False)
                            or _adds_up(measures[p][i], divisions[p][i], want))

            closing = [(p, i) for p in range(len(parts)) for i in stretch if has_notes(p, i)]
            fit = sum(1 for p, i in closing if fits(p, i))
            # Bars of rest alone have no notes to vouch for the metre; a
            # bar's rest fills any metre, so such a stretch is set where
            # every one of its bars is one rest the length of the bar
            # (`close_up` stretches it), and refused otherwise.
            rests = not closing and all(fits(p, i) for p in range(len(parts)) for i in stretch)
            if not rests and (not closing or fit * 2 <= len(closing)):
                index = end + 1
                continue
        for i in stretch:
            wanted[i] = want
        index = end + 1

    # The time signatures, rewritten to say `wanted`.
    held: Metre | None = None
    for index in range(count):
        want = wanted[index]
        if want is None:
            continue
        node, stated = _stated(measures[0][index])
        if node is not None and stated != want and stated is not None:
            shown = node.get("print-object") != "no" or sighted.get(index) == want
            for p in range(len(parts)):
                if _stated(measures[p][index])[0] is not None:
                    _write_time(measures[p][index], want, shown)
            say(PRINTED, index,
                (f"the reading had a {_text(stated)} time signature here and the original prints "
                 f"{_text(want)}" if shown and sighted.get(index) == want else
                 f"the reading changed the time to {_text(stated)} here; the original prints no "
                 f"change, and {_text(want)} is still in force") + ": the reading now has that",
                SET_TIME)
        elif node is None and held is not None and want != held:
            shown = sighted.get(index) == want
            for p in range(len(parts)):
                _write_time(measures[p][index], want, shown)
            say(PRINTED, index,
                (f"the original prints a {_text(want)} time signature here, which the reading did "
                 f"not have" if shown else
                 f"what the original prints is not known from here; the reading's "
                 f"{_text(want)} is put back") + ": written in", SET_TIME)
        held = want

    # The bars: closed up under a metre of another length, or written plain.
    for index in range(count):
        want = wanted[index]
        if want is None:
            continue
        other = file_metre[index] is not None and _length(file_metre[index]) != _length(want)
        row = 0
        for p, part in enumerate(parts):
            mine = [number for which, number in staves if which is part]
            measure = measures[p][index]
            if other:
                if _lone_bar_rest(measure):
                    if close_up(measure, divisions[p][index], want):
                        say(KIND, index,
                            f"a bar's rest, written {_text(file_metre[index])} long; it is now "
                            f"as long as the {_text(want)} the original prints", CLOSED_UP,
                            part.get("id"))
                elif close_up(measure, divisions[p][index], want):
                    say(KIND, index,
                        f"written out to {_text(file_metre[index])} with gaps between its "
                        f"notes; the notes as read add up to the {_text(want)} the original "
                        "prints, and the gaps were taken out", CLOSED_UP, part.get("id"))
            else:
                unsigned = [str(number) for k, number in enumerate(mine)
                            if (row + k, index) in tokens and not any(
                                witness._detected(t).startswith("tuplet")
                                for t in tokens[(row + k, index)])]
                if unsigned and close_up(measure, divisions[p][index], want, plain=unsigned):
                    say(KIND, index,
                        "the reading wrote a tuplet here and copisteria saw no tuplet number "
                        "or bracket printed in the bar; its notes at their printed values "
                        "fill the bar exactly, and are written plain", PLAIN, part.get("id"))
            row += len(mine)
    out.extend(clefs_as_printed(tree, spans, readings))
    out.extend(octave_clef_doubts(tree, spans, readings))
    return out


def octave_clef_doubts(tree: ET.ElementTree, spans: Sequence,
                       readings: Mapping[int, dict] | None = None) -> list[dict]:
    """Each staff the file writes under a clef with an octave figure, once.

    Copisteria's detector called the 15 over a glockenspiel's treble clef an
    8 on all five lines of the one page in the keyed sets that prints such a
    clef (0.93 to 0.98, clean and photocopied): 116 notes an octave low.  One
    page is no ground for a correction, so this changes nothing and says where
    to look.  Not where the number over each of them has been read off the
    original since (`octave_ink.clefs_as_read`).
    """
    clefs = [t for reading in (readings or {}).values()
             for t in (reading.get("tokens") or {}).values()
             if isinstance(t, dict) and witness._confidence(t) >= witness.SEEN
             and (_clef_seen(t) or (None, None, 0))[2]]
    if clefs and all(t.get("figure") for t in clefs):
        return []
    out = []
    for part in tree.getroot().findall("part"):
        several = len({(c.get("number") or "1") for c in part.iter("clef")}) > 1
        said: set[str] = set()
        for index, measure in enumerate(part.findall("measure")):
            for node in measure.findall("attributes/clef"):
                clef = _clef_written(node)
                number = node.get("number") or "1"
                if clef is None or not clef[2] or number in said:
                    continue
                said.add(number)
                figure = 8 if abs(clef[2]) == 1 else 15
                other = 15 if figure == 8 else 8
                out.append({
                    "kind": OCTAVE_CLEF, "part": part.get("id"),
                    "staff": int(number) if several and number.isdigit() else None,
                    "measure": index, "number": measure.get("number"),
                    "page": next((s.page for s in spans if s.first_measure <= index
                                  < s.first_measure + s.measures), None),
                    "detail": f"this staff is written under a clef with a {figure} "
                              f"{'over' if clef[2] > 0 else 'under'} it; the first engine can "
                              f"take a {other} for a {figure}, which puts every note of the "
                              "staff an octave out: check the figure on the original",
                    "suggestions": [f"clef with a {other}, if that is what the original prints"],
                    "resolved": ""})
    return out


# ---------------------------------------------------------------------- clefs


def _clef_seen(token: dict) -> Clef | None:
    match = _CLEF.match(witness._detected(token))
    if not match:
        return None
    octaves = {"8": 1, "15": 2}.get(match[3], 0) * (1 if match[4] == "a" else -1)
    return match[1], int(match[2]), octaves


def _clef_written(node: ET.Element) -> Clef | None:
    try:
        return ((node.findtext("sign") or "").strip(), int(node.findtext("line")),
                int(node.findtext("clef-octave-change") or 0))
    except (TypeError, ValueError):
        return None


def _clef_in_file(node: ET.Element) -> Clef | None:
    """As `_clef_written`, and a percussion clef, which may state no line."""
    return PERCUSSION if (node.findtext("sign") or "").strip() == PERCUSSION[0] \
        else _clef_written(node)


def _divisions_of(part: ET.Element) -> list[int]:
    from . import noteheads

    return noteheads._divisions(part)


def _middle(clef: Clef) -> int | None:
    base = _MIDDLE.get(clef[:2])
    return None if base is None else base + 7 * clef[2]


def _place(clef: Clef) -> int | None:
    """The middle line under a clef, a percussion clef's as its notes are
    written (`display-step`)."""
    return _MIDDLE["G", 2] if clef[0] == PERCUSSION[0] else _middle(clef)


def _any_clef_seen(token: dict) -> Clef | None:
    if witness._detected(token) == "clef_perc":
        return PERCUSSION if witness._confidence(token) >= _SURE else None
    return _clef_seen(token)


def _clef_name(clef: Clef) -> str:
    if clef[0] == PERCUSSION[0]:
        return "percussion"
    known = {("G", 2): "treble", ("F", 4): "bass", ("C", 3): "alto", ("C", 4): "tenor",
             ("F", 3): "baritone", ("C", 1): "soprano"}
    name = known.get(clef[:2], f"{clef[0]} on line {clef[1]}")
    return name + (f" ({'+' if clef[2] > 0 else ''}{clef[2]} octave)" if clef[2] else "")


def _key_alter(step: str, fifths: int) -> int:
    if fifths > 0:
        return 1 if step in _SHARPS[:fifths] else 0
    return -1 if fifths < 0 and step in _FLATS[:-fifths] else 0


def _on_staff(note: ET.Element, number: int) -> bool:
    return (note.findtext("staff") or "1").strip() == str(number)


def _staff_clefs(element: ET.Element, number: int, several: bool) -> list[ET.Element]:
    """The clefs an `<attributes>` states for the staff."""
    return [node for node in element.findall("clef")
            if (node.get("number") or "1") == str(number)
            or not (several or node.get("number"))]


def _file_clefs(measure: ET.Element, number: int, several: bool
                ) -> tuple[ET.Element | None, ET.Element | None]:
    """The clef this measure states for the staff before its first note
    there, and the last it changes to after that, if it does."""
    first = later = None
    sounded = False
    for element in measure:
        if element.tag == "note" and _on_staff(element, number):
            sounded = True
        elif element.tag == "attributes":
            for node in _staff_clefs(element, number, several):
                if sounded:
                    later = node
                else:
                    first = node
    return first, later


def _write_clef(measure: ET.Element, number: int, several: bool, clef: Clef) -> None:
    node, _later = _file_clefs(measure, number, several)
    if node is None:
        attributes = next((e for e in measure if e.tag in ("attributes", "note")), None)
        if attributes is None or attributes.tag != "attributes":
            attributes = ET.Element("attributes")
            measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, attributes)
        node = ET.Element("clef")
        if several:
            node.set("number", str(number))
        order = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef")
        at = max([k + 1 for k, child in enumerate(attributes) if child.tag in order] or [0])
        attributes.insert(at, node)
    for child in list(node):
        node.remove(child)
    ET.SubElement(node, "sign").text = clef[0]
    if clef[0] != PERCUSSION[0]:
        ET.SubElement(node, "line").text = str(clef[1])
    if clef[2]:
        ET.SubElement(node, "clef-octave-change").text = str(clef[2])


def _move(measure: ET.Element, number: int, steps: int, fifths: int) -> None:
    """Every pitched note of the staff to the same place on the staff under
    another clef, `steps` away.  A note takes the key signature on its new
    line; an accidental printed before it, or carried along the bar, stays."""
    for note in measure.findall("note"):
        pitch = note.find("pitch")
        if pitch is None or not _on_staff(note, number):
            continue
        step, octave = (pitch.findtext("step") or "").strip(), pitch.findtext("octave")
        if step not in _STEPS or not (octave or "").strip().lstrip("-").isdigit():
            continue
        at = int(octave) * 7 + _STEPS.index(step) + steps
        fresh = _STEPS[at % 7]
        alter = pitch.find("alter")
        try:
            held = int(float(alter.text)) if alter is not None else 0
        except (TypeError, ValueError):
            held = 0
        if note.find("accidental") is None and held == _key_alter(step, fifths):
            want = _key_alter(fresh, fifths)
            if alter is not None:
                pitch.remove(alter)
            if want:
                node = ET.Element("alter")
                node.text = str(want)
                pitch.insert(1, node)
        pitch.find("step").text = fresh
        pitch.find("octave").text = str(at // 7)


_ACCIDENTALS = {"accid_flat": (-1, "flat"), "accid_sharp": (1, "sharp"),
                "accid_natural": (0, "natural"), "accid_doubleFlat": (-2, "flat-flat"),
                "accid_doubleSharp": (2, "double-sharp")}


def _accidentals_by(measure: ET.Element, number: int, divisions: int,
                    tokens: Sequence[dict]) -> dict[int, tuple[int, str]]:
    """`id` of each note with an accidental printed by its head -> what it is:
    the sign stands left of the head, as high as it, within three heads."""
    from . import noteheads

    signs = [(t, _ACCIDENTALS[witness._detected(t)]) for t in tokens
             if t.get("box") and witness._detected(t) in _ACCIDENTALS
             and witness._real(t) >= witness.REAL]
    paired = noteheads.pair(tokens, noteheads._staff_notes(measure, number, divisions)) \
        if signs else None
    out = {}
    for token, said in signs if paired else ():
        beside = []
        for head, (_onset, note) in paired:
            x0, y0, x1, y1 = head["box"]
            gap, wide, middle = x0 - token["box"][2], x1 - x0, (y0 + y1) / 2
            if -0.3 * wide <= gap <= 3 * wide and token["box"][1] < middle < token["box"][3] \
                    and abs(_foot_of(token) - middle) <= 0.6 * (y1 - y0):
                beside.append((gap, id(note)))
        if beside:
            out[min(beside)[1]] = said
    return out


def _foot_of(token: dict) -> float:
    """How far down the place an accidental is for: a flat's belly is its
    lower part, the others stand round their middle."""
    y0, y1 = token["box"][1], token["box"][3]
    return y0 + (0.72 if "lat" in witness._detected(token) else 0.5) * (y1 - y0)


def _to_pitched(measure: ET.Element, number: int, want: Clef, fifths: int,
                printed: Mapping[int, tuple[int, str]], held: dict) -> None:
    """The staff's notes without pitch as the pitches they are under `want`:
    the same place on the staff, with the accidental printed by the head, one
    carried along the bar or a tie, or the key's.  `held`: place -> alter of
    the last note there, across the bars, for the tie."""
    steps = _place(want) - _place(PERCUSSION)
    along: dict[int, int] = {}
    for note in measure.findall("note"):
        where = note.find("unpitched")
        if where is None or not _on_staff(note, number):
            continue
        step, octave = (where.findtext("display-step") or "").strip(), \
            (where.findtext("display-octave") or "").strip()
        if step not in _STEPS or not step or not octave.lstrip("-").isdigit():
            continue
        at = int(octave) * 7 + _STEPS.index(step) + steps
        fresh = _STEPS[at % 7]
        sign = printed.get(id(note))
        tied = any(t.get("type") == "stop" for t in note.findall("tie"))
        alter = sign[0] if sign else held[at] if tied and at in held \
            else along.get(at, _key_alter(fresh, fifths))
        if sign:
            along[at] = alter
        held[at] = alter
        pitch = ET.Element("pitch")
        ET.SubElement(pitch, "step").text = fresh
        if alter:
            ET.SubElement(pitch, "alter").text = str(alter)
        ET.SubElement(pitch, "octave").text = str(at // 7)
        note[list(note).index(where)] = pitch
        if sign and note.find("accidental") is None:
            before = ("grace", "cue", "chord", "pitch", "duration", "tie", "instrument",
                      "voice", "type", "dot")
            k = max(k for k, child in enumerate(note) if child.tag in before)
            node = ET.Element("accidental")
            node.text = sign[1]
            note.insert(k + 1, node)


def _to_unpitched(measure: ET.Element, number: int, have: Clef) -> None:
    """The staff's pitches as places on a staff without any."""
    steps = _place(PERCUSSION) - _place(have)
    for note in measure.findall("note"):
        pitch = note.find("pitch")
        if pitch is None or not _on_staff(note, number):
            continue
        step, octave = (pitch.findtext("step") or "").strip(), (pitch.findtext("octave") or "").strip()
        if step not in _STEPS or not step or not octave.lstrip("-").isdigit():
            continue
        at = int(octave) * 7 + _STEPS.index(step) + steps
        where = ET.Element("unpitched")
        ET.SubElement(where, "display-step").text = _STEPS[at % 7]
        ET.SubElement(where, "display-octave").text = str(at // 7)
        note[list(note).index(pitch)] = where
        for sign in note.findall("accidental"):
            note.remove(sign)


def _by_the_rest(tokens: Sequence[dict], seen: Sequence[tuple[int, dict]]
                 ) -> tuple[list[dict], list[dict]] | None:
    """(the clefs left of a bar's whole rest, those right of it), where the
    bar holds one and the pictures of all of them are known; None where it
    cannot be told at which end of the bar a clef stands."""
    rests = [t for t in tokens if witness._detected(t).startswith(("mRest", "multiRest"))
             and witness._real(t) >= witness.REAL]
    if not rests or any(not t.get("box") for t in [*rests, *(t for _k, t in seen)]):
        return None
    left, right = min(t["box"][0] for t in rests), max(t["box"][2] for t in rests)
    seen = sorted((token for _k, token in seen), key=lambda t: t["box"][0])
    before = [t for t in seen if t["box"][2] <= left + 1]
    after = [t for t in seen if t["box"][0] >= right - 1]
    return (before, after) if len(before) + len(after) == len(seen) else None


def _level(a: Sequence[float], b: Sequence[float]) -> bool:
    """Two boxes (x1 y1 x2 y2) stand on the same staff: one reaches at least a
    quarter of the way down the other.  Measured on 400 real piano systems,
    every clef after the first of its line overlaps that first one by three
    quarters of the smaller height or more (119) or by nothing (24)."""
    shared = min(a[3], b[3]) - max(a[1], b[1])
    return shared * 4 >= min(a[3] - a[1], b[3] - b[1])


def _not_this_staffs(bars: Mapping[tuple[int, int], list[dict]], row: int) -> set[int]:
    """`id` of each clef token of a staff that stands on another line of the
    page than the staff's notes do.

    A picture cut close around a system can hold the clef of the staff above
    or below, and the reading puts it among this staff's tokens.  Tokens with
    a box (`rhythm.boxed`) can be told apart: the bars of the row are taken a
    line at a time (a bar starting further left than the one before starts a
    line), the line's seen clefs are grouped by standing level with each
    other (`_level`), and where there is more than one group the staff's is
    the one nearest the middle of the line's note heads.  With no head to say
    so, none of them is.  Tokens without boxes are all the staff's, as before.
    """
    lines: list[list[dict]] = []
    last: float | None = None
    for index in sorted(i for r, i in bars if r == row):
        tokens = bars[(row, index)]
        lefts = [t["box"][0] for t in tokens if t.get("box")]
        if not lines or (lefts and last is not None and min(lefts) < last):
            lines.append([])
        if lefts:
            last = min(lefts)
        lines[-1].extend(tokens)
    out: set[int] = set()
    for line in lines:
        groups: list[list[dict]] = []
        for token in line:
            if not (token.get("box") and witness._detected(token).startswith("clef_")
                    and witness._confidence(token) >= witness.SEEN):
                continue
            for group in groups:
                if _level(token["box"], group[0]["box"]):
                    group.append(token)
                    break
            else:
                groups.append([token])
        if len(groups) < 2:
            continue
        heads = sorted((t["box"][1] + t["box"][3]) / 2 for t in line if t.get("box")
                       and str(witness._value(t, "cls") or "").startswith("note_"))
        mine: list[dict] = []
        if heads:
            middle = heads[len(heads) // 2]
            mine = min(groups, key=lambda g: abs(
                sum((t["box"][1] + t["box"][3]) / 2 for t in g) / len(g) - middle))
        out.update(id(t) for group in groups if group is not mine for t in group)
    return out


def _page_clefs(row: int, staves: Sequence, first_part: ET.Element, spans: Sequence,
                readings: Mapping[int, dict], count: int
                ) -> tuple[list[Clef | None], dict[int, int], list[tuple[int, Clef]], dict[int, list]]:
    """The clef the page prints for a staff at each measure, where it is
    known, the page each measure is on, (measure, clef) of each clef seen
    there that is not the staff's (`_not_this_staffs`) and is not used, and
    the tokens of each measure under a clef printed at the end of a bar
    before it on its line."""
    turned: dict[int, list] = {}
    page: list[Clef | None] = [None] * count
    page_of: dict[int, int] = {}
    aside: list[tuple[int, Clef]] = []
    for span in spans:
        reading = readings.get(span.page)
        printed = witness.printed_bars(first_part, span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed,
                                     witness.staves_on(staves, span)) if reading else None
        held: Clef | None = None
        mid = False                     # `held` was printed at the end of a bar, not at a line's head
        foreign = _not_this_staffs(bars, row) if bars else set()
        for index in range(span.first_measure, min(span.first_measure + span.measures, count)):
            page_of[index] = span.page
            if not bars:
                continue
            tokens = bars.get((row, index))
            if tokens and foreign:
                aside.extend((index, clef) for token in tokens if id(token) in foreign
                             for clef in [_clef_seen(token)] if clef is not None)
                tokens = [token for token in tokens if id(token) not in foreign]
            if tokens is None and index in printed:
                held = None             # a bar the reading was not lined up with
                continue
            if tokens is None:          # inside a rest of several bars
                page[index] = held
                if mid:
                    turned[index] = []
                continue
            sounding = [k for k, token in enumerate(tokens) if _sounds(token)]
            seen = [(k, token) for k, token in enumerate(tokens)
                    if witness._detected(token).startswith("clef_")
                    and witness._confidence(token) >= witness.SEEN]
            if seen and not sounding:
                sides = _by_the_rest(tokens, seen)
                if sides is None:
                    # Which end of an empty bar it stands at is not known, and
                    # does not matter where it is the clef in force.
                    if held is None or any(_any_clef_seen(token) != held for _k, token in seen):
                        held = None
                    else:
                        page[index] = held
                    continue
                before, after = sides
            else:
                before = [token for k, token in seen if k < sounding[0]]
                after = [token for k, token in seen if k > sounding[-1]]
            if before:
                held, mid = _any_clef_seen(before[-1]), False
            if len(before) + len(after) < len(seen):
                held = None             # one between the notes
            page[index] = held
            if mid and held is not None:
                turned[index] = tokens
            drums = any(token.get("drums") for token in tokens)
            if after:
                held, mid = _any_clef_seen(after[-1]), True
                if drums and witness._detected(after[-1]) == "clef_perc":
                    held = PERCUSSION           # boxed without being sure, and of its shape
            elif drums:
                held, mid = PERCUSSION, True        # by its shape (`drum_clef`)
    return page, page_of, aside, turned


def clefs_as_printed(tree: ET.ElementTree, spans: Sequence,
                     readings: Mapping[int, dict]) -> list[dict]:
    """A clef the detector saw at the edge of a bar, where the file is in
    another: the file's clef is set to it and the staff's notes are moved to
    the same places under it, until the page's clef and the file's agree again.

    Copisteria writes a line's clef from its reading of the line's first bar
    and can leave out a clef its detector saw: a change read as "the clef
    goes on", or a second clef printed straight after the first.  A clef
    before a bar's first note is that bar's (the last one, where two are
    printed); after its last note, or right of the rest in a bar that holds
    only that, the next bar's: Copisteria drops a clef with no note by it, and
    everything up to the line's end was read under the clef before (ten of the
    owner's pieces, 2027-01-01).  Anything less plain -- between notes, in a
    bar with nothing else read, under 0.5, a bar where the file changes clef
    itself -- changes nothing, and what the page prints is then not known
    until the next clef seen plainly.

    A change to or from a percussion clef is set only where it is printed
    inside a line, at the end of a bar: the notes then get or lose their
    pitch at the same places (`_to_pitched`).  At a line's head the file's own
    percussion clef stands.

    A clef that stands on another line of the page than the staff's notes
    (`_not_this_staffs`; the readings must carry boxes for that) is not the
    staff's and is not used.  Where it is another clef than the file has the
    bar under, that is an open `witness.KIND` doubt: measured on the one such
    system of 400 (2026-11-13), setting it lost 16 notes of 16.
    """
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return []
    out: list[dict] = []
    count = min(len(part.findall("measure")) for part in parts)
    for row, (part, number) in enumerate(staves):
        measures = part.findall("measure")
        several = sum(1 for which, _n in staves if which is part) > 1
        page, page_of, aside, turned = _page_clefs(row, staves, parts[0], spans, readings, count)
        # the file's clef at the start of each bar, and the bars it changes in
        written: list[Clef | None] = []
        changes: list[bool] = []
        fifths: list[int] = []
        clef, key = None, 0
        for measure in measures[:count]:
            node, later = _file_clefs(measure, number, several)
            if node is not None:
                clef = _clef_in_file(node)
            text = measure.findtext("attributes/key/fifths")
            if text and text.strip().lstrip("-").isdigit():
                key = int(text)
            written.append(clef)
            changes.append(later is not None)
            fifths.append(key)
            if later is not None:
                clef = _clef_in_file(later)
        divisions = _divisions_of(part)
        index = 0
        while index < count:
            have, want = written[index], page[index]
            drums = PERCUSSION in (have, want)
            if have is None or want is None or have == want or changes[index] \
                    or _place(have) is None or _place(want) is None \
                    or drums and index not in turned:
                index += 1
                continue
            end = index
            while end + 1 < count and written[end + 1] == have and page[end + 1] == want \
                    and not changes[end + 1] and (not drums or end + 1 in turned):
                end += 1
            steps = _place(want) - _place(have)
            held: dict[int, int] = {}
            for i in range(index, end + 1):
                if i == index or _file_clefs(measures[i], number, several)[0] is not None:
                    _write_clef(measures[i], number, several, want)
                if have == PERCUSSION:
                    _to_pitched(measures[i], number, want, fifths[i], _accidentals_by(
                        measures[i], number, divisions[i], turned[i]), held)
                elif want == PERCUSSION:
                    _to_unpitched(measures[i], number, have)
                else:
                    _move(measures[i], number, steps, fifths[i])
                out.append({
                    "kind": KIND, "page": page_of.get(i), "part": part.get("id"),
                    "staff": number if several else None, "measure": i,
                    "number": measures[i].get("number"), "suggestions": [],
                    "detail": f"the original prints a {_clef_name(want)} clef for this bar and the "
                              f"reading had it under the {_clef_name(have)} clef: the clef is set "
                              "and each note is at the same place on the staff under it",
                    "resolved": MOVED})
            if end + 1 < count and _file_clefs(measures[end + 1], number, several)[0] is None:
                _write_clef(measures[end + 1], number, several, have)
            index = end + 1
        for i, seen in aside:
            have = written[i] if i < len(written) else None
            if have in (None, PERCUSSION) or seen[:2] == have[:2] or _middle(seen) is None:
                continue
            out.append({
                "kind": witness.KIND, "page": page_of.get(i), "part": part.get("id"),
                "staff": number if several else None, "measure": i,
                "number": measures[i].get("number"), "resolved": "",
                "detail": f"copisteria's detector saw a {_clef_name(seen)} clef among this "
                          "bar's signs that does not stand level with the staff's notes, so "
                          "it is probably the clef of the staff above or below in the "
                          f"picture; the reading has the bar under the {_clef_name(have)} clef "
                          "and nothing was changed",
                "suggestions": [f"if the original prints a {_clef_name(seen)} clef on this staff "
                                "here, each note of the bar belongs at the same place on the "
                                "staff under it"]})
    return out


# ------------------------------------------------------------ key signatures


@dataclass(frozen=True)
class Line:
    """What is known of the key signature one line of a page opens with."""
    page: int
    first: int                          # index of the line's first measure
    measures: int
    # Per staff of the system, top to bottom: the fifths of the one signature
    # the detector saw plainly at the line's opening, None where it saw none
    # or more than one.
    printed: tuple[int | None, ...]
    # The key the second engine has on every staff of the same line; None
    # where it has several, none, or the line could not be found in its file.
    second: int | None = None
    # False where a key signature was detected anywhere else on the line, at
    # any confidence: a change of key whose bar is not known.
    plain: bool = True


def _key_name(fifths: int) -> str:
    if fifths == 0:
        return "no sharps or flats"
    count = abs(fifths)
    return f"{count} {'sharp' if fifths > 0 else 'flat'}{'s' if count > 1 else ''}"


def _stated_keys(measure: ET.Element, numbers: Sequence[int]) -> dict[int, list[int]]:
    """staff number -> the keys this measure states for it, in order."""
    out: dict[int, list[int]] = {}
    for node in measure.findall("attributes/key"):
        text = (node.findtext("fifths") or "").strip()
        if not text.lstrip("-").isdigit():
            continue
        which = node.get("number")
        for number in ([int(which)] if which and which.isdigit() else numbers):
            out.setdefault(number, []).append(int(text))
    return out


def _write_key(measure: ET.Element, keys: Sequence[int], numbers: Sequence[int]) -> None:
    """State `keys` (one per staff in `numbers`) at the head of the measure,
    in place of whatever key it stated: one signature when the staves share
    it, one each otherwise."""
    for attributes in measure.findall("attributes"):
        for node in attributes.findall("key"):
            attributes.remove(node)
    attributes = next((e for e in measure if e.tag in ("attributes", "note", "backup", "forward")),
                      None)
    if attributes is None or attributes.tag != "attributes":
        attributes = ET.Element("attributes")
        measure.insert(1 if len(measure) and measure[0].tag == "print" else 0, attributes)
    at = max([k + 1 for k, child in enumerate(attributes)
              if child.tag in ("footnote", "level", "divisions")] or [0])
    one = len(set(keys)) == 1
    for number, fifths in ((None, keys[0]),) if one else zip(numbers, keys):
        node = ET.Element("key")
        if number is not None:
            node.set("number", str(number))
        ET.SubElement(node, "fifths").text = str(fifths)
        attributes.insert(at, node)
        at += 1


def _unstate_key(measure: ET.Element) -> None:
    for attributes in measure.findall("attributes"):
        for node in attributes.findall("key"):
            attributes.remove(node)
        if len(attributes) == 0:
            measure.remove(attributes)


def _under_key(measure: ET.Element, old: Mapping[int, int], fresh: int) -> int:
    """Each pitched note that takes its alteration from the key signature,
    written as under `fresh` where its staff was under `old[staff]`; how many
    changed.  A note with an accidental printed before it keeps it, and so
    does every later note on the same line of the same staff in the bar; a
    note whose alteration is not the old signature's (tied in from a bar where
    it had an accidental) is left as it is."""
    changed = 0
    marked: set[tuple[int, str, str]] = set()
    for note in measure.findall("note"):
        pitch = note.find("pitch")
        if pitch is None:
            continue
        text = (note.findtext("staff") or "1").strip()
        staff = int(text) if text.isdigit() else 1
        step, octave = (pitch.findtext("step") or "").strip(), (pitch.findtext("octave") or "")
        at = (staff, step, octave.strip())
        if note.find("accidental") is not None:
            marked.add(at)
            continue
        if at in marked or staff not in old or step not in _STEPS:
            continue
        alter = pitch.find("alter")
        try:
            held = int(float(alter.text)) if alter is not None else 0
        except (TypeError, ValueError):
            continue
        want = _key_alter(step, fresh)
        if held != _key_alter(step, old[staff]) or held == want:
            continue
        if alter is not None:
            pitch.remove(alter)
        if want:
            node = ET.Element("alter")
            node.text = str(want)
            pitch.insert(1, node)
        changed += 1
    return changed


def keys_as_printed(tree: ET.ElementTree, lines: Sequence[Line],
                    second: str = "the second engine") -> list[dict]:
    """Set a line's key signature to the one the page prints, and write the
    notes that take their alteration from the signature under it.

    Copisteria's writer settles the key of a line itself and can write none,
    or another, under a signature its own detector saw on every staff: each
    note the signature alters is then a semitone out with nothing wrong in
    any bar's arithmetic.  A line is set only when (`NOTES.md`, "The key
    signature as printed, and a system handed over (2026-11-13)"):

    - every staff of the system opens with one signature seen plainly, the
      same on all of them, and no other signature was detected on the line;
    - the second engine has that key on every staff of the same line;
    - the file states no change of key in the line after its first bar.

    A printed signature is a reading, and so is a printed accidental: a note
    with an accidental of its own, and its line after it in the bar, are not
    touched.  The file's own key is stated again on the next line that is not
    set.  Changes `tree`; returns one resolved doubt for each part of each
    line set, saying what the file had.
    """
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    if not staves or not parts:
        return []
    measures = {id(part): part.findall("measure") for part in parts}
    count = min(len(found) for found in measures.values())
    numbers = {id(part): [number for which, number in staves if which is part] for part in parts}
    # the key the file has each staff under at each bar, and what it states where
    was: list[list[int]] = []
    states: list[list[list[int]]] = []
    for part, number in staves:
        held, row, said = 0, [], []
        for measure in measures[id(part)][:count]:
            here = _stated_keys(measure, numbers[id(part)]).get(number, [])
            if here:
                held = here[0]
            row.append(held)
            said.append(here)
            if here:
                held = here[-1]
        was.append(row)
        states.append(said)
    want = [list(row) for row in was]
    taken: list[Line] = []
    for line in sorted(lines, key=lambda found: found.first):
        bars = range(line.first, min(line.first + line.measures, count))
        key = line.printed[0] if line.printed else None
        if not bars or key is None or len(line.printed) != len(staves) or not line.plain \
                or any(seen != key for seen in line.printed) or line.second != key:
            continue
        if any(len(states[row][bars[0]]) > 1 or any(states[row][i] for i in bars[1:])
               for row in range(len(staves))):
            continue
        if all(was[row][bars[0]] == key for row in range(len(staves))):
            continue
        for row in range(len(staves)):
            for i in bars:
                want[row][i] = key
        taken.append(line)
    out: list[dict] = []
    row = 0
    for part in parts:
        mine = numbers[id(part)]
        rows = range(row, row + len(mine))
        row += len(mine)
        for line in taken:
            bars = range(line.first, min(line.first + line.measures, count))
            key = line.printed[0]
            old = {number: was[r][bars[0]] for r, number in zip(rows, mine)}
            for edge in (bars[0], bars[-1] + 1):
                if edge >= count:
                    continue
                now = [want[r][edge] for r in rows]
                if edge == 0 or now != [want[r][edge - 1] for r in rows]:
                    _write_key(measures[id(part)][edge], now, mine)
                else:
                    _unstate_key(measures[id(part)][edge])
            moved = {number: fifths for number, fifths in old.items() if fifths != key}
            if not moved:
                continue
            notes = sum(_under_key(measures[id(part)][i], moved, key) for i in bars)
            had = _key_name(next(iter(moved.values()))) if len(set(old.values())) == 1 else \
                " and ".join(f"{_key_name(fifths)} on staff {number}"
                             for number, fifths in old.items())
            out.append({
                "kind": KIND, "page": line.page, "part": part.get("id"), "staff": None,
                "measure": bars[0], "number": measures[id(part)][bars[0]].get("number"),
                "detail": f"the reading had {had} in the key signature on this line; the original "
                          f"prints {_key_name(key)} on every staff and {second} read "
                          f"{_key_name(key)} too: the key signature is set for the line's "
                          f"{len(bars)} bar(s), and {notes} note(s) that carry no accidental "
                          "of their own are written under it",
                "suggestions": [f"key signature {had}, as the reading had it"],
                "resolved": SET_KEY})
    out.sort(key=lambda found: found["measure"])
    return out
