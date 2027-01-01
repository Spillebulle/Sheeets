"""The viewer's routes: pages to play from, markings, and set lists.

Installed into the API by one line in `app.create_app`, like the editor's.

Three things, and one rule each:

- **Pages.**  A version is drawn per *profile* (a page size: upright, large
  print, a screenful in landscape) with every bar carrying its place in the
  file, and with the pages goes an index of where each bar's staff sits on
  its page.  The device draws nothing itself; it asks for pictures.
- **Markings** (pen strokes, stamps, text).  Never written into the MusicXML.
  A marking is added or removed, never changed: a move is a removal and an
  addition.  So two devices cannot disagree about one, and the log of what
  happened (`annotation_ops`) is what a device pulls from.  A removed marking
  stays in the table.  A marking on the engraving names the version and the
  bar it was drawn on; shown on another version it goes where
  `notes.pair_bars` puts that bar, and where the bar has no partner it is
  listed as unplaced, never dropped.  A marking on a scan page names the page.
- **History** (`annotation_actions`).  Everything a player did to the
  markings, one row a thing done, kept with the piece: which markings it put
  on and which it took off.  Undoing a row takes off what it put on and
  *restores* what it took off, under the same ids; a row is done, undone, or
  dropped (undone, and then something new was done).  The rows are kept for
  good and so is every marking, so undo works after a reload and on another
  device.
- **Set lists.**  An ordered list of pieces with a note on each.  The last
  writer wins, whole list at a time.
- **How the viewer behaves** (`viewer_settings`).  Three levels: common to
  the account, one set list, one piece.  A level holds only the settings set
  *there*; a setting it does not hold is inherited, and which level wins is
  the device's business (`app/src/lib/prefs.ts`).  The last writer wins, one
  level at a time.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import threading
from xml.sax.saxutils import escape
import time
import zlib
from collections import OrderedDict
from dataclasses import asdict, dataclass
from xml.etree import ElementTree as ET

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from .. import breaks, edits, front_matter, papers, part_maps, staff_text, texts
from .. import notes as notes_mod
from . import auth, one_page, render, standing
from .store import Store

# Page sizes a version is drawn at, in Verovio's units (a tenth of a
# millimetre at scale 100).  The staff is the same size in each, so a smaller
# page is larger print on the same screen.
# Pages to play from are not held beside the scan, so a line break of the
# page read is kept only where the line is this full.  Kept always, a line too
# wide for the sheet left its last bar alone on the next: 10 of 81 systems of a
# 403-bar part held one bar, 1 of 68 with this, and it takes 8 pages for 9.
#
# A system taller than the page (a score of nineteen staves) makes the page
# taller: its lowest staves used to be drawn off the bottom edge.
LINES = {"breaksSmartSb": 0.6, "shrinkToFit": True}
# A page in the shape of a screen has its lines spread over all of it.
FILLED = {"justifyVertically": True}
PROFILES = {
    "page": (2100, 2970),    # an upright sheet
    "large": (1500, 2121),   # the same sheet, print 1.4 times the size
    "wide": (2100, 1312),    # a screenful on a 16:10 tablet lying down
}
# A page in the shape of the device's own screen (`s2100x3350`): the width is
# the print size's (`print_width`), and the height goes in steps, so that two
# tablets alike share their pages and a window being resized does not have one
# drawn for every pixel.
_SCREEN = re.compile(r"^s(\d{4})x(\d{3,4})$")
SCREEN_STEP = 50
SCREEN_HEIGHTS = (600, 5000)
# The print size, in percent, in steps: 100 is the page 2100 wide, 140 the one
# 1500 wide.  A step is one more print kept for a piece, on the server and on
# the device, so the steps are few and the width is the one rule both sides use.
PRINT_SIZES = (75, 200)
PRINT_STEP = 5


def print_width(percent: int) -> int:
    """How wide a page is drawn for a print size: the same staff on a narrower
    page is larger on the screen.  Rounded to ten, half up; the app has the
    same rule (`prefs.ts`, `printWidth`)."""
    return (42000 + percent) // (2 * percent) * 10


PRINT_WIDTHS = frozenset(print_width(p) for p in range(PRINT_SIZES[0], PRINT_SIZES[1] + 1, PRINT_STEP))
# The shapes of paper that can be chosen; the device turns them into a size.
SHEETS = ("screen", "window", "page", "letter", "3x4", "10x16", "9x16", "wide")
# An app from before 0.1.5 says the shape and the size of the print in one.
_LARGE = {"screenlarge": "screen", "large": "page"}
# ... and said the size of the print as one of two words.
_PRINT_WORDS = {"normal": 100, "large": 140}


def page_size(profile: str) -> tuple[int, int] | None:
    """The width and height a profile is drawn at, or None: no such one."""
    if profile in PROFILES:
        return PROFILES[profile]
    shape = _SCREEN.match(profile)
    if shape is None:
        return None
    width, height = int(shape.group(1)), int(shape.group(2))
    low, high = SCREEN_HEIGHTS
    return ((width, height) if width in PRINT_WIDTHS and low <= height <= high
            and height % SCREEN_STEP == 0 else None)


# Part of the cache key, with `render.LAYOUT`: change it when the index or
# the ids change.
VIEW = "9"

SURFACES = ("scan", "score")
KINDS = ("ink", "stamp", "span", "text")
MAX_BODY = 400_000          # one marking, as JSON
MAX_OPS = 2000              # one push
HISTORY_PAGE = 200          # rows of history a device is given at a time
STATES = ("done", "undone", "dropped")
ACTION_KINDS = ("pen", "highlight", "stamp", "line", "text", "erase", "clear", "move", "size",
                "colour", "layer", "edit", "remove")
_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_SVG = "{http://www.w3.org/2000/svg}"
# The page number a failed drawing is kept under in `renders`, with why
# (`refused` in `install`): the index is page 0 and the pages 1 and up.
FAILED = -1
# What a failed drawing is kept with, before why: a failure kept without
# it, or with an older one, is tried again once.  Change it when a release
# can draw a file the one before could not, without changing the drawing of
# any other (`render.LAYOUT` would draw every piece again): 2, the staves a
# part states anywhere but its first bar (2026-12-19).
REFUSAL = b"refused2\n"
_LINE = re.compile(r"M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)")
_MEASURE = re.compile(r"^m-(\d+)-(\d+)$")
_TRANSLATE = re.compile(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)")


# ------------------------------------------------------------------ pages

def with_bar_ids(tree: ET.ElementTree) -> ET.ElementTree:
    """The file with `m-<part>-<bar>` on every bar, counted from 0 in file
    order, and the editor's ids on the notes (`edits.note_id`); Verovio keeps
    them.  A page with nothing edited on it is this drawing in the editor."""
    for p, part in enumerate(tree.getroot().findall("part")):
        for m, measure in enumerate(part.findall("measure")):
            if papers.filled(measure):
                measure.set(papers.FILLS, "yes")
            measure.set("id", edits.measure_id(p, m))
            for n, note in enumerate(measure.findall("note")):
                note.set("id", edits.note_id(p, m, n))
    return tree


def _opened(tree: ET.ElementTree) -> ET.ElementTree:
    """A printed part's own file (`papers.alone`, its bars named) as it is
    drawn whole: from its own first bar, opening with what stands there, and
    each bar under the name the whole file's system has."""
    first = papers.lead(tree)
    for p, part in enumerate(tree.getroot().findall("part")):
        measures = part.findall("measure")
        standing_there = _standing(measures[:first]) if first else None
        if standing_there is not None and first < len(measures):
            measures[first].insert(0, standing_there)
        for m, measure in enumerate(measures):
            if m < first:
                part.remove(measure)
            elif not p:
                measure.set("id", edits.measure_id(0, m))
    return tree


# What the head of the first page says, each of which can be placed and left
# off a drawn page, and the `credit-type` each is in a file that states its
# credits.
HEAD = ("title", "subtitle", "composer", "arranger", "part", "movement")
# The words over and under the staff (`docs/staff-text.md`).  They stand at
# their bars, so they can be left off and not placed in a head.
TEXTS = staff_text.KINDS
HIDEABLE = HEAD + TEXTS
# Where the words that are not tempos stand: as the file says, or all on one side.
SIDES = ("printed", "above", "below")
# A player's several instruments in the head: each on its own line, or as the
# file has them, on one.  An address that does not say gets the one line: a
# page is kept by the device for good under its address, so the interface says
# `lines`, its default, and is not answered with a page from before there was
# a choice.
INSTRUMENTS = ("lines", "comma")
_CREDIT = {"title": "title", "subtitle": "subtitle", "composer": "composer",
           "arranger": "arranger", "part": "part name", "movement": "movement title"}
# Where a movement starts on the page: as the file says, always on a new
# page, or never.
MOVEMENTS = ("source", "page", "run")


def movement_starts(tree: ET.ElementTree) -> list[int]:
    """The bars (counted from 0) at which a movement after the first begins.

    A file the ingest marked says so itself (`docs/front-matter.md`, section
    2: a `<grouping member-of="movement">` in the movement's first bar), and
    those marks are the whole answer.  A file with no mark says it the only
    way plain MusicXML can: the bar after a final barline (`light-heavy` on
    the right) that is not the last bar of the piece.  A file with neither
    has one movement and every option about movements does nothing.
    """
    marked = [m["measure"] for m in front_matter.movements(tree)]
    if marked:
        return sorted({m for m in marked if m > 0})
    starts: set[int] = set()
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        for i, measure in enumerate(measures[:-1]):
            for barline in measure.findall("barline"):
                if (barline.get("location", "right") == "right"
                        and (barline.findtext("bar-style") or "") == "light-heavy"
                        and barline.find("repeat") is None):
                    starts.add(i + 1)
    return sorted(starts)


def page_breaks(tree: ET.ElementTree, starts: list[int], movements: str) -> list[int]:
    """The movement starts that begin a new page: all of them, none, or the
    ones where the file itself asks for a new page; and, whichever, every bar
    a person began a page at (`breaks`)."""
    asked, chosen = set(), set()
    for part in tree.getroot().findall("part"):
        for i, measure in enumerate(part.findall("measure")):
            if any(p.get("new-page") == "yes" for p in measure.findall("print")):
                asked.add(i)
                if breaks.chosen_at(measure) == "page":
                    chosen.add(i)
    if movements == "page":
        return sorted(set(starts) | chosen)
    if movements == "run":
        return sorted(chosen)
    return sorted({s for s in starts if s in asked} | chosen)


RESTS = ("source", "joined")
# A multi-bar rest drawn as a bar with its number, or as the rest signs for
# two to four bars (Verovio's "auto": a longer rest is the bar either way).
REST_STYLES = ("bar", "signs")


def texts_at_rest_start(tree: ET.ElementTree) -> ET.ElementTree:
    """A bar that only rests (whole-bar rests, one a staff or voice) with
    what is written in it at its start: a text kept at a place inside such a
    bar has nothing there to stand by, and Verovio drew the bar a quarter of
    the width of the rests beside it (the owner, 2026-12-12: "Bar 188 is
    really small", a tempo read after the first sixteenth of a bar whose
    notes were later made a rest).  The file is not changed."""
    def resting(measure: ET.Element) -> bool:
        notes = measure.findall("note")
        return bool(notes) and any(c.tag in ("backup", "forward") for c in measure) and all(
            (r := n.find("rest")) is not None and r.get("measure") == "yes" for n in notes)

    found = [(p, m) for p, part in enumerate(tree.getroot().findall("part"))
             for m, measure in enumerate(part.findall("measure")) if resting(measure)]
    if not found:
        return tree
    tree = ET.ElementTree(copy.deepcopy(tree.getroot()))
    parts = [part.findall("measure") for part in tree.getroot().findall("part")]
    for p, m in found:
        measure = parts[p][m]
        notes, children = measure.findall("note"), list(measure)
        ending = [c for c in children if c.tag == "barline" and c.get("location") == "right"]
        out = [c for c in children if c.tag not in ("note", "backup", "forward") and c not in ending]
        for k, n in enumerate(notes):
            if k:
                back = ET.Element("backup")
                ET.SubElement(back, "duration").text = notes[k - 1].findtext("duration") or "0"
                out.append(back)
            out.append(n)
        for c in children:
            measure.remove(c)
        measure.extend(out + ending)
    return tree


