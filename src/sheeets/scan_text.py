"""The words above and below the staff, read off a picture of the page.

`staff_text` writes the words a PDF carries as text at their bars.  A scan
carries none, and this reads them: where the words are, what they say, and
how far either can be trusted.  Which bar a text stands over is `staff_text`'s
business and is worked out there exactly as for a PDF.

Where the words are.  The first engine boxes every sign of the music it sees
and draws no box on words (one dynamic inside a sentence, over six pages of a
real part), so what is left of the ink when the staves, everything touching
them and everything boxed is taken away is words, a frame, or dirt.  The rest
is gathered into letters, words and lines by size, baseline and distance.

What they say.  Tesseract's single-line mode, one line at a time, on the
line's own ink and nothing else's, read twice at two sizes.  A metronome
mark is taken apart at its equals sign, which is found as two strokes one over
the other and not read: the note before it is told by its shape, and only the
number is asked of tesseract, as a number.

How far to trust it.  "Which of a known list is it" is the only question that
can be answered well enough to write into a player's part (`words.py` records
why): a line is `sure` when both readings are the same letters and every word
of it is one that is printed over staves (`LEXICON`), or when it is a
metronome mark with the number the same both times.  Anything else that reads
as words is offered, not written.  The figures are in `NOTES.md`, "Words off
a scan".
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

from . import instruments
from .staff_text import NOTE, Printed

# ---------------------------------------------------------------- the words

TEMPO = """grave largo larghetto lento adagio adagietto andante andantino moderato allegretto
allegro vivace vivo presto prestissimo maestoso marziale marcia animato agitato cantabile
sostenuto tranquillo scherzando giocoso grazioso pesante rubato comodo energico espressivo
largamente risoluto brillante misterioso mysterioso funebre doloroso grandioso meccanico
appassionato deciso feroce furioso leggiero lontano lugubre mesto calmo sereno semplice
religioso trionfale valse waltz march swing shuffle ballad bossa samba rock funk latin
lively slowly slow slower fast faster quick quickly brightly bright briskly brisk gently
freely flowing broadly broad steady steadily driving stately solemn majestic majestically
spirited heavy heavily calm calmly relaxed moderately moderate dark intense
intensely cadenza mosso tempo stringendo string allargando allarg allargendo accelerando
accel ritardando ritard rit riten ritenuto rallentando rall calando morendo smorzando
smorz slentando ritmico marcato marcatissimo fuoco moto brio anima spirito grazia forza
bravura espressione langsam schnell lebhaft ruhig sehr bewegt massig lent vif anime modere
chaos meditative mechanical mysterious triumphant joyful playful expressively expressive
doppio movimento""".split()

HOW = """lv lasciar vibrare sim simile sec secco soli solo tutti div divisi unis unison arco
pizz pizzicato sord sordino sordini sul pont ponticello tasto col legno spicc spiccato trem
tremolo mute muted mutes open closed close cup straight harmon plunger bucket stopped bouche
loco gliss glissando cresc crescendo dim diminuendo decresc decrescendo espress espr dolce
leggiero legato marc marcato stacc staccato ten tenuto ad lib libitum sempre subito sub
roll rolls rim rims shot rimshot non sticks stick mallet mallets beater beaters brush brushes
hotrods rods hard soft medium yarn rubber wooden wood metal brass plastic fingers thumb hand
hands damp dampen damped choke choked edge centre center bell dome snares snare on off with
without let ring vibrate motor bow bowed scrape rute tacet play fill fills ossia
normal norm hold fine coda segno dal capo last time first second only""".split()

INSTRUMENT = """perc percussion timp timpani timps drum drums drumkit drumset kit set snare
side bass tenor kick tom toms tomtom tamtam tam gong cym cymbal cymbals sus susp suspended crash
ride splash china hihat hihats hhat hhats hats hat triangle tri trgl tamb tambourine tambourin glock
glockenspiel xylo xyl xylophone vib vibes vibraphone marimba mar mrb marimbas crotales
crot chimes tubular bells bell sleigh wood block blocks woodblock woodblocks temple
castanets cast claves clave maracas maraca shaker guiro cabasa congas conga bongos bongo
lc timbales timbale cowbell cowbells agogo whip slapstick ratchet vibraslap flexatone anvil
celesta piano flute piccolo oboe clarinet bassoon horn trumpet
cornet flugel flugelhorn trombone euphonium euph tuba baritone violin viola cello
windchimes wind mark tree thunder sheet siren whistle bd sd tt sdr bdr dr hh gran cassa piatti tamburo
tamburino muta""".split()

# Words that join the others and say nothing on their own.
JOIN = """a al alla all con e ed ma non troppo assai quasi poco piu meno molto un il la lo in
di da come prima primo i ii l listesso istesso stesso sempre very much little more less
bit the and as at of to take change back from for by like or not no too gradually getting
big small large med low high if poss possible half ds dc both""".split()

# The names there are of percussion instruments, in five languages, and the
# words for how one is played (`instruments`).  Long words only: a short one is
# too easily what a misread of another comes out as.
_NAMES, _WAYS_OF = instruments.lexicon(5)
_OF_BEFORE = frozenset(TEMPO) | frozenset(HOW) | frozenset(INSTRUMENT) | frozenset(JOIN)
INSTRUMENT += sorted(_NAMES - _OF_BEFORE)
HOW += sorted(_WAYS_OF - _NAMES - _OF_BEFORE)

LEXICON = frozenset(TEMPO) | frozenset(HOW) | frozenset(INSTRUMENT) | frozenset(JOIN)
# What says something standing alone; "on", "with" and their like do not.
TELLING = (frozenset(TEMPO) | frozenset(HOW) | frozenset(INSTRUMENT)) - frozenset(
    "on off with without non let set only last first second time ten side mark sheet "
    "tree sub wind cast mar col all".split())

# What says something only with another word: "mosso" alone is the end of a
# "Poco più mosso" whose start was not read.
COMPANY = frozenset("mosso tempo fuoco moto brio anima spirito grazia forza bravura "
                    "espressione movimento".split())
# A line that ends in one of these goes on in the next line.
UNFINISHED = frozenset("with on off the and as at of to take by for from without di con al alla "
                       "all e ed un il la in into piu ma con non".split())

# What tesseract's English cannot spell.
ACCENTED = {"piu": "più", "massig": "mässig", "bouche": "bouché"}


def plain(text: str) -> str:
    """Small letters and digits only, without accents."""
    flat = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in flat if c.isalnum())


def fold(word: str) -> str:
    """A word with the strokes tesseract cannot tell apart as one: "rall."
    comes back as "rail.", "mallets" as "maliets"."""
    return "".join("l" if c in "il1|!" else c for c in word)


_FOLDED: dict[str, str] = {}
for _word in sorted(LEXICON):
    if fold(_word) in _FOLDED:
        _FOLDED[fold(_word)] = ""               # two of the list: neither
    else:
        _FOLDED[fold(_word)] = _word
# "Piu" has a letter tesseract's English has not: Pil, Pit, Piti, PiG, Pii.
_PIU = re.compile(r"^[Pp][iIl1][^\s.,]{1,3}$")
_AFTER_PIU = frozenset("mosso lento vivo vivace allegro animato presto moto adagio largo "
                       "tranquillo sostenuto".split())


# "S.D.Snares off": a stop and a word with no space between them.
_RUN_ON = re.compile(r"\.(?=[^\W\d_]{3})")


def match(text: str) -> list[tuple[str, str]] | None:
    """A line's words as (as read, as the lexicon has it), or None where one
    of them is not in it or none of them says anything.  "B. D." is one word,
    and so are "H-hats" and "L'istesso"."""
    read = [t for t in _RUN_ON.sub(". ", text).split() if plain(t)]
    out: list[tuple[str, str]] = []
    k = 0
    while k < len(read):
        word = read[k]
        key = fold(plain(word))
        after = plain(read[k + 1]) if k + 1 < len(read) else ""
        if key not in _FOLDED and _PIU.match(word) and after in _AFTER_PIU:
            out.append((word, "piu"))
        elif len(key) == 1 and len(after) == 1 and _FOLDED.get(key + fold(after)):
            out.append((f"{word} {read[k + 1]}", _FOLDED[key + fold(after)]))
            k += 1
        elif key == "l" and out and out[-1][1] == "tempo":
            out.append(("I", "i"))
        elif out and out[-1][1] in INSTRUMENT and re.fullmatch(r"[1-4]\.?", word):
            out.append((word, plain(word)))       # "tom 2"
        elif _FOLDED.get(key):
            out.append((word, _FOLDED[key]))
        else:
            return None
        k += 1
    if not any(word in TELLING and (word not in COMPANY or len(out) > 1) for _as, word in out):
        return None
    return out if out[-1][1] not in UNFINISHED or out[-1][1] in ("off", "on") else None


def known(text: str) -> bool:
    return match(text) is not None


def spelled(text: str) -> str:
    """A line of known words as it is written: the letters the lexicon's, the
    capitals and the stops the page's, a stray mark at either end gone."""
    out = []
    for word, want in match(text) or []:
        letters = [c for c in word if c.isalnum()]
        if plain(word) != want or want in ACCENTED and word.isascii():
            lone = "".join(letters)
            put = ACCENTED.get(want, want)
            put = put.upper() if lone.isupper() and len(lone) > 2 else (
                put.capitalize() if lone[:1].isupper() else put)
            if word.find(lone) >= 0:
                word = word.replace(lone, put)
            elif len(letters) == len(want):       # stops or a hyphen inside it
                new = iter(put)
                word = "".join(next(new) if c.isalnum() else c for c in word)
        lone = "".join(c for c in word if c.isalpha())
        if not (lone.islower() or lone.isupper() or lone[1:].islower() or "-" in word
                or "." in word.rstrip(".")):
            word = word[:1] + word[1:].lower()        # "MOSSo", "TomS"
        out.append(word)
    text = " ".join(out).strip(" '\"`,;:*-@&")
    return re.sub(r"(?<=\w)\.\.$", ".", text)


