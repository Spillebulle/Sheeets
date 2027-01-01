"""Transcribing: a scan in, the whole of its music out as MusicXML.

This is what the project is for since 2026-11-10 (see CLAUDE.md, "Where this
is going").  `retype` reads a score in order to throw eighteen staves of it
away and set the nineteenth again; this keeps everything the engine read, in
the order the page prints it, and its product is the MusicXML — the file a
person opens in a notation program and edits — not a PDF.

Three rules shape it, and they are the owner's, not a matter of taste:

*   **As is.**  Nothing musical is changed on the strength of a guess.  The
    repairs `retype` makes to get a part through an engraver — padding a short
    bar, trimming a long one — are not made to the file written here; what a
    repair *would* do is written beside the doubt as a suggestion.  Only
    repairs that are not music at all are applied: a `divisions` of 0, a
    tuplet that stops without starting.
*   **Doubt is data.**  Every reason to distrust a bar goes into a sidecar
    (`<name>.doubts.json`) with the part, the staff, the bar, the page it came
    from and what was seen, because the next thing built on this is an app that
    asks a person about exactly those bars.
*   **Two readings beat one.**  The only check the old half had was
    arithmetic, and arithmetic cannot see a wrong pitch.  Reading the same page
    twice at different sizes and comparing the answers can: where two readings
    disagree at least one of them is wrong, and that is the first signal in
    this codebase that points at a *note*.  See `_combine`.

The stages before recognition (`detect/`, `layout.py`) are not used here.
They exist to find one staff; the engine finds all of them itself, and on a
page of music it has never been wrong about how many there are in a way those
stages could have corrected.  If that changes it is a measurement to make, not
an assumption.
"""

from __future__ import annotations

import copy
import json
import re
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Callable, Sequence
from xml.etree import ElementTree as ET

from . import instruments
from . import notes as notes_mod
from . import reconcile as reconcile_mod
from . import render, review, score_xml
from .recognize import Recognizer, cached_page, get_recognizer, movements

Progress = Callable[[str], None]

# Kinds of doubt.  A closed list on purpose: the app that reads the sidecar
# has to know what question to ask for each.
BAR_LENGTH = "bar-length"            # the bar does not add up to its metre
READINGS_DISAGREE = "readings-disagree"  # two readings of the page differ here
REST_AND_NOTES = "rest-and-notes"    # a whole-bar rest beside written notes
VOICE_RESTS = "voice-rests-alone"    # one voice rests the bar, another plays
SIGNATURE = "signature-flicker"      # a key or clef that changes for one system
KEY_LATE = "key-change-late"         # a new key first seen at the head of a system
PARTS_CHANGED = "parts-changed"      # a page with a different number of parts
PAGE_FAILED = "page-failed"          # the engine returned nothing for a page
REPAIRED = "structural-repair"       # something not music was fixed in the file
METRE = "metre"                      # a time signature its own bars disagree with
BAR_COUNT = "bar-count"              # the page's printed bar numbers say otherwise
MARKS = "rehearsal-marks"            # boxed letters on the page: put in, or not
TEXT = "text"                        # words in the file that nothing checked
ONE_INSTRUMENT = "one-instrument"    # one staff a system, read as several parts
DRUMS = "drum-notation"              # a percussion-only page read for drum notation


@dataclass
class Doubt:
    kind: str
    detail: str
    page: int | None = None          # 1-based page of the source
    part: str | None = None          # part id, as in the MusicXML
    staff: int | None = None         # 1-based within the part; None = the whole part
    measure: int | None = None       # 0-based index of the <measure> in its part
    number: str | None = None        # the measure's printed number in the output
    suggestions: list[str] = field(default_factory=list)
    # Set when the file was changed on the strength of this doubt: which
    # reading the bar in the file is, and why that one.  Empty means the file
    # holds the main reading untouched.
    resolved: str = ""
    # How sure the engine that wrote the bar was of it, 0-1, where it says
    # (`two_engines.bar_confidences`); lower is to be looked at sooner.
    # None means nothing was measured, not that the bar is sure.
    confidence: float | None = None
    # True where the engine that wrote the bar, reading the page again another
    # way, read this bar differently (`two_engines.second_reading_marks`);
    # False where it read it the same; None where it was not read again.
    reread_differs: bool | None = None
    # How many of the checking engine's other readings of the page hold
    # exactly the bar this file holds, though the reading it settled on does
    # not (`two_engines.checker_marks`); None where that was not looked at.
    checker_agrees: int | None = None
    # True where the page is drawn and what it draws in this bar is not what
    # the file has (`confirm`); the detail says what.  None: not known.
    drawing_differs: bool | None = None
    # Of a doubt about which instrument a text means (`instrument_doubts`): the
    # words, the instruments it could be (keys of `instruments`), and whether
    # the words are in the file; `placement` is where they go if they are not.
    text: str | None = None
    instruments: list[str] | None = None
    written: bool | None = None
    placement: str | None = None
    # Of a doubt with one cause on many bars (`grouped`, which has the rules):
    # all its bars, `measure` the first of them; the noteheads it is about and
    # the head to write for them.
    bars: list[int] | None = None
    heads: list[list] | None = None
    shape: str | None = None
    # Of a doubt about what a bar holds: the bars that stand under a sign repeating
    # it (`grouped.with_repeats`).  What is put right in `measure` is right in them.
    repeats: list[int] | None = None
    # While a reading is made only: what this bar's doubt has in common with
    # others', and the noteheads as the ink shows them.
    cause: str | None = None
    seen: list[tuple] | None = None

    def as_dict(self) -> dict:
        """As the sidecar has it: what only some doubts have is left out of the rest."""
        return {key: value for key, value in asdict(self).items()
                if key not in ("cause", "seen") and not (value is None and key in ("bars", "heads", "shape", "repeats"))}


@dataclass
class PageRead:
    page: int            # 1-based
    first_measure: int   # 0-based index, inclusive
    measures: int
    parts: int
    readings: int = 1
    # Only of a file that holds several printed parts (`several_parts`): the id
    # of the first of the `parts` this page is of, and the piece of the sheet
    # it is where a sheet was cut.
    part: str | None = None
    box: list | None = None

    def as_dict(self) -> dict:
        return {key: value for key, value in asdict(self).items()
                if value is not None or key not in ("part", "box")}


@dataclass
class TranscribeResult:
    source: str
    engine: str
    musicxml: Path
    report: Path
    preview: Path | None
    parts: list[dict]
    measures: int
    pages: list[PageRead]
    doubts: list[Doubt]
    warnings: list[str]
    # How many bars two readings were compared on, and how many they agreed on.
    compared: int = 0
    agreed: int = 0
    # How many bars (a staff's bar each, as `compared` counts them) a second
    # engine was to check and did not: a staff it has no match for, a page it
    # could not read, the whole file where it read nothing.
    unchecked: int = 0
    # The words round the music as `front_read` read them off the pages: each
    # field with its page, box, confidence and whether it was written.
    front_matter: dict | None = None
    # The words above and below the staff (`staff_text`): each with its page,
    # box, the bar it was written at or why it was not.
    staff_text: dict | None = None
    # On a drawn page: how many bars its own drawing agrees with, differs from
    # and could not be held against (`confirm`), and the (part id, measure)
    # that agree on every staff.  None on a scan.
    drawing: dict | None = None
    confirmed: set[tuple[str, int]] = field(default_factory=set)
    # The number printed at the head of each line, (page, line from 0) -> number,
    # and how many lines each page was seen to have (`line_numbers`).  Not in
    # the sidecar: only the step after this one asks.
    line_numbers: dict[tuple[int, int], int] = field(default_factory=dict)
    line_rows: dict[int, int] = field(default_factory=dict)
    # Of a file that holds several printed parts (`several_parts`), in the
    # order they stand in it: each one's name, title, part ids, pages, and
    # which of the file's bars are its own.
    printed_parts: list[dict] | None = None

    def settled(self) -> set[tuple[str, int]]:
        """Bars no one need look at: the page's own drawing agrees with the
        file and no doubt on them is open."""
        return self.confirmed - {(d.part, d.measure) for d in self.doubts if not d.resolved}

    def flagged(self) -> set[tuple[str, int]]:
        """(part id, measure index) of every bar some doubt points at, but for
        those `settled`."""
        return {(d.part, d.measure) for d in self.doubts
                if d.part is not None and d.measure is not None} - self.settled()

    def flagged_bars(self) -> set[tuple[int, int]]:
        """The same, as (staff index, bar index) in `notes.staves` order.

        This is the shape `tools/roundtrip.py` scores against: it is how the
        question "of the bars that are wrong, how many were pointed at" gets a
        number.  A doubt about a part with two staves flags the bar on both
        unless it names one.
        """
        tree = ET.parse(self.musicxml)
        settled = self.settled()
        by_staff: dict[tuple[str, int], set[int | None]] = {}
        for d in self.doubts:
            if d.part is not None and d.measure is not None \
                    and (d.part, d.measure) not in settled:
                by_staff.setdefault((d.part, d.measure), set()).add(d.staff)
        out: set[tuple[int, int]] = set()
        for index, staff in enumerate(notes_mod.staves(tree)):
            for bar_index, bar in enumerate(staff.bars):
                wanted = by_staff.get((staff.part, bar.source))
                if wanted and (None in wanted or staff.number in wanted):
                    out.add((index, bar_index))
        return out

    def summary(self) -> str:
        bars = len(self.flagged())
        total = self.measures * max(1, len(self.parts))
        line = (f"{self.measures} measure(s) in {len(self.parts)} part(s) from "
                f"{len(self.pages)} page(s), read by {self.engine}; "
                f"{bars} of {total} bar(s) to check")
        # A doubt that names no bar — bars the page numbers and nobody read,
        # a page the engine failed on — is not in that count, and a part came
        # back "9 of 393 to check" with nine bars missing and no word of it.
        wider = sum(1 for d in self.doubts if d.measure is None and not d.resolved)
        if wider:
            line += f", and {wider} open doubt(s) about a whole system or page"
        if self.compared:
            line += f"; two readings agree on {self.agreed} of {self.compared}"
        if self.unchecked:
            line += f"; {self.unchecked} bar(s) not checked by a second engine"
        if self.drawing:
            line += (f"; the original's own drawing agrees with {self.drawing['agrees']} bar(s) and "
                     f"differs from {self.drawing['differs']}")
        return line

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "engine": self.engine,
            "musicxml": str(self.musicxml),
            "preview": str(self.preview) if self.preview else None,
            "measures": self.measures,
            "parts": self.parts,
            "pages": [p.as_dict() for p in self.pages],
            "readings": {"bars_compared": self.compared, "bars_agreed": self.agreed,
                         "bars_unchecked": self.unchecked},
            "bars_to_check": len(self.flagged()),
            "wider_doubts": sum(1 for d in self.doubts
                                if d.measure is None and not d.resolved),
            "front_matter": self.front_matter,
            "staff_text": self.staff_text,
            **({"drawing": self.drawing} if self.drawing else {}),
            **({"printed_parts": self.printed_parts} if self.printed_parts else {}),
            "doubts": [d.as_dict() for d in self.doubts],
            # The doubts stay as they were found (a review is kept by a doubt's
            # place in that list); this is the order to read them in.
            "review_order": review.order(self.doubts),
            "warnings": self.warnings,
        }


# ------------------------------------------------------------------ helpers


def number_doubts(tree: ET.ElementTree, doubts: list[Doubt]) -> None:
    """Give each doubt on a bar the number that bar prints in the output."""
    numbers = {
        part.get("id", ""): [m.get("number", "") for m in part.findall("measure")]
        for part in tree.getroot().findall("part")
    }
    for doubt in doubts:
        if doubt.number is None and doubt.part in numbers and doubt.measure is not None \
                and 0 <= doubt.measure < len(numbers[doubt.part]):
            doubt.number = numbers[doubt.part][doubt.measure]