def _clef_said(clef: ET.Element) -> tuple:
    return ((clef.findtext("sign") or "").strip(), (clef.findtext("line") or "").strip(),
            (clef.findtext("clef-octave-change") or "0").strip())


def _rest_hidden(measures: list[ET.Element]) -> set[int]:
    """The bars inside a multi-bar rest the file joins, after its first: the
    engraver draws none of what they hold."""
    out: set[int] = set()
    for k, measure in enumerate(measures):
        said = next((a.findtext("measure-style/multiple-rest") for a in measure.findall("attributes")
                     if a.find("measure-style/multiple-rest") is not None), None)
        said = (said or "").strip()
        if said.isdigit():
            out.update(range(k + 1, k + int(said)))
    return out


def clefs_where_seen(tree: ET.ElementTree) -> ET.ElementTree:
    """The drawing without the clefs a player could not see change anything:
    a change of clef with no note under it before the next clef (rests only),
    one in a bar inside a multi-bar rest (Verovio 6.4.1 draws nothing of such
    a bar, and places later notes by the clef before it), and one that is
    the clef in force as drawn.  Verovio draws every `<clef>` it is given as
    a change, the same clef too, mid-line or as a warning at a line's end.

    The owner, 2026-12-13, bars 547, 557 and 575 of a part a player made
    from another's: a treble clef over the other player's bars, now rests in
    a multi-bar rest, and each bass clef after it drawn as a change from a
    clef nobody could see.  The file is not changed."""
    root = tree.getroot()
    doomed: set[int] = set()
    for part in root.findall("part"):
        measures = part.findall("measure")
        hidden = _rest_hidden(measures)
        events = []                         # (staff, clef or None for a note), in order
        for m, measure in enumerate(measures):
            for child in measure:
                if child.tag == "attributes":
                    events += [(clef.get("number", "1"), clef, m) for clef in child.findall("clef")]
                elif child.tag == "note" and child.find("rest") is None:
                    events.append(((child.findtext("staff") or "1").strip(), None, m))
        for staff in {e[0] for e in events if e[1] is not None}:
            mine = [e for e in events if e[0] == staff]
            # A clef the engraver does not draw goes first: the notes after it
            # are under the clef before it.
            doomed.update(id(e[1]) for e in mine[1:] if e[1] is not None and e[2] in hidden)
            mine = [e for e in mine if id(e[1]) not in doomed]
            clefs = [k for k, e in enumerate(mine) if e[1] is not None]
            force = None
            for n, k in enumerate(clefs):
                said = _clef_said(mine[k][1])
                end = clefs[n + 1] if n + 1 < len(clefs) else len(mine)
                if force is not None and (said == force or all(e[1] is not None for e in mine[k + 1:end])):
                    doomed.add(id(mine[k][1]))
                    continue
                force = said
    if not doomed:
        return tree
    places = {(p, m, i) for p, part in enumerate(root.findall("part"))
              for m, measure in enumerate(part.findall("measure"))
              for i, clef in enumerate(measure.iter("clef")) if id(clef) in doomed}
    tree = ET.ElementTree(copy.deepcopy(root))
    for p, part in enumerate(tree.getroot().findall("part")):
        for m, measure in enumerate(part.findall("measure")):
            for i, clef in enumerate(list(measure.iter("clef"))):
                if (p, m, i) not in places:
                    continue
                holder = next(a for a in measure.findall("attributes") if clef in list(a))
                holder.remove(clef)
                if not len(holder):
                    measure.remove(holder)
    return tree


def joined_rests(tree: ET.ElementTree) -> ET.ElementTree:
    """Bars of rest that follow one another drawn as one rest of that many
    bars, whether or not the file says so.

    A run ends where a player needs to see a bar: where something is stated
    (a key, a time, a clef), printed over or under the staff, or where a
    barline is more than a line.  Every part has to rest: the engraver draws
    their bars together."""
    parts = [part.findall("measure") for part in tree.getroot().findall("part")]
    count = min((len(p) for p in parts), default=0)

    def rests(measure: ET.Element) -> bool:
        notes = measure.findall("note")
        return bool(notes) and all(n.find("rest") is not None and n.find("notations") is None
                                   for n in notes)

    def said(measure: ET.Element) -> bool:
        return any(child.tag in ("direction", "harmony", "grouping", "sound")
                   or (child.tag == "attributes" and any(
                       c.tag not in ("divisions", "measure-style") for c in child))
                   or (child.tag == "barline" and child.get("location") == "left")
                   for child in measure)

    def closed(measure: ET.Element) -> bool:
        return any(b.get("location", "right") == "right" and (
            b.find("repeat") is not None or b.find("ending") is not None
            or (b.findtext("bar-style") or "regular") not in ("regular", "none"))
            for b in measure.findall("barline"))

    silent = [all(rests(p[k]) for p in parts) for k in range(count)]
    for measures in parts:                  # what the file joined is joined anew
        for k, measure in enumerate(measures):
            for attributes in measure.findall("attributes"):
                for style in attributes.findall("measure-style"):
                    if style.find("multiple-rest") is not None and k < count and silent[k]:
                        attributes.remove(style)
                if not len(attributes):
                    measure.remove(attributes)
    at = 0
    while at < count:
        end = at + 1
        if silent[at]:
            while end < count and silent[end] and not any(
                    said(p[end]) or closed(p[end - 1]) for p in parts):
                end += 1
        for measures in parts if silent[at] else ():
            for measure in measures[at:end]:
                for note in measure.findall("note"):
                    note.attrib.pop("print-object", None)
            if end - at > 1:
                alone = ET.Element("attributes")
                ET.SubElement(ET.SubElement(alone, "measure-style"), "multiple-rest").text = str(end - at)
                into = measures[at]
                into.insert(next(k for k, c in enumerate(into) if c.tag == "note"), alone)
        at = end
    return tree


def without(tree: ET.ElementTree, hide) -> ET.ElementTree:
    """The file with what is not to be printed taken out of its head: the
    credits of those kinds, and the titles Verovio prints where a file has
    no credits.  The music is not touched, and the stored file never is: this
    is done to the copy a page is drawn from.

    A file with one title often has it as `movement-title` and no
    `work-title`: there it is the piece's title, and "title" hides it.  Where
    both are there, `movement-title` is the movement's.
    """
    hide = set(hide)
    root = tree.getroot()
    gone = {_CREDIT[h] for h in hide if h in HEAD}
    for credit in list(root.findall("credit")):
        if (credit.findtext("credit-type") or "").strip().lower() in gone:
            root.remove(credit)
    work = root.find("work")
    has_work_title = work is not None and work.find("work-title") is not None
    if "title" in hide and has_work_title:
        work.remove(work.find("work-title"))
    if ("movement" in hide and has_work_title) or ("title" in hide and not has_work_title):
        for tag in ("movement-title", "movement-number"):
            for found in root.findall(tag):
                root.remove(found)
    identification = root.find("identification")
    if identification is not None:
        for creator in list(identification.findall("creator")):
            if creator.get("type") in hide:
                identification.remove(creator)
    gone = {h for h in hide if h in TEXTS or h == "movement"}
    if gone:
        for measure in root.iter("measure"):
            for direction in list(measure.findall("direction")):
                if text_kind(direction) in gone:
                    measure.remove(direction)
        staff_text.mend_lines(tree)        # the dashed line after a hidden "rit."
    return tree


# Words that say which bar is played next.  They are never a thing to leave
# off a page that is played from, whatever kind they were classed as.
_WAY = re.compile(r"\b(d\. ?[cs]\.|da capo|dal segno|fine|coda|segno|attacca)(?!\w)", re.I)


def text_kind(direction: ET.Element) -> str | None:
    """Which of `TEXTS` a direction is (`texts.kind_of`), or "movement" for a
    movement's heading; None for anything that is not words to be left off."""
    if (direction.get("id") or "").startswith(front_matter.TITLE_ID):
        return "movement"
    kind = texts.kind_of(direction)
    said = " ".join(w.text or "" for w in direction.findall("direction-type/words"))
    return kind if kind in TEXTS and not _WAY.search(said) else None


def on_side(tree: ET.ElementTree, side: str) -> ET.ElementTree:
    """The file with the words that are not tempos all above their staff or
    all below it.  The copy a page is drawn from, never the file.  Two lines
    of one text are two directions, the nearer to the staff first, so lines
    that change sides change their order."""
    if side == "printed":
        return tree
    for measure in tree.getroot().iter("measure"):
        children, run = list(measure), []
        for at, child in enumerate([*children, None]):
            moves = (child is not None and child.tag == "direction"
                     and text_kind(child) in ("expression", "instrument")
                     and child.get("placement", "above") != side)
            if moves:
                run.append(at)
                continue
            for k, one in zip(run, [children[i] for i in reversed(run)]):
                measure[k] = one
                one.set("placement", side)
            run = []
    return tree


