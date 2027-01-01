"""Reading a page's front matter: the words round the music, not in it.

A title, a subtitle, who wrote and arranged it, the name of the part in the
corner, the copyright line at the foot, the heading of each movement and the
tempo word over its first bar.  None of it is music and no OMR engine here
returns it reliably (the first real part came back with its composer as
"Mikhail Gum"), so it is read separately, from the page image and the staves
`detect/` found, and it changes no note.

How, in order:

1.  **Where the words are.**  Three kinds of place, all outside the staves:
    above the first system of a page, between two systems, and below the
    last.  Ink there is gathered into lines by closing the gaps between
    letters; a frame drawn round a name is taken off first.
2.  **What they say.**  A PDF that carries its own text (a born-digital
    part) is asked for it, which is exact.  Anything else is read by
    tesseract one line at a time in its single-line mode, on a crop with
    paper left round it: the two lessons `words.py` and `marks.py` record.
3.  **Which is which** is decided by position and size first and by words
    second, and where a list exists the question is *which of the list*:
    the largest centred line is the title, a smaller centred line under it
    the subtitle, a line ending at the right margin the composer; "arr.",
    "Words by", "(c)" say what their line is whatever its place; a part's
    name is one that holds a known instrument; a tempo is one of the tempo
    words, over the start of a system.
4.  **Where a movement starts**: a heading over a system ("II. Andante",
    "No. 3 - March"), with the system set in from the margin, a wider gap
    above it, or the top of a page as the other witnesses.

Everything read is an `Item` with its page, its box, how sure tesseract was
and whether it is `sure`: the role is not in question and the words were read
cleanly.  Only a sure item is written into the file (`front_matter.apply`);
the rest are offered as doubts.  The thresholds are measured
(`tools/frontmatter.py`; `NOTES.md`, "Front matter").

Imports nothing later than `detect/`.
"""

from __future__ import annotations

import difflib
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

from . import instruments, staff_text
from .front_matter import numbered

ROLES = ("title", "subtitle", "composer", "arranger", "lyricist", "part", "rights",
         "dedication", "tempo", "movement", "other")

# Above this a line read by tesseract is taken as read; below it the words
# are offered, not written.  `NOTES.md`, "Front matter", has the measurement.
SURE = 0.80
# Fonts that draw music, not words, in a PDF that carries text.
_MUSIC_FONTS = ("emmentaler", "feta", "bravura", "maestro", "petrucci", "opus", "leland",
                "gonville", "sonata", "inkpen", "petaluma", "finale", "musejazz", "mscore",
                "gootville", "parmesan", "leipzig")

INSTRUMENTS = (
    "cornet", "trumpet", "horn", "flugel", "flugelhorn", "baritone", "trombone", "euphonium",
    "bass", "tuba", "timpani", "percussion", "drum", "drums", "clarinet", "flute", "piccolo",
    "oboe", "bassoon", "saxophone", "sax", "violin", "viola", "cello", "violoncello",
    "contrabass", "piano", "harp", "glockenspiel", "xylophone", "vibraphone", "marimba",
    "snare", "cymbal", "cymbals", "tambourine", "triangle", "mallets", "bells", "chimes",
    "organ", "guitar", "voice", "soprano", "alto", "tenor", "kit", "drumset", "trommesett",
    "slagverk", "pauker", "trompet", "kornett", "althorn", "baryton", "trombon", "fagott",
    "klarinett", "saksofon", "fiolin", "bratsj", "kontrabass", "conductor", "score",
    "partitur", "recorder", "celesta", "harpsichord", "accordion", "banjo", "mandolin",
    "ukulele", "keyboard", "synthesizer", "tamtam", "gong", "crotales", "tubular",
    "tam", "temple", "blocks", "woodblock", "cowbell", "castanets", "vibraslap",
)
# Words that make a line holding an instrument something other than a part's
# name: "for brass band", "Concerto for horn".
_NOT_A_PART = re.compile(r"^(for|from|to|pour|für|til|fra)\b|\b(concerto|sonata|suite|band|"
                         r"ensemble|orchestra|quartet|quintet|trio|choir)\b", re.I)

TEMPI = (
    "Grave", "Largo", "Larghetto", "Lento", "Adagio", "Adagietto", "Andante", "Andantino",
    "Moderato", "Allegretto", "Allegro", "Vivace", "Vivo", "Presto", "Prestissimo",
    "Maestoso", "Marziale", "Marcia", "Tempo", "Animato", "Agitato", "Cantabile",
    "Sostenuto", "Tranquillo", "Scherzando", "Giocoso", "Grazioso", "Pesante", "Lively",
    "Slowly", "Slow", "Fast", "Brightly", "Briskly", "Gently", "Freely", "Swing", "March",
    "Waltz", "Rubato", "Comodo", "Energico", "Espressivo", "Dolce", "Largamente", "Con",
    "Poco", "Molto", "Piu", "Meno", "Quasi", "Alla", "Langsam", "Schnell", "Lebhaft",
    "Ruhig", "Rolig", "Raskt", "Majestic", "Broadly", "Steady", "Flowing", "Spirited",
    "Doloroso", "Risoluto", "Brillante", "Misterioso", "Funebre", "Sehr", "Etwas",
    "Mässig", "Lent", "Vif", "Anime", "Modere", "Bright", "Medium", "Ballad", "Rock",
    "Shuffle", "Latin", "Funk", "Driving", "Stately", "Solemn", "Calmly", "Heavy",
)

# What a piece is, printed where a name might stand: "QUICK MARCH" at the
# right margin over the composer is not the composer.
GENRES = ("march", "quick", "slow", "waltz", "valse", "polka", "overture", "selection",
          "fantasia", "fantasy", "hymn", "tune", "suite", "galop", "mazurka", "two-step",
          "one-step", "foxtrot", "serenade", "intermezzo", "rhapsody", "air", "varie",
          "variations", "solo", "duet", "trio", "quartet", "quartette", "caprice", "romance",
          "gavotte", "minuet", "barn", "dance", "schottische", "lancers", "quadrille", "song",
          "carol", "anthem", "chorale", "prelude", "concert", "grand", "descriptive", "piece",
          "tone", "poem", "test", "contest", "marsj", "vals", "ouverture", "konsert", "for",
          "brass", "band", "military", "the", "a", "and", "de")


def genre_in(text: str) -> bool:
    """Every word of the line is a word for a kind of piece."""
    words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)?", text.casefold())
    return bool(words) and all(word in GENRES for word in words) \
        and any(word not in ("for", "the", "a", "and", "de", "brass", "band") for word in words)


def name_like(text: str) -> bool:
    """Reads as a person's name (or names): words that start with a capital
    or are initials, nothing but letters and the marks a name carries."""
    words = text.replace("(", " ").replace(")", " ").split()
    if not words or any(c for c in text if not (c.isalnum() or c in " .,'’&()-–—")):
        return False
    if any(not any(c.isalnum() for c in word) for word in words):
        return False                    # a mark standing alone: "T. ). HARLOW"
    return sum(1 for word in words if word[0].isupper() or word[0].isdigit()) >= len(words) / 2


_ARRANGER = re.compile(
    r"^\(?\s*(arr(anged|angement|\.)?|trans(cribed|cription|\.)?|ed(ited|\.)|"
    r"orch(estrated|estration|\.)?|adapted|adapt\.|harm(onised|onized|\.)?|setting|"
    r"bearb(eitet|\.)?|instr(umentation|\.)?)\s*[.:]?\s*(by|av|von|for)?\s*[.:]?\s+"
    r"(?P<name>\S.*)$", re.I)
_LYRICIST = re.compile(
    r"^\(?\s*(words|text|lyrics?|tekst|poem|libretto|verse)\s*(by|av|von)?\s*[.:]?\s+"
    r"(?P<name>\S.*)$", re.I)
_COMPOSER = re.compile(
    r"^\(?\s*((words\s*(and|&)\s*)?music|composed|musikk|musik|komponert|comp\.)\s*"
    r"(by|av|von)?\s*[.:]?\s+(?P<name>\S.*)$", re.I)
