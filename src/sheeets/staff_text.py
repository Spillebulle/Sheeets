"""The words printed above and below the staff, written where the page has them.

Tempo words and metronome marks, "rit." and "accel.", how to play ("l.v",
"medium hard mallets."), what to play it on ("To Perc.", "Tam-tam"): an engine
returns none of them, and a part read without them is not the part.  A
percussionist proofreading their own part said so first of everything that
was missing (`NOTES.md`, "Words above and below the staff").

Two things have to be known of each text, and they come from two witnesses:

*   **What it says** comes from the file itself where the scan is a PDF made
    by a notation program: the PDF carries every word with its place, its
    font and its size, exactly.  A scan has no such layer (`read_pdf` returns
    None) and its words are read off the picture by `scan_text`, which says of
    each whether it may be written; what may not is offered here, at its bar,
    as a doubt, and is not put in the file.
*   **Which bar it stands over** comes from the first engine's own reading
    of the page: the box of every bar it saw, lined up with the bars of the
    file it wrote (`witness.tokens_by_bar`, in part where the page does not
    line up whole).  A text over a bar that reading cannot name is *not*
    written: it is listed with the line it stands on, as a rehearsal letter
    is.  A text in the wrong bar is worse than none.

What is written is what the page prints: the words as spelled, bold where the
page's are bold and italic where they are italic, above or below as they
stand, a metronome mark as a `<metronome>` with the words round it kept
("c.", "(in 8)").  What is left alone, because something else already says
it or because it is not this: the title, names, the part's name and a
movement's heading (`front_read`), the tempo word front matter put over a
movement's first bar, bar numbers and anything else that is only digits,
dynamics and every other sign set in a music font, lyrics, chord symbols.
Rehearsal letters are `marks.py`'s; one it could not place and the PDF
carries is put in here, under the same rule.

Pure functions over a tree, the page's lines and the readings; `read_pdf` is
the one that touches the file.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import front_matter, instruments, marks, vector, witness
from .recognize.engines import opens_line, systems_from_reading

KIND = "staff-text"
ID = "text-"                    # <direction id="text-<kind>-<n>">: what `write` put in
KINDS = ("tempo", "expression", "instrument")

# How far from its staff a text may stand, in staff spaces, and still be that
# staff's; a line set directly over one that is, is too (a tempo marking of
# three lines).  Measured on the first real part, six pages: the furthest
# plain line that is the music's on its own stands 5.2 spaces off its staff,
# and the nearest plain line that is not (the page's running header) 14.2.
FRAMED = 0.15          # of the type's size: how far a text's box may stand out of the frame round its letters
REACH = 5.5
# A tempo, set bold, is printed over everything else its bar has, a rehearsal
# letter's box included: on the same part they stand up to 8.5 spaces off on
# their own (two further ones are level with or over another).  A movement's
# heading stands as near (7.0) and is known by front matter having taken it,
# not by where it is.
REACH_TEMPO = 8.5
BETWEEN = 14.0                  # further from the staff under it than words between two stand
MIDWAY = 0.7                    # off a picture, one staff is nearer only by more than this
ALIKE = 0.7                     # an engine's reading of the same words: 0.75 the one seen
STACK = 4                       # lines one over the other
# A text's own left edge stands a little left of what it is over.
NUDGE = 2.0                     # staff spaces
HEAD = 4.0                      # the same for a metronome mark and what is set flush with it

_MUSIC_FONTS = ("emmentaler", "feta", "bravura", "maestro", "petrucci", "opus", "leland",
                "sonata", "gonville", "musejazz", "petaluma", "finale", "november",
                "inkpen", "helsinki", "reprise", "jazz", "engraver", "norfolk", "pori",
                "musicalsymbols", "mscore", "gootville", "smufl")
# The note of a metronome mark, as music text fonts spell it: the letters of
# the fonts that follow Sonata's layout (Opus, Maestro, Petrucci, ...), and
# SMuFL's code points (Bravura Text, Leland Text, ...).
_UNITS = {"w": "whole", "h": "half", "q": "quarter", "e": "eighth", "x": "16th",
          "": "whole", "": "half", "": "half", "": "quarter",
          "": "quarter", "": "eighth", "": "eighth", "": "16th",
          "": "16th", "": "whole", "": "half", "": "half",
          "": "quarter", "": "quarter", "": "eighth", "": "eighth",
          "": "16th", "": "16th", "\U0001d15d": "whole", "\U0001d15e": "half",
          "♩": "quarter", "\U0001d15f": "quarter", "♪": "eighth",
          "\U0001d160": "eighth", "\U0001d161": "16th"}
_DOTS = {".", "k", "", "", "\U0001d16d"}
_SHOWN = {"whole": "\U0001d15d", "half": "\U0001d15e", "quarter": "♩",
          "eighth": "♪", "16th": "\U0001d161"}
_QUARTERS = {"whole": Fraction(4), "half": Fraction(2), "quarter": Fraction(1),
             "eighth": Fraction(1, 2), "16th": Fraction(1, 4)}
NOTE = "￼"                 # where a line's metronome note stands, in its text

_TEMPO_WORDS = (
    "grave", "largo", "larghetto", "lento", "adagio", "adagietto", "andante", "andantino",
    "moderato", "allegretto", "allegro", "vivace", "vivo", "presto", "prestissimo",
    "maestoso", "tempo", "rit", "ritard", "ritardando", "riten", "ritenuto", "rall",
    "rallentando", "accel", "accelerando", "string", "stringendo", "allarg", "allargando",
    "rubato", "mosso", "slow", "slower", "slowly", "fast", "faster", "quick", "quickly",
    "lively", "brisk", "march", "marcia", "swing", "calando", "morendo", "smorzando",
    "langsam", "schnell", "lebhaft", "lent", "vif", "animato", "agitato", "doppio",
    "sostenuto", "tranquillo", "pesante", "freely", "broadly", "steady", "hold", "back")
_TO_AN_INSTRUMENT = re.compile(r"^\(?\s*(to|take|change to|muta in|switch to|pick up|"
                               r"prendre|nimmt)\b", re.I)
_FOOT = re.compile(r"©|\(c\)|copyright|rights reserved|www\.|https?:|@"
                   r"|\bis[mbs]n\b|\border\s*(?:no|num|nr)|\bordren", re.I)
# The same under a page's last staff, where a line is the music's or the page's
# own small print: a web address, an order number, a year a copyist signs with.
_SMALL_PRINT = re.compile(_FOOT.pattern + r"|all rights|\.(?:com|no|net|org|de|dk)\b|\b(?:19|20)\d\d\b", re.I)
_ABOUT = re.compile(rf"^\s*(?:(?:c|ca|circa|approx)\.?\s*)?{NOTE}", re.I)
# How the beats of a bar are grouped, printed over it: "2+2+3" over a 7/8
# (2026-12-08, the owner's second part, four bars, all left out as digits).
_GROUPING = re.compile(r"^\(?\d(?:\s*\+\s*\d)+\)?$")
_REHEARSAL = re.compile(r"^(?:[A-Z]{1,2}|[A-Z]\d)$")
_CHORD = re.compile(r"^[A-G][#b♯♭]?(?:maj|min|m|M|dim|aug|sus|add|°|ø|\+|-|Δ)?\d{0,2}"
                    r"(?:[#b♯♭]\d{1,2}|sus\d?|add\d{1,2}|\(\S{1,6}\))*(?:/[A-G][#b♯♭]?)?$")
_METRONOME = re.compile(
    rf"^(?P<before>.*?)\s*{NOTE}(?P<dot>\.?)\s*=\s*(?P<about>(?:c|ca|circa|approx)\.?\s*)?"
    r"(?P<count>\d{2,3}(?:\s*[-–—]\s*\d{2,3})?)\s*(?P<after>.*)$", re.I)
# "(dotted half) = (quarter)": the beat of the old time is so long in the new.
# The second note stands in the line's text as it is shown.
_LIKE = re.compile(
    rf"^(?P<before>.*?)\s*{NOTE}(?P<dot>\.?)\s*=\s*"
    rf"(?P<like>{'|'.join(_SHOWN.values())})\s?(?P<likedot>\.?)(?P<after>.*)$")
# One publisher's text font has the notes where others have these letters.
_AS_LETTERS = {"Œ": "♩", "‰": "♪", "Ó": "\U0001d15e"}


@dataclass
class Printed:
    """One line of words as the PDF has it."""

    text: str                             # a metronome's note is `NOTE`
    box: tuple[float, float, float, float]   # pixels of the page at the dpi read
    size: float                           # of its type, pixels
    bold: bool = False
    italic: bool = False
    boxed: bool = False                   # a frame is drawn round it
    unit: str = ""                        # the metronome's note: "quarter", ...
    dotted: bool = False
    under: "Printed | None" = None        # a metronome mark set under these words
    scanned: bool = False                 # read off a picture (`scan_text`)
    unsure: str = ""                      # why it is only offered; "" for what may be written
    plain_words: bool = False             # surely read, and no word of it is a tempo's
    mark: bool = False                    # a number that is a rehearsal mark (`numbers_marked`)
    round: bool = False                   # its frame is a circle
    listed: bool = False                  # a name of the part's own list of instruments, in a frame


@dataclass
class Bar:
    """A bar the first engine saw on a page: where, and which bar of the
    file it is where that is known."""

    box: tuple[float, float, float, float]
    row: int | None = None                # which staff of the page's, from the top
    measure: int | None = None            # index in the file
    tokens: list[dict] = field(default_factory=list)


@dataclass
class Placed:
    """A text with what was made of it."""

    printed: Printed
    kind: str                             # one of KINDS, or "rehearsal"
    above: bool = True
    row: int | None = None
    measure: int | None = None            # index in the file; None: not known
    onset: Fraction | None = None         # into its bar, in quarter notes
    written: bool = False
    why: str = ""                         # why it was not written
    staff: int | None = None              # which staff of its page, from the top


# ------------------------------------------------------------ the PDF's words


def _sideways(line: Printed) -> bool:
    """Whether the words run up the margin, as a shop's line about who bought
    the copy does: no marking for a player is printed so."""
    x0, y0, x1, y1 = line.box
    return len(line.text) > 4 and y1 - y0 > 3 * (x1 - x0)


def _is_music(font: str) -> bool:
    low = font.casefold()
    return any(name in low for name in _MUSIC_FONTS)


#: Of a font's characters on a page, as many are letters or digits where it is
#: one for words: 0.5 the least of the owner's drawn pieces (a font used for
#: numbers in brackets), 0.16 the most of one for music (2027-01-01).
LETTERED = 0.35
_SIGN_LETTERS = "œŒƒ"           # letters that stand for heads and rests in the older music fonts


def named_as_music(spans: Sequence[Mapping]) -> list[Mapping]:
    """A page's spans with a music font that goes by another name called one.

    A publisher's own ("Leonardo") is in no list of names, and its noteheads
    came out as 112 words over two parts ("œœœ‹").  What it is for shows in
    what it is used for: hardly a letter in it.  A font with code points of
    its own (U+F0xx) has no letters to show and is left to what reads those."""
    held: dict[str, Counter] = {}
    for span in spans:
        held.setdefault(span.get("font", ""), Counter()).update(
            c for c in span.get("text", "") if not c.isspace())
    signs = set()
    for font, count in held.items():
        many = sum(count.values())
        own = sum(n for c, n in count.items() if "\ue000" <= c <= "\uf8ff" or c == "\ufffd")
        letters = sum(n for c, n in count.items() if c.isalnum() and c not in _SIGN_LETTERS)
        if many >= 8 and 2 * own < many and letters < LETTERED * many and not _is_music(font):
            signs.add(font)
    return [{**span, "font": f"{span.get('font', '')} musicalsymbols"} if span.get("font", "") in signs else span
            for span in spans] if signs else list(spans)


def _is_bold(span: Mapping) -> bool:
    low = span.get("font", "").casefold()
    return bool(span.get("flags", 0) & 16) or any(w in low for w in ("bold", "black", "heavy"))


def _is_italic(span: Mapping) -> bool:
    low = span.get("font", "").casefold()
    return bool(span.get("flags", 0) & 2) or "italic" in low or "oblique" in low


def lines_of(spans: Sequence[Mapping], scale: float = 1.0,
             frames: Sequence[Sequence[float]] = (),
             rings: Sequence[Sequence[float]] = ()) -> list[Printed]:
    """A page's spans of text (pymupdf's: `text`, `font`, `size`, `flags`,
    `bbox`) gathered into the lines that were set as one.

    Words set together share a baseline to a hair and stand a word space
    apart; two texts that only happen to be level ("Slow (shine)" and the
    "rit." after it, 0.9 pt out and 0.8 of the type's size apart on the first
    real part) are two.  A metronome's note is set in a music font between
    the words on either side of it and is put back between them.
    """
    words = [s for s in spans if s.get("text", "").strip() and not _is_music(s.get("font", ""))]
    notes = [s for s in spans if _is_music(s.get("font", ""))
             and s.get("text", "").strip()[:1] in _UNITS and len(s["text"].strip()) <= 2]
    groups: list[list[Mapping]] = []
    for span in sorted(words, key=lambda s: (round(s["bbox"][1], 1), s["bbox"][0])):
        size = span["size"]
        for group in groups:
            last = group[-1]
            level = (abs(last["bbox"][1] - span["bbox"][1]) < 0.06 * size
                     and abs(last["bbox"][3] - span["bbox"][3]) < 0.06 * size)
            if level and -0.2 * size < span["bbox"][0] - last["bbox"][2] < 0.6 * size \
                    and abs(last["size"] - size) < 0.05 * size:
                group.append(span)
                break
        else:
            groups.append([span])

    def said(group: Sequence[Mapping]) -> str:
        text = group[0]["text"]
        for before, span in zip(group, group[1:]):
            apart = span["bbox"][0] - before["bbox"][2] > 0.1 * span["size"]
            spaced = text.endswith(" ") or span["text"].startswith(" ")
            text += (" " if apart and not spaced else "") + span["text"]
        return text

    pieces = [{"text": said(g), "x0": min(s["bbox"][0] for s in g),
               "y0": min(s["bbox"][1] for s in g), "x1": max(s["bbox"][2] for s in g),
               "y1": max(s["bbox"][3] for s in g), "size": max(s["size"] for s in g),
               "bold": all(_is_bold(s) for s in g), "italic": all(_is_italic(s) for s in g),
               "unit": "", "dotted": False} for g in groups]
    for note in notes:
        x0, y0, x1, y1 = note["bbox"]
        size = note["size"]
        level = lambda p: min(p["y1"], y1) - max(p["y0"], y0) > 0.4 * (y1 - y0)   # noqa: E731
        after = next((p for p in pieces if level(p) and p["text"].lstrip().startswith("=")
                      and -0.3 * size < p["x0"] - x1 < 0.8 * size and not p["unit"]), None)
        glyph = note["text"].strip()
        if after is None:           # the second of "(dotted half) = (quarter)"
            to = next((p for p in pieces if p["unit"] and level(p) and p["text"].rstrip().endswith("=")
                       and -0.3 * size < x0 - p["x1"] < 0.8 * size), None)
            if to is not None:
                to["text"] = f"{to['text'].rstrip()} {_SHOWN[_UNITS[glyph[0]]]}"                     + ("." if len(glyph) > 1 and glyph[1:] in _DOTS else "")
                to["x1"] = max(to["x1"], x1)
            continue
        after["unit"], after["dotted"] = _UNITS[glyph[0]], glyph[1:] in _DOTS and len(glyph) > 1
        after["text"] = NOTE + " " + after["text"].lstrip()
        # the words before the note are set with the "=" after it: the same
        # type on the same baseline.  A rehearsal letter beside a metronome
        # mark came back as "A ♩ = 54" before this was asked.
        before = next((p for p in pieces if p is not after and not p["unit"]
                       and abs(p["y0"] - after["y0"]) < 0.06 * size
                       and abs(p["size"] - after["size"]) < 0.05 * size
                       and p["bold"] == after["bold"]
                       and -0.3 * size < x0 - p["x1"] < 0.8 * size), None)
        after["x0"] = min(after["x0"], x0)
        if before is not None:
            after["text"] = before["text"].rstrip() + " " + after["text"]
            for key in ("x0", "y0"):
                after[key] = min(after[key], before[key])
            after["bold"] = after["bold"] and before["bold"]
            after["italic"] = after["italic"] and before["italic"]
            pieces.remove(before)
    # A sign inside a sentence ("Random accents (note) of no more than mp,
    # not with tuba line.") is set in a music font between two runs of
    # words: the words either side are one line, with the sign said.
    signs = [s for s in spans if _is_music(s.get("font", "")) and s.get("text", "").strip()]
    for sign in sorted(signs, key=lambda s: s["bbox"][0]):
        x0, y0, x1, y1 = sign["bbox"]
        glyph = sign["text"].strip()
        if glyph and all(c in "pmfszr" for c in glyph):
            said_as = glyph
        elif glyph[:1] in _UNITS and len(glyph) <= 2:
            said_as = _SHOWN[_UNITS[glyph[0]]]
        else:
            continue
        level = lambda p: min(p["y1"], y1) - max(p["y0"], y0) > 0.4 * (y1 - y0)   # noqa: E731
        left = next((p for p in pieces if level(p) and not p["unit"]
                     and -0.3 * p["size"] < x0 - p["x1"] < 0.6 * p["size"]), None)
        right = next((p for p in pieces if p is not left and level(p) and not p["unit"]
                      and -0.3 * p["size"] < p["x0"] - x1 < 0.6 * p["size"]), None)
        if left is None or right is None or abs(left["y0"] - right["y0"]) > 0.06 * left["size"]:
            continue
        gap = "" if left["text"].rstrip().endswith("(") else " "
        close = "" if right["text"].lstrip()[:1] in ").,;:" else " "
        left["text"] = left["text"].rstrip() + gap + said_as + close + right["text"].lstrip()
        left["x1"], left["y1"] = right["x1"], max(left["y1"], right["y1"])
        pieces.remove(right)
    # The lines inside one drawn frame are one text.
    for frame in [*frames, *rings]:
        # A text's box goes from the top of its type to the foot, higher than its
        # letters: the frame round one bar number lay 0.501 pt inside it, and
        # the number was taken out as not printed (2027-01-01).
        inside = [p for p in pieces if frame[0] <= p["x0"] + 0.5 and frame[2] >= p["x1"] - 0.5
                  and frame[1] <= p["y0"] + max(0.5, FRAMED * p["size"])
                  and frame[3] >= p["y1"] - max(0.5, FRAMED * p["size"])]
        if not inside or frame[3] - frame[1] > (len(inside) + 1.5) * 1.6 * inside[0]["size"] \
                or frame[2] - frame[0] > max(p["x1"] for p in inside) - min(
                    p["x0"] for p in inside) + 4 * inside[0]["size"]:
            continue
        inside.sort(key=lambda p: (p["y0"], p["x0"]))
        first = inside[0]
        first["text"] = " ".join(p["text"].strip() for p in inside)
        first["x1"] = max(p["x1"] for p in inside)
        first["y1"] = max(p["y1"] for p in inside)
        first["framed"] = True
        first["round"] = frame in rings
        for other in inside[1:]:
            pieces.remove(other)
    out = []
    for p in pieces:
        text = " ".join(p["text"].replace(" ", " ").split())
        if NOTE not in text:
            # a note already in the words, as a text font's own character
            text = re.sub(r"[Œ‰Ó](?=\s?\.?\s*=\s*[\dŒ‰Ó♩♪])", lambda m: _AS_LETTERS[m.group()], text)
            text = re.sub(r"(?<=[♩♪\U0001d15e.=])(\s*=?\s*)([Œ‰Ó])", lambda m: m[1] + _AS_LETTERS[m[2]]
                          if "=" in text[:m.end(1)] else m[0], text)
            found = next((c for c in text if c in _UNITS and not c.isascii()), None)
            if found and re.search(re.escape(found) + r"\.?\s*=", text):
                p["unit"], text = _UNITS[found], text.replace(found, NOTE, 1)
        box = (p["x0"], p["y0"], p["x1"], p["y1"])
        framed = bool(p.get("framed"))
        out.append(Printed(text, tuple(v * scale for v in box), p["size"] * scale,
                           p["bold"], p["italic"], framed, p["unit"], p["dotted"],
                           round=bool(p.get("round"))))
    out.sort(key=lambda line: (line.box[1], line.box[0]))
    kept: list[Printed] = []
    for line in out:                    # a shadowed heading is the same words twice
        if not any(o.text == line.text and abs(o.box[0] - line.box[0]) < o.size
                   and abs(o.box[1] - line.box[1]) < o.size for o in kept):
            kept.append(line)
    return kept


def read_pdf(source, index: int, dpi: float) -> list[Printed] | None:
    """The lines of words one page of a PDF carries as text, in pixels at
    `dpi`; None where it carries none that can be trusted: an image, or a
    scan with somebody's OCR laid under the picture (`front_read._pdf_lines`
    has the same rule)."""
    document = getattr(source, "_doc", None)
    if document is None:
        return None
    try:
        sheet = document[index]
        area = sheet.rect.width * sheet.rect.height
        for image in sheet.get_image_info():
            x0, y0, x1, y1 = image["bbox"]
            if (x1 - x0) * (y1 - y0) > 0.5 * area:
                return None
        spans = [span for block in sheet.get_text("dict").get("blocks", [])
                 for row in block.get("lines", []) if not sideways(row, sheet) for span in row.get("spans", [])]
        spans = named_as_music(spans)
        frames, rings = [], []
        for drawing in sheet.get_drawings():
            rect = drawing.get("rect")
            if rect is None or drawing.get("fill") and not drawing.get("color"):
                continue
            if 4 < rect.height < 60 and vector.ring(drawing.get("items", []), rect):
                rings.append((rect.x0, rect.y0, rect.x1, rect.y1))
                continue
            if 4 < rect.width < 0.6 * sheet.rect.width and 4 < rect.height < 60 and any(
                    item[0] in ("re", "qu") for item in drawing.get("items", [])) or (
                    4 < rect.width < 0.6 * sheet.rect.width and 4 < rect.height < 60
                    and sum(1 for item in drawing.get("items", []) if item[0] == "l") >= 4):
                frames.append((rect.x0, rect.y0, rect.x1, rect.y1))
    except Exception:
        return None
    lines = lines_of(spans, dpi / 72.0, frames, rings)
    return lines if any(any(c.isalpha() for c in line.text) for line in lines) else None


# ------------------------------------------------------------- what a line is


def _plain(text: str) -> str:
    return " ".join(text.casefold().replace(NOTE, " ").split())


def _letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def shown(line: Printed) -> str:
    """A line's words as a person reads them: the metronome's note drawn."""
    note = _SHOWN.get(line.unit, "♩") + ("." if line.dotted else "")
    text = line.text.replace(NOTE, note)
    return f"{text} {shown(line.under)}" if line.under is not None else text


def is_tempo(line: Printed) -> bool:
    words = re.findall(r"[^\W\d_]+", line.text.casefold())
    return bool(line.unit) or (line.under is not None) or any(
        w in _TEMPO_WORDS for w in words) or "a tempo" in line.text.casefold()


def _names_one(line: Printed) -> bool:
    return instruments.is_change(line.text) and not is_tempo(line)


def kind_of(line: Printed, instrument=None, bold_means_tempo: bool = False) -> str | None:
    """What a line of words beside the staff is, or None for what is not
    written here: digits (bar numbers, fingering, a count), a sign, a chord
    symbol.  `instrument` says whether words name an instrument
    (`front_read.instrument_in`)."""
    text = line.text.replace(NOTE, "").strip()
    if line.mark:
        return "rehearsal"
    if _GROUPING.match(text):
        return "expression"
    if sum(c.isalpha() for c in text) < 1 and not line.unit:
        return None
    if _REHEARSAL.match(text) and (line.boxed or line.bold):
        # "BD", "SD" in a frame: a change of instrument (`marks.shaped`)
        return "rehearsal" if marks.shaped(text) else (
            "instrument" if line.listed or instruments.is_change(text) else "expression")
    if len(_letters(text)) < 2 and not line.unit:
        return None
    if _CHORD.match(text) and not text.islower() and len(text) <= 9 and not line.unit \
            and text.casefold().rstrip(".") not in ("a", "do", "fine", "dim", "f", "c"):
        return None
    # Where a page sets some of its words bold, the bold ones are the tempo
    # and the headings over the system and the plain ones how and on what to
    # play: "Fast roll." in plain type is not a tempo.  Where nothing is
    # bold, the words themselves have to say.
    # A name in bold type is still a name: a publisher sets "Xylophone" and
    # "Tub. Bells" over the staff as bold as "Presto", and as tempi nothing
    # was played on them.
    if line.unit or line.under is not None or (line.bold if bold_means_tempo else is_tempo(line)) and not _names_one(line):
        return "tempo"
    if _TO_AN_INSTRUMENT.match(text) or instruments.is_change(text) or (instrument is not None and len(text.split()) <= 3
                                         and instrument(text.strip("()[] .:"))):
        return "instrument"
    return "expression"


# ------------------------------------------------------------ where a bar is


def _value(token: Mapping, name: str):
    return (token.get(name) or {}).get("v")


def _box(token: Mapping) -> tuple[float, float, float, float] | None:
    box = token.get("box")
    return tuple(float(v) for v in box) if box and len(box) == 4 else None


def bars_of(tree: ET.ElementTree, span, reading: Mapping) -> list[Bar]:
    """Every bar the first engine saw on a page, each with the file's bar it
    is where its reading lines up with the file (`witness.tokens_by_bar`; a
    bar left out there is here with no `measure`)."""
    staves = witness._staves(tree)
    parts = tree.getroot().findall("part")
    tokens = [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)]
    owner: dict[int, dict] = {}
    current = None
    held: dict[int, list[dict]] = {}
    for token in tokens:
        if _value(token, "cls") == "measure":
            current = token
            held[id(token)] = []
        elif current is not None:
            owner[id(token)] = current
            held[id(current)].append(token)
    named: dict[int, tuple[int, int]] = {}
    if staves and parts:
        on = witness.staves_on(staves, span)
        count = len(on) or 1
        printed = witness.read_bars(parts[0], span.first_measure, span.measures)
        systems = systems_from_reading(dict(reading), count)
        # Where the file states its own lines (the second engine's file does,
        # and so does the first's once its breaks are marked), they have to
        # be the reading's: the same bars in all, dealt out differently, would
        # name every bar after the first difference wrongly.
        measures = parts[0].findall("measure")
        own, size, last = [], 0, span.first_measure - 1
        for index in printed:
            # A bar put in at the head of a line has the line's break and is
            # not among `printed` (2027-01-01: seven words of a page listed as
            # over no known bar, after two signs were put in at lines' heads).
            if size and any("yes" in (mark.get("new-system"), mark.get("new-page"))
                            for k in range(last + 1, index + 1)
                            for mark in measures[k].findall("print")):
                own.append(size)
                size = 0
            size += 1
            last = index
        own.append(size)
        if systems and len(own) > 1 and own != list(systems):
            systems = None
            lines_differ = True
        else:
            lines_differ = False
        if systems and sum(systems) == len(printed):
            starts, at = [], 0
            for size in systems:
                starts.append(at)
                at += size
            line = bar = -1
            for token in tokens:
                if _value(token, "cls") != "measure":
                    continue
                if opens_line(token) or line < 0:
                    line, bar = line + 1, 0
                else:
                    bar += 1
                named[id(token)] = (line % count, printed[starts[line // count] + bar])
        elif not lines_differ:
            try:
                found = witness.tokens_by_bar(dict(reading), count, printed, on) or {}
            except Exception:
                found = {}
            for key, inside in found.items():
                if inside and id(inside[0]) in owner:
                    named[id(owner[id(inside[0])])] = key
    # Where each bar is.  A bar the reader made out with no box of its own
    # (19 of 54 on the first real page) lies between its neighbours: from the
    # bar before it to the barline that closes it.
    lines: list[list[dict]] = []
    for token in tokens:
        if _value(token, "cls") != "measure":
            continue
        if opens_line(token) or not lines:
            lines.append([])
        lines[-1].append(token)
    edge = max((b[2] for b in map(_box, tokens) if b is not None), default=0.0)
    out = []
    for line in lines:
        own = [_box(t) for t in line]
        closes = []
        for token in line:
            bars = [b for b in (_box(t) for t in held[id(token)]
                                if str(_value(t, "cls") or "").startswith("barLine"))
                    if b is not None]
            closes.append(bars[-1] if bars else None)
        tall = [b for b in closes if b is not None] or [b for b in own if b is not None]
        if not tall:
            continue
        tops, bottoms = sorted(b[1] for b in tall), sorted(b[3] for b in tall)
        top, bottom = tops[len(tops) // 2], bottoms[len(bottoms) // 2]
        # A token's box is looked up by its key, and a key can name a stray
        # box somewhere else on the page (one bar of the first real part's
        # second page was "at" the foot of it): a box off its line is no box.
        own = [b if b is not None and top <= (b[1] + b[3]) / 2 <= bottom else None for b in own]
        right = None
        for k, token in enumerate(line):
            inside = [b for b in map(_box, held[id(token)]) if b is not None]
            if own[k] is not None:
                left = own[k][0] if right is None else min(own[k][0], right)
            elif right is not None:
                left = right
            elif inside:
                left = min(b[0] for b in inside) - (bottom - top)
            else:
                continue
            if own[k] is not None:
                right = own[k][2]
            elif closes[k] is not None:
                right = (closes[k][0] + closes[k][2]) / 2
            elif k + 1 < len(line) and own[k + 1] is not None:
                right = own[k + 1][0]
            elif k + 1 == len(line):
                right = edge
            elif inside:
                right = max(b[2] for b in inside)
            else:
                right = None
                continue
            if right <= left:
                continue
            row, measure = named.get(id(token), (None, None))
            out.append(Bar((left, top, right, bottom), row, measure, held[id(token)]))
    return out


def staff_near(line: Printed, staves: Sequence[tuple[float, float]], over: bool = False
               ) -> tuple[int | None, bool, float]:
    """(which staff of the page a line stands at, whether over it, how far
    off in staff spaces).  With `over`, only a staff under the line is looked
    at: a tempo and a rehearsal letter are printed over their staff, and one
    at the top of a stack of lines is nearer the staff above it."""
    best: tuple[float, int, bool] | None = None
    middle = (line.box[1] + line.box[3]) / 2
    for k, (top, bottom) in enumerate(staves):
        space = (bottom - top) / 4 or 1.0
        above = middle < (top + bottom) / 2
        if over and not above:
            continue
        gap = ((top - line.box[3]) if above else (line.box[1] - bottom)) / space
        if best is None or abs(gap) < abs(best[0]):
            best = (gap, k, above)
    if best is None:
        return None, True, 0.0
    return best[1], best[2], best[0]


def bar_at(line: Printed, staff: tuple[float, float], bars: Sequence[Bar],
           rehearsal: bool = False, heads: bool = False) -> Bar | None:
    """The bar of a staff a line stands at.  A text's left edge says where
    it applies; a rehearsal letter is centred on the barline its bar starts
    at.  `heads`: the line is set flush over or under a metronome mark, and
    is at the start of a bar as that is."""
    top, bottom = staff
    space = (bottom - top) / 4 or 1.0
    # A metronome mark is set at the start of its bar, over the barline or
    # the time signature: on the first real part "Allegro (note) = 126"
    # starts 0.9 of a space left of the double barline its bar begins at.
    nudge = HEAD if (heads or line.unit or line.under is not None) else NUDGE
    at = (line.box[0] + line.box[2]) / 2 + 1.5 * space if rehearsal \
        else line.box[0] + nudge * space
    mine = sorted((bar for bar in bars
                   if top - 2 * space <= (bar.box[1] + bar.box[3]) / 2 <= bottom + 2 * space),
                  key=lambda bar: bar.box[0])
    for k, bar in enumerate(mine):
        if not bar.box[0] <= at < bar.box[2]:
            continue
        # A metronome mark with nothing of its bar left under it is the next
        # bar's, pushed left to clear what stands over the barline: on the
        # first real part "Slower. Pesante. (note) = 80" starts 4.5 spaces
        # before the bar it is the tempo of, over the end of a two-bar rest.
        if (heads or line.unit or line.under is not None) and not rehearsal \
                and k + 1 < len(mine) and abs(mine[k + 1].box[0] - bar.box[2]) < space:
            starts = [b[0] for b in (_box(t) for t in bar.tokens if str(
                _value(t, "cls") or "").startswith(("note_", "rest_"))) if b is not None]
            empty = not starts
            # an empty bar begins after the clef and signature a line opens with
            opens = max([b[2] for b in (_box(t) for t in bar.tokens if str(
                _value(t, "cls") or "").startswith(("clef", "keySig", "timeSig")))
                if b is not None and b[2] < (bar.box[0] + bar.box[2]) / 2] or [bar.box[0]])
            if (empty and line.box[0] > opens + 0.35 * (bar.box[2] - opens)) or (
                    starts and line.box[0] > max(starts) + space
                    and bar.box[2] - line.box[0] < 8 * space):
                return mine[k + 1]
        return bar
    return None


def _timed(measure: ET.Element, staff: int, divisions: int) -> list[tuple[Fraction, ET.Element]]:
    """(when in the bar, in quarter notes; the note) for every note and rest
    of one staff that starts a sound: a chord's first note only."""
    out, at = [], 0
    for child in measure:
        if child.tag == "backup":
            at -= int(child.findtext("duration") or 0)
        elif child.tag == "forward":
            at += int(child.findtext("duration") or 0)
        elif child.tag == "note":
            if child.find("chord") is None and child.find("grace") is None \
                    and int(child.findtext("staff") or 1) == staff:
                out.append((Fraction(at, divisions), child))
            if child.find("chord") is None and child.find("grace") is None:
                at += int(child.findtext("duration") or 0)
    return out