def part_views(tree: ET.ElementTree) -> list[ET.ElementTree]:
    """One single-part document per part, *sharing* the part's elements.

    Everything in `score_xml` was written for a document with one `<part>` and
    asks for it with `root.find("part")`.  Rather than teach forty functions
    about scores, hand each of them a root that holds one part — the same
    element object, not a copy, so a repair made through the view is made to
    the score.
    """
    views = []
    for part in tree.getroot().findall("part"):
        root = ET.Element("score-partwise")
        root.append(part)
        views.append(ET.ElementTree(root))
    return views


def _staves_in(part: ET.Element) -> int:
    count = 1
    for node in part.iter("staves"):
        try:
            count = max(count, int((node.text or "1").strip()))
        except ValueError:
            pass
    return count


def _shape(root: ET.Element) -> list[int]:
    """Staves per part, top to bottom: what a page's systems look like."""
    return [_staves_in(part) for part in root.findall("part")]


def only_percussion(tree: ET.ElementTree) -> bool:
    """Whether every staff the page opens with has a percussion clef."""
    parts = tree.getroot().findall("part")
    clefs = [clef for part in parts for clef in part[0].iter("clef")] if parts else []
    return (bool(clefs) and all(clef.findtext("sign") == "percussion" for clef in clefs)
            and all(any(True for _ in part[0].iter("clef")) for part in parts))


@dataclass
class Joined:
    """What `join_one_instrument` did to a page."""

    done: str = ""     # the parts joined, in words; empty if nothing was
    refused: str = ""  # the labels, when the shape fits and the names do not


def _is_filler(measure: ET.Element) -> bool:
    """A bar the engine wrote for a part absent from this system.

    The engine gives every bar it read a `width`.  The ones it makes up to keep
    the parts the same length have none, and are one whole-bar rest.
    """
    notes = measure.findall("note")
    return (measure.get("width") is None and len(notes) == 1
            and notes[0].find("rest") is not None)


def _same_instrument(a: str, b: str) -> bool:
    """Whether two labels can be one instrument: full name and abbreviation.

    Blank and "Voice" are what the engine writes when it reads no label, so
    they name nothing.  Otherwise the shorter must be the longer with letters
    left out, starting at the same one, and a trailing number must match:
    "Vln. I" is an abbreviation of "Violin II" letter for letter.
    """
    def words(label: str) -> tuple[str, str]:
        tokens = re.findall(r"[a-z0-9]+", label.lower())
        ordinal = ""
        if len(tokens) > 1 and re.fullmatch(r"[1-9]|i{1,3}|iv|v", tokens[-1]):
            ordinal = tokens.pop()
        return "".join(tokens), ordinal

    (one, first), (two, second) = words(a), words(b)
    if not one or not two or "voice" in (one, two):
        return True
    if first != second:
        return False
    short, long = sorted((one, two), key=len)
    letters = iter(long)
    return (len(short) >= 2 and short[0] == long[0]
            and all(letter in letters for letter in short))


def _restate(measure: ET.Element, wanted: ET.Element) -> None:
    """Put one attribute at the head of a bar, in the order MusicXML requires."""
    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        measure.insert(len(measure.findall("print")), attributes)
    if attributes.find(wanted.tag) is not None:
        return
    order = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef")
    earlier = order[:order.index(wanted.tag)]
    at = sum(1 for child in attributes if child.tag in earlier)
    attributes.insert(at, copy.deepcopy(wanted))


def join_one_instrument(tree: ET.ElementTree) -> Joined:
    """Make one part of a page whose systems each hold one staff of one player.

    The engine tells parts apart by the label at the head of a system, so a
    part printing "Timpani" on its first line and "Timp." on the others comes
    back as two parts, each resting through the other's systems.  The page
    prints one staff to a system: that is a reading, not an edit.

    Only when every bar was read in exactly one part, and only when the labels
    can be one instrument.  A page of stacked parts has the same shape, so two
    labels that name different instruments are left alone and reported.
    """
    root = tree.getroot()
    parts = root.findall("part")
    if len(parts) < 2 or any(_staves_in(part) > 1 for part in parts):
        return Joined()
    bars = [part.findall("measure") for part in parts]
    if len({len(measures) for measures in bars}) != 1:
        return Joined()
    owners = []
    for row in zip(*bars):
        read = [i for i, measure in enumerate(row) if not _is_filler(measure)]
        if len(read) != 1:
            return Joined()
        owners.append(read[0])

    entries = {entry.get("id"): entry for entry in root.iter("score-part")}
    labels = [(entries[part.get("id")].findtext("part-name") or "").strip()
              if part.get("id") in entries else "" for part in parts]
    if any(not _same_instrument(a, b) for a in labels for b in labels):
        return Joined(refused=" / ".join(labels))
    named = sorted((label for label in labels
                    if re.sub(r"\W", "", label).lower() not in ("", "voice")), key=len)

    # A bar taken from another part means what that part's attributes say, so
    # whatever it had in force and the joined part does not is restated.
    def signature(node: ET.Element) -> tuple:
        return node.tag, tuple((child.tag, child.text) for child in node), node.text

    tags = ("divisions", "key", "time", "clef")
    state: list[dict[str, ET.Element]] = [{} for _ in parts]
    held: dict[str, tuple] = {}
    merged: list[ET.Element] = []
    for number, owner in enumerate(owners):
        for index, measures in enumerate(bars):
            for attributes in measures[number].findall("attributes"):
                for node in attributes:
                    if node.tag in tags:
                        state[index][node.tag] = node
        measure = bars[owner][number]
        for tag in tags:
            wanted = state[owner].get(tag)
            if wanted is not None and held.get(tag) != signature(wanted):
                if number:
                    _restate(measure, wanted)
                held[tag] = signature(wanted)
        merged.append(measure)

    keep = parts[0]
    for measure in bars[0]:
        keep.remove(measure)
    keep.extend(merged)
    part_list = root.find("part-list")
    for part in parts[1:]:
        root.remove(part)
        entry = entries.get(part.get("id"))
        if entry is not None and part_list is not None:
            part_list.remove(entry)
    entry = entries.get(keep.get("id"))
    name = entry.find("part-name") if entry is not None else None
    if name is not None and named:
        name.text = named[-1]
    return Joined(done=" and ".join(f'"{label}"' for label in labels))


def _blank_measure(like: ET.Element) -> ET.Element:
    """An empty bar to stand where a part is absent from a page."""
    measure = ET.Element("measure", number=like.get("number", "0"))
    note = ET.SubElement(measure, "note")
    ET.SubElement(note, "rest").set("measure", "yes")
    ET.SubElement(note, "duration").text = str(max(1, score_xml.measure_length(like)))
    ET.SubElement(note, "voice").text = "1"
    return measure


def _mark_page(measure: ET.Element) -> None:
    printing = measure.find("print")
    if printing is None:
        printing = ET.Element("print")
        measure.insert(0, printing)
    printing.set("new-page", "yes")


def _end_of(measure: ET.Element) -> int:
    """Where a bar's own writing stops, in divisions: after its last note,
    forward or backup."""
    at = 0
    for node in measure:
        if node.tag == "backup":
            at -= score_xml._count(node.findtext("duration"))
        elif node.tag == "forward" or (node.tag == "note" and node.find("chord") is None
                                       and node.find("grace") is None):
            at += score_xml._count(node.findtext("duration"))
    return max(at, 0)


def _as_staves(parts: list[ET.Element]) -> ET.Element:
    """One-staff parts of one page written as the staves of the first, top
    to bottom: each later part's bars follow the first's after a backup, its
    notes, forwards and directions on its own staff, in voices four higher
    (the second staff's voices are 5 to 8, as the engines write a piano), its
    clefs numbered for its staff.  Its print and barlines are the first's."""
    keep = copy.deepcopy(parts[0])
    rows = [part.findall("measure") for part in parts]
    for measure, *others in zip(keep.findall("measure"), *rows[1:]):
        for staff, other in enumerate(others, start=2):
            end = _end_of(measure)
            if end:
                backup = ET.SubElement(measure, "backup")
                ET.SubElement(backup, "duration").text = str(end)
            for node in other:
                if node.tag in ("print", "barline"):
                    continue
                if node.tag == "attributes":
                    kept = ET.Element("attributes")
                    for child in node:
                        if child.tag in ("clef", "staff-details"):
                            moved = copy.deepcopy(child)
                            moved.set("number", str(staff))
                            kept.append(moved)
                    if len(kept):
                        measure.append(kept)
                    continue
                moved = copy.deepcopy(node)
                if moved.tag in ("note", "forward"):
                    voice = moved.find("voice")
                    if voice is not None:
                        voice.text = str(4 * (staff - 1) + (score_xml._count(voice.text) or 1))
                if moved.tag in score_xml._STAFFED:
                    score_xml.put_staff(moved, staff)
                measure.append(moved)
    return keep


def _fold_into_staves(others: list[ET.Element], staves: int) -> ET.Element | None:
    """The page's parts as the one part's staves, where that is surely what
    they are: the piece is one part, read with `staves` staves on another
    page, and this page holds exactly that many parts of one staff each, all
    with the same bars.  Otherwise None.

    Measured on a ninety-page book of mallet parts (2026-12-19): the pages of
    a marimba on two staves were read as one part of two staves eight times
    and once as two parts of one, and `join_pages` paired the parts from the
    top and dropped the second: 73 notes in 26 bars of the lower staff."""
    if staves < 2 or len(others) != staves or any(_staves_in(part) != 1 for part in others):
        return None
    if len({len(part.findall("measure")) for part in others}) != 1:
        return None
    return _as_staves(others)


def one_player(trees: dict, names, divisions: int) -> bool:
    """Write two parts as one part's two staves, where they are one player's:
    on every page the engine read two parts of one staff each with as many
    bars, treble over bass from the first bar, and `names()`, the names over
    the first page's music, name one instrument and one that is written on two
    staves (a marimba, a piano, a celesta).  True where it was done.

    Four voices on their own staves, or a glockenspiel over timpani, are
    named for what they are or not at all, and stay parts.  Found on a book
    of mallet parts (2027-01-01): a marimba whose beams go from one staff to
    the other came back as two players."""
    held = []
    for tree in trees.values():
        parts = tree.getroot().findall("part")
        if len(parts) != 2 or any(_staves_in(part) != 1 for part in parts) \
                or len({len(part.findall("measure")) for part in parts}) != 1 \
                or [_first_clef(part) for part in parts] != ["G", "F"]:
            return False
        held.append((tree.getroot(), parts))
    if not held:
        return False
    named = {key for name in names() for key in instruments.in_text(name)}
    if len(named) != 1 or not {"treble", "bass"} <= set(instruments.BY_KEY[named.pop()].clefs):
        return False
    for root, parts in held:
        for part in parts:
            movements._rescale(part, divisions)
        both = _as_staves(parts)
        root.insert(list(root).index(parts[0]), both)
        for part in parts:
            root.remove(part)
        for entry in root.findall("part-list/score-part"):
            if entry.get("id") == parts[1].get("id"):
                root.find("part-list").remove(entry)
        score_xml.declare_staves(ET.ElementTree(root))
        first = both.find("measure")      # the lower staff's clef stands at the head now
        for later in first.findall("attributes")[1:]:
            for clef in later.findall("clef")[:1]:
                later.remove(clef)
            if not len(later):
                first.remove(later)
    return True


def _names_over(source, index: int) -> list[str]:
    """The part's names a page prints over its music."""
    from . import printed_parts, several_parts

    return printed_parts.names_of(several_parts.head_of(source, index))


def _first_clef(part: ET.Element) -> str:
    clef = part.find("measure/attributes/clef")
    return (clef.findtext("sign") or "").strip() if clef is not None else ""