# ---------------------------------------------------------------- the ink


@dataclass
class Piece:
    """One letter, or a stroke of one; `eq` an equals sign; `note` the note
    before one, as (its length, dotted)."""

    x0: int
    y0: int
    x1: int
    y1: int
    labels: tuple[int, ...]
    eq: bool = False
    note: tuple[str, bool] | None = None
    weak: bool = False                    # an equals sign that could be a letter

    @property
    def tall(self) -> int:
        return self.y1 - self.y0

    @property
    def wide(self) -> int:
        return self.x1 - self.x0


@dataclass
class Row:
    """One line of words as ink."""

    pieces: list[Piece]
    foot: float = 0.0                     # the baseline
    size: float = 0.0                     # of its type, pixels (the em)
    stops: list[Piece] = field(default_factory=list)   # what is too small to be a letter

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (min(p.x0 for p in self.pieces), min(p.y0 for p in self.pieces),
                max(p.x1 for p in self.pieces), max(p.y1 for p in self.pieces))


@dataclass
class Ink:
    """A page's ink with the music taken out."""

    image: np.ndarray
    labels: np.ndarray
    keep: np.ndarray                      # per label: not the music's
    pieces: list[Piece]
    small: list[Piece]                    # stops, dots, hyphens, specks
    frames: list[tuple[int, int, int, int]]
    space: float
    paper: int = 255
    dark: float = 200.0                   # paper less ink, in greys


@dataclass
class Found:
    """One line as read."""

    printed: Printed
    sure: bool
    readings: list[tuple[str, float]] = field(default_factory=list)
    why: str = ""                         # why it is not sure
    agree: bool = True                    # the readings are the same letters
    after: "Row | None" = None            # words level with a mark that are not its


# How far from the paper towards the ink a pixel has to be to count as ink.
SOFT = 0.35


def _greys(image: np.ndarray) -> tuple[float, float]:
    """(the paper's grey, how much darker the ink is)."""
    sample = image[::4, ::4]
    paper = float(np.percentile(sample, 70))
    return paper, paper - float(np.percentile(sample, 0.5))