def _divisions(part: ET.Element, index: int) -> int:
    found = 1
    for measure in part.findall("measure")[:index + 1]:
        for node in measure.iter("divisions"):
            if (node.text or "").strip().isdigit():
                found = int(node.text)
    return max(found, 1)


def onset_under(line: Printed, bar: Bar, timed: Sequence[tuple[Fraction, ET.Element]]
                ) -> ET.Element | None:
    """The note of the file's bar a line stands at: where the engine saw as
    many notes and rests side by side as the file's bar has moments, the one
    the text starts at; otherwise the moment its place across the bar is
    nearest to.  The bar is what has to be right; within it this is the
    engraver's hint."""
    if not timed:
        return None
    moments = sorted({when for when, _ in timed})
    first = {when: note for when, note in reversed(timed)}
    space = (bar.box[3] - bar.box[1]) / 4 or 1.0
    at = line.box[0] + 0.3 * space
    heads = sorted((b[0] + b[2]) / 2 for b in (
        _box(t) for t in bar.tokens
        if str(_value(t, "cls") or "").startswith(("note_", "rest_", "mRest", "multiRest")))
        if b is not None)
    columns: list[float] = []
    for x in heads:
        if not columns or x - columns[-1] > 0.7 * space:
            columns.append(x)
    if len(columns) == len(moments):
        k = min(range(len(columns)), key=lambda i: (abs(columns[i] - at), i))
        # a text starts at its note or a little before it, not after
        if columns[k] < at - 1.5 * space and k + 1 < len(columns):
            k += 1
        return first[moments[k]]
    if len(moments) == 1 or not columns or at <= columns[0] + space:
        return first[moments[0]]
    share = (at - columns[0]) / max(bar.box[2] - columns[0], 1.0)
    length = moments[-1] + (moments[-1] - moments[-2])
    want = share * length
    return first[min(moments, key=lambda m: abs(m - want))]