def _widen(root: ET.Element, pages: Sequence[tuple[int, ET.Element]], widest: int) -> int:
    """Give the first page's file the parts only a later page has, resting,
    where a later page holds notes in them: how many were added.

    The first page used to decide how many parts a piece has, and a percussion
    part that opens on one staff and divides later lost every second staff:
    three pages of one part, its tom-toms, cymbal and bass drum (2027-01-01)."""
    parts = root.findall("part")
    wanted, model = len(parts), {}
    for _page, other in pages:
        others = other.findall("part")
        if len(parts) == 1 and _fold_into_staves(others, widest) is not None:
            continue
        for at, part in enumerate(others):
            if at >= len(parts) and any(n.find("rest") is None for n in part.iter("note")):
                wanted = max(wanted, at + 1)
        for at, part in enumerate(others):
            model.setdefault(at, part)
    used = {part.get("id") for part in parts}
    listed = root.find("part-list")
    if listed is None:
        listed = ET.Element("part-list")
        root.insert(list(root).index(parts[0]), listed)
    for at in range(len(parts), wanted):
        name = next(f"P{n}" for n in range(at + 1, at + 2 + len(used)) if f"P{n}" not in used)
        used.add(name)
        entry = ET.SubElement(listed, "score-part", id=name)
        ET.SubElement(entry, "part-name").text = f"Part {at + 1}"
        part = ET.Element("part", id=name)
        for measure in parts[0].findall("measure"):
            part.append(_blank_measure(measure))
        stated = ET.Element("attributes")
        mine = parts[0].find("measure/attributes")
        for tag in ("divisions", "key", "time"):
            node = mine.find(tag) if mine is not None else None
            if node is not None:
                stated.append(copy.deepcopy(node))
        clef = model[at].find(".//clef")
        if clef is not None:
            stated.append(copy.deepcopy(clef))
        part.find("measure").insert(0, stated)
        root.insert(list(root).index(root.findall("part")[-1]) + 1, part)
    return wanted - len(parts)


def join_pages(pages: list[tuple[int, ET.ElementTree]], doubts: list[Doubt],
               divisions: int | None = None, widen: bool = False
               ) -> tuple[ET.ElementTree, list[PageRead]]:
    """Put the pages end to end, part by part.

    `retype` joins one part; a score has to keep its parts lined up, because a
    bar is a column through the whole system and one part a bar short puts
    everything after it out against the others.  So when a page comes back
    with a different set of parts, the parts it lacks are given empty bars for
    that page — which keeps bar 40 bar 40 — and the page is named as a doubt.
    An orchestral score that hides its resting staves does this legitimately on
    every other page, and telling that from a staff the engine lost needs the
    instrument names, which is not done here.  It is reported either way.

    `widen`: a page with more parts than the first gives the file those parts
    (`_widen`); without it their music is left out, and said.
    """
    if not pages:
        raise ValueError("nothing to join")
    roots = [tree.getroot() for _, tree in pages]
    # One `divisions` for the whole piece, and when several readings are going
    # to be compared bar for bar, the same one for all of them (`divisions`).
    target = divisions or movements._common_divisions(roots)
    for root in roots:
        for part in root.findall("part"):
            movements._rescale(part, target)

    first_page, first_tree = pages[0]
    root = first_tree.getroot()
    parts = root.findall("part")
    if not parts:
        raise RuntimeError(f"page {first_page}: the engine returned no parts")
    shape = _shape(root)
    spans = [PageRead(page=first_page, first_measure=0,
                      measures=len(parts[0].findall("measure")), parts=len(parts))]
    opened = len(parts)
    # The most staves the one part of a one-part piece is read with on any page.
    widest = max((_staves_in(page_parts[0]) for page_parts in (r.findall("part") for r in roots)
                  if len(page_parts) == 1), default=1) if len(parts) == 1 else 1
    if widen and _widen(root, [(page, tree.getroot()) for page, tree in pages[1:]], widest):
        parts = root.findall("part")
    for page, tree in pages[1:]:
        other = tree.getroot()
        others = other.findall("part")
        count = max((len(p.findall("measure")) for p in others), default=0)
        at = len(parts[0].findall("measure"))
        spans.append(PageRead(page=page, first_measure=at, measures=count, parts=len(others)))
        if not others or count == 0:
            doubts.append(Doubt(PAGE_FAILED, "the engine returned no music for this page",
                                page=page))
            continue
        folded = _fold_into_staves(others, widest) if opened == 1 else None
        if folded is not None:
            doubts.append(Doubt(
                PARTS_CHANGED,
                f"this page was read as {len(others)} parts of one staff each, where the "
                f"piece is one part read with {widest} staves on other pages; they were "
                f"written as its {widest} staves, top to bottom",
                page=page, resolved="written as the one part's staves"))
            others = [folded]
            spans[-1].parts = 1
        elif opened < len(others) <= len(parts):
            doubts.append(Doubt(
                PARTS_CHANGED,
                f"this page was read as {len(others)} part(s) with staves {_shape(other)}, "
                f"where page {first_page} has {opened} with {shape}; parts were paired "
                f"from the top, and the lowest {len(others) - opened} rest(s) on the pages "
                "that do not print them — check which staff is which",
                page=page))
        elif len(others) > len(parts):
            doubts.append(Doubt(
                PARTS_CHANGED,
                f"this page was read as {len(others)} part(s) with staves {_shape(other)}, "
                f"where page {first_page} has {opened} with {shape}; parts were paired "
                f"from the top and the music of the lowest {len(others) - len(parts)} "
                f"part(s) of this page is not in the reading — check which staff is which",
                page=page))
        elif _shape(other) != shape:
            doubts.append(Doubt(
                PARTS_CHANGED,
                f"this page was read as {len(others)} part(s) with staves "
                f"{_shape(other)}, where page {first_page} has {opened} with "
                f"{shape}; parts were paired from the top and any left over are "
                f"empty on this page — check which staff is which",
                page=page))
        model = others[0].findall("measure")
        for index, mine in enumerate(parts):
            theirs = others[index].findall("measure") if index < len(others) else []
            for n in range(count):
                measure = copy.deepcopy(theirs[n]) if n < len(theirs) \
                    else _blank_measure(model[min(n, len(model) - 1)])
                if n == 0:
                    _mark_page(measure)
                mine.append(measure)
    # A page with more staves than the first states them where it begins;
    # the part has to state them from its first bar (`declare_staves`).
    for line in score_xml.declare_staves(first_tree):
        doubts.append(Doubt(REPAIRED, line, resolved="repaired in the reading"))
    opening = parts[0].find("measure")
    for part in parts:
        _renumber(part, pickup=opening is not None and opening.get("implicit") == "yes")
        _drop_restatements(part)
    return first_tree, spans


def staves_declared(tree: ET.ElementTree, doubts: list[Doubt]) -> None:
    """The last thing before a reading is written: every staff a note,
    direction or clef names is declared, from the part's first bar
    (`score_xml.declare_staves`), and the parts number their bars alike
    (`score_xml.same_numbers`), so that no step after `join_pages` can leave
    a file Verovio cannot draw.  Each repair is a resolved doubt."""
    for line in [*score_xml.declare_staves(tree), *score_xml.same_numbers(tree)]:
        doubts.append(Doubt(REPAIRED, line, resolved="repaired in the reading"))


def _renumber(part: ET.Element, pickup: bool | None = None) -> None:
    """Number the bars through the piece; a pickup stays bar 0.  `pickup`:
    whether the first part opens with one, which every part then does (a bar
    is a column; `score_xml.same_numbers`)."""
    measures = part.findall("measure")
    if pickup is not None and measures:
        if pickup:
            measures[0].set("implicit", "yes")
        else:
            measures[0].attrib.pop("implicit", None)
    number = 0 if measures and measures[0].get("implicit") == "yes" else 1
    for measure in measures:
        measure.set("number", str(number))
        number += 1


def _drop_restatements(part: ET.Element) -> int:
    """Take out the clef, key and divisions each page restates.

    Each page is its own document and correctly begins by declaring them.
    Joined, they are a clef change to the same clef at the top of every page —
    which a notation program draws.  Only a restatement of exactly what is
    already in force is removed, so a real change comes through; and unlike
    `score_xml.smooth_seams` the page and system breaks are *kept*, because
    here the layout of the scan is worth having: it is what lets the output be
    put beside the page it came from.
    """
    state: dict[str, str] = {}
    dropped = 0
    for index, measure in enumerate(part.findall("measure")):
        for attributes in measure.findall("attributes"):
            for child in list(attributes):
                if child.tag not in {"clef", "key", "time", "divisions", "staves"}:
                    continue
                signature = " ".join(ET.tostring(child, encoding="unicode").split())
                key = child.tag + (child.get("number") or "")
                if index > 0 and state.get(key) == signature:
                    attributes.remove(child)
                    dropped += 1
                else:
                    state[key] = signature
            if len(attributes) == 0:
                measure.remove(attributes)
    return dropped


# ------------------------------------------------------------------- doubts


def _page_of(spans: list[PageRead], index: int) -> int | None:
    for span in spans:
        if span.first_measure <= index < span.first_measure + span.measures:
            return span.page
    return None


def arithmetic_doubts(tree: ET.ElementTree, spans: list[PageRead]) -> list[Doubt]:
    """Every bar that does not add up, with what a repair would do about it.

    The repair is run on a copy and only *described*.  That is the difference
    between this and `retype`: there the file is made to add up because an
    engraver needs it to; here the file says what was read.
    """
    out: list[Doubt] = []
    for view in part_views(tree):
        part = view.getroot().find("part")
        part_id = part.get("id", "")
        checks = score_xml.check(view)
        measures = part.findall("measure")
        trial = copy.deepcopy(view)
        proposed: dict[int, list[str]] = {}
        try:
            for repair in score_xml.fill_incomplete(trial):
                if repair.measure is not None:
                    proposed.setdefault(repair.measure, []).append(
                        repair.text.split(": ", 1)[-1])
        except Exception:  # a suggestion is not worth a crash
            proposed = {}
        last = len(checks) - 1
        for index, check in enumerate(checks):
            measure = measures[index]
            number = measure.get("number", "")
            where = dict(page=_page_of(spans, index), part=part_id, measure=index,
                         number=number)
            if check.beats != check.expected:
                # A pickup, and the short last bar that completes it, are how
                # music is written and not a fault.
                short = check.beats < check.expected
                if short and measure.get("implicit") == "yes" and index in (0, last):
                    continue
                out.append(Doubt(
                    BAR_LENGTH,
                    f"adds up to {check.beats} of a whole note where the metre "
                    f"asks for {check.expected}",
                    suggestions=proposed.get(check.number, []), **where))
            if check.rest_and_notes:
                out.append(Doubt(
                    REST_AND_NOTES,
                    "a whole-bar rest and written notes in the same voice: the "
                    "original may print this bar empty", **where))
            elif check.voice_rests_alone:
                out.append(Doubt(
                    VOICE_RESTS,
                    "one voice rests right through while another plays: check "
                    "the original is not simply empty here", **where))
    return out