# A part's name with its number and nothing else: "Percussion 1", "Solo Cornet 2".
_NUMBERED = re.compile(r"^[^\W\d_]{4,}\.?(?: [^\W\d_]+)?\.? ?\d$")
_RIGHTS = re.compile(r"©|\(c\)|copyright|all rights|rights reserved|public domain|"
                     r"printed in|international copyright", re.I)
_DEDICATION = re.compile(r"^(to|for|dedicated to|in memoriam|in memory of|til|für|à|"
                         r"commissioned by)\b", re.I)
_PAGE_NUMBER = re.compile(r"^[-–— ]*\d{1,3}[-–— ]*$")
@dataclass
class Line:
    """One line of words on a page, before anyone has said what it is."""

    text: str
    confidence: float
    box: tuple[int, int, int, int]        # x0, y0, x1, y1, pixels of the page read
    page: int                             # 1-based
    region: str                           # "head", "gap", "foot"
    system: int | None = None             # the system on the page it stands over
    height: float = 0.0                   # how tall its letters are, pixels
    source: str = "ocr"
    boxed: bool = False
    unspelled: bool = False               # a PDF's line it has no letters for

    @property
    def middle(self) -> float:
        return (self.box[0] + self.box[2]) / 2


@dataclass
class Item:
    role: str
    text: str                             # exactly as read
    page: int
    box: tuple[float, float, float, float]   # fractions of the page: x0, y0, x1, y1
    confidence: float
    source: str                           # "pdf-text" or "ocr"
    sure: bool = True                     # written into the file; otherwise offered
    name: str = ""                        # a creator's name without "arr." or "Words by"
    why: str = ""
    system: int | None = None             # for a tempo: the system on its page
    spelled: str = ""                     # a title not surely read, as the file's name has it


@dataclass
class Movement:
    page: int                             # 1-based
    system: int                           # 0-based on its page
    number: str = ""                      # as printed: "II", "No. 3", "2"
    title: str = ""                       # as printed, with its number
    first: bool = False                   # the piece's first movement, not a boundary
    sure: bool = True
    cues: list[str] = field(default_factory=list)
    tempo: str = ""
    confidence: float = 1.0
    box: tuple[float, float, float, float] | None = None
    source: str = "ocr"


@dataclass
class PageSeen:
    page: int
    width: int
    height: int
    systems: int
    part: str = ""                        # the part's name in this page's header, if read
    source: str = "ocr"


@dataclass
class Reading:
    items: list[Item] = field(default_factory=list)
    movements: list[Movement] = field(default_factory=list)
    pages: list[PageSeen] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    opening: Movement | None = None       # a heading over the first tempo: a movement's if others are headed so
    letters: int = 0                      # capital letters standing alone (rehearsal marks)
    lists: dict[str, list[str]] = field(default_factory=dict)   # a player's heading: what they play (`player_lists`)

    def best(self, role: str) -> Item | None:
        """The sure item of this role, the first where a page prints several."""
        return next((i for i in self.items if i.role == role and i.sure), None)

    def offered(self, role: str) -> Item | None:
        return next((i for i in self.items if i.role == role and not i.sure), None)

    def as_dict(self) -> dict:
        return {"items": [asdict(i) for i in self.items],
                "movements": [asdict(m) for m in self.movements],
                "pages": [asdict(p) for p in self.pages], "warnings": self.warnings}


# ---------------------------------------------------------------- the words


def _letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def _close(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.casefold(), b.casefold(), autojunk=False).ratio()


def instrument_in(text: str) -> str | None:
    """The known instrument this line names, if it reads as a part's name:
    a few words, one of them an instrument (nearly: OCR drops a letter)."""
    if "," in text:                     # a player's instruments, listed on one line
        each = [instrument_in(piece) for piece in text.split(",") if piece.strip()]
        if each and all(each):
            return each[0]
    words = re.findall(r"[^\W\d_]{3,}", text)
    if not words or len(text.split()) > 6 or _NOT_A_PART.search(text):
        return None
    for word in words:
        low = word.casefold()
        for known in INSTRUMENTS:
            if low == known or low == known + "s" or (
                    len(known) >= 6 and _close(low, known) >= 0.86):
                return known
    return None


# How alike a title read off the page and a run of the file's name have to be
# for the name's spelling to be written (`in_name`), and how far ahead of any
# other run of the name.  Measured in `NOTES.md`, "The file's name as a second
# witness for the title".
NAME_ALIKE = 0.8
NAME_CLEAR = 0.1
NAME_LETTERS = 5


def _only_letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def in_name(read: str, name: str) -> str | None:
    """The run of words in a file's name that a title read off the page is,
    or None.

    Two witnesses, neither enough alone: a title set as artwork is read with
    letters missing (ten letters read as eight, 0 % sure), and a file's name holds the title
    among a part's name, a number and whatever else its owner typed.  Where
    what was read is, letter for letter, nearly one run of the name's words
    and no other run comes close, the page says *which* words and the name
    says how they are spelled.  The words are returned as the name has them.
    A name typed all in small letters or capitals does not say how the title
    is cased, and gives nothing."""
    seen = _only_letters(read)
    spans = [m.span() for m in re.finditer(r"[^\s_\-–—.,;:()\[\]{}+]+", name)]
    words = [name[a:b] for a, b in spans]
    if len(seen) < NAME_LETTERS or not words:
        return None
    scored: list[tuple[float, int, int]] = []
    for start in range(len(words)):
        for end in range(start + 1, min(len(words), start + 8) + 1):
            run = _only_letters("".join(words[start:end]))
            if len(run) >= NAME_LETTERS:
                scored.append((difflib.SequenceMatcher(None, seen, run, autojunk=False).ratio(),
                               start, end))
    if not scored:
        return None
    best, start, end = max(scored)
    apart = max((s for s, a, b in scored if b <= start or a >= end), default=0.0)
    if best < NAME_ALIKE or best - apart < NAME_CLEAR:
        return None
    # as the name has them, with what stands between them ("No. 2" keeps its
    # stop: rebuilt from the words alone, 4 of 120 engraved titles lost one)
    found = " ".join(name[spans[start][0]:spans[end - 1][1]].replace("_", " ").split())
    # The part's name is in a file's name as well, and a part's name printed
    # as large as a title is offered as one: 'Percusion' is not a title.
    if not [w for w in words[start:end]
            if len(w) > 2 and not w.isdigit() and not instrument_in(w)]:
        return None
    letters = [c for c in found if c.isalpha()]
    if not letters or all(c.islower() for c in letters) or (
            all(c.isupper() for c in letters) and not all(
                c.isupper() for c in read if c.isalpha())):
        return None
    return found


def part_in_name(name: str) -> str:
    """The part's name a file's name ends in, or "": "Mnemonic - Percussion 2"
    gives "Percussion 2", "Suite_-_Horn in F 1" "Horn in F 1".  Only the last
    run after a dash, and only where it names an instrument or the mixed
    setup in a few words; a browser's " (1)" for a second download is not
    part of it.  A name with no dash gives nothing: "Percussion 2" alone may
    be the whole title."""
    name = re.sub(r"\s*\(\d{1,2}\)\s*$", "", " ".join(name.replace("_", " ").split()))
    runs = re.split(r"\s+[-–—]\s+", name)
    if len(runs) < 2:
        return ""
    last = runs[-1].strip(" .")
    if not last or len(last.split()) > 5 or not any(c.isalpha() for c in last):
        return ""
    if instrument_in(last) or instruments.in_text(last) or instruments.is_any(last):
        return last
    return ""


def tempo_in(text: str) -> bool:
    """A tempo or character word opens this line (which of a list, not what)."""
    words = re.findall(r"[^\W\d_]+", text)
    if not words or len(words) > 6:
        return False
    first = words[0]
    return any(first.casefold() == known.casefold()
               or (len(known) >= 5 and _close(first, known) >= 0.84) for known in TEMPI)


_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
              "ﬅ": "st", "ﬆ": "st"}