# ------------------------------------------------------------------- writing


def _words(text: str, line: Printed) -> ET.Element:
    kind = ET.Element("direction-type")
    words = ET.SubElement(kind, "words")
    if line.bold:
        words.set("font-weight", "bold")
    # said either way: an engraver's own habit for words over a staff is
    # italics (Verovio's is), and the page's upright words came out slanted
    words.set("font-style", "italic" if line.italic else "normal")
    if line.boxed:
        words.set("enclosure", "rectangle")
    words.text = text
    return kind


def sideways(row: Mapping, sheet) -> bool:
    """A line of words that runs up or down the edge of an upright page: the
    shop's order number and who bought it, never the music's."""
    return not sheet.rotation and abs((row.get("dir") or (1.0, 0.0))[0]) < 0.5


def texts_like(unit: str, dotted: bool, like: str, like_dotted: bool, bold: bool = False) -> ET.Element:
    """"(dotted half) = (quarter)" as the file has it."""
    kind = ET.Element("direction-type")
    mark = ET.SubElement(kind, "metronome")
    if bold:
        mark.set("font-weight", "bold")
    for what, dot in ((unit, dotted), (like, like_dotted)):
        ET.SubElement(mark, "beat-unit").text = what
        if dot:
            ET.SubElement(mark, "beat-unit-dot")
    return kind