def signature_doubts(tree: ET.ElementTree, spans: list[PageRead]) -> list[Doubt]:
    """A key or clef that changes at the start of a system and changes back.

    A key signature is printed at the head of *every* system, so the engine
    reads it a dozen times a page and each reading is independent.  A real
    change of key persists; a misread one lasts exactly one system, because
    the next system prints the right one again.  That is checkable, and a
    wrong key signature is the most expensive single error there is — every
    note on the line it touches is a semitone out and every bar still adds up.

    Named, not corrected: a piece may really visit a key for one line.
    """
    out: list[Doubt] = []
    for part in tree.getroot().findall("part"):
        part_id = part.get("id", "")
        measures = part.findall("measure")
        starts = [0] + [
            i for i, m in enumerate(measures) if i > 0 and m.find("print") is not None
            and (m.find("print").get("new-system") == "yes"
                 or m.find("print").get("new-page") == "yes")
        ]
        starts = sorted(set(starts))
        for tag, label in (("key", "key signature"), ("clef", "clef")):
            # value in force at the head of each system, per staff number
            history: dict[str, list[tuple[int, str]]] = {}
            state: dict[str, str] = _unstated_key(measures) if tag == "key" else {}
            changed_at: dict[str, set[int]] = {}
            for index, measure in enumerate(measures):
                for attributes in measure.findall("attributes"):
                    for node in attributes.findall(tag):
                        which = node.get("number") or "1"
                        value = "".join(node.itertext()).split()
                        text = " ".join(value)
                        if state.get(which) != text:
                            state[which] = text
                            changed_at.setdefault(which, set()).add(index)
                if index in starts:
                    for which, text in state.items():
                        history.setdefault(which, []).append((index, text))
            for which, seen in history.items():
                for (a, before), (b, here), (c, after) in zip(seen, seen[1:], seen[2:]):
                    if here != before and before == after and b in changed_at.get(which, ()) \
                            and c in changed_at.get(which, ()):
                        out.append(Doubt(
                            SIGNATURE,
                            f"the {label} changes for this one system and changes "
                            f"back at the next ({before!r} -> {here!r} -> {after!r}); "
                            f"if the original does not print a change, every note on "
                            f"this line was read against the wrong {label}",
                            page=_page_of(spans, b), part=part_id,
                            staff=int(which) if which.isdigit() else None,
                            measure=b, number=measures[b].get("number", ""),
                            suggestions=[f"read this system's {label} as {before!r}"]))
    return out


def text_doubts(tree: ET.ElementTree, spans: list[PageRead]) -> list[Doubt]:
    """The words in the file, which nothing else here checks.

    Text is read by a different recogniser from the notes and has no
    arithmetic to hold it to: the first real part came back with its composer
    as "Mikhail Gum", "5] (tr)" set over a bar, and the publisher's imprint
    from the foot of the page sung as three syllables of lyric.  `retype`
    deletes the last kind; here nothing the engine read is deleted, so it is
    said instead.

    Three levels, because only two of them can point at a bar: words set
    under the notes as lyrics (in an instrumental part they are page
    furniture — every case seen so far); words beside the staff that are not
    plain words; and, once, everything else that was read as text — title,
    names, part names — listed so that a person reads it through.
    """
    out: list[Doubt] = []
    root = tree.getroot()
    for part in root.findall("part"):
        part_id = part.get("id", "")
        for index, measure in enumerate(part.findall("measure")):
            where = dict(page=_page_of(spans, index), part=part_id, measure=index,
                         number=measure.get("number", ""))
            sung = [(lyric.findtext("text") or "").strip() for lyric in measure.iter("lyric")]
            sung = [word for word in sung if word]
            if sung:
                out.append(Doubt(
                    TEXT, f"read as lyrics under this bar: {' '.join(sung)!r}; if "
                    f"nothing is sung here it is something printed near the staff "
                    f"— a copyright line, a footer", suggestions=["remove the lyric"],
                    **where))
            for words in measure.iter("words"):
                said = " ".join((words.text or "").split())
                if said and not _plain_words(said):
                    out.append(Doubt(
                        TEXT, f"text beside the staff read as {said!r}, which does "
                        f"not look like words", **where))
    listed: list[str] = []
    for tag, label in (("work-title", "title"), ("movement-title", "title"),
                       ("creator", "name"), ("part-name", "part")):
        for node in root.iter(tag):
            said = " ".join((node.text or "").split())
            if said and f"{label}: {said}" not in listed:
                listed.append(f"{label}: {said}")
    if listed:
        out.append(Doubt(
            TEXT, "titles and names as they were read, none of them checked — "
            + "; ".join(listed), resolved="listed for reading through"))
    return out


def _plain_words(text: str) -> bool:
    """Letters, spaces and the punctuation a tempo or an instruction uses."""
    letters = sum(1 for c in text if c.isalpha())
    odd = sum(1 for c in text if not (c.isalpha() or c in " .,'-!&"))
    return letters >= 2 and odd == 0


def _unstated_key(measures: list[ET.Element]) -> dict[str, str]:
    """No key signature at the start is a key signature of nothing.

    A timpani part prints none, so the engine states none — and then reads a
    flat off the second system.  With no starting value that was not seen as
    a change at all, let alone one that changed back a line later.
    """
    if measures and not any(a.find("key") is not None
                            for a in measures[0].findall("attributes")):
        return {"1": "0"}
    return {}


def late_key_doubts(tree: ET.ElementTree, spans: list[PageRead]) -> list[Doubt]:
    """A key that is first seen at the head of a system, and stays.

    A change of key is printed where it happens — usually after a double bar
    in the middle of a line — and then again at the head of every system
    after.  The engine misses the first far more easily than the second: it is
    a few accidentals between two barlines, where the head of a system is
    where it expects a signature.  Measured on the benchmark's `changes` case:
    the change of metre printed at bar 17 was read, the change from two sharps
    to two flats printed beside it was not, and the new key arrived at bar 19
    with the next system.  Two bars, nine notes a semitone out, every bar
    adding up.

    So a key that changes exactly at a system's first bar, with nothing read
    in the system before, puts the bars before it in doubt — from the last
    change of metre or double bar read in that system if there is one, since
    a key seldom changes anywhere else, and from the system's start if not.
    Where the page really changes key at the line break the doubt is wrong
    and costs a look; nothing is altered either way.
    """
    out: list[Doubt] = []
    for part in tree.getroot().findall("part"):
        part_id = part.get("id", "")
        measures = part.findall("measure")
        starts = sorted({0} | {
            i for i, m in enumerate(measures)
            if i > 0 and m.find("print") is not None
            and (m.find("print").get("new-system") == "yes"
                 or m.find("print").get("new-page") == "yes")})
        state: dict[str, str] = _unstated_key(measures)
        changes: dict[str, list[tuple[int, str, str]]] = {}
        for index, measure in enumerate(measures):
            for attributes in measure.findall("attributes"):
                for node in attributes.findall("key"):
                    which = node.get("number") or "1"
                    text = " ".join("".join(node.itertext()).split())
                    if which in state and state[which] != text:
                        changes.setdefault(which, []).append((index, state[which], text))
                    state[which] = text
        for which, seen in changes.items():
            for at, before, after in seen:
                if at not in starts or at == 0:
                    continue
                place = starts.index(at)
                following = starts[place + 1] if place + 1 < len(starts) else len(measures)
                # A key that changes back at the next system is the flicker
                # `signature_doubts` already names, with the opposite advice.
                if any(a == following and new == before for a, _, new in seen):
                    continue
                if any(b == starts[place - 1] and old == after and new == before
                       for b, old, new in seen):
                    continue
                first = starts[place - 1]
                begin = first
                for i in range(first, at):
                    m = measures[i]
                    metre = i > first and any(a.find("time") is not None
                                              for a in m.findall("attributes"))
                    double = i > first and any(
                        (b.findtext("bar-style") or "") in ("light-light", "light-heavy")
                        and b.get("location") == "right"
                        for b in measures[i - 1].findall("barline"))
                    if metre or double:
                        begin = i
                # With a change of metre or a double bar to point at, the bars
                # after it are each in doubt.  With nothing to point at the
                # whole line is, and it is said once: eighteen doubts for one
                # question is how the first real part came back.
                anchored = begin > first
                for i in range(begin, at if anchored else begin + 1):
                    reach = "this bar was" if anchored else (
                        f"the bars from there to bar "
                        f"{measures[at - 1].get('number', '')} were")
                    out.append(Doubt(
                        KEY_LATE,
                        f"the key signature changes ({before!r} -> {after!r}) at the "
                        f"head of the next system, bar {measures[at].get('number', '')}, "
                        f"and no change was read on this line; if the original prints "
                        f"the change earlier, {reach} read in the old key",
                        page=_page_of(spans, i), part=part_id,
                        staff=int(which) if which.isdigit() else None,
                        measure=i, number=measures[i].get("number", ""),
                        suggestions=[f"read this bar in the key {after!r}"]))
    return out


# Bar lengths, in whole notes, that are a metre somebody writes music in.  A
# length that is not here — a part whose bars mostly last five sixteenths — is
# not evidence about the time signature, it is evidence that the reading of
# the notes has gone wrong wholesale, and it is reported as that.
METRES = {
    Fraction(1, 2): (2, 4), Fraction(3, 4): (3, 4), Fraction(1): (4, 4),
    Fraction(3, 8): (3, 8), Fraction(5, 4): (5, 4), Fraction(3, 2): (3, 2),
    Fraction(9, 8): (9, 8), Fraction(5, 8): (5, 8), Fraction(7, 8): (7, 8),
}


def metre_doubts(tree: ET.ElementTree, spans: list[PageRead], apply: bool = True,
                 least: int = 8, declared_under: float = 0.3,
                 modal_over: float = 0.5) -> list[Doubt]:
    """A time signature that almost none of its bars agree with.

    One misread symbol at the head of a piece makes *every* bar "not add up",
    and a list of two hundred bars to check is no list at all.  Measured on a
    photograph in the fleet: 92 bars, measured against 4/4, 8 of them that
    long and 38 exactly half that — the page is in 2/4 and the engine had read
    no time signature at all, so the 4/4 was only ever the default.

    So the bars are asked.  Over a stretch between one time signature and the
    next, pooled across every part (a bar is a column, and all its staves
    share the metre): if fewer than `declared_under` of the bars that hold
    notes last what the signature says, and more than `modal_over` last one
    other length, and that length is a metre (`METRES`), the signature is the
    thing that is wrong.  It is corrected — with `apply` — and reported, and
    every later check then measures against the corrected metre, which is what
    turns the list of bars to check back into a list.

    Where the common length is *not* a metre nothing is changed and the
    stretch is named once: that is not a wrong signature, it is a reading that
    has failed throughout.
    """
    out: list[Doubt] = []
    parts = tree.getroot().findall("part")
    if not parts:
        return out
    starts = {0}
    for part in parts:
        for index, measure in enumerate(part.findall("measure")):
            if measure.find("attributes/time") is not None:
                starts.add(index)
    longest = max(len(p.findall("measure")) for p in parts)
    edges = sorted(starts) + [longest]
    for a, b in zip(edges, edges[1:]):
        lengths: list[Fraction] = []
        declared: Fraction | None = None
        stated = False
        for view in part_views(tree):
            checks = score_xml.check(view)
            measures = view.getroot().find("part").findall("measure")
            for index in range(a, min(b, len(checks))):
                if index == a:
                    declared = checks[index].expected
                    stated = stated or measures[index].find("attributes/time") is not None \
                        or a > 0
                sounding = [n for n in measures[index].findall("note")
                            if n.find("rest") is None]
                if sounding:
                    lengths.append(checks[index].beats)
        if declared is None or len(lengths) < least:
            continue
        agree = sum(1 for length in lengths if length == declared) / len(lengths)
        value, count = max(((v, lengths.count(v)) for v in set(lengths)),
                           key=lambda item: item[1])
        if agree >= declared_under or value == declared or count / len(lengths) <= modal_over:
            continue
        seen = (f"{count} of the {len(lengths)} bars with notes in them last {value} "
                f"of a whole note and {round(agree * len(lengths))} last the {declared} "
                f"that " + ("the time signature read here" if stated else
                            "4/4 would — no time signature was read, so 4/4 was assumed")
                + (" asks for" if stated else ""))
        where = dict(page=_page_of(spans, a), measure=a,
                     number=parts[0].findall("measure")[a].get("number", ""))
        metre = METRES.get(value)
        if metre is None:
            out.append(Doubt(
                METRE, f"{seen}; that is not a metre, so it is the notes that were "
                f"misread from here on, not the time signature", **where))
            continue
        doubt = Doubt(METRE, f"{seen}; the time signature is {metre[0]}/{metre[1]}"
                      + (" or another of the same length" if value == Fraction(3, 4) else ""),
                      suggestions=[f"time signature {metre[0]}/{metre[1]}"], **where)
        if apply:
            for part in parts:
                measures = part.findall("measure")
                if a < len(measures):
                    _set_time(measures[a], metre)
            doubt.resolved = f"the reading says {metre[0]}/{metre[1]} from this bar"
        out.append(doubt)
    return out