def _tidy(text: str) -> str:
    """Runs of spaces as one, and a ligature as the letters it prints."""
    text = re.sub(r"[Œ‰](?=\s?\.?\s*=\s*\d)", lambda m: {"Œ": "♩", "‰": "♪"}[m.group()], text)    # `staff_text.lines_of`
    for one, letters in _LIGATURES.items():
        text = text.replace(one, letters)
    return " ".join(text.split())


def _ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def ocr_line(crop: np.ndarray) -> tuple[str, float]:
    """One line of print as (text, confidence 0-1), by tesseract's single-line
    mode.  The confidence is the mean of its words', weighted by length."""
    from PIL import Image

    if crop.size == 0 or not _ocr_available():
        return "", 0.0
    picture = Image.fromarray(crop)
    # Letters about forty pixels tall are what it reads best; small print is
    # enlarged, display type is left alone (enlarging it gained nothing).
    if crop.shape[0] < 60:
        scale = 60 / max(1, crop.shape[0])
        picture = picture.resize((max(1, int(picture.width * scale)), 60), Image.LANCZOS)
    with tempfile.TemporaryDirectory(prefix="sheeets-front-") as tmp:
        path = Path(tmp) / "line.png"
        picture.save(path)
        out = subprocess.run(["tesseract", str(path), "stdout", "--psm", "7",
                              "-c", "tessedit_create_tsv=1"],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace")
    if out.returncode != 0:
        return "", 0.0
    words: list[tuple[str, float]] = []
    for row in out.stdout.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) >= 12 and cells[0] == "5" and cells[11].strip():
            try:
                words.append((cells[11].strip(), max(0.0, float(cells[10])) / 100))
            except ValueError:
                continue
    if not words:
        return "", 0.0
    weight = sum(len(w) for w, _ in words)
    return " ".join(w for w, _ in words), sum(len(w) * c for w, c in words) / weight


import os as _os

_CROP = _os.environ.get("SHEEETS_FRONT_CROP", "")    # "alone": for measuring only


def _threshold(page: np.ndarray) -> float:
    """Half way between the paper and the ink of a page; -1 for a blank one."""
    sample = page[::4, ::4]
    paper = float(np.percentile(sample, 70))
    ink = float(np.percentile(sample, 0.5))
    return paper - 0.5 * (paper - ink) if paper - ink > 40 else -1.0


def find_lines(image: np.ndarray, y0: int, y1: int, space: float,
               x0: int = 0, x1: int | None = None, level: float | None = None
               ) -> list[tuple[tuple[int, int, int, int], bool, float]]:
    """Boxes of the lines of print in rows y0..y1 of a page: (box, framed,
    how tall its small letters are).

    `level` is the grey below which a pixel is ink.  It is the page's, not
    the strip's: the foot of a page holds one line of small print, too little
    ink to find a level from, and with a level of its own the copyright line
    of eight clean pages in ten was not seen at all.

    Ink is gathered into words by closing gaps narrower than a letter, and
    words into a line where they share their rows and stand closer than a
    line is tall.  A thin rectangle with words inside it is a frame: it is
    left out and the line inside is marked.
    """
    from scipy import ndimage

    x1 = image.shape[1] if x1 is None else x1
    y0, y1 = max(0, int(y0)), min(image.shape[0], int(y1))
    if y1 - y0 < 0.6 * space or x1 - x0 < 4 * space:
        return []
    region = image[y0:y1, x0:x1]
    if level is None:
        level = _threshold(image)
    if level < 0:
        return []
    ink = region < level
    # Grain: a speck of two or three pixels is not print.
    ink = ndimage.binary_opening(ink, structure=np.ones((2, 2), bool))
    labels, count = ndimage.label(ink)
    if not count:
        return []
    found = ndimage.find_objects(labels)
    frames: list[tuple[int, int, int, int]] = []
    keep = np.zeros(count + 1, bool)
    for n, where in enumerate(found, start=1):
        h, w = where[0].stop - where[0].start, where[1].stop - where[1].start
        area = int((labels[where] == n).sum())
        if w > 8 * space and h < 0.25 * space:
            continue                                  # a rule across the page
        if h > 1.2 * space and w > 3 * space and area < 0.2 * h * w:
            frames.append((where[1].start, where[0].start, where[1].stop, where[0].stop))
            continue                                  # a frame, a slur, a bracket
        if h > 12 * space or area < 6:
            continue
        keep[n] = True
    words = keep[labels]
    gap = max(2, int(0.45 * space))
    joined = ndimage.binary_closing(np.pad(words, gap), structure=np.ones((1, gap), bool))[
        gap:-gap, gap:-gap] | words
    labels2, count2 = ndimage.label(joined)
    boxes = [(w[1].start, w[0].start, w[1].stop, w[0].stop)
             for w in ndimage.find_objects(labels2)]
    # A "1" or an "I" is a stroke a sixth of a space wide: on a real part
    # "Percussion 1" was written as "Percussion".  It is let in only as tall
    # as a letter, and (below) only as part of a line.
    boxes = [b for b in boxes if b[3] - b[1] >= 0.45 * space and (
        b[2] - b[0] >= 0.5 * space
        or (b[2] - b[0] >= 0.15 * space and 0.9 * space <= b[3] - b[1] <= 3 * space))]
    # (a word may be all small letters; the line it joins is held to more below)
    boxes.sort(key=lambda b: (b[1], b[0]))
    lines: list[list[int]] = []
    for box in sorted(boxes, key=lambda b: b[0]):
        best = None
        for line in lines:
            overlap = min(line[3], box[3]) - max(line[1], box[1])
            small = min(line[3] - line[1], box[3] - box[1])
            large = max(line[3] - line[1], box[3] - box[1])
            reach = 1.1 * large
            # Display type is let out: on a real march card the two words of
            # the title stood two letters' height apart and came back as a
            # title and a "subtitle".  Words of one size on one baseline are
            # one line across a gap that wide; words of two sizes are not.
            if abs(line[1] - box[1]) < 0.15 * large and abs(line[3] - box[3]) < 0.15 * large:
                reach = 2.4 * large
            if overlap > 0.5 * small and box[0] - line[2] < reach:
                best = line
                break
        if best is None:
            lines.append(list(box))
        else:
            best[0], best[1] = min(best[0], box[0]), min(best[1], box[1])
            best[2], best[3] = max(best[2], box[2]), max(best[3], box[3])
    # Two lines set close enough to touch come out as one box: part it at a
    # row with no ink in it.
    parted: list[list[int]] = []
    for a, b, c, d in lines:
        rows = words[b:d, a:c].sum(axis=1)
        clear = np.flatnonzero(rows <= 0.02 * rows.max()) if rows.size and rows.max() else []
        cuts = [int(r) for r in clear if 0.3 * space < r < (d - b) - 0.3 * space]
        if not cuts or d - b < 1.6 * space:
            parted.append([a, b, c, d])
            continue
        edges, start = [], 0
        for k, r in enumerate(cuts):
            if k == 0 or r - cuts[k - 1] > 1:
                edges.append((start, r))
            start = r + 1
        edges.append((start, d - b))
        for top, bottom in edges:
            piece = words[b + top:b + bottom, a:c]
            cols = np.flatnonzero(piece.any(axis=0))
            lit = np.flatnonzero(piece.any(axis=1))
            if cols.size and lit.size:
                parted.append([a + int(cols[0]), b + top + int(lit[0]),
                               a + int(cols[-1]) + 1, b + top + int(lit[-1]) + 1])
    out = []
    for a, b, c, d in parted:
        if c - a < 1.5 * space or not 0.8 * space <= d - b <= 12 * space:
            continue
        framed = any(f[0] <= a and f[1] <= b and f[2] >= c and f[3] >= d for f in frames)
        # How tall the small letters are: the rows that hold at least half the
        # ink of the fullest row.  The box's own height says less: a line with
        # a "y" and a "d" in it is half as tall again as one without, and a
        # subtitle in 12 point came out "as large as" a title in 26.
        rows = words[b:d, a:c].sum(axis=1)
        core = float((rows >= 0.5 * rows.max()).sum()) if rows.size and rows.max() else 0.0
        out.append(((a + x0, b + y0, c + x0, d + y0), framed, core or float(d - b)))
    return sorted(out, key=lambda item: (item[0][1], item[0][0]))