def direction(line: Printed, kind: str, above: bool, staff: int | None = None,
              without: Sequence[str] = ()) -> ET.Element | None:
    """One line as a `<direction>`: its words, and a metronome mark as a
    `<metronome>` with the words before and after it kept beside it.  Words
    in `without` (plain, lower case) are already in the bar and left out;
    None where nothing is left to write."""
    made = ET.Element("direction", placement="above" if above else "below")
    if kind == "rehearsal":
        mark = ET.SubElement(ET.SubElement(made, "direction-type"), "rehearsal")
        mark.set("enclosure", "circle" if line.round else "rectangle" if line.boxed else "none")
        mark.text = line.text
    for part in ([line] if kind != "rehearsal" else []) + (
            [line.under] if line.under is not None and kind != "rehearsal" else []):
        found = _METRONOME.match(part.text) if part.unit else None
        like = _LIKE.match(part.text) if part.unit and found is None else None
        if like is not None:
            if like["before"].strip():
                made.append(_words(like["before"].strip(), part))
            made.append(texts_like(part.unit, part.dotted or bool(like["dot"]),
                                   next(u for u, c in _SHOWN.items() if c == like["like"]),
                                   bool(like["likedot"]), part.bold))
            if like["after"].strip(" ,;"):
                made.append(_words(like["after"].strip(" ,;"), part))
            continue
        if found is None:
            if part.text.strip() and _plain(part.text) not in without and NOTE not in part.text:
                made.append(_words(part.text, part))
            continue
        if _speed_said(part.unit, part.dotted or bool(found["dot"]), found["count"]) in without:
            continue
        if found["before"].strip():
            made.append(_words(found["before"].strip(), part))
        about = (found["about"] or "").strip()
        if about:
            made.append(_words(about, part))
        mark = ET.SubElement(ET.SubElement(made, "direction-type"), "metronome")
        if part.bold:
            mark.set("font-weight", "bold")
        ET.SubElement(mark, "beat-unit").text = part.unit
        if part.dotted or found["dot"]:
            ET.SubElement(mark, "beat-unit-dot")
        ET.SubElement(mark, "per-minute").text = " ".join(found["count"].split())
        if found["after"].strip():
            made.append(_words(found["after"].strip(), part))
    if not len(made):
        return None
    if staff is not None:
        ET.SubElement(made, "staff").text = str(staff)
    return made