def _set_time(measure: ET.Element, metre: tuple[int, int]) -> None:
    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        at = 1 if measure.find("print") is not None else 0
        measure.insert(at, attributes)
    time = attributes.find("time")
    if time is None:
        time = ET.Element("time")
        # MusicXML wants divisions, key, time, then the rest, in that order.
        at = sum(1 for child in attributes if child.tag in {"divisions", "key"})
        attributes.insert(at, time)
    time.attrib.pop("symbol", None)
    for child in list(time):
        time.remove(child)
    ET.SubElement(time, "beats").text = str(metre[0])
    ET.SubElement(time, "beat-type").text = str(metre[1])


# ------------------------------------------------------------- two readings


def _describe(events: list[notes_mod.Event]) -> str:
    def one(e: notes_mod.Event) -> str:
        length = float(e.duration)
        return f"{e.pitch}@{float(e.onset):g}+{length:g}"
    return " ".join(one(e) for e in events) or "(empty)"


def disagreements(primary: ET.ElementTree, other: ET.ElementTree,
                  page: int, label: str) -> tuple[list[Doubt], int, int]:
    """Where a second reading of one page differs from the first.

    Returns the doubts, the bars compared and the bars agreed.  The measure
    index in each doubt is the index *on the page*; the caller shifts it once
    the pages are joined.

    Nothing is decided here.  Two readings disagreeing means one is wrong and
    does not say which, and a majority of two is not a majority.  What it buys
    is a pointer at the bar, and both versions written out so a person — or
    later, a third reading — can choose.
    """
    mine, theirs = notes_mod.staves(primary), \
        notes_mod.staves(other)
    out: list[Doubt] = []
    compared = agreed = 0
    if len(mine) != len(theirs):
        out.append(Doubt(
            PARTS_CHANGED,
            f"the reading at {label} found {len(theirs)} staves on this page "
            f"where the main reading found {len(mine)}", page=page))
    comparison = notes_mod.compare(mine, theirs)
    wrong = {(d.staff, d.truth_bar): d for d in comparison.differences
             if d.truth_bar is not None}
    for index, staff in enumerate(mine):
        if index >= len(theirs):
            break
        for bar_index, bar in enumerate(staff.bars):
            compared += 1
            difference = wrong.get((index, bar_index))
            if difference is None:
                agreed += 1
                continue
            there = None
            if difference.read_bar is not None and difference.read_bar < len(theirs[index].bars):
                there = theirs[index].bars[difference.read_bar]
            out.append(Doubt(
                READINGS_DISAGREE,
                f"read twice and the two differ: main reading has "
                f"{_describe(difference.missing)} where the reading at {label} has "
                f"{_describe(difference.extra)}"
                if there is not None else
                f"the reading at {label} has no bar here at all",
                page=page, part=staff.part, staff=staff.number, measure=bar.source,
                suggestions=([f"the reading at {label}: {_describe(there.notes)}"]
                             if there is not None else [])))
    # A bar the second reading has and the first lacks belongs to no bar of
    # the first; say so once for the page.
    extra = sum(1 for i, j in comparison.pairs if i is None and j is not None)
    if extra:
        out.append(Doubt(
            READINGS_DISAGREE,
            f"the reading at {label} found {extra} more bar(s) on this page than "
            f"the main reading did", page=page))
    return out, compared, agreed


def _bar_events(tree: ET.ElementTree) -> dict[tuple[str, int], tuple]:
    """(part id, measure index) -> the bar's notes on every staff of the part."""
    out: dict[tuple[str, int], list] = {}
    for staff in notes_mod.staves(tree):
        for bar in staff.bars:
            out.setdefault((staff.part, bar.source), []).append(
                tuple(sorted(e.key() for e in bar.notes)))
    return {key: tuple(value) for key, value in out.items()}


def _signature(measure: ET.Element) -> str:
    """The clefs, keys and metre a measure declares, as one comparable string."""
    found = []
    for attributes in measure.findall("attributes"):
        for child in attributes:
            if child.tag in {"clef", "key", "time", "staves"}:
                found.append(" ".join(ET.tostring(child, encoding="unicode").split()))
    return "|".join(found)


def combine(tree: ET.ElementTree, spans: list[PageRead],
            others: dict[str, tuple[ET.ElementTree, set[int]]],
            doubts: list[Doubt]) -> int:
    """Where the main reading of a bar cannot be right, take one that can.

    `others` is label -> (that reading joined exactly as `tree` was, the pages
    on which it is a reading of its own).  Bars are paired by position, which
    is why a page where the readings count different bars is left out of this
    altogether.

    This is the one place the file is changed on evidence rather than
    certainty, so the rule is kept narrow enough to defend:

    *   Only a reading of the bar that **adds up** gets a vote.  One that does
        not is certainly wrong, so its opinion of the notes is worth nothing.
    *   The bar is taken from whichever version has the most votes, and the
        main reading wins a tie.  So a main reading that does not add up gives
        way to one that does; and a main reading that does add up gives way
        only when more readings agree with each other against it than agree
        with it.  Two readings making the same mistake is possible, and rarer
        than one making it — measured, see NOTES.md, "Reading a page more than
        once".
    *   Two readings that both add up and differ are not a majority.  The
        main one stays and the bar stays a doubt.

    A bar is never swapped across a difference of clef, key or metre: those
    belong to the line, not the bar, and a bar read under another key would
    bring the wrong notes with it under the right names.

    Every swap is reported with `resolved` set; a swapped bar is still a bar
    two readings disagreed about and is still on the list to check.
    """
    swapped = 0
    main_events = _bar_events(tree)
    main_ok: dict[tuple[str, int], bool] = {}
    for view in part_views(tree):
        part_id = view.getroot().find("part").get("id", "")
        for index, check in enumerate(score_xml.check(view)):
            main_ok[(part_id, index)] = check.ok

    prepared = {}
    for label, (other, pages) in others.items():
        ok: dict[tuple[str, int], bool] = {}
        for view in part_views(other):
            part_id = view.getroot().find("part").get("id", "")
            for index, check in enumerate(score_xml.check(view)):
                ok[(part_id, index)] = check.ok
        measures = {part.get("id", ""): part.findall("measure")
                    for part in other.getroot().findall("part")}
        prepared[label] = (_bar_events(other), ok, measures, pages)

    for part in tree.getroot().findall("part"):
        part_id = part.get("id", "")
        mine = part.findall("measure")
        for span in spans:
            for index in range(span.first_measure,
                               min(len(mine), span.first_measure + span.measures)):
                key = (part_id, index)
                candidates = []
                for label, (events, ok, measures, pages) in prepared.items():
                    theirs = measures.get(part_id, [])
                    if span.page not in pages or index >= len(theirs):
                        continue
                    if not ok.get(key) or _signature(theirs[index]) != _signature(mine[index]):
                        continue
                    # `pages` may say which preparation this reading was on
                    # each page; the name a person sees should be that one.
                    name = pages[span.page] if isinstance(pages, dict) else label
                    candidates.append((name, events.get(key), theirs[index]))
                if not candidates:
                    continue
                here = main_events.get(key)
                # One vote per reading that adds up, the main one first so
                # that it wins a tie: it is the main reading because it is the
                # one measured to be right most often.
                voters = ([("main", here, None)] if main_ok.get(key, True) else []) \
                    + candidates
                counts = [sum(1 for v in voters if v[1] == voter[1]) for voter in voters]
                best = counts.index(max(counts))
                if voters[best][0] == "main" or voters[best][1] == here:
                    continue
                chosen = voters[best]
                if not main_ok.get(key, True):
                    why = (f"the main reading of this bar does not add up and the "
                           f"reading at {chosen[0]} does")
                else:
                    why = (f"{counts[best]} other readings agree with each other "
                           f"and not with the main one")
                label, _events, theirs = chosen
                fresh = copy.deepcopy(theirs)
                for old in fresh.findall("print"):
                    fresh.remove(old)
                for at, old in enumerate(mine[index].findall("print")):
                    fresh.insert(at, old)
                # A rehearsal letter was read off the page, not by the engine,
                # and belongs to the bar whichever reading supplies its notes.
                if fresh.find("direction/direction-type/rehearsal") is None:
                    for old in mine[index].findall("direction"):
                        if old.find("direction-type/rehearsal") is not None:
                            fresh.insert(len(fresh.findall("print")), old)
                for name in ("number", "implicit"):
                    if mine[index].get(name) is not None:
                        fresh.set(name, mine[index].get(name))
                    elif name in fresh.attrib:
                        del fresh.attrib[name]
                position = list(part).index(mine[index])
                part.remove(mine[index])
                part.insert(position, fresh)
                mine[index] = fresh
                swapped += 1
                doubts.append(Doubt(
                    READINGS_DISAGREE, f"{why}; the {label} reading is kept",
                    page=span.page, part=part_id, measure=index,
                    resolved=f"used the reading at {label}"))
    return swapped


# --------------------------------------------------------------------- main


def _rasterise(source, indices: list[int], folder: Path, dpi: float,
               want_space: float = 0.0, most_pixels: int | None = None
               ) -> list[tuple[int, Path]]:
    """Each page as an image for the engine.

    With `want_space`, a page whose staff lines come out closer together than
    that is **rendered again at a higher resolution** rather than left for a
    rendering to enlarge.  For a PDF that holds vector music the difference is
    the whole point: enlarging a 300 dpi raster of a small-print score gives
    the engine soft edges, and it read *worse* than the small original — four
    parts on 13 px staves went from 0.894 to 0.819 of notes right when
    "enlarged".  Rendered at the size wanted, the same page is sharp.  A scan
    inside a PDF gains nothing from this and loses nothing; a folder of images
    has no other resolution to offer and is returned as it is.
    """
    import numpy as np
    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    out: list[tuple[int, Path]] = []
    for index in indices:
        path = folder / f"page{index + 1:03d}.png"
        if not path.exists():
            Image.fromarray(source.load(index, dpi).array).save(path, dpi=(dpi, dpi))
        if want_space:
            with Image.open(path) as im:
                page = np.asarray(im.convert("L"))
            space = render.staff_space(page)
            if space and space < want_space * 0.95:
                finer = dpi * want_space / space
                if most_pixels:
                    finer = min(finer, dpi * (0.97 * most_pixels / page.size) ** 0.5)
                finer = float(int(finer))
                sharper = folder / f"page{index + 1:03d}-d{int(finer)}.png"
                if finer > dpi * 1.05:
                    if not sharper.exists():
                        again = source.load(index, finer).array
                        if again.shape != page.shape:   # the source could do it
                            Image.fromarray(again).save(sharper, dpi=(finer, finer))
                    if sharper.exists():
                        path = sharper
        out.append((index, path))
    return out


def _under(im, most_pixels: int):
    """The picture made small enough to hold no more than `most_pixels`."""
    from PIL import Image

    factor = (0.97 * most_pixels / (im.width * im.height)) ** 0.5
    return im.resize((int(im.width * factor), int(im.height * factor)), Image.LANCZOS)