def ink_of(image: np.ndarray, staves: Sequence[tuple[float, float]],
           signs: Sequence[Sequence[float]]) -> Ink | None:
    """The page's ink less the music: what touches a staff, what the first
    engine boxed (`signs`, boxes), and what is too big or too long to be a
    letter."""
    from scipy import ndimage

    paper, dark = _greys(image)
    if dark <= 40 or not staves:
        return None
    level = paper - SOFT * dark
    space = float(np.median([(bottom - top) / 4 for top, bottom in staves])) or 1.0
    labels, count = ndimage.label(image < level, structure=np.ones((3, 3), bool))
    where = ndimage.find_objects(labels)
    keep = np.ones(count + 1, bool)
    keep[0] = False
    for top, bottom in staves:
        rows = labels[max(0, int(top) - 1):int(bottom) + 2]
        keep[np.unique(rows)] = False
    boxes = np.asarray(list(signs), float).reshape(-1, 4)
    frames, pieces, small = [], [], []
    for n, (ys, xs) in enumerate(where, start=1):
        if not keep[n]:
            continue
        tall, wide = ys.stop - ys.start, xs.stop - xs.start
        if tall > 3.2 * space or wide > 9 * space or (wide > 3 * space and tall < 0.35 * space):
            keep[n] = False
            if tall > 1.2 * space and wide > 1.2 * space:
                frames.append((xs.start, ys.start, xs.stop, ys.stop))
            continue
        if len(boxes):
            across = np.minimum(boxes[:, 2], xs.stop) - np.maximum(boxes[:, 0], xs.start)
            down = np.minimum(boxes[:, 3], ys.stop) - np.maximum(boxes[:, 1], ys.start)
            if ((across > 0.6 * wide) & (down > 0.6 * tall)).any():
                keep[n] = False
                continue
        piece = Piece(xs.start, ys.start, xs.stop, ys.stop, (n,))
        if tall >= 0.4 * space and wide >= 0.08 * space:
            pieces.append(piece)
        elif tall * wide >= 4:
            small.append(piece)
    ink = Ink(image, labels, keep, pieces, small, frames, space, int(paper), dark)
    _equals(ink)
    _notes(ink)
    ink.pieces.sort(key=lambda p: p.x0)
    return ink


def _equals(ink: Ink) -> None:
    """Find the equals signs: two flat strokes of one length, one right over
    the other, or (on a photocopy the two run together) one block that is
    lighter along its middle."""
    space = ink.space
    flat = sorted((p for p in ink.small + ink.pieces
                   if p.wide >= 2 * p.tall and 0.35 * space <= p.wide <= 1.8 * space),
                  key=lambda p: (p.y0, p.x0))
    out: list[Piece] = []
    used: set[int] = set()
    for k, a in enumerate(flat):
        for b in flat[k + 1:]:
            if id(a) in used or id(b) in used:
                continue
            if -1 <= b.y0 - a.y1 <= max(a.wide, b.wide) \
                    and abs(a.x0 - b.x0) <= 0.2 * a.wide + 1 \
                    and abs(a.x1 - b.x1) <= 0.2 * a.wide + 1:
                used |= {id(a), id(b)}
                out.append(Piece(min(a.x0, b.x0), a.y0, max(a.x1, b.x1), b.y1,
                                 a.labels + b.labels, True))
    for p in ink.small + ink.pieces:
        if id(p) in used or p.tall < 4 or not 0.35 * space <= p.wide <= 1.8 * space \
                or not 1.25 * p.tall <= p.wide <= 3 * p.tall:
            continue
        # Both its strokes run its whole length: each half of it says so.
        half = p.wide // 2
        if half < 3:
            continue
        parts = [ink.image[p.y0:p.y1, p.x0 + k * half:p.x0 + (k + 1) * half].mean(axis=1)
                 for k in range(2)]
        if all(_two_strokes(rows, ink.dark) for rows in parts):
            used.add(id(p))
            out.append(Piece(p.x0, p.y0, p.x1, p.y1, p.labels, True, weak=True))
    ink.small[:] = [p for p in ink.small if id(p) not in used]
    ink.pieces[:] = [p for p in ink.pieces if id(p) not in used] + out


def _two_strokes(rows: np.ndarray, dark: float) -> bool:
    """Dark, lighter, dark, from top to bottom."""
    k = int(np.argmax(rows[1:-1])) + 1 if len(rows) > 2 else 0
    inner = [j for j in range(1, len(rows) - 1)
             if rows[j] - max(rows[:j].min(), rows[j + 1:].min()) >= 0.06 * dark]
    return bool(k) and bool(inner)


FILLED, HOLLOW = 0.7, 0.45


def _notes(ink: Ink) -> None:
    """Find the note before each equals sign that has a number after it, and
    put it among the pieces as one.  It is looked for in the greys of the
    page and not among the marks: on a photocopy its stem is a shadow a
    sixth as dark as its head, and is no mark at all."""
    for eq in [p for p in ink.pieces if p.eq]:
        middle = (eq.y0 + eq.y1) / 2
        after = [p for p in ink.pieces if not p.eq and p.y0 < middle < p.y1
                 and 0 <= p.x0 - eq.x1 < 2.5 * eq.wide and p.tall < 5 * eq.wide]
        if not after:
            eq.eq = not eq.weak
            continue
        digit = min(after, key=lambda p: p.x0)
        size, foot = digit.tall / 0.72, digit.y1
        found = note_before(ink, eq, foot, size)
        if found is None:
            eq.eq = not eq.weak           # an "m" or an "a", as like as not
            continue
        x0, x1, kind = found
        top = int(foot - 1.05 * size)
        # an engraver's stem may be taller than the figures are
        taken = [p for p in ink.pieces + ink.small if not p.eq and p.x0 >= x0 - 2
                 and p.x1 <= eq.x0 and p.y1 < foot + 0.2 * size
                 and p.y0 > foot - (1.75 if p.x0 <= x1 and p.y1 > foot - 0.5 * size
                                    else 1.2) * size]
        gone = {id(p) for p in taken}
        ink.pieces[:] = [p for p in ink.pieces if id(p) not in gone]
        ink.small[:] = [p for p in ink.small if id(p) not in gone]
        ink.pieces.append(Piece(x0, top, x1, int(foot), tuple(n for p in taken for n in p.labels),
                                note=kind))