def _speed_said(unit: str, dotted: bool, count: str) -> str:
    return f"speed:{unit}{'.' if dotted else ''}={''.join(count.split())}"


def _stated(measure: ET.Element) -> set[str]:
    """What a bar's directions already say, plain."""
    out = set()
    for node in measure.iter("direction"):
        for words in node.iter("words"):
            if (words.text or "").strip():
                out.add(_plain(words.text))
        for mark in node.iter("rehearsal"):
            if (mark.text or "").strip():
                out.add("rehearsal:" + mark.text.strip())
        for mark in node.iter("metronome"):
            if (mark.findtext("per-minute") or "").strip():
                out.add(_speed_said((mark.findtext("beat-unit") or "").strip(),
                                    mark.find("beat-unit-dot") is not None, mark.findtext("per-minute")))
    return out


def renumber(tree: ET.ElementTree) -> None:
    """Give what this module wrote its ids again, in the order of the file:
    `text-<kind>-<n>`, n from 1 over the whole file."""
    count = 0
    for node in tree.getroot().iter("direction"):
        ident = node.get("id") or ""
        if ident.startswith(ID):
            count += 1
            node.set("id", f"{ID}{ident[len(ID):].split('-')[0]}-{count}")


def _one_weight(a: Printed, b: Printed) -> bool:
    """Both bold or both not.  Off a picture a short line's weight is not
    known, and is not asked."""
    return a.bold == b.bold or (a.scanned and b.scanned)


def stack(lines: Sequence[Printed]) -> list[Printed]:
    """The lines with a metronome mark joined to the words set directly over
    it ("Più mosso" over "♩ = 48"): one marking, as a notation program
    writes it.  So is one that opens with its "c.": "Allegro con moto" over
    "c. (note) = 128" was drawn with the mark above the words otherwise,
    because an engraver stacks a metronome mark apart from words."""
    out = list(lines)
    for mark in [l for l in out if l.unit and _ABOUT.match(l.text)]:
        over = next((l for l in out if l is not mark and not l.unit and l.under is None
                     and abs(l.box[0] - mark.box[0]) < 0.4 * mark.size
                     and -0.3 * mark.size < mark.box[1] - l.box[3] < 0.6 * mark.size
                     and _one_weight(l, mark) and bool(l.unsure) == bool(mark.unsure)), None)
        if over is not None:
            over.under = mark
            over.unsure = over.unsure or mark.unsure
            over.box = (min(over.box[0], mark.box[0]), over.box[1],
                        max(over.box[2], mark.box[2]), mark.box[3])
            out.remove(mark)
    # Beside them: "Allegro ma non troppo" in large type and "(note) = 116" in
    # smaller, level with it and right after it.  On a real part each of five
    # such marks stood a bar or more late, at the bar it was printed over, and
    # the tempo is the one its words begin.
    for mark in [l for l in out if l.unit and l.text.lstrip(" ([").startswith(NOTE)]:
        high = mark.box[3] - mark.box[1]
        left = [l for l in out if l is not mark and not l.unit and l.under is None
                and 0.7 * high < min(l.box[3], mark.box[3]) - max(l.box[1], mark.box[1])
                and -0.3 * mark.size < mark.box[0] - l.box[2] < 1.5 * max(l.size, mark.size)
                and (l.bold or is_tempo(l)) and not l.mark and not _REHEARSAL.match(l.text)
                and not _names_one(l) and bool(l.unsure) == bool(mark.unsure)]
        if left:
            words = max(left, key=lambda l: l.box[2])
            words.under = mark
            words.box = (words.box[0], min(words.box[1], mark.box[1]),
                         mark.box[2], max(words.box[3], mark.box[3]))
            out.remove(mark)
    return out