def _said(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()


def one_name(tree: ET.ElementTree, plan: dict | None = None) -> ET.ElementTree:
    """The file with the name beside the first staff left off where the head
    of the page already prints it.

    A part's file carries its instrument twice (`docs/front-matter.md`): as
    the `part name` credit, which is the heading the page prints, and as the
    one part's `<part-name>`, which an engraver draws beside the first staff.
    Drawn as they stand the same words are on the first page twice, and a
    player's list of six instruments beside the staff took the whole first
    line.  So in a file of **one part** whose name is a heading of the first
    page (or is placed as one, with no credits), the label is not drawn.  It
    is decided on the file as it is kept, before anything is hidden: hiding
    the instrument hides it, it does not bring the label back.  A file of
    several parts keeps every label, which is what tells its staves apart;
    the short name on later lines is left as the file has it.  Done to the
    copy a page is drawn from, like `without`.
    """
    root = tree.getroot()
    parts = root.findall("part-list/score-part")
    name = parts[0].find("part-name") if len(parts) == 1 else None
    if name is None or not _said(name.text):
        return tree
    credits = [c for c in root.findall("credit") if c.get("page", "1") == "1"]
    headed = any(_said(" ".join(w.text or "" for w in c.findall("credit-words")))
                 == _said(name.text) for c in credits)
    if headed or (not credits and plan and "part" in plan):
        name.set("print-object", "no")
        shown = parts[0].find("part-name-display")
        if shown is not None:
            parts[0].remove(shown)
    return tree


def with_title(tree: ET.ElementTree, title: str) -> ET.ElementTree:
    """The file with `title` printed as its title where it states none: the
    piece's name in the library, on a page that would otherwise have no
    title at all (a title drawn as artwork is not read, and is not written).
    A fallback for the picture only: the stored file still has no title, and
    the reading's own offer of one is still open."""
    root = tree.getroot()
    # The engraver draws credits and nothing else: a title the file states
    # only as its work title (the name given at upload is kept that way) is
    # on no page, so it is the first thing to print, before the library's.
    if any((c.findtext("credit-type") or "").strip() == "title" for c in root.findall("credit")):
        return tree
    stated = front_matter.fields(tree).get("title")
    if stated and root.find("credit") is None:
        return tree          # `credited` prints all the file states
    title = " ".join((stated or title or "").split())
    if not title:
        return tree
    credit = ET.Element("credit", page="1")
    ET.SubElement(credit, "credit-type").text = "title"
    ET.SubElement(credit, "credit-words", justify="center", halign="center",
                  valign="top").text = title
    at = next((i for i, child in enumerate(root)
               if child.tag in ("credit", "part-list")), len(root))
    root.insert(at, credit)
    return tree


def instruments_of(name: str) -> list[str]:
    """The instruments a part's name lists, or the name alone where it is one.

    Cut at a comma or a semicolon outside brackets, and only where every piece
    has a word in it: "Flute 1, 2" and "Horn in F, 1" are one name."""
    pieces, depth, start = [], 0, 0
    for at, letter in enumerate(name):
        if letter in "([":
            depth += 1
        elif letter in ")]":
            depth = max(0, depth - 1)
        elif letter in ",;" and not depth:
            pieces.append(name[start:at])
            start = at + 1
    pieces = [" ".join(p.split()) for p in [*pieces, name[start:]]]
    if len(pieces) > 1 and not pieces[-1]:
        pieces.pop()                       # a comma after the last one
    if len(pieces) > 1 and all(re.search(r"[^\W\d_]{3}", p) for p in pieces):
        return pieces
    return [" ".join(name.split())]


def instruments_apart(tree: ET.ElementTree) -> ET.ElementTree:
    """The file with each of the player's instruments a credit of its own,
    which the engraver prints under each other.  The copy, never the file;
    after `one_name`, which knows the name by its whole text."""
    root = tree.getroot()
    for credit in root.findall("credit"):
        words = credit.findall("credit-words")
        if (credit.findtext("credit-type") or "").strip().lower() != _CREDIT["part"] or not words:
            continue
        names = instruments_of(" ".join(w.text or "" for w in words))
        if len(names) < 2:
            continue
        at = list(root).index(credit)
        root.remove(credit)
        for n, name in enumerate(names):
            one = copy.deepcopy(credit)
            kept, *rest = one.findall("credit-words")
            kept.text = name
            for extra in rest:
                one.remove(extra)
            root.insert(at + n, one)
    return tree


# Verovio sets a head's line at 405 units on a page 21000 wide and nothing
# wraps; a letter of its text font is about 0.45 of that wide on average.
_HEAD_LETTER = 0.45 * 405 / 21000


def head_apart(tree: ET.ElementTree, width: int = 2100) -> ET.ElementTree:
    """The file with its title on a line of its own where the head, drawn
    the engraver's way, would print two texts through each other.

    Verovio draws every top credit on one line in three columns, at one
    size, and wraps nothing: a player's six instruments at the left ran
    through the title in the middle.  Where the widths (estimated from the
    count of letters) say the title's column and a margin's overlap, the
    credits beside the title are given the row under it (`valign="middle"`,
    which Verovio reads).  Nothing is done to a head that fits, so a page
    that was drawn well is drawn as before.  The copy, never the file."""
    root = tree.getroot()
    top = [(c, c.find("credit-words")) for c in root.findall("credit")
           if c.get("page", "1") == "1" and c.find("credit-words") is not None
           and c.find("credit-words").get("valign", "top") == "top"]
    wide = {"left": 0.0, "center": 0.0, "right": 0.0}
    for _, words in top:
        column = words.get("justify") if words.get("justify") in wide else "left"
        # The letters are a fixed size and the page is not: on a narrower page
        # (larger print) the same words take more of its width.
        wide[column] = max(wide[column], len(" ".join((words.text or "").split())) * _HEAD_LETTER * 2100 / width)
    if not wide["center"] or max(wide["left"], wide["right"]) + wide["center"] / 2 < 0.48:
        return tree
    for _, words in top:
        if words.get("justify") in ("left", "right", None):
            words.set("valign", "middle")
    return tree


def as_on_the_stand(tree: ET.ElementTree, title: str = "") -> ET.ElementTree:
    """The file with its head as the viewer prints it where nothing is set:
    the instruments once and under each other, a title where the piece has
    one, and no two texts through each other.  Review, Proofread and the
    editor drew the file as it stands, so what the viewer had long put right
    (a list of six instruments printed twice, the second time across the
    first line of music) was still there.  The copy, never the file; no bar
    and no note is touched."""
    return head_apart(instruments_apart(with_title(one_name(tree), title)))


# ---------------------------------------------------------------- the head
#
# Where each text of the head is put.  Measured on Verovio 2100 x 2970 with
# credits written every way (scratch `hd.py`, 2026-11-30): of a credit it
# takes `justify` (three columns) and `valign` (three rows) and stacks what
# shares a cell, one line 361 units under the other; `font-size`, `default-x`
# and `default-y` change nothing, and `halign` is not read.  So a size cannot
# be asked of it.  What is done instead: Verovio is given as many one-line
# place-holders as the wanted head is lines high, which is what makes room
# above the first system, and the texts are then written into the head of
# the first page's picture.  The file that is kept is never touched.

HEAD_ALIGN = {"p": None, "l": "left", "c": "center", "r": "right"}
HEAD_ROW = {"p": None, "1": 1, "2": 2}
HEAD_SIZE = {"s": 0.75, "n": 1.0, "l": 1.3}
# as printed, where the file does not say: (column, row, how many lines high)
_HEAD_DEFAULT = {"title": ("center", 1, 1.4), "subtitle": ("center", 2, 1.0),
                 "composer": ("right", 2, 1.0), "arranger": ("right", 2, 1.0),
                 "part": ("left", 2, 1.0), "movement": ("center", 2, 1.0),
                 "other": ("center", 2, 1.0)}
_ANCHOR = {"left": "start", "center": "middle", "right": "end"}
_PG_HEAD = re.compile(r'(<g id="[^"]*" class="pgHead[^"]*">)(.*?)(\s*</g>)', re.S)
_PLACE_HOLDER = "\u2e3b"            # a character no title holds


def head_plan(spec: str) -> dict[str, tuple[str, str, str]]:
    """`title.c.1.l,composer.r.2.n` as {kind: (column, row, size)}, each a
    letter of `HEAD_ALIGN`, `HEAD_ROW`, `HEAD_SIZE`.  ValueError otherwise."""
    plan = {}
    for word in filter(None, spec.split(",")):
        bits = word.split(".")
        if (len(bits) != 4 or bits[0] not in HEAD or bits[0] in plan or bits[1] not in HEAD_ALIGN
                or bits[2] not in HEAD_ROW or bits[3] not in HEAD_SIZE):
            raise ValueError(f"A heading cannot be placed as {word!r}.")
        if bits[1:] != ["p", "p", "n"]:
            plan[bits[0]] = (bits[1], bits[2], bits[3])
    return plan


def head_texts(tree: ET.ElementTree, part_too: bool = False) -> list[dict]:
    """What the head of this file says, each with its kind and, where the
    file states one, its column: the first page's credits, or with no
    credits the titles and names.  A credit of no stated kind is the kind
    whose text it repeats, or `other`.

    A file with no credits prints no instrument in its head, and its one
    part's name becomes one only with `part_too`: where the player placed
    it, which is asking for it."""
    root = tree.getroot()
    work = root.find("work")
    work_title = (work.findtext("work-title") or "").strip() if work is not None else ""
    movement_title = (root.findtext("movement-title") or "").strip()
    named = {"title": work_title or movement_title,
             "movement": movement_title if work_title else ""}
    identification = root.find("identification")
    if identification is not None:
        for creator in identification.findall("creator"):
            if creator.get("type") in ("composer", "arranger") and (creator.text or "").strip():
                named.setdefault(creator.get("type"), creator.text.strip())
    kind_of = {v: k for k, v in _CREDIT.items()}
    out = []
    for credit in root.findall("credit"):
        if credit.get("page", "1") != "1":
            continue
        words = credit.findall("credit-words")
        text = " ".join(" ".join((w.text or "").split()) for w in words).strip()
        if not text:
            continue
        kind = kind_of.get((credit.findtext("credit-type") or "").strip().lower())
        if kind is None:
            kind = next((k for k, v in named.items() if v and v == text), "other")
        justify = words[0].get("justify")
        out.append({"kind": kind, "text": text,
                    "justify": justify if justify in _ANCHOR else None})
    if not out:
        parts = root.findall("part-list/score-part")
        if part_too and len(parts) == 1 and (parts[0].findtext("part-name") or "").strip():
            named["part"] = parts[0].findtext("part-name").strip()
        out = [{"kind": k, "text": named[k], "justify": None}
               for k in HEAD if named.get(k)]
    return out


def credited(tree: ET.ElementTree) -> ET.ElementTree:
    """A file that states its title and names and prints them nowhere, with
    them printed: every piece is headed the same way, whatever wrote it."""
    root = tree.getroot()
    if root.find("credit") is not None:
        return tree
    at = next((i for i, child in enumerate(root) if child.tag == "part-list"), len(root))
    for text in head_texts(tree):
        column, row, _ = _HEAD_DEFAULT[text["kind"]]
        credit = ET.Element("credit", page="1")
        if text["kind"] in _CREDIT:
            ET.SubElement(credit, "credit-type").text = _CREDIT[text["kind"]]
        ET.SubElement(credit, "credit-words", justify=column, halign=column,
                      valign="top" if row == 1 else "middle").text = text["text"]
        root.insert(at, credit)
        at += 1
    return tree


def head_rows(texts: list[dict], plan: dict) -> list[list[dict]]:
    """The head laid out: rows from the top, each a list of
    {text, kind, column, lines (its height in lines), top (lines from the
    top of the head)}.  What shares a column of a row is stacked."""
    rows: dict[int, list[dict]] = {}
    for text in texts:
        column, row, lines = _HEAD_DEFAULT[text["kind"]]
        column = text["justify"] or column
        a, r, s = plan.get(text["kind"], ("p", "p", "n"))
        rows.setdefault(HEAD_ROW[r] or row, []).append(
            {"text": text["text"], "kind": text["kind"], "column": HEAD_ALIGN[a] or column,
             "lines": lines * HEAD_SIZE[s]})
    out, top = [], 0.0
    for number in sorted(rows):
        used: dict[str, float] = {}
        for item in rows[number]:
            item["top"] = top + used.get(item["column"], 0.0)
            used[item["column"]] = used.get(item["column"], 0.0) + item["lines"]
        top += max(used.values())
        out.append(rows[number])
    return out


def with_head(tree: ET.ElementTree, plan: dict,
              instruments: str = "comma") -> tuple[ET.ElementTree, list[list[dict]]]:
    """The file with its head taken out and room for the planned one held
    open, and the planned head.  With nothing planned, or nothing to print,
    the file as it is and no rows: Verovio prints the head its own way."""
    texts = head_texts(tree, "part" in plan) if plan else []
    if not texts:
        return tree, []
    if instruments == "lines":             # a name that is no credit is not cut yet
        texts = [{**t, "text": name} for t in texts
                 for name in (instruments_of(t["text"]) if t["kind"] == "part" else [t["text"]])]
    rows = head_rows(texts, plan)
    high = max(i["top"] + i["lines"] for row in rows for i in row)
    root = tree.getroot()
    for credit in list(root.findall("credit")):
        root.remove(credit)
    at = next((i for i, child in enumerate(root) if child.tag == "part-list"), len(root))
    # 0.35 of a line may hang into the white Verovio leaves under its head
    for n in range(max(1, math.ceil(high - 0.35))):
        credit = ET.Element("credit", page="1")
        ET.SubElement(credit, "credit-words", justify="right", valign="top").text = _PLACE_HOLDER
        root.insert(at, credit)
    return tree, rows


def set_head(svg: str, rows: list[list[dict]]) -> str:
    """The first page's picture with the planned head written where the
    place-holders are.  The right edge, the size of a line and the height of
    a line are read off the place-holders, so a page of another size works."""
    found = _PG_HEAD.search(svg)
    if not rows or found is None:
        return svg
    marks = re.findall(r'x="(-?[\d.]+)" y="(-?[\d.]+)"', found.group(2))
    size = re.search(r'font-size="([\d.]+)px">' + _PLACE_HOLDER, found.group(2))
    if not marks or size is None:
        return svg
    right, first = float(marks[0][0]), float(marks[0][1])
    size = float(size.group(1))
    pitch = float(marks[1][1]) - first if len(marks) > 1 else size * 0.89
    x = {"left": 0.0, "center": right / 2, "right": right}
    made = []
    for row in rows:
        for item in row:
            px = size * item["lines"]
            y = item["top"] * pitch + first * item["lines"]
            made.append(f'\n<text font-size="0px"><tspan class="rend" data-head="{item["kind"]}" '
                        f'x="{x[item["column"]]:.0f}" y="{y:.0f}" '
                        f'text-anchor="{_ANCHOR[item["column"]]}"><tspan class="text">'
                        f'<tspan font-size="{px:.0f}px">{escape(item["text"])}</tspan></tspan></tspan></text>')
    return svg[:found.start(2)] + "".join(made) + svg[found.end(2):]


_ATTRIBUTE_ORDER = ("divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
                    "staff-details", "transpose")


def _standing(measures) -> ET.Element | None:
    """The clef, key, time and the rest in force after these bars, as one
    `attributes`: what a part cut at this point has to open with."""
    held: dict[tuple[str, str], ET.Element] = {}
    for measure in measures:
        for attributes in measure.iter("attributes"):
            for child in attributes:
                if child.tag in _ATTRIBUTE_ORDER:
                    held[(child.tag, child.get("number", ""))] = child
    if not held:
        return None
    made = ET.Element("attributes")
    for tag in _ATTRIBUTE_ORDER:
        for (kind, _), child in sorted(held.items(), key=lambda kv: kv[0][1]):
            if kind == tag:
                made.append(copy.deepcopy(child))
    return made


def in_movements(tree: ET.ElementTree, breaks: list[int]) -> list[ET.ElementTree]:
    """The file cut at these bars into files of its own, each opening with
    the clef, key and time that stand there.  Drawing each by itself is what
    starts it on a new page (Verovio's `smart` breaks, which the lines need,
    take no page break from a file).  A bar keeps the id it had, so where a
    bar is on its page is still known by its place in the whole file.  Only
    the first keeps the head of the file: the title is printed once."""
    root = tree.getroot()
    count = max((len(p.findall("measure")) for p in root.findall("part")), default=0)
    cuts = [0] + [b for b in sorted(set(breaks)) if 0 < b < count] + [count]
    if len(cuts) == 2:
        return [tree]
    out = []
    for k, (start, end) in enumerate(zip(cuts, cuts[1:])):
        piece = copy.deepcopy(root)
        if k:
            for tag in ("work", "movement-title", "movement-number", "credit"):
                for found in piece.findall(tag):
                    piece.remove(found)
        for part, whole in zip(piece.findall("part"), root.findall("part")):
            measures = part.findall("measure")
            for i, measure in enumerate(measures):
                if not start <= i < end:
                    part.remove(measure)
            standing = _standing(whole.findall("measure")[:start]) if k else None
            if standing is not None and start < len(measures):
                measures[start].insert(0, standing)
        out.append(ET.ElementTree(piece))
    return out


def labelled(tree: ET.ElementTree, how: "Print") -> bool:
    """Whether a name stands beside the staves of a page drawn this way."""
    bare = ET.Element("score")
    bare.extend(c for c in tree.getroot() if c.tag != "part")
    listed = one_name(ET.ElementTree(copy.deepcopy(bare)), head_plan(how.head)).getroot()
    return any(_said(node.text) and node.get("print-object") != "no"
               for node in listed.iter("part-name"))


class _Drawn:
    """The pages of printed parts as they were last drawn, by what is in them.
    An edit is in one part, and every save is a version laid out whole: a book
    of 55 parts was drawn again from the first to the last, 1.7 s on the PC,
    for a note in one of them (2027-01-01)."""

    def __init__(self, most: int = 12_000_000) -> None:
        self.most, self.size, self.held, self.lock = most, 0, OrderedDict(), threading.Lock()

    def get(self, key, make) -> list[str]:
        with self.lock:
            kept = self.held.get(key)
            if kept is not None:
                self.held.move_to_end(key)
        if kept is not None:
            return json.loads(zlib.decompress(kept))
        made = make()
        kept = zlib.compress(json.dumps(made).encode(), 1)
        with self.lock:
            self.size += len(kept) - len(self.held.get(key, b""))
            self.held[key] = kept
            while self.size > self.most:
                self.size -= len(self.held.popitem(last=False)[1])
        return made


_DRAWN = _Drawn()


@dataclass(frozen=True)
class Print:
    """How a page is drawn: the shape of the paper and everything the player
    set about what is on it.  The viewer's kept pages (`pages`) and the one
    page the editor draws for every press (`page`) both come from here, so a
    page being edited is the page that is read."""
    profile: str = "page"
    hide: tuple[str, ...] = ()
    movements: str = "source"
    head: str = ""
    texts: str = "printed"
    instruments: str = "comma"
    rests: str = "source"
    reststyle: str = "bar"

    @classmethod
    def of(cls, profile: str, hide: str = "", movements: str = "source", head: str = "",
           texts: str = "printed", instruments: str = "comma", rests: str = "source",
           reststyle: str = "bar") -> "Print":
        """From what a device asks for.  LookupError for a page size there is
        none of, ValueError for the rest."""
        if page_size(profile) is None:
            raise LookupError("There is no such page size.")
        hidden = tuple(sorted({h for h in hide.split(",") if h}))
        if (any(h not in HIDEABLE for h in hidden) or movements not in MOVEMENTS
                or texts not in SIDES or instruments not in INSTRUMENTS or rests not in RESTS
                or reststyle not in REST_STYLES):
            raise ValueError("A page cannot be drawn that way.")
        head_plan(head)
        return cls(profile, hidden, movements, head, texts, instruments, rests, reststyle)

    def kind(self, title: str) -> str:
        kind = f"view{render.LAYOUT}.{VIEW}-{self.profile}"
        if title and "title" not in self.hide:
            kind += "-t." + hashlib.sha256(title.encode()).hexdigest()[:12]
        if self.hide:
            kind += "-h." + ".".join(self.hide)
        for mark, said, usual in (("m", self.movements, "source"), ("s", self.texts, "printed"),
                                  ("i", self.instruments, "comma"), ("r", self.rests, "source"),
                                  ("y", self.reststyle, "bar")):
            if said != usual:
                kind += f"-{mark}.{said}"
        plan = head_plan(self.head)
        if plan:
            kind += "-p." + "_".join(k + "".join(plan[k]) for k in sorted(plan))
        return kind

    @property
    def options(self) -> dict:
        shaped = dict(LINES) if self.profile in PROFILES else {**LINES, **FILLED}
        return {**shaped, "multiRestStyle": "auto"} if self.reststyle == "signs" else shaped

    def _headed(self, tree: ET.ElementTree, title: str) -> ET.ElementTree:
        # Where a file says how large its own page was, Verovio leaves out a
        # credit that does not say where on that page it stands.
        for defaults in tree.getroot().findall("defaults"):
            tree.getroot().remove(defaults)
        tree = one_name(tree, head_plan(self.head))
        tree = credited(with_title(tree, title if "title" not in self.hide else ""))
        return instruments_apart(tree) if self.instruments == "lines" else tree

    def _dressed(self, tree: ET.ElementTree) -> ET.ElementTree:
        tree = texts_at_rest_start(clefs_where_seen(on_side(without(tree, self.hide), self.texts)))
        return joined_rests(tree) if self.rests == "joined" else tree

    def _draw(self, tree: ET.ElementTree, first: bool, options: dict, most: int | None = None,
              again: list[tuple] | None = None) -> list[str]:
        """Pages of a file that is dressed; the piece's first page is headed."""
        tree, rows = with_head(tree, head_plan(self.head) if first else {}, self.instruments)
        if not rows:
            tree = head_apart(tree, page_size(self.profile)[0])
        # With no credits the engraver makes a head of its own and numbers
        # the pages after the first.  A page drawn alone cannot have that
        # number, and the device says which page it is.
        if not first or tree.getroot().find("credit") is None:
            options = {**options, "header": "none"}
        made = render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"),
                                 *page_size(self.profile), options, most, again)
        if rows and made:
            made[0] = set_head(made[0], rows)
        return made

    def pages(self, tree: ET.ElementTree, title: str) -> list[str]:
        tree = with_bar_ids(tree)
        sheets = papers.each(tree)
        if not sheets:
            return self._run(_opened(tree) if papers.lead(tree) else tree, title)
        # Printed each on its own paper: one after another, as in the original.
        return [papers.stamped(svg, k) for k, (_paper, mine) in enumerate(sheets)
                for svg in _DRAWN.get((self, title, hashlib.sha256(ET.tostring(mine.getroot())).digest()), lambda: self._run(_opened(mine), title))]

    def _run(self, tree: ET.ElementTree, title: str) -> list[str]:
        """The pages of one part or score, from its first bar to its last."""
        tree = self._headed(tree, title)
        breaks = page_breaks(tree, movement_starts(tree), self.movements)
        out: list[str] = []
        for piece in in_movements(self._dressed(tree), breaks):
            out += self._draw(piece, not out, self.options)
        return out

    def page(self, tree: ET.ElementTree, title: str, starts: list[int], at: int,
             lines: list[int] = (), more: dict | None = None) -> tuple[str, list[int]]:
        """Page number `at` (from 0) of a file being edited, and the bar each
        page begins with as that then is (`one_page`).

        `lines` are the bars its lines began with.  Those before the first bar
        whose rhythm was edited stay as they are, and the engraver breaks the
        rest of the page as it will when the edit is saved.  Where a name
        stands beside the staves all lines stay: how much goes on one follows
        from the width of the first line's name, which a later page does not
        have."""
        return self._page(tree, title, starts, at, lines, more)

    def plain(self, tree: ET.ElementTree, title: str, starts: list[int], at: int, lines: list[int], more: dict | None,
              shown: list[int], through: int) -> dict | None:
        """The same page drawn not to be shown but for where its lines stand
        (`standing.plain`): `shown` the bars they begin with, none of them
        spread.  And how sure it is that it ends before bar `through`: "less"
        and "more", how much lower and higher a page would still hold these
        lines and no other (0: this one, -1: not even this)."""
        height = page_size(self.profile)[1]
        last = [(edits.measure_id(0, shown[-1]), "1")] + ([(edits.measure_id(0, through), "2")] if through < max(
            len(part.findall("measure")) for part in tree.getroot().findall("part")) else [])
        asked = [({**standing.unspread(height), "adjustPageHeight": False, "footer": "none", "systemMaxPerPage": 0, "pageHeight": h}, bar)
                 for h, (bar, _on) in [*((height - standing.SPARE, one) for one in last[:1]), *((height + standing.SPARE, one) for one in last[1:]),
                                       *((height, one) for one in last)]]
        said: list[str] = []
        svg, _starts = self._page(tree, title, starts, at, lines, {**(more or {}), **standing.unspread(height, len(shown))}, asked, said)
        found = standing.plain(svg)
        if found is None or len(said) != len(asked) or said[-len(last):] != [on for _bar, on in last]:
            return None                         # (another page than the one shown)
        return {**found, "less": standing.SPARE if said[0] == "1" else 0, "more": standing.SPARE if len(last) < 2 or said[1] == "2" else 0}

    def _page(self, tree: ET.ElementTree, title: str, starts: list[int], at: int, lines: list[int], more: dict | None,
              again: list[tuple] | None = None, said: list[str] | None = None) -> tuple[str, list[int]]:
        named = labelled(tree, self)
        until = self.kept_until(tree, starts[min(at, len(starts) - 1)], lines, named)
        breaks = page_breaks(tree, movement_starts(tree), self.movements)

        def draw(part: ET.ElementTree, first: bool) -> list[str]:
            if not first and not named:
                for node in part.getroot().iter("part-name"):
                    node.set("print-object", "no")
            part = self._dressed(self._headed(part, title) if first else part)
            made = self._draw(part, first, {**self.options, **(more or {}), **(
                {"breaks": "line"} if lines and until is None else {})}, 1, again)
            if again:
                said[:], made = made[-len(again):], made[:-len(again)]
            return made
        return one_page.draw(tree, starts, at, draw, breaks, lines, until)

    @staticmethod
    def kept_until(tree: ET.ElementTree, first: int, lines: list[int], named: bool) -> int | None:
        """The line, of a page that begins with bar `first`, up to which the
        lines are kept as they were (`page`); None where all are."""
        touched = next((k for part in tree.getroot().findall("part")[:1]
                        for k, m in enumerate(part.findall("measure"))
                        if k >= first and m.get(edits.EDITED) == edits.WIDER), None)
        return None if named or touched is None else max((b for b in lines if b <= touched), default=first)

    def line(self, part: ET.ElementTree, title: str, named: bool, before: int, first: int, end: int, stop: int, heads: bool, opens: bool,
             mixed: bool, more: dict | None = None, free: bool = False, across: tuple[bool, bool] | None = None,
             natural: bool = False) -> tuple[str, str, tuple[int, int]] | None:
        """The bars of one line of a page, drawn without the rest of it: as
        `page` draws them, for what is shown until the page itself is drawn.

        `part` is an `one_page.excerpt` whose first bar is the piece's bar
        `before`; the line is its bars `first` to `end` (not included), drawn
        with those from its first and up to `stop` where something reaches
        into the line or out of it (`one_page.reaching_over`).  `heads`:
        it is the first line of its page, which is drawn with nothing before
        it (`one_page.draw`); a line that is not is spaced as one
        that follows another only with a bar before it.  `opens`: it begins a
        movement on a page of its own.  `named`: a name
        stands beside the staves of the piece (`labelled`).  `mixed`: a staff of the page has one
        line in some bars and five in others.  None where it cannot be told
        apart from the lines beside it.  `free`: the page leaves the breaks after
        this line to the engraver (`page`), which then sets the piece's last
        line no wider than it is; only told for that line.

        `across`: what reaches over its ends besides what does here, so that
        two drawings of a line can be held against each other.

        Its lines are not spread over the page's height, so it stands higher
        or lower than on the page: whoever puts it there moves it.

        With it comes what stands round it (the bars drawn, of the piece), and
        with `natural` the same bars on one line with the room they take by
        themselves (`standing.widths`)."""
        reaches = one_page.reaching_over(part, first, end, heads)
        if reaches is None:
            return None
        across = tuple(a or b for a, b in zip(reaches, across or (False, False)))
        begin = first if heads else 0 if across[0] else max(first - 1, 0)
        stop = stop if across[1] else min(end + 1, stop)
        window = ET.ElementTree(one_page.window_tree(part, begin, stop, opens and begin == first,
                                                     [begin, first, end], first if free else None, before))
        if mixed:
            window.getroot().set(render.MIXED, "yes")
        if before + begin <= papers.lead(part):
            window = self._headed(window, title)
            for child in [c for c in window.getroot() if c.tag not in ("part-list", "part")]:
                window.getroot().remove(child)
        elif not named:
            for node in window.getroot().iter("part-name"):
                node.set("print-object", "no")
        made = self._draw(self._dressed(window), False,
                          {**self.options, **(more or {}), **({} if free else {"breaks": "line"}),
                           **standing.unspread(page_size(self.profile)[1])}, 1, [({"breaks": "none"}, None)] if natural else None)
        if not made or not made[0]:
            return None
        return made[0], made[-1] if natural else "", (before + begin, before + stop)