def note_before(ink: Ink, eq: Piece, foot: float, size: float
                ) -> tuple[int, int, tuple[str, bool]] | None:
    """(left, right, (its length, dotted)) of the note an equals sign is set
    after, or None where what stands there is not a note with its stem up."""
    level = ink.paper - SOFT * ink.dark
    a, b = max(0, int(eq.x0 - 1.6 * size)), eq.x0
    y0, y1 = max(0, int(foot - 0.36 * size)), int(foot + 0.1 * size)
    low = ink.image[y0:y1, a:b].astype(float)
    if low.size == 0:
        return None
    inked = (low < level).sum(axis=0) >= 2
    runs, start = [], None
    for x, on in enumerate([*inked, False]):
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x))
            start = None
    narrow = []
    while runs and runs[-1][1] - runs[-1][0] < 0.22 * size:
        narrow.append(runs.pop())
    dot = None
    for start, end in narrow:
        # A dot is a solid round; the grain of a photocopy between the note and
        # the sign is not, and the end of an eighth's flag hangs from the stem.
        solid = (low[:, start:end] < ink.paper - 0.5 * ink.dark).sum(axis=0).max()
        hung = ink.image[int(foot - 0.6 * size):int(foot - 0.4 * size),
                         a + start:a + end].astype(float)
        if runs and start - runs[-1][1] < 0.45 * size and solid >= 0.07 * size and not (
                hung.size and float((ink.paper - hung).mean()) > 0.15 * ink.dark):
            dot = (start, end)
    dotted = dot is not None
    if not runs:
        return None
    x0, x1 = runs[-1][0] + a, runs[-1][1] + a
    if not 0.25 * size <= x1 - x0 <= 0.95 * size or eq.x0 - x1 > 1.0 * size:
        return None
    rows = np.flatnonzero((ink.image[y0:y1, x0:x1] < level).sum(axis=1) >= 0.3 * (x1 - x0))
    if not len(rows):
        return None
    top, bottom = y0 + int(rows[0]), y0 + int(rows[-1]) + 1
    # the stem: the darkest column over the head, over the head's right side
    up0, up1 = max(0, int(foot - 0.85 * size)), int(foot - 0.42 * size)
    over = ink.paper - ink.image[up0:up1, x0 - 2:x1 + 3].astype(float).mean(axis=0)
    stem = int(np.argmax(over))
    if over[stem] < 0.08 * ink.dark:
        return None
    stem += x0 - 2
    # The head's own width ends at its stem; what is right of it is a flag.
    if stem - x0 < 0.22 * size or stem - x0 > 0.62 * size:
        return None
    left = over[:max(1, int(0.6 * (stem - x0)))]
    if left.max() > 0.5 * over[stem - x0 + 2]:
        return None                       # a letter: "d" has a bowl, "b" its stem at the left
    # A flag crosses every row right of the stem, close to it in one font and
    # half a letter away in another (an eighth was written as a quarter).
    right = ink.paper - ink.image[up0:up1, stem + 3:int(stem + 0.42 * size)].astype(float)
    crossed = float((right > 0.35 * ink.dark).any(axis=1).mean()) if right.size else 0.0
    if 0.4 < crossed < 0.6:
        return None
    flag = crossed >= 0.6
    head = ink.paper - ink.image[top:bottom, x0:stem].astype(float)
    tall, wide = head.shape
    if tall < 4 or wide < 4:
        return None
    core = head[int(0.35 * tall):max(int(0.65 * tall), int(0.35 * tall) + 1),
                int(0.3 * wide):max(int(0.7 * wide), int(0.3 * wide) + 1)]
    # how dark the middle of the head is beside its darkest: a stem-up note
    # in between is blurred print and is not called either
    share = float(np.percentile(core, 20)) / max(float(np.percentile(head, 95)), 1.0)
    if flag:
        kind = "eighth" if share > FILLED else None
    else:
        kind = "quarter" if share > FILLED else "half" if share < HOLLOW else None
    end = a + dot[1] if dotted else max(x1, stem + 2)
    return (x0, end, (kind, dotted)) if kind else None


def _foot(pieces: Sequence[Piece]) -> float:
    """The baseline: the height the most letters stand on.  The dot of an i
    stands on nothing."""
    middle = (min(p.y0 for p in pieces) + max(p.y1 for p in pieces)) / 2
    feet = [p.y1 for p in pieces if not p.eq and p.y1 > middle] or [p.y1 for p in pieces]
    best = max(feet, key=lambda f: (sum(1 for g in feet if abs(f - g) <= 1.5), -f))
    near = [g for g in feet if abs(best - g) <= 1.5]
    return sum(near) / len(near)


def _size(pieces: Sequence[Piece]) -> float:
    """The size of the type: a capital is 0.72 of it."""
    foot = _foot(pieces)
    up = sorted(foot - p.y0 for p in pieces if not p.eq and not p.note) or [pieces[0].tall]
    return max(up[int(0.85 * (len(up) - 1))], 1.0) / 0.72


def rows_of(ink: Ink) -> list[Row]:
    """Letters into words, words into lines."""
    space = ink.space
    words: list[list[Piece]] = []
    for piece in ink.pieces:
        best = None
        for word in words:
            top, foot = min(p.y0 for p in word), max(p.y1 for p in word)
            tall = max(p.tall for p in word)
            shared = min(foot, piece.y1) - max(top, piece.y0)
            apart = piece.x0 - max(p.x1 for p in word)
            if shared > 0.5 * min(foot - top, piece.tall) \
                    and apart < 0.3 * max(tall, piece.tall) \
                    and max(foot, piece.y1) - min(top, piece.y0) <= 3.4 * space \
                    and (best is None or apart < best[0]):
                best = (apart, word)
        if best is None:
            words.append([piece])
        else:
            best[1].append(piece)
    rows: list[Row] = []
    for word in sorted(words, key=lambda w: min(p.x0 for p in w)):
        one = Row(word, _foot(word), _size(word))
        best = None
        for row in rows:
            apart = one.box[0] - row.box[2]
            size = max(row.size, one.size)
            level = abs(one.foot - row.foot) <= max(2.0, 0.1 * size)
            if not level and (word[0].eq or row.pieces[-1].eq):
                # An equals sign stands above the baseline, and is joined by
                # being level with what it stands beside.
                level = min(one.box[3], row.box[3]) - max(one.box[1], row.box[1]) \
                    > 0.5 * min(one.box[3] - one.box[1], row.box[3] - row.box[1])
            if level and -0.2 * size < apart < 0.62 * size and (best is None or apart < best[0]):
                best = (apart, row)
        if best is None:
            rows.append(one)
        else:
            row = best[1]
            row.pieces = row.pieces + word
            row.foot, row.size = _foot(row.pieces), _size(row.pieces)
    lone = [r for r in rows if len(r.pieces) < 2 and r.box[2] - r.box[0] <= 1.5 * space]
    rows = [r for r in rows if not any(r is one for one in lone)]
    for row in rows:
        _take_lone(row, lone)
        row.pieces.sort(key=lambda p: p.x0)
        _stops(ink, row)
    ink.lone = [one.pieces[0] for one in lone]
    return rows


def row_of(ink: Ink, pieces: Sequence[Piece]) -> Row | None:
    """Some of a line's letters as a line of their own."""
    if not pieces:
        return None
    row = Row(list(pieces), _foot(pieces), _size(pieces))
    _stops(ink, row)
    return row