def numbers_marked(tree: ET.ElementTree, pages: Sequence[tuple[Sequence[Printed],
                   Sequence[tuple[float, float]], Sequence[Bar]]]) -> int:
    """Find the rehearsal marks that are numbers, and say so on each line
    (`Printed.mark`).  How many there are.

    Where a part's rehearsal marks are the numbers of their bars they are in
    larger or bolder type than the bar numbers at the head of each line, or in
    a frame.  That they are the numbers of the bars they stand at is the proof:
    most of them have to be, and at least three."""
    part = tree.getroot().find("part")
    measures = part.findall("measure") if part is not None else []
    heads: list[Printed] = []
    others: list[tuple[Printed, int | None]] = []
    for lines, staves, bars in pages:
        for line in lines:
            if not re.fullmatch(r"\d{1,4}", line.text.strip()) or line.scanned:
                continue
            staff, above, gap = staff_near(line, staves, True)
            if staff is None or not above or not -1 <= gap <= REACH:
                continue
            top, bottom = staves[staff]
            level = [b.box[0] for b in bars if top <= (b.box[1] + b.box[3]) / 2 <= bottom]
            bar = bar_at(line, staves[staff], bars, True)
            number = measures[bar.measure].get("number") if bar is not None and bar.measure is not None \
                and bar.measure < len(measures) else None
            others.append((line, int(number) if number and number.isdigit() else None))
            if level and line.box[0] < min(level) + (bottom - top) / 2:
                heads.append(line)
    sizes = sorted(h.size for h in heads)
    if not sizes:
        return 0
    # the numbers at the line heads are in one type, and the marks in another
    usual = min(sizes, key=lambda size: (-sum(abs(size - s) < 0.04 * size for s in sizes), size))
    plain = not all(h.bold for h in heads if abs(h.size - usual) < 0.04 * usual)
    found = [(line, number) for line, number in others
             if line.boxed or line.size > 1.08 * usual or line.bold and plain and line.size > 0.95 * usual]
    known = [(int(line.text), number) for line, number in found if number is not None]
    right = sum(said == number for said, number in known)
    if right < 3 or right < 0.6 * len(known):
        return 0
    for line, number in found:
        # a bar or two out is the file short of bars; further is another number
        line.mark = number is None or abs(int(line.text) - number) <= 4
    return sum(line.mark for line, _ in found)


def place(lines: Sequence[Printed], staves: Sequence[tuple[float, float]],
          bars: Sequence[Bar], skip=None, instrument=None, weak=None) -> list[Placed]:
    """Each line of a page that is the music's, with the bar it stands at.

    `staves` are the page's (top line, bottom line), as the page itself shows
    them; `bars` what the first engine made of them.  A line is a staff's
    when it stands within `REACH` spaces of it, or directly over a line that
    is.  `skip(line)` says a line is something else's (front matter);
    `weak(line)` that it is only the music's if it stands near the staff
    itself (a line of the page's header).  A line at a staff with no bar the
    file can name there comes back with no `measure`."""
    lines = stack([l for l in lines if not (skip and skip(l))])
    bold = any(l.bold for l in lines if kind_of(l, instrument) not in (None, "rehearsal"))
    found: list[tuple[Printed, str, int, bool, float]] = []
    # A staff's name is printed left of its first bar ("Solo", "Violin II",
    # "Piano" between its two staves): every one of sixteen engraved files
    # gained an open doubt for it before this.
    # The first line of a piece is set in from the margin, so it is the bars
    # level with the name that say where its staff begins.
    def named_staff(line: Printed) -> bool:
        middle = (line.box[1] + line.box[3]) / 2
        level = [bar.box[0] for bar in bars
                 if bar.box[1] - 0.75 * (bar.box[3] - bar.box[1]) <= middle
                 <= bar.box[3] + 0.75 * (bar.box[3] - bar.box[1])]
        # the engine's first box of a line starts a little left of the staff
        # (18 px into "Solo", 32 into "Piano" at 45 px type on engraved pages)
        return bool(level) and line.box[2] <= min(level) + line.size

    for line in lines:
        kind = kind_of(line, instrument, bold)
        if kind is None or named_staff(line):
            continue
        if line.scanned and line.plain_words:
            kind = kind if kind != "tempo" else "expression"
            gaps = sorted(gap for at in staves for _k, _above, gap in [
                staff_near(line, [at])])
            if len(gaps) > 1 and gaps[1] - gaps[0] < MIDWAY:
                line.unsure = "it stands midway between two staves"
        elif line.scanned and len({line.bold, is_tempo(line), not line.plain_words}) > 1:
            # How thick the type is and what the words are do not say the
            # same of it, and a tempo stands over its staff and other words
            # over or under: where that makes it another staff's, it is not
            # known which.
            over, under = staff_near(line, staves, True), staff_near(line, staves, False)
            if over[0] not in (None, under[0]) and over[2] <= BETWEEN:
                line.unsure = line.unsure or "it could stand at the staff over it or under it"
            kind = "tempo" if (line.bold or is_tempo(line)) and not _names_one(line) else kind
        staff, above, gap = staff_near(line, staves, kind in ("rehearsal", "tempo"))
        if staff is None:       # a tempo with no staff under it
            staff, above, gap = -1, True, 99.0
        found.append((line, kind, staff, above, gap))
    near = [f for f in found if -4.5 <= f[4] <= (REACH_TEMPO if f[1] == "tempo" and (
        f[0].bold or f[0].scanned and not f[0].unsure) else REACH)]
    for _ in range(STACK):
        grown = False
        for f in found:
            if f in near or not f[3] or f[4] < 0 or (weak and weak(f[0])):
                continue
            line = f[0]
            # over a line that is the staff's, or (a tempo) level with one:
            # "rit." beside "Meno mosso" on the first real part stood 8.7
            # spaces off, its foot 0.25 of its size above the other's
            if any(n[3] and n[2] == f[2] and (
                   (-0.35 * line.size <= n[0].box[1] - line.box[3] < 0.9 * line.size
                    and min(n[0].box[2], line.box[2]) > max(n[0].box[0], line.box[0]))
                   or (f[1] == "tempo" and n[1] == "tempo" and _one_weight(line, n[0])
                       and min(abs(n[0].box[3] - line.box[3]),
                               abs(n[0].box[1] - line.box[1])) < 0.3 * line.size))
                   for n in near):
                near.append(f)
                grown = True
        if not grown:
            break
    out = []
    # What stands at no staff the page was found to have (a staff of one line
    # is not found, nor one the engine did not read) is said, not dropped: on
    # the first real part the last two systems of the last page were not
    # read, and eight texts over them, three of them tempos, went unsaid.
    head = min((top for top, _bottom in staves), default=0.0)
    for f in found:
        if f not in near and f[1] != "rehearsal" and f[0].box[1] > head and not _sideways(f[0]) \
                and not _FOOT.search(f[0].text) and not (weak and weak(f[0])):
            out.append(Placed(f[0], f[1], f[3], None, None, staff=None,
                              why="it stands at no staff that was found on the original"))
    for line, kind, staff, above, _far in sorted(near, key=lambda f: (f[0].box[1], f[0].box[0])):
        marks = [n[0] for n in near if n[2] == staff and (n[0].unit or n[0].under is not None)]
        flush = any(abs(m.box[0] - line.box[0]) < 0.3 * line.size and _one_weight(m, line)
                    and abs(m.box[1] - line.box[1]) < 4 * line.size for m in marks)
        bar = bar_at(line, staves[staff], bars, kind == "rehearsal", flush)
        known = bar is not None and bar.measure is not None
        out.append(Placed(line, kind, above, bar.row if known else None,
                          bar.measure if known else None, staff=staff,
                          why="" if known else
                          "it stands over a bar the first engine's reading of the original "
                          "could not be lined up with the reading's"))
    return out


def lyrics(placed: Sequence[Placed], bars: Sequence[Bar]) -> list[Placed]:
    """The texts that are a line of words to sing: under a staff, level with
    each other, three or more spread along the line.  Not written here."""
    out: list[Placed] = []
    under = [p for p in placed if not p.above and p.kind == "expression"]
    for p in under:
        level = [q for q in under if abs(q.printed.box[3] - p.printed.box[3]) < 0.4 * p.printed.size]
        hyphens = sum(1 for q in level if q.printed.text.strip().endswith("-")
                      or q.printed.text.strip().startswith("-") or " - " in q.printed.text)
        if len(level) >= 4 or (len(level) >= 2 and hyphens >= 1) or (
                len(p.printed.text.split()) >= 6 and hyphens >= 2):
            out.append(p)
    return out