def page_boxes(svg: str, page: int) -> tuple[list[list], float, float]:
    """Where each bar's staves sit on a drawn page.

    Returns (boxes, width, height): a box is [page, bar, staff, left, right,
    top line, bottom line], lengths as fractions of the page's **width**, so
    a box means the same at any size the page is shown.  `staff` counts the
    staves of the system from 0, top to bottom, over every part.  A staff of
    one line has top = bottom.
    """
    root = ET.fromstring(svg)
    inner = root.find(f"{_SVG}svg")
    view = (inner.get("viewBox") if inner is not None else "") or ""
    size = [float(x) for x in view.split()] if view else []
    if len(size) != 4 or not size[2]:
        return [], 0.0, 0.0
    width, height = size[2], size[3]
    margin = inner.find(f"{_SVG}g[@class='page-margin']")
    shift = _TRANSLATE.search(margin.get("transform", "")) if margin is not None else None
    dx, dy = (float(shift.group(1)), float(shift.group(2))) if shift else (0.0, 0.0)
    boxes = []
    for group in root.iter(f"{_SVG}g"):
        if "measure" not in (group.get("class") or "").split():
            continue
        named = _MEASURE.match(group.get("id") or "")
        if not named:
            continue
        staff = 0
        for child in group:
            if child.tag != f"{_SVG}g" or "staff" not in (child.get("class") or "").split():
                continue
            lines = [m for m in (_LINE.match(path.get("d", "")) for path in child
                                 if path.tag == f"{_SVG}path") if m]
            if lines:
                xs = [float(v) for m in lines for v in (m.group(1), m.group(3))]
                ys = [float(v) for m in lines for v in (m.group(2), m.group(4))]
                # A bar on one line on a staff of five elsewhere keeps the five
                # lines' height (`render.off_the_page`).
                ys += [float(v) for v in (child.get("data-span") or "").split()]
                boxes.append([page, int(named.group(2)), staff,
                              round((min(xs) + dx) / width, 5), round((max(xs) + dx) / width, 5),
                              round((min(ys) + dy) / width, 5), round((max(ys) + dy) / width, 5)])
            staff += 1
    return boxes, width, height