def _crop(image: np.ndarray, box, alone: bool = False) -> np.ndarray:
    """The piece of page to hand to tesseract for one line.

    Ordinarily the line with the paper round it, as it lies.  `alone` lifts
    the line's own box onto clean paper instead: for a name in a frame, whose
    rules stand closer to the words than any margin.
    """
    x0, y0, x1, y1 = box
    tall = y1 - y0
    if _CROP == "wide":
        pad = max(6, int(0.35 * tall))
        a, b = max(0, y0 - pad), min(image.shape[0], y1 + pad)
        c, d = max(0, x0 - pad), min(image.shape[1], x1 + pad)
        return image[a:b, c:d]
    # Measured (`NOTES.md`, "Front matter"): with a third of the line's height
    # of page left round it on every side, a tempo word came back with the
    # tops of the notes under it read into it; cut to three pixels all round,
    # a faint closing bracket at the end of a line was cut off.  So: close
    # above and below, where the neighbours are, and room at the two ends.
    edge = 3
    side = edge if alone else max(6, int(0.5 * tall))
    a, b = max(0, y0 - edge), min(image.shape[0], y1 + edge)
    c, d = max(0, x0 - side), min(image.shape[1], x1 + side)
    piece = image[a:b, c:d]
    return np.pad(piece, max(8, int(0.4 * tall)),
                  constant_values=int(np.percentile(piece, 85)))


def _pdf_lines(source, index: int, dpi: float, page: int) -> list[Line] | None:
    """The words a PDF page carries as text, or None where it carries none it
    can be trusted for: a scan with a hidden layer of someone's OCR is read
    here again like any image."""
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
        blocks = sheet.get_text("dict").get("blocks", [])
    except Exception:
        return None
    scale = dpi / 72.0
    out: list[Line] = []
    signs = {s.get("font", "")[:-len(" musicalsymbols")] for s in staff_text.named_as_music(
        [s for block in blocks for row in block.get("lines", []) for s in row.get("spans", [])])
        if s.get("font", "").endswith(" musicalsymbols")}
    for block in blocks:
        for row in block.get("lines", []):
            if staff_text.sideways(row, sheet):
                continue
            spans = [s for s in row.get("spans", []) if s.get("text", "").strip()
                     and not any(m in s.get("font", "").casefold() for m in _MUSIC_FONTS)
                     and s.get("font", "") not in signs]
            # Things set on one baseline at the two margins are one "line" to
            # the PDF; a gap wider than two letters' height parts them.
            groups: list[list[dict]] = []
            for span in sorted(spans, key=lambda s: s["bbox"][0]):
                if groups and span["bbox"][0] - groups[-1][-1]["bbox"][2] < 2 * span["size"]:
                    groups[-1].append(span)
                else:
                    groups.append([span])
            for group in groups:
                # A file may carry each word as a span of its own with no
                # space in either: a real part came back 'AntonRuzicka(2016)'.
                text = group[0]["text"]
                for before, span in zip(group, group[1:]):
                    apart = span["bbox"][0] - before["bbox"][2] > 0.1 * span["size"]
                    spaced = text.endswith(" ") or span["text"].startswith(" ")
                    text += (" " if apart and not spaced else "") + span["text"]
                text = _tidy(text)
                if not text:
                    continue
                box = (min(s["bbox"][0] for s in group), min(s["bbox"][1] for s in group),
                       max(s["bbox"][2] for s in group), max(s["bbox"][3] for s in group))
                size = max(s["size"] for s in group)
                out.append(Line(text, 1.0, tuple(int(round(v * scale)) for v in box), page,
                                "", height=0.5 * size * scale, source="pdf-text"))
    kept: list[Line] = []
    for line in out:                    # a shadowed title is the same words twice
        if not any(o.text == line.text and abs(o.box[0] - line.box[0]) < o.height
                   and abs(o.box[1] - line.box[1]) < o.height for o in kept):
            kept.append(line)
    return kept if any(any(c.isalpha() for c in line.text) for line in kept) else None


def _unspelled(text: str) -> bool:
    """The file has no letters for some of this line: a display font whose
    glyphs are numbered, not named."""
    return any("\ue000" <= c <= "\uf8ff" or c == "\ufffd" for c in text)


def _regions(detected) -> list[tuple[str, int | None, int, int]]:
    """(kind, the system below, y0, y1) for each place on a page to look in."""
    systems = detected.systems
    height = detected.image.shape[0]
    if not systems:
        return []
    space = detected.space
    out = [("head", 0, 0, int(systems[0].staves[0].top - 1.0 * space))]
    for k in range(1, len(systems)):
        above = systems[k - 1].staves[-1].bottom
        below = systems[k].staves[0].top
        out.append(("gap", k, int(above + 1.0 * space), int(below - 1.0 * space)))
    out.append(("foot", None, int(systems[-1].staves[-1].bottom + 3.0 * space), height))
    return out


def page_lines(detected, source=None, dpi: float = 300.0,
               kinds: Sequence[str] = ("head", "gap", "foot")) -> list[Line]:
    """Every line of words outside the staves of one detected page, or only
    those over its first staff (`kinds=("head",)`)."""
    page = detected.page.index + 1
    image = detected.image
    space = detected.space
    regions = [region for region in _regions(detected) if region[0] in kinds]
    level = _threshold(image)
    carried = _pdf_lines(source, detected.page.index, dpi, page) if source is not None else None
    out: list[Line] = []
    if carried is not None:
        for line in carried:
            middle = (line.box[1] + line.box[3]) / 2
            place = next(((kind, system) for kind, system, y0, y1 in regions
                          if y0 <= middle < y1), None)
            if place is None:
                continue
            line.region, line.system = place
            out.append(line)
            if _unspelled(line.text):
                # Read off the picture, like a scan.  Whatever comes back the
                # line keeps its place and size, so that a smaller line is not
                # taken for the title in its stead.
                words, sure = ocr_line(_crop(image, line.box)) if _ocr_available() else ("", 0.0)
                words = _tidy(words).strip("|[]{}_ ")
                line.text = words if sum(c.isalnum() for c in words) >= 2 else \
                    "".join(c for c in line.text if not _unspelled(c))
                line.confidence, line.source, line.unspelled = min(sure, 0.5), "ocr", True
        return out
    for kind, system, y0, y1 in regions:
        for box, framed, core in find_lines(image, y0, y1, space, level=level):
            tall = box[3] - box[1]
            if kind == "gap":
                # Between systems most ink is dynamics, slurs and lyrics; a
                # heading is a line of letters, wider than it is tall.
                if tall > 3.5 * space or box[2] - box[0] < 2.5 * tall:
                    continue
            text, sure = ocr_line(_crop(image, box, framed))
            # a rule beside the words (a frame's side) comes back as a bar
            text = _tidy(text).strip("|[]{}_ ")
            if sum(c.isalnum() for c in text) < 1:
                continue
            out.append(Line(text, sure, box, page, kind, system, height=core,
                            source="ocr", boxed=framed))
    return out


# --------------------------------------------------------------- what is what


def _fraction(box, width: int, height: int) -> tuple[float, float, float, float]:
    return (round(box[0] / width, 4), round(box[1] / height, 4),
            round(box[2] / width, 4), round(box[3] / height, 4))


def _align(line: Line, left: float, right: float) -> str:
    """Where a line stands between the margins of the music."""
    width = right - left
    centre = (left + right) / 2
    if abs(line.middle - centre) <= 0.05 * width and line.box[0] > left + 0.08 * width \
            and line.box[2] < right - 0.08 * width:
        return "centre"
    if abs(line.middle - centre) <= 0.03 * width:
        return "centre"                               # a line as wide as the page
    if line.box[2] >= right - 0.05 * width and line.middle > centre + 0.1 * width:
        return "right"
    if line.box[0] <= left + 0.06 * width and line.middle < centre - 0.1 * width:
        return "left"
    return "right" if line.middle > centre + 0.2 * width else \
        "left" if line.middle < centre - 0.2 * width else "centre"