def _rendered(image: Path, name: str, folder: Path, most_pixels: int | None = None,
              widths: list[int] | None = None, kept: Path | None = None) -> Path:
    """The same page prepared another way (`sheeets.render`), for another opinion.

    `most_pixels` is the largest image the engine will accept.  Audiveris
    refuses anything over twenty million pixels — not with an error but with a
    warning in a log and no output — and an A4 page at 300 dpi enlarged by 1.75
    is twenty-six million, so an enlargement that reads best on one page reads
    *nothing* on a bigger one.  The page is brought back under the limit here,
    where every rendering passes, rather than in each of them.

    A page with staves drawn in (`oneline`) is drawn anew each time: which
    lines get a staff is a reading, and a better one must not go on being
    given the picture, and the engine's reading of it (in `kept`), of an older
    one.  (2027-01-01: of nine one-line staves seven were drawn in by the code
    before; the code after found all nine and read the old seven, 67 bars for
    79.)
    """
    import numpy as np
    from PIL import Image

    path = image if name == "plain" else folder / f"{image.stem}-{name}.png"
    fitted = folder / f"{path.stem}-capped.png"
    drawn_in = "oneline" in name.split("-")
    if most_pixels and not drawn_in and fitted.exists():
        path = fitted
    elif drawn_in or not path.exists():
        with Image.open(image) as im:
            page = np.asarray(im.convert("L"))
        made = render.get(name)(page)
        if path.exists():
            with Image.open(path) as im:
                same = np.array_equal(np.asarray(im.convert("L")), made)
            for old in [] if same else [*folder.glob(f"{path.stem}*"),
                                        *(kept.glob(f"{path.stem}*") if kept else ())]:
                if old.is_file():
                    old.unlink()
        if most_pixels and made.size > most_pixels and not drawn_in:
            # Brought under the limit before it is written: a page of small
            # print enlarged came to 242 million pixels, which the picture
            # library refuses to open again, and the whole second engine was
            # lost to that one page (2027-01-01).
            _under(Image.fromarray(made), most_pixels).save(fitted)
            path = fitted
        elif not path.exists():
            Image.fromarray(made).save(path)
    if most_pixels and path != fitted:
        with Image.open(path) as im:
            if im.width * im.height > most_pixels:
                if not fitted.exists():
                    _under(im.convert("L"), most_pixels).save(fitted)
                path = fitted
    # Two readings at the same size are one reading paid for twice.  It
    # happens when the limit above flattens two enlargements onto each other,
    # and when a page already is the size a rendering asks for; the later
    # reading is then taken smaller instead, which is still another opinion.
    if widths is not None:
        with Image.open(path) as im:
            width, height = im.width, im.height
        step = 0
        while any(abs(width - other) <= 0.04 * other for other in widths) and step < 4:
            step += 1
            width, height = int(width * 0.85), int(height * 0.85)
        if step:
            smaller = folder / f"{path.stem}-s{step}.png"
            if not smaller.exists():
                with Image.open(path) as im:
                    im.convert("L").resize((width, height), Image.LANCZOS).save(smaller)
            path = smaller
        widths.append(width)
    return path


# How a page is prepared for each reading, in order; the first is the main
# reading and the one the file holds unless `combine` has a reason to prefer
# another.  See NOTES.md, "Reading a page more than once", for why these, in
# this order, and what each was measured to do.
#
# The last two are only read when five are asked for (`--readings 5`).  They
# are for a page the first three leave in doubt — measured on the small-print
# case from a damaged image, the only one far below the rest: 0.863 to 0.887
# of notes on the "scan" and 0.887 to 0.896 on the "photocopy", for two thirds
# more time.
READINGS = ("levels-fit25", "levels-fit30", "levels-fit20",
            "levels-fit35", "levels-fit16")


def transcribe(
    source: str | Path,
    out: str | Path = "score.musicxml",
    pages: str | Sequence[int] | None = None,
    dpi: float = 300.0,
    engine: Recognizer | str | None = None,
    readings: int | Sequence[str] = 1,
    resolve: bool = True,
    page_numbers: bool = True,
    workdir: str | Path | None = None,
    reuse: bool = False,
    jobs: int = 1,
    preview: bool = True,
    title: str = "",
    progress: Progress | None = None,
    front: bool = True,
    name: str = "",
    opens: bool | None = None,
) -> TranscribeResult:
    """Read every page of `source` and write the music as one MusicXML file.

    `dpi` is the resolution a PDF is rendered at; an image is read at its own
    size.  `readings` is how many times each page is read — a count, taking
    the first so many of `READINGS`, or the names of the renderings to use —
    and with more than one the run reports where they differ.  It multiplies
    the time and is the only check here that can see a wrong note.  With
    `resolve`, a bar the main
    reading cannot have right is taken from a reading that can (`combine`);
    without it the file is the main reading and nothing else.

    `opens`: whether the first of `pages` is the first page of its music, so
    that the line with no number over it is bar 1.  Left out, it is where the
    file's first page is read.
    """
    from .sources import open_source, parse_pages

    recognizer = engine if isinstance(engine, Recognizer) else get_recognizer(engine)
    if recognizer is None:
        raise RuntimeError(
            "no optical music recognition engine is available.  Install one and "
            "point Sheeets at it: SHEEETS_AUDIVERIS, SHEEETS_OEMER, or a command "
            "template in SHEEETS_OMR_COMMAND (see `sheeets engines`).")
    out = Path(out)
    if out.suffix.lower() not in {".musicxml", ".xml"}:
        out = out.with_suffix(".musicxml")
    holder = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="sheeets-transcribe-"))
    holder.mkdir(parents=True, exist_ok=True)
    say = progress or (lambda _line: None)

    src = open_source(source) if isinstance(source, (str, Path)) else source
    if isinstance(pages, str) or pages is None:
        indices = parse_pages(pages, src.page_count())
    else:
        indices = list(pages)
    if not indices:
        raise RuntimeError("no pages to read")
    wanted = list(READINGS[:max(1, readings)]) if isinstance(readings, int) \
        else list(dict.fromkeys(readings))
    if not wanted:
        raise ValueError("at least one reading is needed")
    for name in wanted:
        render.get(name)  # an unknown name fails here, before an hour of reading

    most_pixels = getattr(recognizer, "max_pixels", None)
    # The largest staff size any reading asks for decides how finely a PDF is
    # rendered in the first place; see `_rasterise`.
    sizes = [float(piece[3:]) for name in wanted for piece in name.split("-")
             if piece.startswith("fit") and piece[3:].replace(".", "", 1).isdigit()]
    images = _rasterise(src, indices, holder / "pages", dpi,
                        want_space=max(sizes, default=0.0), most_pixels=most_pixels)
    xml_folder = holder / getattr(recognizer, "cache_folder", "xml")
    labels: list[str] = []
    jobs_list: list[tuple[int, Path, str]] = []
    widths: dict[int, list[int]] = {index: [] for index, _path in images}
    for n, name in enumerate(wanted):
        label = name
        labels.append(label)
        for index, path in images:
            jobs_list.append((index, _rendered(
                path, name, holder / "pages", most_pixels, widths[index], xml_folder), label))
    readings = len(wanted)
    say(f"reading {len(images)} page(s) with {recognizer.name}"
        + (f", {readings} ways each ({', '.join(wanted)})" if readings > 1 else ""))

    def read_one(job: tuple[int, Path, str]) -> Path:
        _index, image, _label = job
        cached = cached_page(recognizer, image, xml_folder) if reuse else None
        if cached is not None:
            return cached
        return recognizer.recognize_page(image, xml_folder)

    doubts: list[Doubt] = []
    warnings: list[str] = []
    produced: dict[tuple[int, str], Path] = {}

    def keep(job, path=None, error=None):
        index, image, label = job
        if error is not None:
            line = f"page {index + 1} ({label} reading): {_brief(error)}"
            warnings.append(line)
            say(f"  FAILED {line}")
            return
        produced[(index, label)] = path
        say(f"  page {index + 1} read ({label})")
        remarks = getattr(recognizer, "remarks", None)
        for remark in remarks(image, xml_folder) if remarks else []:
            warnings.append(f"page {index + 1} ({label} reading): {remark}")

    if jobs > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(read_one, job): job for job in jobs_list}
            for future in as_completed(futures):
                try:
                    keep(futures[future], path=future.result())
                except Exception as exc:
                    keep(futures[future], error=exc)
    else:
        for job in jobs_list:
            try:
                keep(job, path=read_one(job))
            except Exception as exc:
                keep(job, error=exc)

    stems = {(index, label): image.stem for index, image, label in jobs_list}
    trees: dict[tuple[int, str], ET.ElementTree] = {}

    def parse(where: tuple[int, str], path: Path) -> None:
        try:
            trees[where] = score_xml.read(path)
        except ET.ParseError as exc:
            warnings.append(f"page {where[0] + 1} ({where[1]} reading): unreadable MusicXML: {exc}")

    for where, path in produced.items():
        parse(where, path)

    # A page of nothing but percussion staves is read again for drum notation.
    # Only such a page: the setting invents x-noteheads on pitched music.
    drums = getattr(recognizer, "drum_reader", None)
    if drums is not None:
        reader = drums()
        drum_folder = holder / getattr(reader, "cache_folder", "xml-drums")
        for index in indices:
            first = next((trees[(index, label)] for label in labels if (index, label) in trees), None)
            if first is None or not only_percussion(first):
                continue
            for job in (job for job in jobs_list if job[0] == index):
                where, image = (job[0], job[2]), job[1]
                try:
                    cached = cached_page(reader, image, drum_folder) if reuse else None
                    path = cached or reader.recognize_page(image, drum_folder)
                except Exception as exc:
                    warnings.append(f"page {index + 1} ({job[2]} reading, for drum notation): "
                                    f"{_brief(exc)}; the ordinary reading stands")
                    continue
                parse(where, path)
            doubts.append(Doubt(
                DRUMS, "every staff on this page has a percussion clef; read for drum notation, "
                "where the engine finds x-noteheads and can also invent them",
                page=index + 1, resolved="read for drum notation"))

    one_instrument = {where: join_one_instrument(tree) for where, tree in trees.items()}
    # One `divisions` for everything, so that a bar can be moved from one
    # reading into another without its notes changing length.
    divisions = movements._common_divisions([t.getroot() for t in trees.values()])
    if one_player(trees, lambda: _names_over(src, indices[0]), divisions):
        doubts.append(Doubt(
            ONE_INSTRUMENT, "two staves under one instrument's name, treble over bass; they were "
            "read as two parts and are one player's", page=indices[0] + 1,
            resolved="written as one part on two staves"))

    # Which reading is the main one is decided page by page: the first of the
    # wanted renderings that the engine returned anything for.  It has to be,
    # because an engine can simply crash on one preparation of one page — on a
    # photograph in the fleet Audiveris died of a NullPointerException in its
    # stem step at 25 px a staff space and read the same page at 20 and at 30 —
    # and a run that had three readings of a page in hand reported that the
    # page could not be read.
    ranked: dict[int, list[tuple[str, ET.ElementTree]]] = {
        index: [(label, trees[(index, label)]) for label in labels
                if (index, label) in trees]
        for index in indices
    }
    for index in indices:
        if not ranked[index]:
            continue
        joined = one_instrument[(index, ranked[index][0][0])]
        if joined.done:
            doubts.append(Doubt(
                ONE_INSTRUMENT, f"every system holds one staff; {joined.done} are one part",
                page=index + 1, resolved="joined into one part"))
        elif joined.refused:
            doubts.append(Doubt(
                ONE_INSTRUMENT,
                f"every system holds one staff but its labels differ: {joined.refused}",
                page=index + 1,
                suggestions=["join these into one part if they are one player"]))
    # What the page prints about its own bars, where it is a part and prints
    # anything.  Every reading of a page is made to agree with it, the same
    # way, before the readings are compared — so that a multi-bar rest whose
    # count one reading got and another did not is not a disagreement about
    # the music.
    cut_doubts: dict[int, list[Doubt]] = {}    # bars a rest was cut out of, by page
    printed: list = []                         # what each system prints, before any of it is refused
    if page_numbers and resolve:
        # Where the pages were read with a staff drawn round their one-line
        # stretches, the staves are counted on the page as drawn: the staff
        # finder knows five lines only, and a page whose systems it cannot
        # all find has its printed bar numbers thrown away.
        counted = (_StretchesDrawn(src) if any("oneline" in label.split("-") for label in labels)
                   else src)
        opens = min(indices) == 0 if opens is None else opens
        evidence = _page_evidence(counted, indices, dpi, trees, say, holder, opens, printed)
        if evidence is None and any(len(tree.getroot().findall("part")) > 1
                                    for tree in trees.values()):
            doubts.extend(_score_numbers(counted, indices, dpi, ranked, say, opens, printed))
        if evidence is not None:
            facts, wanted, refused, detected = evidence
            for line in refused:
                doubts.append(Doubt(BAR_COUNT, line, resolved="the number is not used"))
            letters = _rehearsal_letters(detected, say, doubts)
            for index in indices:
                for rank, (_label, tree) in enumerate(ranked[index]):
                    shaky: set[int] = set()
                    used: list = []
                    cut: list = []
                    try:
                        # pad=False: a rest's count corrected from the
                        # page is a reading; bars nobody read are not, and
                        # under "as is" they are a suggestion, not a change.
                        lines = reconcile_mod.reconcile(tree, facts, wanted, index,
                                                        shaky, used, pad=False, cut=cut)
                    except Exception as exc:
                        lines = []
                        shaky.add(-1)
                        warnings.append(f"page {index + 1}: the printed bar numbers "
                                        f"could not be applied: {_brief(exc)}")
                    if rank == 0:
                        cut_doubts[index] = _cut_doubts(tree, cut, index)
                        _place_letters(tree, letters.get(index), shaky, used,
                                       index, doubts, say)
                        for line in lines:
                            missing = "nothing was put in" in line
                            doubts.append(Doubt(
                                BAR_COUNT, line, page=index + 1,
                                suggestions=["find the missing bar(s) of this system "
                                             "on the original and enter them"] if missing else [],
                                resolved="" if missing else "see the detail"))
                            say(line)

    # A part a later page is the first to print: the second engine's file is
    # held against the first's part by part, and keeps the parts it opened with.
    widen = bool(getattr(recognizer, "writes_every_staff", False))
    main_pages: list[tuple[int, ET.ElementTree]] = []
    page_doubts: dict[int, list[Doubt]] = {index: list(found)
                                           for index, found in cut_doubts.items() if found}
    compared = agreed = 0
    for index in indices:
        if not ranked[index]:
            doubts.append(Doubt(PAGE_FAILED, "the engine could not read this page; "
                                "its music is missing from the output", page=index + 1))
            continue
        main_label, tree = ranked[index][0]
        if main_label != labels[0]:
            line = (f"page {index + 1}: the reading prepared as {labels[0]} failed; "
                    f"{main_label} is the main reading of this page")
            warnings.append(line)
            say(line)
        for line in movements.describe(xml_folder, stems[(index, main_label)]):
            warnings.append(f"page {index + 1}: {line}")
            say(f"page {index + 1}: {line}")
        for label, other in ranked[index][1:]:
            try:
                found, a, b = disagreements(tree, other, index + 1, label)
            except Exception as exc:
                warnings.append(f"page {index + 1}: could not compare readings: {_brief(exc)}")
                continue
            page_doubts.setdefault(index, []).extend(found)
            compared += a
            agreed += b
        main_pages.append((index + 1, tree))
    if not main_pages:
        raise RuntimeError(f"{recognizer.name} could not read any page")

    # The other readings, joined the same way so that bar N of one is bar N of
    # all.  They are lined up by rank — each page's second reading, each
    # page's third — and a page with no reading at that rank, or one that
    # counted its bars differently, is filled with the main reading's page: it
    # keeps the bars lined up and is recorded as not being a reading of its own.
    others: dict[str, tuple[ET.ElementTree, dict[int, str]]] = {}
    for rank in range(1, len(labels)):
        own: dict[int, str] = {}
        aligned: list[tuple[int, ET.ElementTree]] = []
        for page, main_tree in main_pages:
            mine = ranked[page - 1]
            label, other = mine[rank] if rank < len(mine) else ("", None)
            if other is not None and _shape(other.getroot()) == _shape(main_tree.getroot()) \
                    and _counts(other) == _counts(main_tree):
                own[page] = label
                aligned.append((page, other))
            else:
                aligned.append((page, copy.deepcopy(main_tree)))
        if own:
            try:
                others[f"reading {rank + 1}"] = (join_pages(aligned, [], divisions, widen)[0], own)
            except Exception as exc:
                warnings.append(f"could not line up reading {rank + 1}: {_brief(exc)}")
    tree, spans = join_pages(main_pages, doubts, divisions, widen)
    for span in spans:
        span.readings = readings
        for doubt in page_doubts.get(span.page - 1, []):
            if doubt.measure is not None:
                doubt.measure += span.first_measure
            doubts.append(doubt)

    # Repairs that are not music.
    for view in part_views(tree):
        part_id = view.getroot().find("part").get("id", "")
        for line in score_xml.sanitize(view):
            doubts.append(Doubt(REPAIRED, line, part=part_id, resolved="repaired in the reading"))
    for _label, (other, _own) in others.items():
        for view in part_views(other):
            score_xml.sanitize(view)

    # The metre before anything that adds a bar up: `combine` lets only the
    # readings that add up vote, and against a misread time signature none do.
    for doubt in metre_doubts(tree, spans, apply=resolve):
        doubts.append(doubt)
        say(f"bar {doubt.number}: {doubt.detail}")
    for _label, (other, _own) in others.items():
        metre_doubts(other, spans, apply=resolve)

    if resolve and others:
        swapped = combine(tree, spans, others, doubts)
        if swapped:
            say(f"{swapped} bar(s) taken from another reading because the main "
                f"one could not be right")

    doubts.extend(arithmetic_doubts(tree, spans))
    doubts.extend(signature_doubts(tree, spans))
    doubts.extend(late_key_doubts(tree, spans))
    doubts.extend(text_doubts(tree, spans))
    number_doubts(tree, doubts)

    if title:
        score_xml.set_titles(tree, title=title, part_abbreviation=None)
    front_block = None
    if front:   # the title, the names, the movements: read off the page, not the engine
        doubts, front_block = front_matter_of(tree, spans, src, indices, dpi, title,
                                              doubts, warnings, say, name)
    staves_declared(tree, doubts)
    musicxml = score_xml.write(tree, out)
    parts = _describe_parts(tree)
    measures = max((len(p.findall("measure")) for p in tree.getroot().findall("part")),
                   default=0)

    result = TranscribeResult(
        source=str(source), engine=recognizer.name, musicxml=musicxml,
        report=out.with_suffix(".doubts.json"), preview=None, parts=parts,
        measures=measures, pages=spans, doubts=doubts, warnings=warnings,
        compared=compared, agreed=agreed, front_matter=front_block,
        line_numbers={(page + 1, row): number for page, row, number in printed if number is not None},
        line_rows=dict(Counter(page + 1 for page, _row, _number in printed)),
    )
    if preview:
        try:
            result.preview = _preview(tree, out.with_suffix(".preview.pdf"), warnings)
        except Exception as exc:
            warnings.append(f"no preview: {_brief(exc)}")
    result.report.write_text(json.dumps(result.as_dict(), indent=2), encoding="utf-8")
    say(result.summary())
    return result