def index_of(pages: list[str], tree: ET.ElementTree) -> dict:
    """What a device needs to know about a version's pages besides the
    pictures: how many, their shape, every bar's box, and the printed number
    of every bar (for "go to bar")."""
    boxes, width, height = [], 0.0, 0.0
    for number, svg in enumerate(pages, start=1):
        found, w, h = page_boxes(svg, number)
        boxes += found
        width, height = (w, h) if w else (width, height)
    heights = sorted(b[6] - b[5] for b in boxes if b[6] > b[5])
    # The distance from a staff's top line to its bottom line: what a
    # marking's size and height are counted in.  Four spaces of 180 where no
    # five-line staff is on any page.
    unit = heights[len(heights) // 2] if heights else (720.0 / width if width else 0.034)
    part = tree.getroot().find("part")
    numbers = [m.get("number") or "" for m in part.findall("measure")] if part is not None else []
    index = {"pages": len(pages), "width": width, "height": height, "unit": round(unit, 5),
             "boxes": boxes, "numbers": numbers}
    return {**index, **_sheets_said(pages, boxes, tree)}


def staves_in(tree: ET.ElementTree, parts) -> int:
    """How many staves these parts of the file are written on."""
    return sum(max([int(n.text or 1) for n in part.iterfind("measure/attributes/staves")] or [1])
               for part in tree.getroot().findall("part") if part.get("id") in parts)


def _sheets_said(pages: list[str], boxes: list[list], tree: ET.ElementTree) -> dict:
    """Of a file of several printed parts (else nothing): `whose` each page
    is, and of each part (`sheets`) which of the file's parts it is, its first
    staff counted over the whole file, its bars and their numbers.  The boxes'
    staves are counted over the whole file too."""
    found = papers.groups(tree)
    if not found:
        return {}
    whose = [papers.stamp_of(svg) or 0 for svg in pages]
    sheets, staff = [], 0
    for paper in found:
        measures = next(p for p in tree.getroot().findall("part") if p.get("id") == paper.parts[0]).findall("measure")
        sheets.append({**papers.said_of(tree, paper), "staff": staff,
                       "numbers": [m.get("number") or "" for m in measures]})
        staff += staves_in(tree, paper.parts)
    for box in boxes:
        box[2] += sheets[whose[box[0] - 1]]["staff"]
    return {"whose": whose, "sheets": sheets}


def laid_out(musicxml: str, how: Print, title: str) -> tuple[list[str], bytes]:
    """A version's file (its path) laid out one way: the pages, and their
    index as the JSON it is kept as.  Done in a laying-out process
    (`render.lay_out`): everything here holds Python's lock, and on the
    server it was a tenth of a whole drawing even with Verovio elsewhere."""
    tree = ET.parse(musicxml)
    pages = how.pages(tree, title)
    return pages, json.dumps(index_of(pages, tree)).encode()


def warm() -> None:
    """What a laying-out process does first, so the first piece asked for
    does not wait for it: this module and the engraver loaded."""
    render.toolkit()


# ---------------------------------------------------------------- markings

def bar_map(old: ET.ElementTree, new: ET.ElementTree) -> list[int | None]:
    """For each bar of `old`, the bar of `new` that is the same music, or
    None where it has no partner.  The two files are lined up the way two
    readings are (`notes.pair_bars`), not by counting, so a bar put in does
    not move every marking after it."""
    mine, theirs = notes_mod.staves(old), notes_mod.staves(new)
    count = len(mine[0].bars) if mine else 0
    if not mine or not theirs:
        return [None] * count
    pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches([s.bars for s in mine]),
                                notes_mod.unpitched_as_pitches([s.bars for s in theirs]))
    where: list[int | None] = [None] * count
    for i, j in pairs:
        if i is not None and j is not None and i < count:
            where[i] = j
    return where


class _Maps:
    """Bar maps between pairs of versions.  Versions never change, so a map
    is good for as long as it is kept."""

    def __init__(self, keep: int = 64) -> None:
        self.keep, self.held, self.lock = keep, OrderedDict(), threading.Lock()

    def get(self, key, make):
        with self.lock:
            if key in self.held:
                self.held.move_to_end(key)
                return self.held[key]
        made = make()
        with self.lock:
            self.held[key] = made
            while len(self.held) > self.keep:
                self.held.popitem(last=False)
        return made