def _readable(line: Line) -> bool:
    """Words, not what tesseract makes of a slur or a row of noteheads."""
    letters = sum(c.isalpha() for c in line.text)
    digits = sum(c.isdigit() for c in line.text)
    if letters < 2 and digits < 4 and not numbered(line.text) and not _numeral_like(line.text):
        return False
    odd = sum(1 for c in line.text if not (c.isalnum() or c in " .,'’\"-–—:;()&!?/©°#+♭♯"))
    if _numeral_like(line.text) or line.unspelled:
        return True
    if line.source == "ocr" and line.confidence < 0.3 and letters >= 6             and len(line.text.split()) <= 3 and instrument_in(line.text):
        return True     # a guess, but one of a known list: offered ("'PERCUSSION", at 0.12)
    return odd <= max(1, len(line.text) // 6) and (line.source != "ocr" or line.confidence >= 0.3)


def _numeral_like(text: str) -> bool:
    """What tesseract makes of a roman numeral standing alone: "II" comes
    back as "Il", "I1" or "IT", "III" as "II1", never surely."""
    return bool(re.fullmatch(r"[Il1|T!]{2,4}\.?", text.strip()))


def _roman_misread(text: str) -> str | None:
    """A part's name whose last word may be a roman numeral misread
    ("Violin I1"): the name with that word as the numeral, or None."""
    words = text.split()
    if len(words) < 2 or not re.fullmatch(r"[Il1|T!]{2,3}", words[-1]) \
            or re.fullmatch(r"I{2,3}|1+", words[-1]):
        return None
    return " ".join([*words[:-1], "I" * len(words[-1])])


def _sure(line: Line) -> bool:
    return line.source != "ocr" or line.confidence >= SURE


def classify(lines: list[Line], detected, first_page: bool, reading: Reading) -> None:
    """Say what each line of one page is, adding to `reading`."""
    systems = detected.systems
    height, width = detected.image.shape[:2]
    page = detected.page.index + 1
    space = detected.space
    seen = PageSeen(page, width, height, len(systems),
                    source=lines[0].source if lines else "ocr")
    reading.pages.append(seen)
    if not systems:
        return
    lefts = sorted(s.staves[0].x0 for s in systems)
    left = float(lefts[0])
    right = float(max(s.staves[0].x1 for s in systems))
    # Rehearsal letters, where the page's words are known letter for letter.
    reading.letters += sum(1 for line in lines if line.source == "pdf-text"
                           and re.fullmatch(r"[A-HJ-UWYZ]", line.text.strip()))
    lines = [line for line in lines if _readable(line)]

    def item(role: str, line: Line, sure: bool = True, name: str = "", why: str = "",
             system: int | None = None) -> Item:
        made = Item(role, line.text, page, _fraction(line.box, width, height),
                    round(line.confidence, 3), line.source, sure and _sure(line), name, why,
                    system)
        if sure and not _sure(line):
            made.why = (why + "; " if why else "") + "the words were not read cleanly"
        reading.items.append(made)
        return made

    head = [line for line in lines if line.region == "head"]
    used: set[int] = set()

    titled = _over_their_tempi(lines, systems, space)
    # Tempo words: over the start of a system, one of the list.
    tempi: dict[int, Line] = {}
    for line in lines:
        if line.region not in ("head", "gap") or line.system is None:
            continue
        if any(line is title for title, _tempo in titled.values()):
            continue                    # "Scherzo" over "Presto" is what the movement is called
        staff = systems[line.system].staves[0]
        # A marking of three lines over a rehearsal letter stands fifteen
        # spaces up (measured on a real part); the list of words is what keeps
        # anything else there out, and a capital: "medium hard mallets." is
        # how to play, not how fast.
        # That far up it must be small type at the left: "March of the
        # Lanterns", centred in 26 point, was taken for a tempo at this reach.
        far = staff.top - line.box[3] > 6.5 * space
        near = staff.top - line.box[3] <= 16 * space and line.text[:1].isupper() and not (
            far and (line.height > 1.8 * space or _align(line, left, right) == "centre"))
        starts = staff.x0 - 3 * space <= line.box[0] <= staff.x0 + 0.3 * (staff.x1 - staff.x0)
        if near and starts and tempo_in(line.text) and not numbered(line.text):
            # the topmost: "medium hard mallets." under "Grave" is not the tempo
            if line.system not in tempi or line.box[1] < tempi[line.system].box[1]:
                tempi[line.system] = line
    used.update(id(line) for line in tempi.values())
    # A marking of several lines ("Grave / c. 34 (in 8) / Like a hymn.") is one
    # marking: what stands under its first line at the same left edge is not
    # front matter.
    for k, first in tempi.items():
        last = first
        for line in sorted(lines, key=lambda line: line.box[1]):
            if id(line) in used or line.system != k or line.region != first.region:
                continue
            if abs(line.box[0] - first.box[0]) <= 1.5 * space \
                    and 0 <= line.box[1] - last.box[1] <= 3.2 * max(last.height, line.height) \
                    and line.box[1] >= last.box[3] - 0.5 * last.height:
                used.add(id(line))
                last = line

    # Movement headings between systems and at the top of a later page.
    gaps = [systems[k].staves[0].top - systems[k - 1].staves[-1].bottom
            for k in range(1, len(systems))]
    usual = float(np.median(gaps)) if gaps else 0.0
    common_left = float(np.median(lefts)) if len(lefts) > 2 else left
    headings: list[tuple[Line, Movement]] = []
    for k in range(len(systems)):
        if k == 0 and first_page:
            continue
        staff = systems[k].staves[0]
        cues = []
        if staff.x0 - common_left > 1.5 * space:
            cues.append("the system is set in from the margin")
        # ... and not one so wide that staves were missed in it (a real part:
        # three systems not found, and the next "began a movement")
        if k and usual and 1.3 * usual < gaps[k - 1] < 3.0 * usual and len(gaps) > 1:
            cues.append("a wider gap above it")
        if k == 0:
            cues.append(TOP_OF_A_PAGE)
        over = [line for line in lines if line.system == k and id(line) not in used
                and line.region in ("head", "gap")
                and (staff.top - line.box[3] <= 12 * space or numbered(line.text))
                and not _PAGE_NUMBER.match(line.text) and not _RIGHTS.search(line.text)]
        if k:   # in a gap: what hangs under the system above is not a heading
            above = systems[k - 1].staves[-1].bottom
            over = [line for line in over
                    if line.box[1] - above > 0.35 * (staff.top - above) or numbered(line.text)]
        laid_out = any(cue != TOP_OF_A_PAGE for cue in cues)
        strong = [line for line in over if numbered(line.text) and not line.boxed
                  and (laid_out or not _an_ending(line.text))]
        plain = [line for line in over if not numbered(line.text)
                 and _align(line, left, right) in ("centre", "left")
                 and line.height >= 0.9 * space and not instrument_in(line.text)
                 and sum(c.isalpha() for c in line.text) >= 4
                 # "(drum kit + tamb.)" over a system set in from the margin was
                 # written as a movement on a real part: a title opens with a
                 # capital or a figure, and is not a tempo.
                 and (line.text[0].isupper() or line.text[0].isdigit())
                 and not tempo_in(line.text)]
        if k == 0:
            # A running header (the title again, a page number, the part) is
            # not a heading: only a numbered line, or one close over the staff.
            plain = [line for line in plain if staff.top - line.box[3] <= 7 * space
                     and _align(line, left, right) == "centre"]
        chosen = None
        if k in titled and cues and not strong:
            chosen = titled[k][0]
            movement = Movement(page, k, "", chosen.text, sure=_sure(chosen), cues=[OVER_ITS_TEMPO, *cues],
                                confidence=round(chosen.confidence, 3),
                                box=_fraction(chosen.box, width, height), source=chosen.source)
            used.add(id(chosen))
            headings.append((chosen, movement))
            reading.movements.append(movement)
            continue
        numerals = [line for line in over if _numeral_like(line.text)
                    and _align(line, left, right) in ("centre", "left")]
        if not strong and numerals and cues:
            # A numeral alone, not surely read: the start is offered with the
            # words as they came, for a person to put right.
            chosen = max(numerals, key=lambda line: line.box[3])
            movement = Movement(page, k, "", chosen.text, sure=False,
                                cues=["a heading that may be a roman numeral", *cues],
                                confidence=round(chosen.confidence, 3),
                                box=_fraction(chosen.box, width, height), source=chosen.source)
        elif strong:
            chosen = max(strong, key=lambda line: line.box[3])
            number, _title = numbered(chosen.text)
            sure = bool(len(cues)) or bool(_title) or len(strong) == 1
            movement = Movement(page, k, number, chosen.text, sure=sure and _sure(chosen),
                                cues=["a numbered heading", *cues],
                                confidence=round(chosen.confidence, 3),
                                box=_fraction(chosen.box, width, height), source=chosen.source)
        elif plain and len(cues) >= 2:   # at a page's top too: a line there is most often not one
            chosen = max(plain, key=lambda line: line.box[3])
            movement = Movement(page, k, "", chosen.text, sure=len(cues) >= 2 and _sure(chosen),
                                cues=["a heading", *cues],
                                confidence=round(chosen.confidence, 3),
                                box=_fraction(chosen.box, width, height), source=chosen.source)
        elif len(cues) >= 2 and k:
            movement = Movement(page, k, sure=False, cues=cues)
        else:
            continue
        if chosen is not None:
            used.add(id(chosen))
            headings.append((chosen, movement))
        reading.movements.append(movement)

    if first_page and 0 in titled:
        title = titled[0][0]
        reading.opening = Movement(page, 0, "", title.text, first=True, sure=_sure(title),
                                   cues=["headed as the later movements are"],
                                   confidence=round(title.confidence, 3), tempo=titled[0][1].text,
                                   box=_fraction(title.box, width, height), source=title.source)
    if first_page:
        _first_page(head, lines, detected, left, right, used, item, reading, headings, tempi)
    else:
        # A later page's header: only the part's name is looked for, so that
        # a book of parts shows itself.
        # It stands clear of the music: "Percussion" printed on the first
        # staff of a page is a change of instrument, and on a real part two
        # such made a book of parts out of one player's.
        top = systems[0].staves[0].top
        clear = [line for line in head if id(line) not in used and instrument_in(line.text)
                 and top - line.box[3] >= 4 * space]
        clear.sort(key=lambda line: line.box[1])
        if clear:
            seen.part = clear[0].text
    for k, line in sorted(tempi.items()):
        starts = (k == 0 and first_page) or any(m.page == page and m.system == k
                                                for m in reading.movements)
        if starts:
            item("tempo", line, system=k)
            for movement in reading.movements:
                if movement.page == page and movement.system == k:
                    movement.tempo = line.text
    foot = [line for line in lines if line.region == "foot" and id(line) not in used]
    rights = [line for line in foot if _RIGHTS.search(line.text)]
    if rights and (first_page or not reading.best("rights")):
        rights.sort(key=lambda line: line.box[1])
        joined = rights[0]
        # The lines set under it, one block: a real page prints the
        # publisher's address between "(c)" and "All Rights Reserved".
        # (a line of words: a speck under the line read as "I" at 0.2 made a
        # copyright line that had been written an offer)
        below = sorted((line for line in foot if line.box[1] > joined.box[1]
                        and sum(c.isalnum() for c in line.text) >= 4
                        and (line.source != "ocr" or line.confidence >= 0.6)),
                       key=lambda line: line.box[1])
        for more in below:
            beside = min(more.box[2], joined.box[2]) - max(more.box[0], joined.box[0])
            if more.box[1] - joined.box[3] < 1.5 * max(more.height, joined.height)                     and beside > 0.5 * min(more.box[2] - more.box[0],
                                           joined.box[2] - joined.box[0]):
                joined = Line(f"{joined.text} {more.text}",
                              min(joined.confidence, more.confidence),
                              (min(joined.box[0], more.box[0]), joined.box[1],
                               max(joined.box[2], more.box[2]), more.box[3]),
                              joined.page, "foot", None, joined.height, joined.source)
        if first_page:
            item("rights", joined)


OVER_ITS_TEMPO = "a heading in larger type right over the tempo it begins with"


def _over_their_tempi(lines: list[Line], systems, space: float) -> dict[int, tuple[Line, Line]]:
    """system -> (heading, tempo) where a PDF's own text sets a few words in
    larger type straight over a tempo, at one left edge: "Scherzo" over
    "Presto (♩ = 180)".  Only from text a file states: a size read off a
    picture is not sure to a tenth."""
    out: dict[int, tuple[Line, Line]] = {}
    for tempo in lines:
        k = tempo.system
        if k is None or tempo.source == "ocr" or tempo.region not in ("head", "gap") or not tempo_in(tempo.text):
            continue
        staff = systems[k].staves[0]
        if not staff.x0 - 3 * space <= tempo.box[0] <= staff.x0 + 0.3 * (staff.x1 - staff.x0):
            continue
        for line in lines:
            if line is not tempo and line.system == k and line.source == tempo.source                     and abs(line.box[0] - tempo.box[0]) <= 0.5 * space                     and 1.05 * tempo.height <= line.height <= 2 * tempo.height                     and 0 < tempo.box[3] - line.box[3] <= 3.5 * tempo.height                     and line.text[:1].isupper() and sum(c.isalpha() for c in line.text) >= 4                     and "=" not in line.text and not instrument_in(line.text):
                out[k] = (line, tempo)
    return out


def _opening(reading: Reading) -> None:
    """The first movement's heading, known by the later ones': a line over the
    first tempo of a piece with one movement may be anything."""
    first = reading.opening
    if first is None or any(m.first for m in reading.movements)             or not any(OVER_ITS_TEMPO in m.cues for m in reading.movements):
        return
    reading.items = [i for i in reading.items if not (
        i.role == "other" and i.page == first.page and i.text == first.title)]
    reading.movements.insert(0, first)


def _first_page(head, lines, detected, left, right, used, item, reading, headings, tempi) -> None:
    """The header of the page a piece starts on."""
    systems = detected.systems
    space = detected.space
    page = detected.page.index + 1
    height, width = detected.image.shape[:2]
    seen = reading.pages[-1]
    staff = systems[0].staves[0]
    free = [line for line in head if id(line) not in used and not _PAGE_NUMBER.match(line.text)]

    def take(line: Line) -> None:
        used.add(id(line))

    # What the words themselves say, wherever they stand.
    for line in list(free):
        text = line.text
        for role, pattern in (("arranger", _ARRANGER), ("lyricist", _LYRICIST),
                              ("composer", _COMPOSER)):
            found = pattern.match(text)
            if found and len(found.group("name")) >= 3:
                item(role, line, name=found.group("name").strip(" )"))
                take(line)
                break
        else:
            if _RIGHTS.search(text):
                item("rights", line)
                take(line)
    free = [line for line in free if id(line) not in used]

    # The first movement's own heading, close over the first system.
    first_heading = None
    close = [line for line in free if staff.top - line.box[3] <= 9 * space]
    # A numbered line is the first movement's heading where it is the last
    # thing printed before the music, however far the page was let out.
    lowest = max((line for line in free if not tempo_in(line.text)),
                 key=lambda line: line.box[3], default=None)
    strong = [line for line in free if numbered(line.text)
              and _align(line, left, right) in ("left", "centre")
              and (staff.top - line.box[3] <= 12 * space or line is lowest)]
    if strong:
        first_heading = max(strong, key=lambda line: line.box[3])
    elif headings:
        # No number, but the later movements are headed in one way: a line in
        # the same place and size over the first system is the first's.
        like, _movement = headings[0]
        how = _align(like, left, right)
        same = [line for line in close if _align(line, left, right) == how
                and 0.8 <= line.height / max(1.0, like.height) <= 1.25
                and not instrument_in(line.text)]
        if same and how in ("left", "centre"):
            first_heading = max(same, key=lambda line: line.box[3])
    if first_heading is not None:
        take(first_heading)
        found = numbered(first_heading.text)
        reading.movements.insert(
            len([m for m in reading.movements if m.page < page]),
            Movement(page, 0, found[0] if found else "", first_heading.text, first=True,
                     sure=_sure(first_heading),
                     cues=["a numbered heading" if found else "headed as the later movements are"],
                     confidence=round(first_heading.confidence, 3),
                     box=_fraction(first_heading.box, width, height),
                     source=first_heading.source))
        if 0 in tempi:
            reading.movements[len([m for m in reading.movements if m.page < page])].tempo = \
                tempi[0].text
        free = [line for line in free if id(line) not in used]

    # The title: the tallest line that stands in the middle.
    centred = [line for line in free if _align(line, left, right) == "centre"]
    pool = centred or [line for line in free if not instrument_in(line.text)]
    title = None
    if pool:
        tallest = max(line.height for line in pool)
        top = [line for line in pool if line.height >= 0.85 * tallest]
        top.sort(key=lambda line: line.box[1])
        title = top[0]
        parts = [title]
        for more in top[1:]:            # a title set on two lines
            if more.box[1] - parts[-1].box[3] < 1.6 * tallest and len(parts) < 3:
                parts.append(more)
        rivals = [line for line in top if line not in parts]
        if len(parts) > 1:
            for more in parts[1:]:
                take(more)
            title = Line(" ".join(p.text for p in parts), min(p.confidence for p in parts),
                         (min(p.box[0] for p in parts), parts[0].box[1],
                          max(p.box[2] for p in parts), parts[-1].box[3]),
                         title.page, "head", 0, tallest, title.source)
            take(parts[0])
        else:
            take(title)
        smaller = [line for line in pool if line not in parts and line not in rivals]
        clear = not rivals and (not smaller or tallest >= 1.15 * max(l.height for l in smaller)
                                or len(centred) == 1 or not centred or True)
        item("title", title, sure=clear and bool(centred),
             why="" if clear and centred else
             ("another line is as large: " + "; ".join(repr(r.text) for r in rivals) if rivals
              else "no line stands in the middle of the original; this is the largest"))
        for rival in rivals:
            item("other", rival, sure=False, why="as large as the title")
            take(rival)
    free = [line for line in free if id(line) not in used]

    # The part's name: a line that holds a known instrument, not in the middle
    # under the title unless nothing else there could be it.
    named = [line for line in free if instrument_in(line.text)
             and line.text.lstrip("'‘’\"“ ")[:1].isupper() | line.text[:1].isdigit()]
    # "Tub. Bells" close over the first bar is what to play there, beside the
    # part's own name over it.
    highest = min(named, key=lambda line: line.box[1], default=None)
    over = [line for line in named if line is not highest and instruments.is_change(line.text)
            and staff.top - line.box[3] <= 5 * space and abs(line.box[0] - highest.box[0]) > space]
    for line in over:
        take(line)
    named = [line for line in named if line not in over]
    corner = [line for line in named if _align(line, left, right) != "centre"]
    part = None
    if corner:
        part = min(corner, key=lambda line: (line.box[1], line.box[0]))
        # One player's instruments listed under each other: one name.  Only
        # lines that follow each other at one left edge, each an instrument.
        stack = [part]
        for line in sorted(corner, key=lambda line: line.box[1]):
            last = stack[-1]
            if line is not part and abs(line.box[0] - part.box[0]) <= space \
                    and 0 < line.box[1] - last.box[1] <= 3.2 * max(last.height, line.height) \
                    and _align(line, left, right) == _align(part, left, right):
                stack.append(line)
        if len(stack) > 1:
            for line in stack:
                take(line)
            corner = [line for line in corner if line not in stack]
            part = Line(", ".join(line.text for line in stack),
                        min(line.confidence for line in stack),
                        (min(l.box[0] for l in stack), stack[0].box[1],
                         max(l.box[2] for l in stack), stack[-1].box[3]),
                        part.page, "head", 0, part.height, part.source)
            corner.append(part)
            named = [line for line in named if line not in stack] + [part]
    elif named:
        part = min(named, key=lambda line: line.box[1])
    if part is not None:
        numeral = _roman_misread(part.text) if part.source == "ocr" else None
        # "Percussion 1" over the instruments its player has is the part's name,
        # and the others are no rivals of it (2027-01-01: two parts of it were
        # called "Part 1").
        if len(corner) > 1 and _NUMBERED.match(part.text) \
                and not any(_NUMBERED.match(line.text) for line in corner if line is not part):
            corner = [part]
        item("part", part,
             sure=len(corner) <= 1 and (part in corner or len(named) == 1) and not numeral,
             why=f"its last word may be a roman numeral: {numeral!r}" if numeral else
             "" if len(corner) <= 1 else "more than one line names an instrument")
        seen.part = part.text
        take(part)
        free = [line for line in free if id(line) not in used]

    # Centred under (or over) the title.
    if title is not None:
        under = sorted((line for line in free if _align(line, left, right) == "centre"
                        and (abs(line.middle - title.middle) <= 0.06 * (right - left)
                             or abs(line.middle - (left + right) / 2) <= 0.06 * (right - left))),
                       key=lambda line: line.box[1])
        subtitle_taken = False
        for line in under:
            take(line)
            if line.box[1] > title.box[1] and instruments.is_change(line.text) \
                    and staff.top - line.box[3] <= 5 * space:
                # What to play from a bar of the first line: "BD" over bar 5 was
                # the subtitle, and every other "BD" of the page was then taken
                # for a copy of it and left out (2027-01-01).
                continue
            if line.source == "ocr" and line.confidence < 0.6 \
                    and not _DEDICATION.match(line.text):
                continue    # no word says what it is and its own words are a guess
            if line.box[1] < title.box[1]:
                if _DEDICATION.match(line.text):
                    item("dedication", line)
                else:
                    item("other", line, sure=False, why="a line over the title")
            elif _DEDICATION.match(line.text) and not re.match(
                    r"^(for|pour|für)\s", line.text, re.I):
                item("dedication", line)
            elif _RIGHTS.search(line.text) or re.match(r"^published\b", line.text, re.I):
                item("other", line, sure=False, why="the publisher's line")
            elif not subtitle_taken:
                item("subtitle", line)
                subtitle_taken = True
            else:
                item("other", line, sure=False, why="a second line under the title")
        free = [line for line in free if id(line) not in used]

    # At the right margin: the composer, the topmost; anything under it with
    # no word to say what it is is offered.
    at_right = sorted((line for line in free if _align(line, left, right) == "right"),
                      key=lambda line: line.box[1])
    has_composer = reading.best("composer") is not None or reading.offered("composer") is not None
    for n, line in enumerate(at_right):
        take(line)
        if _DEDICATION.match(line.text) and re.match(r"^(to|dedicated|in mem)", line.text, re.I):
            item("dedication", line)
        elif genre_in(line.text):
            item("other", line, sure=False, why="what kind of piece it is")
        elif not has_composer:
            has_composer = True
            clean = name_like(line.text)
            item("composer", line, sure=clean, name=line.text,
                 why="" if clean else "it does not read as a name")
        else:
            item("other", line, sure=False,
                 why="at the right margin under the composer, with no word saying what it is")
    free = [line for line in free if id(line) not in used]

    # At the left margin: with no word to say so, a name there may be the
    # author of the words, or anything else.
    for line in free:
        take(line)
        if _DEDICATION.match(line.text):
            item("dedication", line, sure=False, why="at the left margin")
        elif line.source == "ocr" and line.confidence < 0.6:
            continue
        elif staff.top - line.box[3] <= 5 * space and (instruments.is_change(line.text) or not (
                name_like(line.text) and line.box[0] <= left + 0.06 * (right - left))):
            # On the staff's own ground: a playing instruction, a pencilled
            # note, a dynamic.  A real part had ten of them listed.
            continue
        else:
            item("other", line, sure=False, why="at the left margin, with no word saying "
                 "what it is")


def player_lists(lines: list[Line]) -> dict[str, list[str]]:
    """What each player needs, off a page with no music: {"Percussion 1":
    ["Tubular Bells", "Marimba", ...]}.

    A heading is a player ("Percussion 1:", "Timpani"); the lines after it are
    theirs as long as half of what stands between the commas is an instrument."""
    out: dict[str, list[str]] = {}
    now: list[str] | None = None
    for line in sorted(lines, key=lambda l: (l.box[1], l.box[0])):
        head, colon, after = line.text.partition(":")
        head = head.strip()
        if instruments.is_any(head) or instruments.plain(head) == "timpani":
            now = out.setdefault(head, [])
            if not after.strip():
                continue
            said = after
        else:
            said = line.text
        if now is None:
            continue
        names = [re.sub(r"\(\W*\)", "", name).strip(" .*(") for name in re.split(r"[,;](?![^(]*\))", said)]
        names = [name for name in names if name]
        if names and 2 * sum(bool(instruments.in_text(name)) for name in names) >= len(names):
            now += names
        elif now:
            now = None
    return {head: names for head, names in out.items() if names}


# -------------------------------------------------------------------- reading


def with_drum_staves(page):
    """A page no five-line staff was found on, with its percussion staves of
    one line (`detect.single`) or of two in their place, each as tall as five
    lines are: such pages had no heading read, and a third player's went to
    the second (2026-12-31).  Staves of two lines are told by their clefs,
    which stand one under another where the staves begin, and by a line beside
    each: a cover's drawing and a list of who plays what held such clefs, and
    both pages were said to be music not read (2027-01-01)."""
    from dataclasses import replace

    from .detect import single
    from .model import Staff, System

    height, width = page.image.shape[:2]
    found = single.find(page.image)
    if found.one_line_page and found.head:
        space = float(found.head)
        staves = [(line.y_at(width / 2), line.x0, line.x1) for line in found.lines]
    else:
        ink = single.binarise(page.image, 160)
        clefs = [c for c in single.clefs(ink) if c[0] < width / 4 and single.ruled_beside(ink, c)]
        column = max(([c for c in clefs if abs(c[0] - at[0]) <= at[3]] for at in clefs),
                     key=len, default=[])
        if len(column) < 2:
            return page
        space = sorted(c[3] for c in column)[len(column) // 2]
        staves = [(c[2], c[0] - space, width - c[0]) for c in sorted(column, key=lambda c: c[2])]
    return replace(page, space=space, systems=[
        System([Staff([y + k * space for k in range(-2, 3)], space, int(x0), int(x1), index=0)],
               page.page.index, k) for k, (y, x0, x1) in enumerate(staves)])


def read(source, pages=None, dpi: float | str = 300.0, progress=None) -> Reading:
    """The front matter of every page of `source` (a path or an open source).
    `progress(done, total)` is told before each page."""
    from .pipeline import analyse
    from .sources import PageSource, open_source, parse_pages

    src = source if isinstance(source, PageSource) else open_source(source)
    indices = parse_pages(pages, src.page_count()) if pages is None or isinstance(pages, str) \
        else [int(i) for i in pages]
    reading = Reading()
    if not _ocr_available():
        reading.warnings.append("tesseract is not installed: only a PDF's own text is read")
    begun = False
    for done, index in enumerate(indices):
        if progress is not None:
            progress(done, len(indices))
        try:
            _src, detected, used_dpi = analyse(src, pages=[index], dpi=dpi)
            page = detected[0]
            if not page.systems:    # a drum part's page has no other staff to stand over
                page = with_drum_staves(page)
            lines = page_lines(page, src, used_dpi)
            # The piece starts on the first page with music on it: a bound
            # score opens with a cover and a list of players, and its title
            # page was the third.
            first = not begun and bool(page.systems)
            begun = begun or first
            classify(lines, page, first, reading)
            if not page.systems:
                for head, names in player_lists(_pdf_lines(src, index, used_dpi, index + 1) or []).items():
                    reading.lists.setdefault(head, names)
        except Exception as exc:    # the words are a bonus; a page that fails is said
            reading.warnings.append(f"page {index + 1}: the front matter was not read ({exc})")
    _opening(reading)
    _in_order(reading)
    _book(reading)
    return reading


_ROMAN = {"I": 1, "V": 5, "X": 10}


TOP_OF_A_PAGE = "the top of a page"


def _an_ending(text: str) -> bool:
    """A number that is no movement's where the layout does not say so: one
    with no words after it ("1." and "2." under the brackets of an ending,
    "18." of a page), and a first after the music has begun ("1. Opt.
    Repeat", "1. Pl." of a player).  Of 27 starts said on the user's pieces
    four were written and five asked about for these (2027-01-01)."""
    number, title = numbered(text) or ("", "")
    return not title and number.strip(" .").isdigit() or _count(number) == 1


def _count(number: str) -> int | None:
    """A movement's number as a count: "2", "No. 3", "IV"."""
    digits = re.search(r"\d+", number)
    if digits:
        return int(digits.group())
    letters = [c for c in number.upper() if c in _ROMAN]
    if not letters or len(letters) != sum(c.isalpha() for c in number):
        return None
    total = 0
    for here, after in zip(letters, [*letters[1:], ""]):
        value = _ROMAN[here]
        total += -value if after and _ROMAN[after] > value else value
    return total


def _in_order(reading: Reading) -> None:
    """Movements are numbered one after another; a rehearsal letter is not.

    A real part letters its rehearsal marks A to X, and "I", "V" and "X" came
    back as three movements.  A number that does not follow the one before is
    not a movement's: a letter standing alone is dropped, a heading with words
    is offered and says why."""
    last = None
    for movement in list(reading.movements):
        count = _count(movement.number) if movement.number else None
        if count is None:
            continue
        bare = not (numbered(movement.title) or ("", ""))[1]
        follows = count == last + 1 if last is not None else count in (1, 2)
        lettered = bare and reading.letters >= 2 and re.fullmatch(r"[IVX]", movement.number)
        # Out of turn with nothing in the layout to say a movement starts
        # here: a letter, or an up-bow read as "V".  With the layout's word
        # for it, it is kept as an offer: on a scan the numeral before it may
        # be the one that was not read.
        if lettered or (bare and not follows and len(movement.cues) < 2):
            reading.movements.remove(movement)
            reading.items = [i for i in reading.items if not (
                i.role == "tempo" and i.page == movement.page and i.system == movement.system)]
        elif follows:
            last = count
        else:
            movement.sure = False
            movement.cues.append("its number does not follow the one before")


def _book(reading: Reading) -> None:
    """Where later pages are headed with another part's name, say so."""
    first = reading.best("part") or reading.offered("part")
    if first is None:
        # the first page's own name was not made out: the first header that was
        first = next((Item("part", seen.part, seen.page, (0, 0, 0, 0), 0.0, seen.source)
                      for seen in reading.pages if seen.part), None)
    if first is None:
        return
    mine = _letters(first.text)
    for seen in reading.pages:
        if seen.page > first.page and seen.part and _close(_letters(seen.part), mine) < 0.7:
            reading.warnings.append(
                f"page {seen.page} is headed {seen.part!r} where page {first.page} is headed "
                f"{first.text!r}: this file may hold more than one part")


def read_into(tree, spans, source, pages=None, dpi: float | str = 300.0,
              given_title: str = "", say=None, file_name: str = "") -> tuple[list[dict], dict]:
    """Read the front matter of `source` and write what was surely read into
    `tree` (`front_matter.apply`): (doubts as dictionaries, the sidecar's
    `front_matter` block).  `spans` say which bars are on which page."""
    from . import front_matter

    reading = read(source, pages, dpi)
    if file_name and not given_title.strip():
        for item in reading.items:
            if item.role == "title" and not item.sure:
                item.spelled = in_name(item.text, file_name) or ""
    found, block = front_matter.apply(tree, spans, reading, given_title)
    if say is not None:
        written = [role for role, entry in block["fields"].items() if entry["written"]]
        marked = sum(1 for m in block["movements"] if m["written"] and not m["first"])
        line = "front matter: " + (", ".join(written) + " written" if written
                                   else "nothing written")
        if marked:
            line += f"; {marked} movement start(s) marked"
        open_ones = sum(1 for d in found if not d["resolved"])
        if open_ones:
            line += f"; {open_ones} thing(s) read and not written, listed"
        say(line)
    return found, block