def front_matter_of(tree: ET.ElementTree, spans, source, pages, dpi: float, title: str,
                    doubts: list[Doubt], warnings: list[str], say: Progress, name: str = ""):
    """The title, the names, the part's name and the movements, read off the
    pages by `front_read` and written into `tree` where they were surely
    read; everything else it read is a doubt.  No note is touched, and a
    failure here costs only the words: (the doubts with its own added, the
    sidecar's `front_matter` block or None)."""
    try:
        from . import front_read

        found, block = front_read.read_into(tree, spans, source, pages, dpi, title, say, name)
    except Exception as exc:
        warnings.append(f"the front matter was not read ({_brief(exc)})")
        return doubts, None
    covers(doubts, block, spans)
    return [*doubts, *(Doubt(**fields) for fields in found)], block


NO_STAVES = "there is no staff on this page"


def covers(doubts: Sequence[Doubt], block: dict | None, spans) -> None:
    """Answer a doubt about a page with no music where the page has no staff
    and stands before the first page of music or after the last: a cover, a
    list of who plays what, an empty page.  Between two pages of music it
    stays open: both readers may have failed on one bad picture."""
    read = [span.page for span in spans if span.measures]
    bare = {page["page"] for page in (block or {}).get("pages", ()) if page.get("systems") == 0}
    for doubt in doubts:
        if doubt.kind == PAGE_FAILED and not doubt.resolved and doubt.page in bare                 and read and not min(read) < doubt.page < max(read):
            doubt.resolved = NO_STAVES


def take_bars_from_detections(facts, per_page: dict[int, list[tuple[int, list[int]]]]
                              ) -> list[str]:
    """Copisteria's bars and rest places in place of the page's barline count.

    The page's estimate of how many bars a system writes, and which of them
    each multi-bar rest is in, comes from counting barlines in the image, and
    on a part a note stem counts as one: 13 bars for a 5-bar system on a
    born-digital part, so its bar number 6 was refused and none of its eight
    rests could be placed (2026-11-11).  Copisteria's detections count bars
    that close (see `engines.bars_and_rests_from_detections`).  They replace
    the estimate only on a page where they find as many systems as the page,
    and in a system only where they find as many multi-bar rests as the page
    read counts for.  What the page prints, numbers and counts, is untouched.
    """
    lines: list[str] = []
    for page, systems in per_page.items():
        mine = [f for f in facts if f.page_index == page]
        if not systems or len(systems) != len(mine):
            continue
        taken = 0
        for fact, (bars, rests) in zip(mine, systems):
            if bars < 1 or len(rests) != len(fact.rests):
                continue
            fact.written, fact.rest_bars = bars, list(rests)
            taken += 1
        if taken:
            lines.append(f"page {page + 1}: bars and rest places taken from copisteria's "
                         f"detections in {taken} of {len(mine)} system(s)")
    return lines