def small_print(pages: Mapping[int, Sequence[Printed] | None], staves_of) -> dict[int, list[Printed]]:
    """page -> its lines that are the page's own and not the music's:

    - at the foot, under the last staff: a line of rights, an address or a
      year, and every line from there down that is clear of the staff;
    - four words or more that stand on another page too, in the same place: a
      stamp or a running line.

    On the user's pieces 22 such lines were written into the music, over the
    bar they happened to stand under, and others were asked about on every
    page (2027-01-01).  `staves_of(page)` gives (top line, bottom line)."""
    out: dict[int, list[Printed]] = {}
    places: dict[str, list[tuple[int, Printed]]] = {}
    for page, lines in pages.items():
        for line in lines or ():
            if len(line.text.split()) >= 4:
                places.setdefault(_letters(line.text), []).append((page, line))
        staves = staves_of(page)
        if not staves or not lines:
            continue
        bottom = max(low for _top, low in staves)
        space = (staves[-1][1] - staves[-1][0]) / 4
        under = [line for line in lines if line.box[1] > bottom + space]
        first = min((line.box[1] - 1.5 * line.size for line in under if _SMALL_PRINT.search(line.text)),
                    default=None)
        if first is not None:
            out[page] = [line for line in under if _SMALL_PRINT.search(line.text)
                         or line.box[1] >= max(first, bottom + 2.5 * space)]
    for same in places.values():
        for page, line in same:
            if any(other != page and all(abs(a - b) <= line.size for a, b in zip(line.box, there.box))
                   for other, there in same) and not any(line is x for x in out.get(page, ())):
                out.setdefault(page, []).append(line)
    return out


def write(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, Mapping],
          pages: Mapping[int, Sequence[Printed] | None], known: Sequence[str] = (),
          instrument=None, lines_at: Mapping[int, Sequence[tuple[float, float]]] | None = None
          ) -> tuple[list[dict], dict]:
    """Write every page's texts into the file at their bars.

    `spans` say which bars are on which page, `readings` are the first
    engine's with boxes (`rhythm.boxed`), `pages` the PDF's lines per page
    (None: the page carries no text), `known` what front matter has taken
    (titles, names, headers, movement headings), `lines_at` each page's staves
    as (top line, bottom line) where the page was looked at for them; without
    them the staves are where the engine's bars are.  Returns (doubts as
    dictionaries, the sidecar's `staff_text` block).  One resolved doubt a
    page for what was written, one open doubt a page for what was not.
    """
    from . import instrument_doubts, jumps       # which knows the texts of a file, as this module is known to them

    staves = witness._staves(tree)
    taken = {_letters(text) for text in known if _letters(text)}
    # A player's instruments are listed at the head of every page, one under
    # the other, and the same words are printed over a bar where the player
    # changes to one: a line of the list is known by standing clear of the
    # staff, never by its words.
    listed = {_letters(piece) for text in known for piece in text.split(",")
              if _letters(piece)} - taken
    block: dict[str, Any] = {"items": [], "pages": []}
    doubts: list[dict] = []

    def skip(line: Printed) -> bool:
        return _letters(line.text) in taken

    def weak(line: Printed, bars: Sequence[Bar]) -> bool:
        first = min((b.box[1] for b in bars), default=0.0)
        return _letters(line.text) in listed and line.box[3] < first

    seen_bars = {span.page: bars_of(tree, span, readings[span.page]) for span in spans
                 if pages.get(span.page) and readings.get(span.page) is not None}

    def staves_of(page: int) -> list[tuple[float, float]]:
        if lines_at and lines_at.get(page):
            return sorted(lines_at[page])
        return sorted({(round(b.box[1], 1), round(b.box[3], 1)) for b in seen_bars[page]})

    apart = small_print({page: lines for page, lines in pages.items() if lines and seen_bars.get(page)}, staves_of)
    pages = {page: lines and [line for line in lines if not any(line is x for x in apart.get(page, ()))]
             for page, lines in pages.items()}
    for page, lines in sorted(apart.items()):
        unsaid = [line for line in lines if not skip(line) and not _SMALL_PRINT.search(line.text)]
        if unsaid:
            doubts.append({
                "kind": KIND, "page": page, "part": None, "measure": None,
                "detail": f"{len(unsaid)} line(s) of the original's own small print, left out of the music: "
                          + "; ".join(repr(shown(line)) for line in unsaid),
                "suggestions": [], "resolved": "left out: not the music's"})
    texts = [line for lines in pages.values() for line in lines or () if line.boxed or line.bold]
    series = marks.lettered(line.text.strip() for line in texts)
    for line in texts:
        line.mark = line.mark or line.text.strip() in series
        line.listed = line.boxed and _letters(line.text) in listed
    numbers_marked(tree, [(pages[page], staves_of(page), found)
                          for page, found in seen_bars.items() if found])
    for span in spans:
        lines = pages.get(span.page)
        reading = readings.get(span.page)
        scanned = any(line.scanned for line in lines or [])
        seen = {"page": span.page,
                "source": None if lines is None else "ocr" if scanned else "pdf-text",
                "written": 0, "not_written": 0, "already": 0, "lyrics": 0}
        if scanned:
            seen["offered"] = 0
        block["pages"].append(seen)
        if lines is None or reading is None:
            continue
        bars = seen_bars.get(span.page)
        if not bars:
            continue
        where = staves_of(span.page)
        placed = place(lines, where, bars, skip, instrument, lambda line: weak(line, bars))
        sung = lyrics(placed, bars)
        seen["lyrics"] = len(sung)
        placed = [p for p in placed if not any(p is s for s in sung)]
        on = witness.staves_on(staves, span)
        said: list[tuple[int, str]] = []
        lost: list[str] = []
        offered: list[tuple[int, str]] = []
        replaced: list[tuple[int, str, str]] = []
        moved = letters_as_printed(tree, span, placed, on, lines)
        # Nearest the staff first: that is the order an engraver stacks them in.
        placed.sort(key=lambda p: -p.printed.box[3] if p.above else p.printed.box[1])
        for item in placed:
            line = item.printed
            entry = {"text": shown(line), "kind": item.kind, "page": span.page,
                     "box": [round(v, 1) for v in line.box], "placement":
                     "above" if item.above else "below", "measure": item.measure,
                     "written": False}
            block["items"].append(entry)
            part = number = None
            if item.measure is not None and item.row is not None and item.row < len(on):
                part, number = on[item.row]
            measures = part.findall("measure") if part is not None else []
            if part is None or item.measure >= len(measures):
                item.why = item.why or "its bar is not in the reading"
                entry["why"] = item.why
                seen["not_written"] += 1
                lost.append(shown(line))
                continue
            measure = measures[item.measure]
            entry["part"] = part.get("id", "")
            already = _stated(measure)
            if line.scanned and _said_already(line, already):
                entry["why"] = "already in the reading"
                seen["already"] += 1
                continue
            if line.unsure and jumps.cleaned(line.text):
                # One of the few lines that say where to go on, letter for letter.
                line.text, line.unsure = jumps.cleaned(line.text), ""
                entry["text"] = line.text
            if line.unsure:
                # What it seems to say, and where: a person's to confirm.
                entry["why"], entry["offered"] = line.unsure, True
                seen["offered"] += 1
                if jumps.speaks_of(line.text):
                    entry["asked"] = True
                    doubts.append(jumps.unread(span.page, part, item.measure, shown(line), "above" if item.above else "below"))
                    continue
                if instrument_doubts.names_one(shown(line)) and instrument_doubts.percussion(tree, part):
                    entry["asked"] = True
                    doubts.append(instrument_doubts.unread(
                        span.page, part.get("id", ""), number if len([s for s in staves if s[0] is part]) > 1 else None,
                        item.measure, measure.get("number"), shown(line), "above" if item.above else "below"))
                    continue
                offered.append((item.measure, shown(line)))
                continue
            if item.kind == "rehearsal" and "rehearsal:" + line.text.strip() in already:
                entry["why"] = "already in the reading"
                seen["already"] += 1
                continue
            many = len([s for s in staves if s[0] is part]) > 1
            made = direction(line, item.kind, item.above, number if many else None, already)
            if made is None:
                entry["why"] = "already in the reading"
                seen["already"] += 1
                continue
            if made.find("direction-type/metronome") is not None:
                # The front matter's own copy of it, in plain words ("Lento (♩ = 54)").
                for node in [n for n in measure.findall("direction")
                             if (n.get("id") or "").startswith(front_matter.TEMPO_ID)]:
                    if _letters(" ".join(w.text or "" for w in node.iter("words"))) == _letters(shown(line)):
                        measure.remove(node)
            timed = _timed(measure, number, _divisions(part, item.measure))
            bar = next((b for b in bars if b.measure == item.measure and b.row == item.row), None)
            note = onset_under(line, bar, timed) if bar is not None else None
            first = timed[0][1] if timed else None
            if item.kind != "rehearsal":
                made.set("id", f"{ID}{item.kind}-0")
                # What an engine made of the same words is taken out and said:
                # the page's own text has them exactly ("tamb. on Mb" beside
                # "tamb. on h/h" on a second real part, read off the picture).
                for node in list(measure.findall("direction")):
                    if node.get("id") or node.find("direction-type/words") is None:
                        continue
                    had = " ".join((w.text or "") for w in node.iter("words"))
                    if _letters(had) and difflib.SequenceMatcher(
                            None, _letters(had), _letters(line.text),
                            autojunk=False).ratio() >= ALIKE:
                        measure.remove(node)
                        entry["instead_of"] = " ".join(had.split())
                        replaced.append((item.measure, " ".join(had.split()), shown(line)))
            if note is not None and item.kind != "rehearsal" and note is not first:
                measure.insert(list(measure).index(note), made)
            else:
                # At the head of the bar, nearer the staff than a movement's
                # heading and the tempo word under it, which stand over all.
                children = list(measure)
                # (a bar nothing was read in holds its time as a gap, and the words
                # over a multi-bar rest stood behind it once the rest was written)
                at = children.index(first) if first is not None else next(
                    (k for k, c in enumerate(children) if c.tag in ("forward", "backup")),
                    len(children))
                if item.kind == "rehearsal":
                    at = min([k for k, c in enumerate(children[:at]) if c.tag == "direction"]
                             or [at])
                elif item.above:
                    front = [k for k, c in enumerate(children[:at]) if c.tag == "direction"
                             and (c.get("id") or "").startswith("movement-")]
                    at = min(front) if front else at
                measure.insert(at, made)
            item.written = entry["written"] = True
            seen["written"] += 1
            said.append((item.measure, shown(line)))
        if moved:
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": "rehearsal letters set to where the reading's own text has them: "
                          + "; ".join(moved),
                "suggestions": [], "resolved": "written as the original prints them"})
        if replaced:
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": "words an engine read off the picture, taken out for the same "
                          "words as the reading's own text has them: " + "; ".join(
                              f"bar {measures_number(tree, on, m)} {old!r} (now {new!r})"
                              for m, old, new in replaced),
                "suggestions": [], "resolved": "written as the original prints them"})
        if said:
            bars_said = "; ".join(
                f"bar {measures_number(tree, on, m)} {text!r}" for m, text in said)
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": f"{len(said)} text(s) above and below the staff written at their "
                          f"bars as " + ("read off the original" if scanned else
                                         "the reading's own text has them") + f": {bars_said}",
                "suggestions": [], "resolved": "written as the original prints them"})
        if offered:
            each = "; ".join(f"bar {measures_number(tree, on, m)} {text!r}"
                             for m, text in offered)
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": f"{len(offered)} text(s) beside the staff were read off the original but "
                          f"not surely enough to write: {each}",
                "suggestions": [f"write in {each}"], "resolved": ""})
        if lost:
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": f"{len(lost)} text(s) the original prints beside the staff stand where "
                          f"no bar of the reading is known (a staff that was not found or not "
                          f"read, or bars that could not be lined up with the reading's); left "
                          f"out: " + "; ".join(repr(t) for t in lost),
                "suggestions": ["write in " + "; ".join(repr(t) for t in lost)],
                "resolved": ""})
        if sung:
            doubts.append({
                "kind": KIND, "page": span.page, "part": None, "measure": None,
                "detail": f"{len(sung)} text(s) under the staff look like words to sing and "
                          f"were not written: " + "; ".join(repr(shown(s.printed))
                                                            for s in sung[:12]),
                "suggestions": [], "resolved": ""})
    renumber(tree)
    doubts += instrument_doubts.written(tree, lambda index: next(
        (span.page for span in spans if span.first_measure <= index < span.first_measure + span.measures), None))
    return doubts, block


