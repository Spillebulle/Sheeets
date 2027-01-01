"""Where one printed part ends and the next begins in a file that holds several.

A publisher's set, a scanner left running or a folder joined to one PDF puts
"Percussion 1", "Percussion 2" and "Timpani" behind one another in one file.
Read as one part they are played one after the other, and every bar number,
rest count and clef after the first part is checked against the wrong page.

What tells them apart is printed at the head of each page, and nothing here
looks at a note.  A part's first page has the piece's title in large type with
the part's name at the left margin; its later pages repeat the name, small, in
the middle or at the margin.  So a page begins another part when

* it has a title block and a name that is not the name of the part before; or
* it has the title block the part before began with once more, title and
  composer at the same size, and not the very same name (one that cannot be
  read is not the same: a part prints its title block once); or
* it has two lines or more of the part's first page at the same places and of
  the same size (title, dedication, arranger), whatever size that is, and
  another name or another line where the name stands; or
* it has no title and a name that cannot be the same part's: the same word
  with another number ("Percussion 1", "Percussion 2"); or
* it has no title, another name, and a page number that does not follow: a
  "-4-" under "Xylophone" behind the "-2-" of "Timpani" is a loose page of
  another player's.

An instrument over the first bar is not a part's name (a player changes
instrument), a movement's heading is not a title block of another part while
the name goes on, and a page that says nothing belongs to the part before it.
The figures are in `NOTES.md`, "Several printed parts in one file".
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Sequence

from . import front_read, instruments

TITLE = 1.55          # a title's letters, in staff spaces; a running header's are 1.0-1.4
CLEAR = 4.5           # a name stands this many spaces over the staff; over the first bar 0.5-4.1
MARGIN = 0.03         # and begins within this much of the page's width of the staff's left end
ALIKE = 0.8           # two readings of one name
THE_SAME = 0.92       # and of one name where the title is printed again: "Xylophone, SD" is not "Xylophone, BD"


@dataclass(frozen=True)
class Line:
    """One line of words over a page's first staff."""

    text: str
    height: float                 # of its letters, in staff spaces
    left: float                   # fractions of the page's width
    right: float
    up: float                     # staff spaces from its foot to the first staff
    sure: float = 1.0


@dataclass(frozen=True)
class Head:
    """What one page prints over its first staff."""

    page: int
    lines: tuple[Line, ...] = ()
    margin: float = 0.07          # where its staves begin, a fraction of the width
    systems: int = 1


@dataclass
class Part:
    """One printed part: its pages (as the heads number them) and its name."""

    pages: list[int]
    names: list[str] = field(default_factory=list)
    title: str = ""
    size: float = 0.0             # of its title where it began with a title block, in staff spaces
    at: int | None = None         # the page number its last page prints or, printing none, has
    corner: str = ""              # what stands where a name does, where none there is known as one
    opens: bool = True            # whether its first page here is its page 1: the one with a title
    first: Head | None = None     # what its first page prints over the music

    @property
    def name(self) -> str:
        """What to call it: the player ("Percussion 2") without the list of
        instruments under it, or the instruments where that is all it says."""
        first = self.names[:1]
        if first and (numbers(first[0]) or instruments.is_any(first[0])):
            return first[0].strip(" ,;:")
        return ", ".join(name.strip(" ,;:") for name in self.names) or self.corner.strip(" ,;:")


_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
_PAGE_NUMBER = re.compile(r"\s*[-–—]\s*\d{1,2}\s*[-–—]?\s*$|^\s*\d{1,2}\s*[-–—]\s*")
_PLAYER = re.compile(r"^\W*(?:(\d{1,2})\s*\.?\s*(?:pl|player|spiller)\b|(?:pl|player|spiller)\s*\.?\s*(\d{1,2})\b)", re.I)
_STICKS = re.compile(r"[^\W\d_]{3,}\s+(?:mallets?|sticks?|beaters?)\b", re.I)   # "wooden mallets" says how
_NUMBERED = re.compile(r"([^\W\d_]{3,})(?:\.?\s*\(?\s*(?=\d)|\.?[\s(]+)(\d{1,2}|[ivx]{1,3})\b\)?", re.I)


def _plain(text: str) -> str:
    return "".join(c for c in _PAGE_NUMBER.sub("", text).casefold() if c.isalnum())