def _detected_bars(holder: Path | None, indices: list[int]) -> dict[int, list[tuple[int, list[int]]]]:
    """What copisteria's detections say per page, where it left any."""
    import json

    from .recognize.engines import bars_and_rests_from_detections

    out: dict[int, list[tuple[int, list[int]]]] = {}
    if holder is None:
        return out
    for index in indices:
        from .recognize.engines import page_file

        found = page_file(Path(holder) / "pages", index + 1, ".dets_*.json")
        if found is None:
            continue
        try:
            systems = bars_and_rests_from_detections(
                json.loads(found.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if systems:
            out[index] = systems
    return out


class _StretchesDrawn:
    """A source whose pages have a staff drawn round each one-line stretch
    (`render.staff_round_single_lines`), for the staff finder.  A page with
    no five-line staff at all is given as printed, as it always was, unless
    its clefs say which lines are staves.

    Turned level first, as the page the engine is given: on a scan a hair
    crooked one of nine lines was not found as it lay, and then no number the
    page prints could be used (2027-01-01)."""

    def __init__(self, source) -> None:
        self._source = source

    def __getattr__(self, name):
        return getattr(self._source, name)

    @property
    def name(self) -> str:
        return self._source.name

    def page_count(self) -> int:
        return self._source.page_count()

    def load(self, index: int, dpi: float):
        from dataclasses import replace as _replace

        from .render import get, staff_round_single_lines

        page = self._source.load(index, dpi)
        try:
            level = get("deskew")(page.array)
            drawn = staff_round_single_lines(level, whole_pages=False)
        except Exception:
            return page
        return page if drawn is level else _replace(page, array=drawn)


AS_PRINTED = "written-as-printed"     # `frame.KIND`, not imported: frame imports later stages
CUT_RESOLVED = "rest count written in, cut from the bar after"


def _cut_doubts(tree: ET.ElementTree, cut: list, page_index: int) -> list[Doubt]:
    """What `reconcile` said in one line about a rest cut out of the bar the
    reading ran it into, said again at each bar: the rest, with the count the
    original prints (resolved), and the bar of notes after it, which holds
    only what the reading had of it (open where it does not fill the rest's
    bar).  Their `measure` is an index into this page's tree."""
    part = tree.getroot().find("part")
    if part is None or not cut:
        return []
    measures = part.findall("measure")
    out: list[Doubt] = []
    for rest, fresh, count, where in cut:
        if rest not in measures or fresh not in measures:
            continue
        at, after = measures.index(rest), measures.index(fresh)
        out.append(Doubt(
            AS_PRINTED,
            f"a rest of {count} bars ({where}): the original prints one bar with {count} over "
            f"it, and the reading ran it into the bar after, the rest and that bar's first notes "
            f"in one bar.  The bar numbers the original prints want exactly one bar more than "
            f"the counts read give, so it was cut in two where the barline is missing and the "
            f"rest written with its count",
            page=page_index + 1, part=part.get("id"), measure=at,
            suggestions=["one bar holding the rest and the notes after it, as the reading had it"],
            resolved=CUT_RESOLVED))
        played = [n for n in fresh.findall("note") if n.find("chord") is None]
        held = sum(int((n.findtext("duration") or "0").strip() or 0) for n in played)
        whole = next((int((n.findtext("duration") or "0").strip() or 0)
                      for n in rest.findall("note") if n.find("rest") is not None), 0)
        full = bool(whole) and held >= whole
        out.append(Doubt(
            BAR_COUNT,
            f"this bar's notes were read in the bar of the rest before it ({where}), and are "
            f"put here from the start of the bar"
            + ("" if full else
               "; they do not fill it, so the reading lost the rest of what the original "
               "prints in this bar"),
            page=page_index + 1, part=part.get("id"), measure=after,
            suggestions=[] if full else ["enter the notes of this bar from the original"],
            resolved="the notes fill the bar" if full else ""))
    return out


def _page_evidence(src, indices: list[int], dpi: float,
                   trees: dict[tuple[int, str], ET.ElementTree], say: Progress,
                   holder: Path | None = None, opens: bool = True, printed: list | None = None):
    """The bar numbers and multi-bar rest counts the pages print, if they are
    a numbering at all: (facts, bars wanted per system, lines about numbers
    that were thrown out), or None.

    This is the one outside check on *how many bars there are* — see CLAUDE.md,
    "A part carries evidence a score does not" — and it is `retype`'s machinery
    used as it stands.  It is only used where every reading of every page came
    back as a single one-staff part, because `reconcile` changes one part's
    measures and a score's parts have to stay lined up bar for bar: on a score
    the numbers would be just as true, and applying them to nineteen parts at
    once is not written.

    Needs `tesseract`; without it nothing is read and this is None.
    """
    for tree in trees.values():
        parts = tree.getroot().findall("part")
        if len(parts) != 1 or _staves_in(parts[0]) != 1:
            return None
    try:
        from . import barnum
        from .pipeline import analyse

        _source, detected, _dpi = analyse(src, pages=indices, dpi=dpi)
        if any(len(system.staves) != 1 for page in detected for system in page.systems):
            return None
        facts = barnum.survey(detected, {page.page.index: 0 for page in detected},
                              starts_the_piece=opens)
        for line in take_bars_from_detections(facts, _detected_bars(holder, indices)):
            say(line)
        if not reconcile_mod.numbers_are_worth_using(facts):
            return None
        if printed is not None:
            printed += [(f.page_index, f.system_index, f.number) for f in facts]
        refused = reconcile_mod.drop_what_the_page_denies(facts)
        wanted = barnum.bars_wanted(facts)
    except Exception as exc:  # the evidence is a bonus; its absence is not a failure
        say(f"the printed bar numbers could not be read: {_brief(exc)}")
        return None
    numbered = len([f for f in facts if f.number is not None])
    say(f"the page numbers its bars ({numbered} of {len(facts)} systems carry a "
        f"number); the reading is checked against them")
    return facts, wanted, refused, detected


def _score_numbers(src, indices: list[int], dpi: float,
                   ranked: dict[int, list[tuple[str, ET.ElementTree]]],
                   say: Progress, opens: bool = True, printed: list | None = None) -> list[Doubt]:
    """On a score, the printed bar numbers as a check and nothing more.

    A bar number is printed once over the top staff and is true of every staff
    under it, so the count of bars in a system is known for the whole score
    wherever two numbers bracket it.  Nothing is changed on the strength of
    it — putting bars into nineteen parts at once is not written, and under
    "as is" would be a suggestion anyway — but a system that came back with a
    different number of bars than the page gives it is said, with both counts.

    The same three guards as on a part: the numbers must be a run, a number
    the systems either side deny is dropped, and a span the barlines
    contradict is not used.
    """
    out: list[Doubt] = []
    try:
        from . import barnum
        from .pipeline import analyse

        _source, detected, _dpi = analyse(src, pages=indices, dpi=dpi)
        facts = barnum.survey(detected, starts_the_piece=opens)
        if not reconcile_mod.numbers_are_worth_using(facts):
            return out
        if printed is not None:
            printed += [(f.page_index, f.system_index, f.number) for f in facts]
        for line in reconcile_mod.drop_what_the_page_denies(facts):
            out.append(Doubt(BAR_COUNT, line, resolved="the number is not used"))
        wanted = barnum.bars_wanted(facts)
    except Exception as exc:
        say(f"the printed bar numbers could not be read: {_brief(exc)}")
        return out
    checked = wrong = 0
    for index in indices:
        if not ranked.get(index):
            continue
        mine = [f for f in facts if f.page_index == index]
        spans = score_xml.systems_of(part_views(ranked[index][0][1])[0])
        if len(mine) != len(spans):
            if any((f.page_index, f.system_index) in wanted for f in mine):
                out.append(Doubt(
                    BAR_COUNT, f"the original shows {len(mine)} system(s) on this page and "
                    f"the reading {len(spans)}; its bar count could not be checked "
                    f"against the printed numbers", page=index + 1))
            continue
        for fact, span in zip(mine, spans):
            want = wanted.get((fact.page_index, fact.system_index))
            if want is None or not reconcile_mod._page_agrees(want, fact):
                continue
            checked += 1
            got = span[1] - span[0]
            if got != want:
                wrong += 1
                out.append(Doubt(
                    BAR_COUNT, f"system {fact.system_index + 1}: the printed bar numbers "
                    f"give this system {want} bar(s) (it starts at bar {fact.number}) "
                    f"and {got} were read", page=index + 1,
                    suggestions=[f"this system should hold {want} bar(s) in every part"]))
    say(f"the score numbers its bars: {checked} system(s) checked against them, "
        f"{wrong} with a different count")
    return out


def _rehearsal_letters(detected, say: Progress, doubts: list[Doubt]) -> dict:
    """Boxed rehearsal letters, read off the page: page -> [(system, bar, letter)].

    The engine returns none of them — set beside its scan, the first part
    through `transcribe` had lost all fifteen — and `retype` already finds
    them by shape and reads them as a run (`marks.py`; the rules are in
    CLAUDE.md and are not loosened here).  A letter is printed on the page, so
    putting it in is a reading and not an edit; where it goes is the part that
    can be wrong, and `_place_letters` refuses rather than guesses.
    """
    from types import SimpleNamespace

    from .retype import _find_marks

    said: list[str] = []
    try:
        found = _find_marks(SimpleNamespace(detected=detected), say, said)
    except Exception as exc:
        say(f"rehearsal letters could not be looked for: {_brief(exc)}")
        return {}
    for line in said:
        doubts.append(Doubt(MARKS, line))
    return found


def _place_letters(tree: ET.ElementTree, found, shaky: set[int], used: list,
                   index: int, doubts: list[Doubt], say: Progress) -> None:
    if not found:
        return
    from .retype import _place_marks

    try:
        placed, line = _place_marks(tree, found, shaky, used or None)
    except Exception as exc:
        placed, line = 0, f"the rehearsal letters could not be placed: {_brief(exc)}"
    text = " ".join(letter for _system, _bar, letter in found)
    if line:
        doubts.append(Doubt(MARKS, f"{line} (the original has: {text})", page=index + 1,
                            suggestions=[f"write in the rehearsal letters {text}"]))
        say(f"page {index + 1}: {line}")
    if placed:
        say(f"page {index + 1}: {placed} rehearsal letter(s) read off the page and put in")
        doubts.append(Doubt(
            MARKS, f"{placed} rehearsal letter(s) of {len(found)} read off the original "
                   f"({text}) and put in at the bar the original shows them over",
            page=index + 1, resolved="see the detail"))


def _counts(tree: ET.ElementTree) -> list[int]:
    return [len(part.findall("measure")) for part in tree.getroot().findall("part")]


def _describe_parts(tree: ET.ElementTree) -> list[dict]:
    names = {}
    for entry in tree.getroot().findall("part-list/score-part"):
        names[entry.get("id", "")] = (entry.findtext("part-name") or "").strip()
    return [
        {"id": part.get("id", ""), "name": names.get(part.get("id", ""), ""),
         "staves": _staves_in(part), "measures": len(part.findall("measure"))}
        for part in tree.getroot().findall("part")
    ]


def _preview(tree: ET.ElementTree, pdf: Path, warnings: list[str]) -> Path | None:
    """Engrave a *copy*, repaired enough for LilyPond to set it.

    The preview is for putting beside the scan.  It is not the product and it
    is not identical to it: bars that do not add up are padded or trimmed here
    so the barlines land, exactly the edits the MusicXML refuses to make.  The
    doubts file says which bars those are.
    """
    from .engrave import LilyPondEngraver

    engraver = LilyPondEngraver()
    if not engraver.available():
        return None
    draft = copy.deepcopy(tree)
    for view in part_views(draft):
        # The scan's own line and page breaks are kept in the product and
        # taken out here: the engraver chooses how many systems the piece
        # needs on *its* paper, and LilyPond given both that count and a list
        # of forced breaks that contradict it does not complain, it aborts on
        # an assertion.  Measured on the first real part put through this.
        for measure in view.getroot().iter("measure"):
            for printing in measure.findall("print"):
                measure.remove(printing)
        score_xml.close_the_spanners(view)
        score_xml.tame_text(view)
        score_xml.strip_stray_lyrics(view)
        score_xml.dedupe_directions(view)
        score_xml.show_bar_rests(view)
        score_xml.fill_incomplete(view)
        score_xml.name_durations(view)
    source = pdf.with_suffix(".musicxml")
    score_xml.write(draft, source)
    try:
        engraved = engraver.engrave(source, pdf)
    except Exception:
        # `musicxml2ly` dies on a tuplet bracket that starts and never stops
        # (`TypeError: '>' not supported between 'int' and 'NoneType'`, on the
        # hand-copied manuscript in the fleet).  The brackets are drawing; the
        # triplets themselves are in <time-modification> and stay.  Second
        # attempt without the brackets, and the preview says so.
        dropped = 0
        for notations in draft.getroot().iter("notations"):
            for bracket in notations.findall("tuplet"):
                notations.remove(bracket)
                dropped += 1
        if not dropped:
            raise
        score_xml.write(draft, source)
        engraved = engraver.engrave(source, pdf)
        warnings.append(f"preview: engraved without its {dropped} tuplet bracket(s); "
                        f"with them the converter failed")
    for complaint in engraved.complaints():
        warnings.append(f"preview: {complaint}")
    return engraved.pdf


def _brief(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    return text[-1][:200] if text else exc.__class__.__name__


__all__ = ["transcribe", "TranscribeResult", "Doubt", "PageRead", "join_pages",
           "part_views", "arithmetic_doubts", "signature_doubts", "disagreements",
           "combine"]