def letters_as_printed(tree: ET.ElementTree, span, placed: Sequence[Placed],
                       on: Sequence, lines: Sequence[Printed] = ()) -> list[str]:
    """Take out of a page's bars the rehearsal letters that are not where the
    PDF's own text has them, and say each: one the page does not print at
    all, and one printed over another bar (its right bar is then written like
    any other text).  Only on a page whose text carries rehearsal letters:
    where it carries none they may be drawn, not set, and what was read off
    the picture (`marks.py`) stands.

    The letters read off the picture are a run closed over what was not
    read, and the first real part showed both ways that goes wrong against
    its own text: B two bars late, and Y and Z put on a page that ends at X.

    A mark the page's text holds as a framed line of its own (`lines`) is
    printed, though not placed among the page's letters, and stays where it
    is: campaign round 13 (2026-12-09) found 12 marks the PDF's drawing had
    put on their bars taken out here as "not printed" on 8 pieces of the
    finding side and the owner's parts, every one of them a framed line of
    the page's text (R beside a tempo's words, boxed bar numbers 18, 32, 37,
    93, letters D, I, T, BB).  Only what has the shape of a mark: a
    number, one capital letter, or one letter twice or thrice (AA).  A framed
    instrument's name is not one: on the same pieces a boxed "BD" (bass drum)
    the drawing had taken for a mark would have been kept.
    """
    printed = {p.printed.text.strip(): p for p in placed if p.kind == "rehearsal"}
    boxed = {text for line in lines if line.boxed
             for text in [line.text.strip()] if line.mark or marks.shaped(text)}
    if not printed or not on:
        return []
    part = on[0][0]
    said = []
    measures = part.findall("measure")
    for index in range(span.first_measure, min(span.first_measure + span.measures,
                                               len(measures))):
        measure = measures[index]
        for node in list(measure.findall("direction")):
            mark = node.find("direction-type/rehearsal")
            letter = (mark.text or "").strip() if mark is not None else ""
            if not letter:
                continue
            number = measure.get("number") or str(index + 1)
            mine = printed.get(letter)
            if mine is None and letter in boxed:
                continue          # printed in its frame; where, the text did not say
            if mine is None:
                measure.remove(node)
                said.append(f"{letter!r} taken out of bar {number} (this page does not "
                            f"print it)")
            elif mine.measure is not None and mine.measure != index:
                measure.remove(node)
                to = measures[mine.measure].get("number") or str(mine.measure + 1)
                said.append(f"{letter!r} moved from bar {number} to bar {to}")
    return said


def _said_already(line: Printed, already: set[str]) -> bool:
    """A bar says nearly these words already: an engine's reading of them, or
    the tempo front matter put over a movement.  Asked only of a line read off
    a picture, whose spelling is a reading too."""
    own = _letters(line.text.replace(NOTE, ""))
    return len(own) >= 3 and not line.unit and any(
        difflib.SequenceMatcher(None, own, _letters(text), autojunk=False).ratio() >= ALIKE
        for text in already if not text.startswith(("rehearsal:", "speed:")))


def measures_number(tree: ET.ElementTree, on: Sequence, index: int) -> str:
    """The printed number of a bar, for a sentence."""
    part = on[0][0] if on else tree.getroot().find("part")
    bars = part.findall("measure") if part is not None else []
    return (bars[index].get("number") or str(index + 1)) if index < len(bars) else str(index + 1)


def is_end(direction: ET.Element) -> bool:
    """Whether a direction is only the end of the dashed line after a text
    ("rall. - - -"): `drawn_signs.lasting` writes it, with the text's kind in
    its id, so that what hides or keeps the one does the other."""
    held = [child for group in direction.findall("direction-type") for child in group]
    return bool(held) and all(child.tag == "dashes" and child.get("type") == "stop"
                              for child in held)


def mend_lines(tree: ET.ElementTree) -> None:
    """Take out every end of a dashed line that has lost its other end: the
    text it followed was taken out, or moved behind where it stopped.  A line
    with one end is drawn to the end of the piece."""
    for part in tree.getroot().iter("part"):
        started: dict[str, tuple] = {}
        lone: list[tuple] = []
        for measure in part.findall("measure"):
            for node in measure.findall("direction"):
                for group in node.findall("direction-type"):
                    for mark in group.findall("dashes"):
                        number = mark.get("number", "1")
                        if mark.get("type") == "start":
                            if number in started:
                                lone.append(started[number])
                            started[number] = (measure, node, group)
                        elif mark.get("type") == "stop" and started.pop(number, None) is None:
                            lone.append((measure, node, group))
        for measure, node, group in [*lone, *started.values()]:
            node.remove(group)
            if node.find("direction-type") is None:
                measure.remove(node)


def without(tree: ET.ElementTree, kinds: Sequence[str]) -> ET.ElementTree:
    """The file with the texts of these kinds (of `KINDS`) taken out: what a
    viewer does to the copy it draws from when a player hides them."""
    gone = tuple(f"{ID}{kind}-" for kind in kinds if kind in KINDS)
    if not gone:
        return tree
    for measure in tree.getroot().iter("measure"):
        for node in list(measure.findall("direction")):
            if (node.get("id") or "").startswith(gone):
                measure.remove(node)
    return tree