def numbers(text: str) -> dict[str, int]:
    """The numbered names in a line: "Percussion II" -> {"percussion": 2},
    "2. Pl. Tambourine" -> {"player": 2}."""
    text = _PAGE_NUMBER.sub("", text)
    out: dict[str, int] = {}
    player = _PLAYER.match(text)
    if player:
        out["player"] = int(player.group(1) or player.group(2))
    for word, number in _NUMBERED.findall(text):
        if front_read.instrument_in(word) is None and not instruments.is_any(word):
            continue
        out[word.casefold().rstrip("s")] = _ROMAN.get(number.casefold()) or \
            (int(number) if number.isdigit() else 0)
    return {word: n for word, n in out.items() if n}


def is_name(text: str) -> bool:
    """Whether a line names a part: an instrument, a player, a mixed setup."""
    if front_read.tempo_in(text) or _STICKS.search(text):
        return False
    return bool(numbers(text) or front_read.instrument_in(text) or instruments.is_any(text)
                or _PLAYER.match(text) or len(text.split()) <= 6 and instruments.in_text(text))


def _same_text(a: str, b: str) -> bool:
    one, two = _plain(a), _plain(b)
    if not one or not two:
        return False
    if re.findall(r"\d", one) != re.findall(r"\d", two) and one not in two and two not in one:
        return False
    return one in two or two in one or \
        difflib.SequenceMatcher(None, one, two).ratio() >= ALIKE


def _identical(one: Sequence[str], two: Sequence[str]) -> bool:
    a, b = _plain(" ".join(one)), _plain(" ".join(two))
    return bool(a and b) and re.findall(r"\d", a) == re.findall(r"\d", b) and \
        difflib.SequenceMatcher(None, a, b).ratio() >= THE_SAME


def same_name(one: Sequence[str], two: Sequence[str]) -> bool | None:
    """Whether two pages' names are one part's: None where they cannot say."""
    if not one or not two:
        return None
    first: dict[str, int] = {}
    second: dict[str, int] = {}
    for text in one:
        first.update(numbers(text))
    for text in two:
        second.update(numbers(text))
    shared = set(first) & set(second)
    if shared:
        return all(first[word] == second[word] for word in shared)
    if any(_same_text(a, b) for a in one[:1] for b in two) or \
            any(_same_text(a, b) for a in one for b in two[:1]):
        return True
    return False


def names_of(head: Head) -> list[str]:
    """The part's names at a page's left margin, from the top, or its running
    header where that names a part."""
    at_margin = [line for line in head.lines
                 if line.up >= CLEAR and abs(line.left - head.margin) <= MARGIN
                 and line.right < 0.5 and is_name(line.text)]
    if at_margin:
        return [line.text for line in sorted(at_margin, key=lambda l: -l.up)]
    running = [line for line in head.lines
               if line.up >= 2.0 and line.height < TITLE
               and abs((line.left + line.right) / 2 - 0.5) <= 0.04 and is_name(line.text)]
    running.sort(key=lambda l: -l.up)
    return [line.text for line in running[:1]]


def corner_of(head: Head) -> str:
    """The line at a titled page's top left corner, over the title, where the
    part's name stands: what to call a part by whose name is no known
    instrument's.  It names a part and never tells two apart."""
    title, _size = title_of(head)
    over = [line.up for line in head.lines if line.text == title]
    at = [line for line in head.lines if over and line.up > max(over) and line.height < TITLE
          and abs(line.left - head.margin) <= MARGIN and line.right < 0.4
          and sum(c.isalpha() for c in line.text) >= 2 and not front_read.tempo_in(line.text)]
    return max(at, key=lambda l: l.up).text if at else ""


def title_of(head: Head) -> tuple[str, float]:
    """(the large line in the middle of a page's head, its size where a
    composer or an arranger stands at its right as on a first page, else 0)."""
    large = [line for line in head.lines
             if line.height >= TITLE and line.up >= CLEAR and line.left > head.margin + 0.03
             and abs((line.left + line.right) / 2 - 0.5) <= 0.15
             and sum(c.isalpha() for c in line.text) >= 4]
    if not large:
        return "", 0.0
    title = max(large, key=lambda l: l.height)
    beside = any(line is not title and line.right > 0.82 and line.left > 0.55 and line.up >= 2.0
                 and sum(c.isalpha() for c in line.text) >= 6 for line in head.lines)
    return title.text, title.height if beside else 0.0