def checked(body: dict) -> dict:
    """A marking as a device sent it, or ValueError with a sentence.

    The server needs to understand only where a marking is anchored; what it
    looks like is the interface's business and is kept as sent.
    """
    if not isinstance(body, dict):
        raise ValueError("A marking is an object.")
    if not isinstance(body.get("id"), str) or not _ID.match(body["id"]):
        raise ValueError("A marking needs an id of 6 to 40 letters, digits, - or _.")
    if body.get("kind") not in KINDS:
        raise ValueError(f"A marking is one of: {', '.join(KINDS)}.")
    layer = body.get("layer")
    if not isinstance(layer, str) or not 0 < len(layer) <= 40:
        raise ValueError("A marking names its layer.")
    anchors = [body.get("anchor")] + ([body["to"]] if body.get("to") is not None else [])
    for anchor in anchors:
        if not isinstance(anchor, dict) or anchor.get("surface") not in SURFACES:
            raise ValueError("A marking is anchored to a page of the original or to a bar of the engraving.")
        if anchor["surface"] != anchors[0]["surface"]:
            raise ValueError("A marking's two ends are on the same kind of page.")
        if anchor["surface"] == "scan":
            if not isinstance(anchor.get("page"), int) or anchor["page"] < 1:
                raise ValueError("A marking on the original names its page.")
        else:
            if not isinstance(anchor.get("version"), str) or not anchor["version"]:
                raise ValueError("A marking on the engraving names the version it was drawn on.")
            if anchor["version"] != anchors[0]["version"]:
                raise ValueError("A marking's two ends are on the same version.")
            if not isinstance(anchor.get("measure"), int) or anchor["measure"] < 0:
                raise ValueError("A marking on the engraving names its bar.")
    if len(json.dumps(body)) > MAX_BODY:
        raise ValueError("This marking is too large to keep.")
    return body


# What can be set about how the viewer behaves, and the values each takes.
# `app/src/lib/prefs.ts` holds the same list (a test reads both); a setting is
# added in both places or the server refuses it.
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
SETTINGS: dict[str, object] = {
    "turnBy": ("both", "tap", "drag"),
    "zones": ("edges", "right", "bottom"),
    "step": ("page", "part", "one"),
    "part": (30, 70),
    "snap": bool,
    "animation": ("none", "slide", "fade"),
    "surround": ("theme", "black", "paper", "custom"),
    "surroundColour": _COLOUR,
    "paper": ("white", "warm", "night"),
    "margin": ("none", "small", "large"),
    "surface": ("last", "score", "scan"),
    "two": bool,
    "fit": ("page", "width"),
    "profile": SHEETS,
    "print": PRINT_SIZES,
    "doubts": bool,
    "card": bool,
    "keys": ("all", "pages", "sideways", "updown", "space"),
    "keysSwap": bool,
    "awake": bool,
    "showTitle": bool,
    "showSubtitle": bool,
    "showComposer": bool,
    "showArranger": bool,
    "showPart": bool,
    "showMovement": bool,
    "instruments": INSTRUMENTS,
    "movements": MOVEMENTS,
    "rests": RESTS,
    "restStyle": REST_STYLES,
    "showTempo": bool,
    "showExpression": bool,
    "showInstrument": bool,
    "texts": SIDES,
    **{f"{what}{kind.capitalize()}": allowed for kind in HEAD
       for what, allowed in (("at", ("printed", "left", "centre", "right")),
                             ("row", ("printed", "1", "2")),
                             ("size", ("small", "normal", "large")))},
}
SCOPES = ("common", "setlist", "piece")


def clean_settings(body) -> dict:
    """One level's settings as kept: only what is set there, each a value
    its setting takes.  Anything else is refused, not dropped: a device that
    sends a setting this server does not know is told so."""
    if not isinstance(body, dict):
        raise ValueError("Settings are sent as one object.")
    if body.get("profile") in tuple(_LARGE):
        body = {"print": 140, **body, "profile": _LARGE[body["profile"]]}
    out = {}
    for key, value in body.items():
        if value is None:
            continue                       # "not set here"
        allowed = SETTINGS.get(key)
        if allowed is None:
            raise ValueError(f"There is no viewer setting called {key!r}.")
        if key == "print" and isinstance(value, str) and value in _PRINT_WORDS:
            value = _PRINT_WORDS[value]    # an app from before the steps
        if allowed is bool:
            good = isinstance(value, bool)
        elif isinstance(allowed, re.Pattern):
            good = isinstance(value, str) and bool(allowed.match(value))
        elif isinstance(allowed[0], int):
            good = (isinstance(value, int) and not isinstance(value, bool)
                    and allowed[0] <= value <= allowed[1]
                    and (key != "print" or value % PRINT_STEP == 0))
        else:
            good = isinstance(value, str) and value in allowed
        if not good:
            raise ValueError(f"The viewer setting {key!r} cannot be {value!r}.")
        out[key] = value
    return out


def checked_action(body) -> dict:
    """A row of the history as a device sent it, or ValueError."""
    if not isinstance(body, dict):
        raise ValueError("A row of the history is an object.")
    if not isinstance(body.get("id"), str) or not _ID.match(body["id"]):
        raise ValueError("A row of the history needs an id of 6 to 40 letters, digits, - or _.")
    if body.get("kind") not in ACTION_KINDS:
        raise ValueError("A row of the history says what kind of thing was done.")
    label = body.get("label")
    if not isinstance(label, str) or not 0 < len(label) <= 200:
        raise ValueError("A row of the history says what was done, in a few words.")
    if body.get("surface") not in SURFACES:
        raise ValueError("A row of the history is on the original or on the engraving.")
    page = body.get("page")
    if page is not None and (not isinstance(page, int) or isinstance(page, bool) or page < 1):
        raise ValueError("A row of the history names its page, or none.")
    for side in ("added", "removed"):
        ids = body.get(side)
        if (not isinstance(ids, list) or len(ids) > MAX_OPS
                or any(not isinstance(i, str) or not _ID.match(i) for i in ids)):
            raise ValueError("A row of the history lists the markings it put on and took off.")
    return {"id": body["id"], "kind": body["kind"], "label": label, "surface": body["surface"],
            "page": page, "added": list(body["added"]), "removed": list(body["removed"])}


def forget_piece(db, piece_id: str) -> None:
    """A piece's markings go when the piece does, and it leaves every set list."""
    db.execute("DELETE FROM annotations WHERE piece_id = ?", (piece_id,))
    db.execute("DELETE FROM viewer_settings WHERE scope = 'piece' AND target = ?", (piece_id,))
    db.execute("DELETE FROM annotation_ops WHERE piece_id = ?", (piece_id,))
    db.execute("DELETE FROM annotation_actions WHERE piece_id = ?", (piece_id,))
    for row in db.execute("SELECT id, items_json FROM setlists WHERE items_json LIKE ?",
                          (f'%"{piece_id}"%',)).fetchall():
        items = json.loads(row["items_json"])
        kept = [item for item in items if item.get("piece_id") != piece_id]
        if len(kept) != len(items):
            db.execute("UPDATE setlists SET items_json = ?, updated = ?, revision = revision + 1 "
                       "WHERE id = ?", (json.dumps(kept), time.time(), row["id"]))


class Push(BaseModel):
    ops: list[dict] = []
    after: int = 0
    version: str | None = None
    history: int | None = None     # the history cursor; None: a device that keeps no history


class SetlistBody(BaseModel):
    id: str | None = None          # a new list's, where the device has named it already
    name: str | None = None
    items: list[dict] | None = None


def clean_items(items: list[dict]) -> list[dict]:
    """A set list's entries as kept: an id, the piece, and a note."""
    out, seen = [], set()
    if len(items) > 500:
        raise ValueError("A set list holds at most 500 entries.")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("piece_id"), str):
            raise ValueError("Every entry of a set list names a piece.")
        entry = str(item.get("id") or "")
        if not _ID.match(entry) or entry in seen:
            entry = Store.new_id()
        seen.add(entry)
        note = str(item.get("note") or "")
        if len(note) > 2000:
            raise ValueError("That note is too long.")
        out.append({"id": entry, "piece_id": item["piece_id"], "note": note})
    return out