def _take_lone(row: Row, lone: list[Row]) -> None:
    """A figure or a letter on its own, level with a line and close to it, is
    its last word or its first: "tom 2" was read as "tom", both times and
    surely, where the space before the 2 was set wide."""
    taken = True
    while taken:
        taken = False
        for one in list(lone):
            p = one.pieces[0]
            apart = max(p.x0 - row.box[2], row.box[0] - p.x1)
            if -2 <= apart < 1.0 * row.size and abs(p.y1 - row.foot) <= max(2.0, 0.1 * row.size) \
                    and 0.4 * row.size <= p.tall <= 1.0 * row.size:
                row.pieces.append(p)
                lone.remove(one)
                taken = True


def _stops(ink: Ink, row: Row) -> None:
    """The stops, dots, hyphens and accents of a line: small marks inside it,
    close over it, or close after its last letter at the foot."""
    x0, y0, x1, y1 = row.box
    top = min(y0, row.foot - 0.75 * row.size)
    inside = [p for p in ink.small if p.x0 >= x0 - 2 and p.x1 <= x1 + 2
              and p.y0 >= top - 0.25 * row.size and p.y1 <= y1 + 2]
    edge = x1
    for p in sorted(ink.small, key=lambda p: p.x0):
        if 0 <= p.x0 - edge + 2 < 0.35 * row.size and p.x1 > edge \
                and row.foot - 0.4 * row.size <= p.y0 and p.y1 <= row.foot + 0.25 * row.size \
                and max(p.wide, p.tall) <= 0.4 * row.size:
            inside.append(p)
            edge = p.x1
    row.stops = inside


# ------------------------------------------------------------ reading a line


HEIGHTS, THIRD = (60, 44), 90


def crop_of(ink: Ink, pieces: Sequence[Piece]) -> np.ndarray:
    """These marks on paper and nothing else: every other mark in their box
    is painted over, with the grey edge round it."""
    from scipy import ndimage

    if not pieces:
        return np.zeros((0, 0), np.uint8)
    x0, y0 = min(p.x0 for p in pieces), min(p.y0 for p in pieces)
    x1, y1 = max(p.x1 for p in pieces), max(p.y1 for p in pieces)
    labels = [n for p in pieces for n in p.labels]
    edge = 3
    a, b = max(0, y0 - edge), min(ink.image.shape[0], y1 + edge)
    c, d = max(0, x0 - edge), min(ink.image.shape[1], x1 + edge)
    piece, seen = ink.image[a:b, c:d].copy(), ink.labels[a:b, c:d]
    mine = np.isin(seen, np.asarray(labels))
    other = (seen > 0) & ~mine
    piece[ndimage.binary_dilation(other, iterations=2) & ~ndimage.binary_dilation(mine)] = \
        ink.paper
    return np.pad(piece, max(8, int(0.4 * (y1 - y0))), constant_values=ink.paper)