PLACE = 0.015         # of the page's width: a line printed again stands within this of where it stood
SIZE = 0.12           # and its letters are as tall, but for this share


def _leftmost(head: Head) -> str:
    """The highest line at a page's left margin that is no tempo: a name, known or not."""
    at = [line for line in head.lines if line.up >= CLEAR and abs(line.left - head.margin) <= MARGIN
          and line.right < 0.4 and sum(c.isalpha() for c in line.text) >= 4
          and not front_read.tempo_in(line.text)]
    return max(at, key=lambda l: l.up).text if at else ""


def block_again(first: Head | None, head: Head) -> bool:
    """Whether a page prints the title block of a part's first page once more
    over another name.  By where its lines stand and not by how large they
    are: in a set of four the title's letters came to 1.56 spaces on one page
    and 1.47 on the next, under what a title's are (`TITLE`), and in a set of
    two the title was written by hand and not read at all; each time two
    players' parts were read as one (2027-01-01)."""
    if first is None:
        return False
    one, two = _leftmost(first), _leftmost(head)
    if not one or not two or _identical([one], [two]):
        return False

    def block(of: Head, name: str) -> list[Line]:
        return [line for line in of.lines if line.up >= CLEAR and line.text != name and not is_name(line.text)
                and sum(c.isalpha() for c in line.text) >= 6 and not front_read.tempo_in(line.text)]

    mine, there = block(first, one), block(head, two)
    again = {k for k, line in enumerate(mine) for other in there
             if abs(line.left - other.left) <= PLACE and abs(line.right - other.right) <= PLACE
             and abs(line.height - other.height) <= SIZE * line.height
             and difflib.SequenceMatcher(None, _plain(line.text), _plain(other.text)).ratio() >= 0.9}
    return len(again) >= 2


_RUNNING = re.compile(r"[^\W\d_]\W+[-–—]\s*(\d{1,2})\s*[-–—]?\s*$|^\s*[-–—]\s*(\d{1,2})\s*[-–—]\s*$")


def page_number(head: Head) -> int | None:
    """The number a page's running header prints between or behind dashes
    ("Title -4-", "- 4 -").  A bare number is not one: it may be a bar's."""
    for line in sorted(head.lines, key=lambda l: -l.up):
        found = _RUNNING.search(line.text)
        if found and line.up >= 2.0:
            return int(found[1] or found[2])
    return None


def _opens(title: str, number: int | None) -> bool:
    """Whether a part's first page in the file is its own first page.  A later
    page repeats the name small and prints no title, or a page number."""
    return bool(title) and number in (None, 1)


def split(heads: Sequence[Head]) -> list[Part]:
    """The printed parts of a file, in order, each with its pages.  One part
    where nothing says otherwise."""
    parts: list[Part] = []
    waiting: list[int] = []               # pages with no music before the first with some
    for head in heads:
        if not head.systems:
            (parts[-1].pages if parts else waiting).append(head.page)
            continue
        names = names_of(head)
        title, full = title_of(head)
        number = page_number(head)
        if not parts:
            parts.append(Part([*waiting, head.page], names, title, full, number or 1,
                              corner_of(head), number in (None, 1), head))
            continue
        now = parts[-1]
        same, block = same_name(now.names, names), False
        if full and now.size and _same_text(title, now.title) and \
                abs(full - now.size) <= 0.2 * now.size:
            begins = not _identical(now.names, names)
        elif block_again(now.first, head) and same is not True:
            begins = block = True
        elif title and same is False:
            begins = True
        elif title and full and not names:
            begins = len(parts) > 1        # a file already known to hold several
        elif not title and same is False:
            known = {word for text in now.names for word in numbers(text)}
            begins = bool(known & {word for text in names for word in numbers(text)}) \
                or None not in (number, now.at) and number != now.at + 1
        else:
            begins = False
        if begins:
            parts.append(Part([head.page], names, title, full, number or (1 if title else None),
                              corner_of(head) or (_leftmost(head) if block else ""),
                              _opens(title, number) or block and number in (None, 1), head))
            continue
        now.at = number or (now.at + 1 if now.at else None)
        now.pages.append(head.page)
        if not now.names and names:
            now.names = names
        if not now.title and title and full:
            now.title, now.size = title, full
    return parts or [Part(waiting)]