def install(app: FastAPI, store: Store, require_device) -> None:
    from . import events      # here, not above: `events` imports the editor, which imports this
    maps = _Maps()

    def piece_row(device: auth.Device, piece_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM pieces WHERE id = ? AND account_id = ?",
                             (piece_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such piece.")
        return row

    def version_row(device: auth.Device, version_id: str):
        with store.db(write=False) as db:
            row = db.execute(
                "SELECT v.* FROM versions v JOIN pieces p ON p.id = v.piece_id "
                "WHERE v.id = ? AND p.account_id = ?", (version_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such version.")
        return row

    # -------------------------------------------------------------- pages

    def kept(version_id: str, kind: str, page: int) -> bytes | None:
        with store.db(write=False) as db:
            row = db.execute("SELECT sha FROM renders WHERE version_id = ? AND kind = ? AND "
                             "page = ? AND width = 0", (version_id, kind, page)).fetchone()
        if row and store.blob_path(row["sha"]).exists():
            return store.blob_path(row["sha"]).read_bytes()
        return None

    # One drawing at a time of a version one way: two devices that ask for it
    # at once wait for the same one.
    flights: dict[tuple[str, str], threading.Lock] = {}
    flights_lock = threading.Lock()

    def drawn(row, how: Print) -> str:
        """Draw a version one way, once: every page and the index are kept
        from the one layout.  Returns what they are kept under."""
        # The piece's name in the library stands in for a title the file
        # does not have (`with_title`), so it is part of what a page is kept
        # under: renaming the piece draws it again.
        title = title_of(row)
        kind = how.kind(title)
        if kept(row["id"], kind, 0) is not None:
            return kind
        refused(row["id"], kind)
        key = (row["id"], kind)
        with flights_lock:
            mine = flights.setdefault(key, threading.Lock())
        try:
            with mine:
                if kept(row["id"], kind, 0) is None:
                    refused(row["id"], kind)
                    try:
                        pages, index = render.lay_out(laid_out, str(store.blob_path(row["musicxml_sha"])),
                                                      how, title)
                    except ValueError as exc:
                        # Kept as the answer too: the same file drawn the same
                        # way fails the same way (`refused`).
                        with store.db() as db:
                            db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                                       (row["id"], kind, FAILED, 0,
                                        store.put_blob(REFUSAL + str(exc).encode())))
                        raise HTTPException(422, str(exc)) from None
                    shas = [store.put_blob(svg.encode()) for svg in pages]
                    with store.db() as db:
                        for number, sha in enumerate(shas, start=1):
                            db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                                       (row["id"], kind, number, 0, sha))
                        db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                                   (row["id"], kind, 0, 0, store.put_blob(index)))
        finally:
            with flights_lock:
                if flights.get(key) is mine:
                    del flights[key]
        return kind

    def refused(version_id: str, kind: str) -> None:
        """A drawing that failed before fails at once: the reading of a
        90-page part that Verovio cannot load was laid out again on every
        open, 14-20 s on pancake each time, for the same 422, and the page
        and the editor's preview both waited for it (2026-12-11).  `kind`
        carries the drawing code's version, so a release that draws
        differently tries again."""
        why = kept(version_id, kind, FAILED)
        if why is not None and why.startswith(REFUSAL):
            raise HTTPException(422, why[len(REFUSAL):].decode("utf-8", "replace"))

    def title_of(row) -> str:
        with store.db(write=False) as db:
            named = db.execute("SELECT title FROM pieces WHERE id = ?",
                               (row["piece_id"],)).fetchone()
        return (named["title"] or "").strip() if named else ""

    def asked_for(profile: str, hide: str, movements: str, head: str, texts: str,
                  instruments: str, rests: str, reststyle: str) -> Print:
        try:
            return Print.of(profile, hide, movements, head, texts, instruments, rests, reststyle)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    # How pages were last asked for, the newest last: each device has its own
    # shape of screen, and a version made from now on is drawn for them before
    # it is opened.
    # Kept over a restart, or nothing would be ready after a deploy.
    remembered = store.root / "views.json"
    asked: dict[Print, None] = {}
    try:
        for how in json.loads(remembered.read_text(encoding="utf-8")):
            asked[Print.of(**how)] = None
    except (OSError, ValueError, TypeError, LookupError):
        asked.clear()

    def ask_for(how: Print) -> None:
        if next(reversed(asked), None) == how:
            return
        asked.pop(how, None)
        asked[how] = None
        while len(asked) > 4:
            asked.pop(next(iter(asked)))
        try:
            remembered.write_text(json.dumps([{**asdict(one), "hide": ",".join(one.hide)}
                                              for one in asked]), encoding="utf-8")
        except OSError:
            pass                    # they are drawn when they are opened

    def ready(row) -> None:
        for how in list(asked):
            drawn(row, how)

    def view_of(row, how: Print) -> dict:
        """The index of a version drawn this way, for the editor: where its
        pages and lines begin."""
        return json.loads(kept(row["id"], drawn(row, how), 0))

    app.state.view_asked = asked
    app.state.view_ready = ready
    app.state.view_of = view_of
    app.state.view_page = lambda row, how, page: kept(row["id"], drawn(row, how), page).decode()

    forever = {"Cache-Control": "private, max-age=31536000, immutable"}

    @app.get("/api/versions/{version_id}/view/{profile}")
    def view_index(version_id: str, profile: str, hide: str = "", movements: str = "source",
                   head: str = "", texts: str = "printed", instruments: str = "comma",
                   rests: str = "source", reststyle: str = "bar",
                   device: auth.Device = Depends(require_device)):
        """A version's pages at one page size: how many, and where every
        bar's staff is on its page (`index_of`).  `hide` leaves headings and
        words off the page (`HIDEABLE`), `movements` says where a movement
        starts, `texts` on which side of the staff the words stand,
        `instruments` whether a player's several stand under each other,
        `rests` whether bars of rest are drawn as one, `reststyle` whether a
        multi-bar rest is a bar with its number or the rest signs."""
        row = version_row(device, version_id)
        how = asked_for(profile, hide, movements, head, texts, instruments, rests, reststyle)
        kind = drawn(row, how)
        ask_for(how)
        # `drawn` changes whenever the pictures would: the interface puts it in
        # their addresses, which are kept for good, and asks for this anew.
        # `by` is the drawing code alone, as the editor on a device names its
        # own (`boot.drawn_by`): a device lays out by an index it kept only
        # where the two are the same.
        index = {**json.loads(kept(version_id, kind, 0)),
                 "drawn": hashlib.sha256(kind.encode()).hexdigest()[:12],
                 "by": f"{render.LAYOUT}.{VIEW}"}
        return Response(json.dumps(index), media_type="application/json",
                        headers={"Cache-Control": "private, no-cache"})

    @app.get("/api/versions/{version_id}/view/{profile}/{page}.svg")
    def view_page(version_id: str, profile: str, page: int, hide: str = "",
                  movements: str = "source", head: str = "", texts: str = "printed",
                  instruments: str = "comma", rests: str = "source", reststyle: str = "bar",
                  device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        kind = drawn(row, asked_for(profile, hide, movements, head, texts, instruments, rests,
                                    reststyle))
        data = kept(version_id, kind, page) if page >= 1 else None
        if data is None:
            raise HTTPException(404, "There is no such page.")
        return Response(data, media_type="image/svg+xml", headers=forever)

    # ----------------------------------------------------------- markings

    def tree_of(version_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT musicxml_sha FROM versions WHERE id = ?",
                             (version_id,)).fetchone()
        return ET.parse(store.blob_path(row["musicxml_sha"])) if row else None

    def pages_said(version_id: str) -> list:
        """The sidecar's pages of a version: whose each is, in a piece of
        several printed parts."""
        with store.db(write=False) as db:
            row = db.execute("SELECT doubts_sha FROM versions WHERE id = ?", (version_id,)).fetchone()
        pages = json.loads(store.blob_path(row["doubts_sha"]).read_bytes()).get("pages") if row else None
        return [p for p in pages if isinstance(p, dict)] if isinstance(pages, list) else []

    def maps_between(old: str, new: str) -> dict[str, list[int | None]]:
        def make():
            a, b = tree_of(old), tree_of(new)
            if a is None or b is None:
                return {old: []}
            apart = part_maps.places(a, b, pages_said(old), pages_said(new))
            return {old: bar_map(a, b)} if apart is None else part_maps.sent(old, apart)
        return maps.get((old, new), make)
    app.state.maps_between = maps_between

    def described(row, device: auth.Device) -> dict:
        return {"id": row["id"], "seq": row["seq"], "kind": row["kind"], "label": row["label"],
                "surface": row["surface"], "page": row["page"], "at": row["at"],
                "added": json.loads(row["added_json"]), "removed": json.loads(row["removed_json"]),
                "state": row["state"], "mine": row["device_id"] == device.id}

    def held(db, piece_id: str, rows) -> dict:
        """The markings these rows name that are off the page now: what a
        device needs to show one again when a row is undone or redone while
        the server cannot be reached."""
        named = sorted({i for row in rows if row["state"] != "dropped"
                        for i in json.loads(row["added_json"]) + json.loads(row["removed_json"])})
        out = {}
        for start in range(0, len(named), 500):
            lot = named[start:start + 500]
            for found in db.execute(
                    f"SELECT id, body_json FROM annotations WHERE piece_id = ? AND removed = 1 "
                    f"AND id IN ({','.join('?' * len(lot))})", (piece_id, *lot)):
                out[found["id"]] = json.loads(found["body_json"])
        return out

    def history_of(db, piece_id: str, device: auth.Device, since: int) -> dict:
        """The rows of the history a device lacks: with `since` 0 the newest
        `HISTORY_PAGE` that were not dropped; otherwise every row that was
        added or changed its state after that cursor."""
        cursor = db.execute("SELECT COALESCE(MAX(rev), 0) FROM annotation_actions WHERE "
                            "piece_id = ?", (piece_id,)).fetchone()[0]
        if since <= 0:
            rows = db.execute("SELECT * FROM annotation_actions WHERE piece_id = ? AND "
                              "state != 'dropped' ORDER BY seq DESC LIMIT ?",
                              (piece_id, HISTORY_PAGE + 1)).fetchall()
            more, rows = len(rows) > HISTORY_PAGE, list(reversed(rows[:HISTORY_PAGE]))
        else:
            rows = db.execute("SELECT * FROM annotation_actions WHERE piece_id = ? AND rev > ? "
                              "ORDER BY seq", (piece_id, since)).fetchall()
            more = None
        out = {"cursor": cursor, "actions": [described(r, device) for r in rows],
               "held": held(db, piece_id, rows)}
        if more is not None:
            out["more"] = more
        return out

    def state(piece_id: str, after: int, version: str | None, device: auth.Device | None = None,
              history: int | None = None) -> dict:
        """What a device that has seen everything up to `after` lacks."""
        with store.db(write=False) as db:
            cursor = db.execute("SELECT COALESCE(MAX(seq), 0) FROM annotation_ops WHERE "
                                "piece_id = ?", (piece_id,)).fetchone()[0]
            if after <= 0:
                rows = db.execute("SELECT body_json FROM annotations WHERE piece_id = ? AND "
                                  "removed = 0 ORDER BY created", (piece_id,)).fetchall()
                removed = []
            else:
                # Every marking something happened to since, as it is now: a
                # marking taken off and put back since is on the page.
                touched = db.execute(
                    "SELECT a.id, a.body_json, a.removed FROM annotations a WHERE a.piece_id = ? "
                    "AND a.id IN (SELECT annotation_id FROM annotation_ops WHERE piece_id = ? "
                    "AND seq > ?) ORDER BY a.created", (piece_id, piece_id, after)).fetchall()
                rows = [(r["body_json"],) for r in touched if not r["removed"]]
                removed = [r["id"] for r in touched if r["removed"]]
            others = [r[0] for r in db.execute(
                "SELECT DISTINCT version_id FROM annotations WHERE piece_id = ? AND removed = 0 "
                "AND surface = 'score' AND version_id IS NOT NULL", (piece_id,))]
            past = (history_of(db, piece_id, device, history)
                    if history is not None and device is not None else None)
        out = {"cursor": cursor, "added": [json.loads(r[0]) for r in rows], "removed": removed}
        if past is not None:
            out["history"] = past
        if version:
            # Where the bars of every version that carries a marking are in
            # the version being shown (of several printed parts, each
            # staff's own besides: `part_maps.sent`).
            out["maps"] = {key: bars for old in others if old != version
                           for key, bars in maps_between(old, version).items()}
        return out

    @app.get("/api/pieces/{piece_id}/annotations")
    def annotations(piece_id: str, after: int = 0, version: str | None = None,
                    history: int | None = None, device: auth.Device = Depends(require_device)):
        """The markings on a piece: everything (`after` 0) or what has
        happened since a cursor.  With `version`, also where the bars of the
        other versions that carry markings are in that one.  With `history`,
        also the rows of the history since that cursor (0: the newest)."""
        piece_row(device, piece_id)
        if version and version_row(device, version)["piece_id"] != piece_id:
            raise HTTPException(404, "This piece has no such version.")
        return state(piece_id, after, version, device, history)

    @app.get("/api/pieces/{piece_id}/history")
    def older_history(piece_id: str, before: int, device: auth.Device = Depends(require_device)):
        """The rows of the history before one a device already has, newest
        `HISTORY_PAGE` of them, oldest first."""
        piece_row(device, piece_id)
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM annotation_actions WHERE piece_id = ? AND seq < ? "
                              "AND state != 'dropped' ORDER BY seq DESC LIMIT ?",
                              (piece_id, before, HISTORY_PAGE + 1)).fetchall()
            more, rows = len(rows) > HISTORY_PAGE, list(reversed(rows[:HISTORY_PAGE]))
            return {"actions": [described(r, device) for r in rows], "more": more,
                    "held": held(db, piece_id, rows)}

    @app.post("/api/pieces/{piece_id}/annotations")
    def push(piece_id: str, body: Push, device: auth.Device = Depends(require_device)):
        """Add and remove markings, and get back what this device lacks.

        Safe to send twice: a marking already there is not added again, and
        one already removed is not removed again, so a device that did not
        hear the answer sends the same list once more.
        """
        piece_row(device, piece_id)
        if len(body.ops) > MAX_OPS:
            raise HTTPException(413, "Too many markings at once; send them in smaller lots.")
        if body.version and version_row(device, body.version)["piece_id"] != piece_id:
            raise HTTPException(404, "This piece has no such version.")
        adds = []
        for op in body.ops:
            what = op.get("op")
            try:
                if what == "add":
                    adds.append(checked(op.get("annotation")))
                elif what == "action":
                    op["action"] = checked_action(op.get("action"))
                elif what == "state":
                    if not isinstance(op.get("id"), str) or op.get("state") not in STATES:
                        raise ValueError("A row of the history is done, undone or dropped.")
                elif what not in ("remove", "restore") or not isinstance(op.get("id"), str):
                    raise ValueError("A marking is added, removed or put back.")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        now = time.time()
        with store.db() as db:
            mine = {r[0] for r in db.execute("SELECT id FROM versions WHERE piece_id = ?",
                                             (piece_id,))}
            for marking in adds:
                anchor = marking["anchor"]
                if anchor["surface"] == "score" and anchor["version"] not in mine:
                    raise HTTPException(422, "A marking names a version this piece does not have.")
            events.fill(db, piece_id, store)

            def next_rev() -> int:
                return db.execute("SELECT COALESCE(MAX(rev), 0) + 1 FROM annotation_actions "
                                  "WHERE piece_id = ?", (piece_id,)).fetchone()[0]

            for op in body.ops:
                if op["op"] == "action":
                    action = op["action"]
                    db.execute(
                        "INSERT OR IGNORE INTO annotation_actions (id, piece_id, account_id, "
                        "device_id, kind, label, surface, page, added_json, removed_json, at, "
                        "state, rev) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (action["id"], piece_id, device.account_id, device.id, action["kind"],
                         action["label"], action["surface"], action["page"],
                         json.dumps(action["added"]), json.dumps(action["removed"]), now, "done",
                         next_rev()))
                elif op["op"] == "state":
                    # A dropped row stays dropped: something was done after it.
                    moved = db.execute(
                        "UPDATE annotation_actions SET state = ?, rev = ? WHERE id = ? "
                        "AND piece_id = ? AND state != ? AND state != 'dropped'",
                        (op["state"], next_rev(), op["id"], piece_id, op["state"])).rowcount
                    if moved and op["state"] in ("done", "undone"):
                        label = db.execute("SELECT label FROM annotation_actions WHERE id = ?",
                                           (op["id"],)).fetchone()[0]
                        events.record(db, piece_id, device.id, "drawing",
                                      (f"Undid: {label}" if op["state"] == "undone"
                                       else f"Did again: {label}"))
                elif op["op"] == "restore":
                    # Put back under its own id: only ever by undoing or
                    # redoing a row of the history.  The marking itself is as
                    # it was drawn; nothing about it can be changed this way.
                    done = db.execute("UPDATE annotations SET removed = 0, removed_at = NULL, "
                                      "removed_by = NULL WHERE id = ? AND piece_id = ? AND "
                                      "removed = 1", (op["id"], piece_id))
                    if done.rowcount:
                        db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                                   "VALUES (?,?,?,?)", (piece_id, op["id"], "restore", now))
                elif op["op"] == "add":
                    marking = op["annotation"]
                    anchor = marking["anchor"]
                    done = db.execute(
                        "INSERT OR IGNORE INTO annotations (id, piece_id, account_id, surface, "
                        "version_id, layer, body_json, device_id, created) VALUES "
                        "(?,?,?,?,?,?,?,?,?)",
                        (marking["id"], piece_id, device.account_id, anchor["surface"],
                         anchor.get("version"), marking["layer"], json.dumps(marking),
                         device.id, now))
                    if done.rowcount:
                        db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                                   "VALUES (?,?,?,?)", (piece_id, marking["id"], "add", now))
                else:
                    done = db.execute(
                        "UPDATE annotations SET removed = 1, removed_at = ?, removed_by = ? "
                        "WHERE id = ? AND piece_id = ? AND removed = 0",
                        (now, device.id, op["id"], piece_id))
                    if done.rowcount:
                        db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                                   "VALUES (?,?,?,?)", (piece_id, op["id"], "remove", now))
        return state(piece_id, body.after, body.version, device, body.history)

    # ---------------------------------------------------------- set lists

    def titles(device: auth.Device) -> dict[str, dict]:
        with store.db(write=False) as db:
            return {r["id"]: {"title": r["title"], "current_version_id": r["current_version_id"]}
                    for r in db.execute("SELECT id, title, current_version_id FROM pieces "
                                        "WHERE account_id = ?", (device.account_id,))}

    def describe(row, known: dict[str, dict]) -> dict:
        items = []
        for item in json.loads(row["items_json"]):
            piece = known.get(item["piece_id"])
            # An entry whose piece is gone is said, not hidden.
            items.append({**item, "title": piece["title"] if piece else None,
                          "current_version_id": piece["current_version_id"] if piece else None,
                          "missing": piece is None})
        return {"id": row["id"], "name": row["name"], "created": row["created"],
                "updated": row["updated"], "revision": row["revision"], "items": items}

    def setlist_row(device: auth.Device, setlist_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM setlists WHERE id = ? AND account_id = ?",
                             (setlist_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such set list.")
        return row

    def chosen_id(wanted: str | None) -> str:
        """A device with no network names what it makes, and sends it when it
        can.  Sent twice (the first answer was lost) it is still one."""
        if wanted is None:
            return store.new_id()
        if not _ID.match(wanted):
            raise HTTPException(422, "That is not an id a set list can have.")
        return wanted

    def there(device: auth.Device, setlist_id: str) -> bool:
        with store.db(write=False) as db:
            row = db.execute("SELECT account_id FROM setlists WHERE id = ?",
                             (setlist_id,)).fetchone()
        if row is not None and row["account_id"] != device.account_id:
            raise HTTPException(409, "That id is taken.")
        return row is not None

    def named(name: str | None) -> str:
        name = (name or "").strip()
        if not name:
            raise HTTPException(422, "A set list needs a name.")
        if len(name) > 200:
            raise HTTPException(422, "That name is too long.")
        return name

    def entries(device: auth.Device, items: list[dict]) -> str:
        try:
            cleaned = clean_items(items)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        known = titles(device)
        if any(item["piece_id"] not in known for item in cleaned):
            raise HTTPException(422, "A set list names a piece that is not in the library.")
        return json.dumps(cleaned)

    @app.get("/api/setlists")
    def setlists(device: auth.Device = Depends(require_device)):
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM setlists WHERE account_id = ? ORDER BY updated DESC",
                              (device.account_id,)).fetchall()
        known = titles(device)
        return [describe(row, known) for row in rows]

    @app.post("/api/setlists")
    def create_setlist(body: SetlistBody, device: auth.Device = Depends(require_device)):
        name, items = named(body.name), entries(device, body.items or [])
        fresh, now = chosen_id(body.id), time.time()
        if there(device, fresh):
            return describe(setlist_row(device, fresh), titles(device))
        with store.db() as db:
            db.execute("INSERT INTO setlists (id, account_id, name, items_json, created, updated) "
                       "VALUES (?,?,?,?,?,?)", (fresh, device.account_id, name, items, now, now))
        return describe(setlist_row(device, fresh), titles(device))

    @app.get("/api/setlists/{setlist_id}")
    def get_setlist(setlist_id: str, device: auth.Device = Depends(require_device)):
        return describe(setlist_row(device, setlist_id), titles(device))

    @app.put("/api/setlists/{setlist_id}")
    def change_setlist(setlist_id: str, body: SetlistBody,
                       device: auth.Device = Depends(require_device)):
        """Rename a set list, or replace its entries (order, notes).  The
        whole list is sent and the last one sent stands."""
        setlist_row(device, setlist_id)
        name = named(body.name) if body.name is not None else None
        items = entries(device, body.items) if body.items is not None else None
        with store.db() as db:
            if name is not None:
                db.execute("UPDATE setlists SET name = ? WHERE id = ?", (name, setlist_id))
            if items is not None:
                db.execute("UPDATE setlists SET items_json = ? WHERE id = ?", (items, setlist_id))
            db.execute("UPDATE setlists SET updated = ?, revision = revision + 1 WHERE id = ?",
                       (time.time(), setlist_id))
        return describe(setlist_row(device, setlist_id), titles(device))

    @app.post("/api/setlists/{setlist_id}/duplicate")
    def duplicate_setlist(setlist_id: str, body: SetlistBody | None = None,
                          device: auth.Device = Depends(require_device)):
        row = setlist_row(device, setlist_id)
        items = [{**item, "id": store.new_id()} for item in json.loads(row["items_json"])]
        fresh, now = chosen_id(body.id if body else None), time.time()
        if there(device, fresh):
            return describe(setlist_row(device, fresh), titles(device))
        with store.db() as db:
            db.execute("INSERT INTO setlists (id, account_id, name, items_json, created, updated) "
                       "VALUES (?,?,?,?,?,?)", (fresh, device.account_id,
                                                f"{row['name']} (copy)"[:200], json.dumps(items),
                                                now, now))
            # A copy plays as the list it was copied from does.
            db.execute("INSERT INTO viewer_settings (account_id, scope, target, body_json, "
                       "updated) SELECT account_id, scope, ?, body_json, ? FROM viewer_settings "
                       "WHERE account_id = ? AND scope = 'setlist' AND target = ?",
                       (fresh, now, device.account_id, setlist_id))
        return describe(setlist_row(device, fresh), titles(device))

    @app.delete("/api/setlists/{setlist_id}", status_code=204)
    def delete_setlist(setlist_id: str, device: auth.Device = Depends(require_device)):
        setlist_row(device, setlist_id)
        with store.db() as db:
            db.execute("DELETE FROM setlists WHERE id = ?", (setlist_id,))
            db.execute("DELETE FROM viewer_settings WHERE scope = 'setlist' AND target = ?",
                       (setlist_id,))
        return Response(status_code=204)

    # ------------------------------------------------- how the viewer behaves

    @app.get("/api/viewer-settings")
    def viewer_settings(device: auth.Device = Depends(require_device)):
        """Every level's settings, in one answer: there are few, and a device
        about to play wants them all at once."""
        out: dict = {"common": {}, "setlists": {}, "pieces": {}}
        with store.db(write=False) as db:
            for row in db.execute("SELECT scope, target, body_json FROM viewer_settings "
                                  "WHERE account_id = ?", (device.account_id,)):
                values = json.loads(row["body_json"])
                if row["scope"] == "common":
                    out["common"] = values
                elif row["scope"] in ("setlist", "piece"):
                    out[row["scope"] + "s"][row["target"]] = values
        return out

    def keep_settings(device: auth.Device, scope: str, target: str, body) -> dict:
        try:
            values = clean_settings(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with store.db() as db:
            if values:
                db.execute("INSERT INTO viewer_settings (account_id, scope, target, body_json, "
                           "updated) VALUES (?,?,?,?,?) ON CONFLICT (account_id, scope, target) "
                           "DO UPDATE SET body_json = excluded.body_json, "
                           "updated = excluded.updated",
                           (device.account_id, scope, target, json.dumps(values), time.time()))
            else:
                # Nothing set here: the level inherits everything again.
                db.execute("DELETE FROM viewer_settings WHERE account_id = ? AND scope = ? "
                           "AND target = ?", (device.account_id, scope, target))
        return values

    @app.put("/api/viewer-settings/common")
    def set_common(body: dict = Body(...), device: auth.Device = Depends(require_device)):
        """The settings every piece starts from.  The whole level is sent;
        what is left out goes back to the built-in value."""
        return keep_settings(device, "common", "", body)

    @app.put("/api/viewer-settings/setlist/{setlist_id}")
    def set_for_setlist(setlist_id: str, body: dict = Body(...),
                        device: auth.Device = Depends(require_device)):
        setlist_row(device, setlist_id)
        return keep_settings(device, "setlist", setlist_id, body)

    @app.put("/api/viewer-settings/piece/{piece_id}")
    def set_for_piece(piece_id: str, body: dict = Body(...),
                      device: auth.Device = Depends(require_device)):
        piece_row(device, piece_id)
        return keep_settings(device, "piece", piece_id, body)