def ocr(crop: np.ndarray, height: int, digits: bool = False) -> tuple[str, float]:
    """One line by tesseract's single-line mode, at a height: (text, how sure
    0-1, the least sure of its words)."""
    from PIL import Image

    if crop.size == 0:
        return "", 0.0
    scale = height / crop.shape[0]
    picture = Image.fromarray(crop).resize((max(1, round(crop.shape[1] * scale)), height),
                                           Image.LANCZOS)
    extra = ["-c", "tessedit_char_whitelist=0123456789-"] if digits else []
    with tempfile.TemporaryDirectory(prefix="sheeets-text-") as tmp:
        path = Path(tmp) / "line.png"
        picture.save(path)
        out = subprocess.run(["tesseract", str(path), "stdout", "--psm", "7", *extra,
                              "-c", "tessedit_create_tsv=1"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace",
                             env={**os.environ, "OMP_THREAD_LIMIT": "1"})   # several run at once
    words = []
    for line in out.stdout.splitlines()[1:] if out.returncode == 0 else []:
        cells = line.split("\t")
        if len(cells) >= 12 and cells[0] == "5" and cells[11].strip():
            words.append((cells[11].strip(), max(0.0, float(cells[10])) / 100))
    return (" ".join(w for w, _ in words).strip("|[]{}_~ "),
            min((c for _, c in words), default=0.0))


# ------------------------------------------------------------ what a line says


_LV = re.compile(r"^\(?[lLIi1|!]+[.,]?\s*[lLI]?[.,]?\s*[vVyY][.,]?\)?$")
_LETTER = re.compile(r"^[^\w]*[A-Z]{1,2}[^\w]*$")       # a rehearsal letter
_AFTER = re.compile(r"^\((?:in|a) \d{1,2}\)$", re.I)
_ABOUT = re.compile(r"^\(?(?:c|ca|circa|approx)[.,]?$", re.I)
SLOWEST, FASTEST = 20, 300


NUMBER_HEIGHTS = (44, 60, 90)
_HOLES = {"0": 1, "4": 1, "6": 1, "8": 2, "9": 1}


def holes_agree(ink: Ink, number: Sequence[Piece], count: str) -> bool:
    """The closed loops in a number's figures are those of what it was read
    as.  Tesseract read the "90" of a blurred page as "20" at three sizes of
    five, the same each time and 0.9 sure; a nine has a loop and a two has
    not."""
    from scipy import ndimage

    want = sum(_HOLES.get(c, 0) for c in count)
    x0, x1 = min(p.x0 for p in number), max(p.x1 for p in number)
    y0, y1 = min(p.y0 for p in number), max(p.y1 for p in number)
    grey = np.pad(ink.image[max(0, y0 - 1):y1 + 1, max(0, x0 - 1):x1 + 1].astype(float), 2,
                  constant_values=ink.paper)
    grey = ndimage.zoom(grey, 3, order=1)
    least = (0.05 * 3 * (y1 - y0)) ** 2
    seen = []
    for part in (0.35, 0.5, 0.65):
        light, n = ndimage.label(grey >= ink.paper - part * ink.dark)
        outer = light[0, 0]
        areas = ndimage.sum_labels(np.ones_like(light), light, range(1, n + 1)) if n else []
        seen.append(sum(1 for k, area in enumerate(areas, 1) if k != outer and area >= least))
    # a blurred four's is the first to fill; a speck of grain makes one more
    return sum(1 for n in seen if want - count.count("4") <= n <= want) >= 2


CLOSE = 0.12                    # no space between two letters of a word is wider


def metronome(ink: Ink, row: Row, sizes: Sequence[int] = HEIGHTS) -> Found | None:
    """A line with an equals sign in it as a metronome mark, or None."""
    signs = [k for k, p in enumerate(row.pieces[:-1]) if p.eq]
    if not signs:
        return None
    # the one with a note before it: two level strokes of a word's letters
    # made another, in "Allegro con brio"
    at = max(signs, key=lambda k: (k > 0 and row.pieces[k - 1].note is not None, k))
    eq, right = row.pieces[at], row.pieces[at + 1:]
    number = [right[0]]
    for piece in right[1:]:
        # a "1" stands apart; a bracket is taller, and goes under the line
        if piece.x0 - number[-1].x1 > 0.32 * row.size or piece.tall > 1.15 * right[0].tall \
                or piece.y1 - right[0].y1 > max(1.5, 0.08 * right[0].tall):
            break
        number.append(piece)
    rest = right[len(number):]

    def stops(a: float, b: float) -> list[Piece]:
        return [p for p in row.stops if p.x0 >= a and p.x1 <= b]

    picture = crop_of(ink, number)
    counts = [ocr(picture, h, digits=True) for h in NUMBER_HEIGHTS]
    if not all(re.fullmatch(r"\d{1,4}", text) for text, _ in counts):
        return None
    count = max(counts, key=lambda c: c[1])[0]
    sure = all(text == count for text, _ in counts) and SLOWEST <= int(count) <= FASTEST
    why = "" if sure else "its number was read two ways"
    if sure and not holes_agree(ink, number, count):
        sure, why = False, "its figures do not have the shapes of the number read"
    left = row.pieces[:at]
    unit = left[-1].note if left else None
    if unit and len(left) > 1 and left[-2].wide > 0.4 * left[-2].tall \
            and left[-1].x0 - left[-2].x1 < CLOSE * row.size \
            and right[0].x0 - eq.x1 < CLOSE * row.size:
        return None                           # the "dan" of "ritardando"
    before = left[:-1] if unit else left
    if unit is None:
        sure, why = False, "its note could not be told"
    said, tail, bracket = "", "", False
    if before:
        words = crop_of(ink, before + stops(before[0].x0, (left[-1] if unit else eq).x0))
        reads = [ocr(words, h)[0] for h in sizes]
        said = reads[0].strip()
        if said.endswith("(") and rest:       # "Adagio (note = 60)"
            reads, said = [r.strip().rstrip("( ") for r in reads], said.rstrip("( ")
            bracket = True
        voted = _vote([(read, 1.0) for read in reads])
        if not said:
            pass
        elif re.fullmatch(r"[A-Z]{1,2}", said):
            said = ""                             # the rehearsal letter beside it
        elif voted is not None:
            said = spelled(voted)
        elif not (plain(reads[0]) == plain(reads[1]) and _ABOUT.match(said)):
            sure, why = False, "the words before it were not read surely"
        elif _ABOUT.match(said):
            said = said.replace(",", ".")
            if before[0].tall < 0.85 * number[0].tall:
                said = said.lower()           # "c." and "C." are one shape
    after = None
    if rest and bracket:                      # its closing bracket, and what is another text
        after, rest = row_of(ink, rest[1:]), []
    if rest:
        words = crop_of(ink, rest + stops(number[-1].x1, 10 ** 6))
        reads = [ocr(words, h)[0] for h in sizes]
        tail = reads[0].strip()
        if known(tail):                       # "crash", over the note beside the mark
            after, tail = row_of(ink, rest), ""
        elif not (plain(reads[0]) == plain(reads[1]) and _AFTER.match(tail)):
            sure, why = False, "the words after it were not read surely"
    text = " ".join(t for t in (said, NOTE, "=", count, tail) if t)
    printed = _printed(ink, row, text)
    printed.bold = weight(ink, row, number) > BOLD
    printed.unit, printed.dotted = unit if unit else ("quarter", False)
    found = Found(printed, sure, list(counts), why, len({t for t, _ in counts}) == 1)
    found.after = after
    return found


# How thick a letter's strokes are beside the size of its type, from which it
# is bold.  Over the real part's 150 lines of four letters and more, clean,
# scanned and photocopied, plain type with a tall letter in it is 0.08-0.12
# and bold 0.13-0.22.
BOLD = 0.127


def weight(ink: Ink, row: Row, figures: Sequence[Piece] = ()) -> float:
    """How thick a line's strokes are, in sizes of its type; 0 where it has
    no letter taller than its others to tell the size by (`figures` are all
    of one height, and need none)."""
    out, up = [], []
    for p in figures or row.pieces:
        if p.eq or p.note or p.tall < 0.35 * row.size:
            continue
        up.append(row.foot - p.y0)
        ys, xs = slice(max(0, p.y0 - 1), p.y1 + 1), slice(max(0, p.x0 - 1), p.x1 + 1)
        grey = np.clip(ink.paper - ink.image[ys, xs].astype(float), 0, None) / ink.dark
        grey[(ink.labels[ys, xs] > 0) & ~np.isin(ink.labels[ys, xs], p.labels)] = 0
        strokes = (np.diff((grey > 0.5).astype(int), axis=1) == 1).sum(axis=1)
        if (strokes > 0).any():
            out.append(float(np.median(grey.sum(axis=1)[strokes > 0] / strokes[strokes > 0])))
    if not out or not figures and (
            len(out) < 3 or max(up) < 1.2 * float(np.percentile(up, 30))):
        return 0.0
    return float(np.median(out)) / row.size


def _printed(ink: Ink, row: Row, text: str) -> Printed:
    x0, _y0, x1, _y1 = row.box
    return Printed(text, (float(x0), row.foot - 0.95 * row.size, float(x1),
                          row.foot + 0.2 * row.size), row.size, bold=weight(ink, row) > BOLD)


UNKNOWN = "not one of the words known here"


# A line that begins with one of these began in the line before it.
CARRIED = frozenset("con ma e ed di and with non al alla".split())


def _one_text(a: str, b: str) -> bool:
    """Two lines of known words that are one set wide: "Susp." and "Cym.",
    "Allegro" and "con fuoco", "tamb." and "on h/h"."""
    first, second = match(a) or [], match(b) or []
    if not first or not second:
        return False
    return second[0][1] in CARRIED or first[-1][1] in INSTRUMENT and (
        second[0][1] in ("on", "off") or all(word in INSTRUMENT for _as, word in first + second))


def _joined(found: list[Found]) -> list[Found]:
    """Rows that are one line set wide: level, of one size and less than a
    letter apart.  What is written of a line is all of it or none: "China
    cym." is not what a page says that says "China cym. if poss."""
    out: list[Found] = []
    for f in sorted(found, key=lambda f: f.printed.box[0]):
        size = f.printed.size
        for g in out:
            a, b = g.printed, f.printed
            if a.unit or b.unit or g.sure and f.sure and not _one_text(a.text, b.text):
                continue                      # "Vivace" beside "Vivo": two texts
            large = max(a.size, size)
            apart = b.box[0] - a.box[2]
            level = abs(a.box[3] - 0.2 * a.size - b.box[3] + 0.2 * b.size) \
                <= max(2.0, 0.07 * large) and min(a.size, size) > 0.65 * large \
                and -0.2 * large < apart < (1.7 if g.sure and f.sure else 0.95) * large
            # "snares" has no tall letter and "off" in italics two that go under
            # the line: neither says where the line is, and the words do.
            said = g.agree and f.agree and known(f"{a.text} {b.text}") \
                and 0 < apart < 0.6 * large \
                and min(a.box[3], b.box[3]) - max(a.box[1], b.box[1]) > 0.5 * min(a.size, size)
            if level or said:
                a.text = f"{a.text} {b.text}"
                a.box = (a.box[0], min(a.box[1], b.box[1]), b.box[2], max(a.box[3], b.box[3]))
                a.size, a.bold = large, a.bold or b.bold
                g.agree = g.agree and f.agree
                g.readings = g.readings + f.readings
                g.sure = g.agree and known(a.text)
                g.why = "" if g.sure else UNKNOWN if g.agree else "it was read two ways"
                if g.sure:
                    a.text = spelled(a.text)
                break
        else:
            out.append(f)
    return out


def _whole(found: list[Found], lone: Sequence[Piece] = ()) -> list[Found]:
    """A sure line set close over or under one of its size that was not read
    surely is half a text, and is not sure: a hand-lettered "molto" over
    "rall." came back as "rall.".  So is one with an unread word close beside
    it ("Sus." and a "cym." no reading could make out), or with a letter there
    that is in no line: where print has run together "poco a poco cresc." came
    back as "poco", a lone "a" and "poco cresc."."""
    for f in [f for f in found if f.sure and not f.printed.unit]:
        a = f.printed
        if any(0.25 * a.size < p.tall < 0.9 * a.size
               and 0 < max(p.x0 - a.box[2], a.box[0] - p.x1) < 1.0 * a.size
               and min(p.y1, a.box[3]) - max(p.y0, a.box[1]) > 0.8 * p.tall for p in lone):
            f.sure, f.why = False, "a letter beside it was not read"
            continue
        for g in found:
            b = g.printed
            if g.sure or b.unit or sum(c.isalpha() for c in b.text) < LETTERS:
                continue
            large, small = max(a.size, b.size), min(a.size, b.size)
            apart = abs((a.box[3] - 0.2 * a.size) - (b.box[3] - 0.2 * b.size))
            shared = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
            if 0.6 * large < apart < 1.4 * large and small > 0.75 * large \
                    and shared > 0.3 * min(a.box[2] - a.box[0], b.box[2] - b.box[0]):
                f.sure, f.why = False, "the line over or under it was not read surely"
                break
            if apart <= 0.6 * large and -0.8 * large < shared <= 0.2 * large:
                f.sure, f.why = False, "the word beside it was not read surely"
                break
    return found


def _words(row: Row) -> list[list[Piece]]:
    """A line's letters as words, by the space between them."""
    out: list[list[Piece]] = []
    for piece in row.pieces:
        if out and piece.x0 - max(p.x1 for p in out[-1]) < 0.17 * row.size:
            out[-1].append(piece)
        else:
            out.append([piece])
    return out


def _short(row: Row) -> bool:
    """An "l" and a "v": two letters, the second well under the first (an
    "IV" is level)."""
    tall = [p for p in row.pieces if p.tall > 0.25 * row.size]
    return len(tall) == 2 and tall[1].tall < 0.85 * tall[0].tall \
        and tall[0].wide < 0.8 * tall[1].wide


def _vote(reads: Sequence[tuple[str, float]]) -> str | None:
    """The reading two of them agree on, word for word as the lexicon has
    them, where no other is known words that differ; None otherwise."""
    said: dict[tuple[str, ...], list[tuple[float, str]]] = {}
    for text, sure in reads:
        words = match(text)
        if words:
            said.setdefault(tuple(w for _, w in words), []).append((sure, text))
    if len(said) != 1:
        return None
    (votes,) = said.values()
    return max(votes)[1] if len(votes) >= 2 else None


def read_row(ink: Ink, row: Row, sizes: Sequence[int] = HEIGHTS) -> Found | None:
    """One line of the page, read; None where it is not words."""
    if any(p.eq for p in row.pieces):
        found = metronome(ink, row, sizes)
        if found is not None and (found.sure or not any(p.weak for p in row.pieces)
                                  or found.agree and len(found.readings[0][0]) in (2, 3)):
            return found
    crop = crop_of(ink, row.pieces + row.stops)
    reads = [ocr(crop, h) for h in sizes]
    if _short(row) and any(t for t, _ in reads) and all(_LV.match(t) for t, _ in reads if t):
        both = all(t for t, _ in reads)
        return Found(_printed(ink, row, "l.v."), both, reads,
                     "" if both else "it was read one time of two", both)
    text = max(reads, key=lambda r: r[1])[0]
    if sum(c.isalpha() for c in text) < 2 or _LETTER.match(text):
        return None
    sure = _vote(reads)
    if sure is None and any(known(t) for t, _ in reads):
        # One reading of the two is all known words: a third says whether.
        reads.append(ocr(crop, THIRD))
        sure = _vote(reads)
    if sure is not None:
        return Found(_printed(ink, row, spelled(sure)), True, reads)
    # A rehearsal letter level with the words and close before or after them is
    # not one of them, and is of another size: "HI HAT" is all one.  A figure
    # is left where it is: "tom 2" was cut to "tom", whose letters are small.
    parts = _words(row)
    if len(parts) > 1:
        for rest, alone in ((parts[1:], parts[0]), (parts[:-1], parts[-1])):
            letters = [p.tall for word in rest for p in word]
            if len(alone) > 2 or not rest or 0.87 < max(p.tall for p in alone) / np.percentile(
                    letters, 85) < 1.15:
                continue
            lone = ocr(crop_of(ink, alone), HEIGHTS[0])[0]
            if re.fullmatch(r"[A-Z]{1,2}", lone) and text.split() and \
                    plain(text.split()[0 if alone is parts[0] else -1]) == plain(lone):
                return read_row(ink, row_of(ink, [p for word in rest for p in word]), sizes)
    agree = len({fold(plain(t)) for t, _ in reads}) == 1
    return Found(_printed(ink, row, text), False, reads,
                 UNKNOWN if agree else "it was read two ways", agree)


# Print smaller than this between two staff lines is enlarged before its
# letters are looked for: at 9 px a letter's thin strokes are a pixel of grey.
SMALL, AT_LEAST = 12.0, 16.0


def read(image: np.ndarray, staves: Sequence[tuple[float, float]],
         signs: Sequence[Sequence[float]]) -> list[Found]:
    """Every line of words on a page outside its staves, in the page's own
    pixels."""
    if not staves or not shutil.which("tesseract"):
        return []
    space = float(np.median([(bottom - top) / 4 for top, bottom in staves])) or 1.0
    scale = AT_LEAST / space if space < SMALL else 1.0
    if scale != 1.0:
        from PIL import Image

        image = np.asarray(Image.fromarray(image).resize(
            (round(image.shape[1] * scale), round(image.shape[0] * scale)), Image.LANCZOS))
        staves = [(top * scale, bottom * scale) for top, bottom in staves]
        signs = [[v * scale for v in box] for box in signs]
    ink = ink_of(image, staves, signs)
    if ink is None:
        return []
    rows = rows_of(ink)
    with ThreadPoolExecutor(4) as pool:
        found = [f for f in pool.map(lambda row: read_row(ink, row), rows) if f is not None]
        after = [f.after for f in found if f.after is not None]
        found += [f for f in pool.map(lambda row: read_row(ink, row), after) if f is not None]
    found = _whole(_joined(found), ink.lone)
    if scale != 1.0:
        for f in found:
            f.printed.box = tuple(v / scale for v in f.printed.box)
            f.printed.size /= scale
    return found


# ------------------------------------------------------------- for one page


# What was read and is not known words is offered where it reads as words at
# all.  The scraps of music that were read as letters (99 of them over the
# real part and 88 engraved pages) are two letters, or below this.
OFFER, LETTERS = 0.6, 3
_STICKING = re.compile(r"^[RLBrlb\W\d]+$")


def worth_offering(f: Found) -> bool:
    letters = [c for c in f.printed.text if c.isalpha()]
    if f.printed.unit:
        return True
    return len(letters) >= LETTERS and not _STICKING.match(f.printed.text) \
        and min((c for _t, c in f.readings), default=0.0) >= (OFFER if f.agree else 0.4) \
        and sum(len(t) > 1 for t in f.printed.text.split()) > 0


def all_staves(found: Sequence[tuple[float, float]], detections: Sequence[Mapping]
               ) -> list[tuple[float, float]]:
    """The staves found on the page and the ones only the first engine saw.

    Its box round a bar is the staff's height to a pixel or two (medians of
    0 to 2 px over 30 real and simulated pages).  Small print in a phone's
    picture lost 14 of 56 staves here, all 14 of which it had bars on, and a
    text beside a staff that was not found goes to the next one: three of the
    46 written there were in a wrong bar."""
    lines: list[list[list[float]]] = []
    for box in sorted((d["xyxy"] for d in detections
                       if d.get("cls") == "measure" and d.get("conf", 0) >= 0.4),
                      key=lambda b: b[1]):
        for line in lines:
            top, bottom = (float(np.median([b[k] for b in line])) for k in (1, 3))
            if min(bottom, box[3]) - max(top, box[1]) > 0.5 * min(bottom - top, box[3] - box[1]):
                line.append(box)
                break
        else:
            lines.append([box])
    out = list(found)
    tall = float(np.median([b - a for a, b in found])) if found else 0.0
    for line in lines:
        top, bottom = (float(np.median([b[k] for b in line])) for k in (1, 3))
        if (0.7 * tall < bottom - top < 1.4 * tall if found else len(line) > 1) \
                and not any(min(b, bottom) - max(a, top) > 0 for a, b in out):
            out.append((top, bottom))
    return sorted(out)


def page(picture: Path, detections: Sequence[Mapping], front: Mapping | None, number: int
         ) -> tuple[list[Printed] | None, list[tuple[float, float]]]:
    """The lines of words on the picture the first engine read, for
    `staff_text.write`, and where its staves are: (None, []) where it has no
    staves or nothing to read with.  `detections` are the engine's, `front`
    the front matter's block, whose words are not read again here."""
    from PIL import Image

    from .detect import get_detector
    from .model import PageImage

    with Image.open(picture) as opened:
        image = np.asarray(opened.convert("L"))
    seen = get_detector().detect(PageImage(number - 1, image, 300.0))
    staves = all_staves([(staff.top, staff.bottom) for system in seen.systems
                         for staff in system.staves], detections)
    signs = [d["xyxy"] for d in detections
             if d.get("cls") != "measure" and d.get("conf", 0) >= 0.4]
    if not staves:
        return None, []
    taken = _front_boxes(front or {}, number, image.shape)
    doubtful = _front_boxes(front or {}, number, image.shape, written=False)
    out = []
    for f in read(image, staves, signs):
        line = f.printed
        middle = ((line.box[0] + line.box[2]) / 2, (line.box[1] + line.box[3]) / 2)
        if any(a <= middle[0] <= c and b <= middle[1] <= d
               for a, b, c, d in (taken if f.sure else taken + doubtful)):
            continue
        if not f.sure and not worth_offering(f):
            continue
        line.scanned, line.unsure = True, "" if f.sure else f.why or UNKNOWN
        line.plain_words = f.sure and not line.unit and not any(
            word in TEMPO for _as, word in match(line.text) or [("", "tempo")])
        out.append(line)
    return out, staves


def claimed(known: Sequence[str], front: Mapping) -> list[str]:
    """Front matter's words without those that are also printed over staves:
    an "Allegro" it took for a subtitle is not read again where it stands
    (`_front_boxes`), and the one over a later bar is."""
    free = {plain(entry.get("text", "")) for entry in [
        *(entry for name, entry in (front.get("fields") or {}).items() if name != "part"),
        *(front.get("others") or [])] if match(entry.get("text", ""))}
    return [text for text in known if plain(text) not in free]


def _front_boxes(front: Mapping, number: int, shape: Sequence[int], written: bool = True
                 ) -> list[tuple[float, ...]]:
    """Where a page's title, names and movement headings stand, in pixels; with
    `written` false what front matter read over the music and put nowhere: an
    "a tempo" over the first bars is that, and is the music's."""
    tall, wide = shape[:2]
    entries = [*(front.get("fields") or {}).values(), *(front.get("others") or []),
               *(front.get("movements") or [])]
    return [(box[0] * wide, box[1] * tall, box[2] * wide, box[3] * tall)
            for entry in entries for box in [entry.get("box")]
            if box and len(box) == 4 and entry.get("page") == number
            and bool(entry.get("written", True)) == written]
