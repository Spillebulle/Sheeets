"""Sharps, flats and naturals the page prints and the reading lost, and those
it made up.

The first engine sometimes boxes no accidental where one is printed, and the
note comes back plain; and it sometimes gives a note a flat or a sharp with
nothing behind it: no sign in the bar, none in the key, no tie.  Both sound
wrong and neither was said by anything (13 bars of 115 silently wrong on the
clean pictures of the drawn pieces; `NOTES.md`, "Right bars, not fewer
questions").

The page is its own pattern: the accidentals the detector was sure of are
held against the paper left of every other head.  How alike they are leaves a
wide gap between a printed sign and none -- on 10,684 heads with no sign
read, clean pictures, damaged ones and real scans, all but 19 came to 0.75 or
less, and the 19, at 0.85 to 1.00, were each a printed sign.

Under a percussion clef too: bells and mallets are printed there with their
flats and sharps in two publishers' parts, and the reading, whose notes have
no pitch there, dropped every sign without a word (`UNPITCHED`).

Pure but for the pictures it is given.  Changes `<accidental>` and `<alter>`
of pitched notes and `<accidental>` of others, nothing else.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

KIND = "written-as-printed"
UNSURE = "accidental-unexplained"
RESOLVED = "accidentals written as the original prints them"
UNPITCHED = "pitched-under-percussion-clef"
EXPLAINED = "a later step wrote what explains the note: its tie, or its sign"
NAMES_NOTES = " is sharp or flat in the reading with no "
SIGNS = {"accid_flat": ("flat", -1), "accid_sharp": ("sharp", 1), "accid_natural": ("natural", 0)}
PRINTED = .82       # so alike, a sign is printed: nothing was seen between 0.75 and 0.85
CLEAR = .76         # under this, none is
SURE = .8           # a box the detector is this sure of is a pattern
SEEN = .3           # a box fainter than this is no box
TALL = 1.3          # heads: every sign is at least so tall
PATTERNS = 4        # of each sign, a page
SAME = .03          # pages whose heads differ by more in height lend their patterns resized

_ORDER = "FCGDAEB"
_ALTER = {"sharp": 1, "flat": -1, "natural": 0, "double-sharp": 2, "sharp-sharp": 2,
          "flat-flat": -2, "natural-sharp": 1, "natural-flat": -1}
# what comes before <accidental> in a note
_BEFORE = {"grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument",
           "footnote", "level", "voice", "type", "dot"}


def _key_alter(step: str, fifths: int) -> int:
    if fifths > 0:
        return 1 if step in _ORDER[:fifths] else 0
    return -1 if fifths < 0 and step in _ORDER[::-1][:-fifths] else 0


def _place(note: ET.Element) -> tuple[str, str, str]:
    return ((note.findtext("staff") or "1").strip(), note.findtext("pitch/step") or "",
            note.findtext("pitch/octave") or "")


def _alter(note: ET.Element) -> int:
    return int(float(note.findtext("pitch/alter") or 0))


def _tied_in(note: ET.Element) -> bool:
    return any(t.get("type") == "stop" for t in note.findall("tie"))


def _events(measure: ET.Element) -> list[tuple]:
    """(ticks from the bar's start, 0 a key or 1 a note, what) in order of sounding."""
    at = last = 0
    out: list[tuple] = []
    for e in measure:
        ticks = int(float(e.findtext("duration") or 0))
        if e.tag == "attributes":
            out.extend((at, 0, key) for key in e.findall("key") if key.find("fifths") is not None)
        elif e.tag == "backup":
            at -= ticks
        elif e.tag == "forward":
            at += ticks
        elif e.tag == "note":
            if e.find("chord") is None:
                last = at
                at += 0 if e.find("grace") is not None else ticks
            if e.find("pitch") is not None:
                out.append((last, 1, e))
    return sorted(out, key=lambda event: event[:2])


def _walk(measure: ET.Element, keys: dict):
    """(note, what the signs before it, or the key, make it) for each pitched
    note of a bar.  `keys` (staff -> fifths) is carried from bar to bar.  A
    generator, so a sign written into a note counts for those after it."""
    signs: dict[tuple, int] = {}
    for _at, kind, what in _events(measure):
        if kind == 0:
            value = int(what.findtext("fifths") or 0)
            if what.get("number"):
                keys[what.get("number")] = value
            else:
                keys.clear()
                keys[""] = value
            continue
        place = _place(what)
        plain = _key_alter(place[1], keys.get(place[0], keys.get("", 0)))
        yield what, signs.get(place, plain)
        printed = (what.findtext("accidental") or "").strip()
        if printed in _ALTER:
            signs[place] = _ALTER[printed]


def _sound(note: ET.Element, alter: int) -> None:
    pitch = note.find("pitch")
    found = pitch.find("alter")
    if alter == 0:
        if found is not None:
            pitch.remove(found)
        return
    if found is None:
        found = ET.Element("alter")
        pitch.insert(1, found)
    found.text = str(alter)


def _write(note: ET.Element, name: str) -> None:
    found = ET.Element("accidental")
    found.text = name
    note.insert(sum(1 for child in note if child.tag in _BEFORE), found)


# ---------------------------------------------------------------- the page


def _tokens(reading: Mapping, family: str) -> list[dict]:
    from . import witness

    return [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict) and "box" in t
            and witness._detected(t).startswith(family)]


def _mine(sign: dict, heads: Sequence[dict], space: float) -> dict | None:
    """The head a sign's box stands before, level with it."""
    from . import witness

    x1, y1, x2, y2 = sign["box"]
    level = y1 + (y2 - y1) * (.7 if witness._detected(sign) == "accid_flat" else .5)
    near = [(h["box"][0] - x2, k) for k, h in enumerate(heads)
            if -.3 * space < h["box"][0] - x2 < 1.6 * space
            and abs((h["box"][1] + h["box"][3]) / 2 - level) < .35 * space]
    return heads[min(near)[1]] if near else None


class Page:
    """One page's heads, its boxed signs and the patterns cut from its sure ones."""

    def __init__(self, reading: Mapping, gray: np.ndarray):
        from . import witness

        self.gray = gray.astype(np.float32)
        self.heads = _tokens(reading, "note_")
        self.space = float(np.median([h["box"][3] - h["box"][1] for h in self.heads])) \
            if self.heads else 0.0
        self.boxed: dict[int, list[tuple[float, str]]] = defaultdict(list)
        self.sure: Counter = Counter()          # how many of each sign
        self.boxes = [t["box"] for t in (reading.get("tokens") or {}).values()
                      if isinstance(t, dict) and "box" in t and witness._confidence(t) >= SEEN
                      and not witness._detected(t).startswith(("measure", "staff", "system"))]
        self.found: dict[int, tuple[float, str]] = {}
        self.alone: set[int] = set()            # sure signs with no head after them
        cut: dict[str, list] = defaultdict(list)
        for sign in _tokens(reading, "accid_"):
            name, sure = witness._detected(sign), witness._confidence(sign)
            head = _mine(sign, self.heads, self.space)
            if name not in SIGNS or head is None:
                if name in SIGNS and sure >= SURE:
                    self.alone.add(id(sign))
                continue
            self.boxed[id(head)].append((sure, name))
            if sure >= SURE and sign["box"][3] - sign["box"][1] >= TALL * self.space:
                self.sure[name] += 1
                x1, y1, x2, y2 = (int(round(v)) for v in sign["box"])
                crop = self.gray[max(y1, 0):y2, max(x1, 0):x2]
                if min(crop.shape) >= 4 and crop.std() > 1:
                    middle = (head["box"][1] + head["box"][3]) / 2
                    cut[name].append((crop, y1 - middle))
        self.patterns = [(name, *found[k]) for name, found in cut.items()
                         for k in range(0, len(found), max(1, len(found) // PATTERNS))][:3 * PATTERNS + 3]

    def borrow(self, others: Sequence["Page"]) -> None:
        """Patterns of the signs this page has no sure one of, from the other pages."""
        from .repeat_ink import _resized

        have = {name for name, *_rest in self.patterns}
        for other in others:
            if other is self or not other.space or not self.space:
                continue
            scale = self.space / other.space
            for name, crop, off in list(other.patterns):
                if name in have or not .5 < scale < 2:
                    continue
                if abs(scale - 1) > SAME:
                    crop = _resized(crop, round(crop.shape[1] * scale), round(crop.shape[0] * scale))
                self.patterns.append((name, crop, off * scale))
            have = {name for name, *_rest in self.patterns}

    def trust(self, sure: Mapping[str, int]) -> None:
        """Drop the patterns that see their sign before more heads without one
        than the piece has sure ones (`sure`).  Signs are lost now and then,
        not mostly: in a part written by hand the one flat the detector was
        sure of was none, and matched the stave before 60 notes."""
        while self.patterns:
            seen = Counter(name for head in self.heads if not self.boxed.get(id(head))
                           for like, name in [self.likeness(head)] if like >= PRINTED)
            bad = {name for name, count in seen.items() if count > sure.get(name, 0)}
            if not bad:
                return
            self.patterns = [p for p in self.patterns if p[0] not in bad]
            self.found.clear()

    def bare(self, head: dict) -> bool:
        """Nothing the detector boxed stands where a sign would, and no other head."""
        x1, y1, _x2, y2 = head["box"]
        level, near = (y1 + y2) / 2, .35 * self.space
        return not any(b is not head["box"] and b[2] > x1 - self.space and b[0] < x1 - .1 * self.space
                       and b[3] > level - near and b[1] < level + near
                       and b[2] - b[0] < 3 * self.space for b in self.boxes)

    def likeness(self, head: dict) -> tuple[float, str]:
        """How much the paper left of a head looks like a sign, and which."""
        if id(head) not in self.found:
            self.found[id(head)] = self._likeness(head)
        return self.found[id(head)]

    def _likeness(self, head: dict) -> tuple[float, str]:
        from .repeat_ink import correlation

        x1, y1, _x2, y2 = head["box"]
        middle, best = (y1 + y2) / 2, (0.0, "")
        for name, crop, off in self.patterns:
            high, wide = crop.shape
            left, right = int(x1 - 1.5 * self.space - .6 * wide), int(x1 + .25 * self.space)
            top = int(middle + off - .25 * self.space)
            region = self.gray[max(0, top):top + high + int(.5 * self.space) + 1, max(0, left):right]
            found = correlation(region, crop)
            if found is not None and found.size:
                best = max(best, (float(np.nanmax(found)), name))
        return best


# ---------------------------------------------------------------- the rule


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               images: Mapping[int, object]) -> list[dict]:
    """Write each sign the page prints and the reading has none of, and take
    off each flat or sharp nothing explains where the paper before its head
    is clear.  Changes `tree`; returns a doubt's fields for each bar: resolved
    for what was written, open (`UNSURE`) where an unexplained one stands
    before paper that is neither clear nor a known sign, and where a sign the
    detector was sure of has no note after it (such a bar was wrong 7 times
    of 10, a note lost, and 6 of the 7 said nothing).

    Only bars whose heads pair one for one with the file's notes
    (`noteheads.pair`) are looked at.  A note tied in from before sounds what
    its tie carries and is left alone, and so is a note that has a sign.

    An unexplained flat or sharp was wrong in 18 of 20 bars the drawing could
    judge; in the other two its sign was printed and had been lost, which the
    likeness tells.  Two things leave it standing, and ask: a sign in the bar
    whose own note the reading lost (it may hold for this one), and the same
    sound on that line at the end of the bar before (a tie may be lost)."""
    from . import noteheads, witness

    staves = witness._staves(tree)
    if not staves:
        return []
    pages = {span.page: Page(readings[span.page], noteheads._picture(images[span.page]))
             for span in spans if readings.get(span.page) and images.get(span.page) is not None}
    for page in pages.values():
        page.borrow(list(pages.values()))
    sure = sum((page.sure for page in pages.values()), Counter())
    for page in pages.values():
        page.trust(sure)
    heads: dict[int, tuple[Page, dict]] = {}        # the file's note -> its head on its page
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    home: dict[tuple[int, int], int] = {}
    headless: set[tuple] = set()                    # bars with a sign whose note is lost
    for span in spans:
        page = pages.get(span.page)
        if page is None:
            continue
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(readings[span.page], len(staves), printed,
                                     witness.staves_on(staves, span)) or {}
        for (row, index), tokens in bars.items():
            part, number = staves[row]
            measures = part.findall("measure")
            if index >= len(measures):
                continue
            if any(id(token) in page.alone for token in tokens):
                headless.add((id(part), str(number), index))
                home[id(part), index] = span.page
            placed = noteheads._staff_notes(measures[index], number, divisions[id(part)][index])
            for token, (_onset, note) in noteheads.pair(tokens, placed) or []:
                heads[id(note)] = page, token
                home[id(part), index] = span.page
    several = {id(part): sum(1 for p, _n in staves if p is part) > 1 for part, _n in staves}
    out = _unpitched([part for part, _n in staves], heads, home, several)
    for part in dict.fromkeys(part for part, _n in staves):
        keys: dict[str, int] = {}
        carried: dict[tuple, tuple[int, int]] = {}   # a note changed and tied on: was, is
        ended: dict[tuple, int] = {}                 # what each line last sounded in the bar before
        for index, measure in enumerate(part.findall("measure")):
            put: dict[str, list[str]] = defaultdict(list)
            off: dict[str, list[str]] = defaultdict(list)
            open_: dict[str, list[str]] = defaultdict(list)
            after: dict[str, list[str]] = defaultdict(list)
            signed: set[tuple] = set()               # lines a sign stood on, so far in the bar
            written: set[tuple] = set()              # and those of them written here
            sounded: dict[tuple, int] = {}
            for note, meant in _walk(measure, keys):
                place, now = _place(note), _alter(note)
                was = now
                if _tied_in(note):
                    if place in carried and carried[place][0] == now:
                        _sound(note, carried[place][1])
                elif note.find("accidental") is None and id(note) in heads:
                    page, head = heads[id(note)]
                    boxed = max(page.boxed.get(id(head), []), default=(0.0, ""))
                    like, name = page.likeness(head) if page.patterns else (1.0, "")
                    if name and (like >= PRINTED or boxed[0] >= SURE and boxed[1] == name and like >= CLEAR):
                        word, alter = SIGNS[name]
                        _write(note, word)
                        _sound(note, alter)
                        written.add(place)
                        put[place[0]].append(f"{word} before {place[1]}{place[2]}")
                    elif now != meant:
                        clear = bool(page.patterns) and like < CLEAR and boxed[0] < SEEN and page.bare(head) \
                            and (id(part), place[0], index) not in headless \
                            and (place in sounded or ended.get(place) != now)
                        if place in written:
                            _sound(note, meant)
                            after[place[0]].append(place[1] + place[2])
                        elif clear and place not in signed:
                            _sound(note, meant)
                            off[place[0]].append(place[1] + place[2])
                        else:
                            open_[place[0]].append(place[1] + place[2])
                sounded[place] = _alter(note)
                if note.find("accidental") is not None:
                    signed.add(place)
                carried.pop(place, None)
                if _alter(note) != was and any(t.get("type") == "start" for t in note.findall("tie")):
                    carried[place] = was, _alter(note)
            ended = sounded
            for staff in sorted({*put, *off, *after, *open_}):
                where = {"page": home.get((id(part), index)), "part": part.get("id"),
                         "staff": int(staff) if several[id(part)] and staff.isdigit() else None,
                         "measure": index, "number": measure.get("number"), "suggestions": []}
                said = []
                if put[staff]:
                    said.append(f"the original prints a {' and a '.join(put[staff])} that the "
                                "reading did not have")
                if off[staff]:
                    said.append(f"the reading had {', '.join(dict.fromkeys(off[staff]))} sharp or flat with no sign in the bar, "
                                "in the key or across a tie, and the original prints none")
                if after[staff]:
                    said.append(f"{', '.join(dict.fromkeys(after[staff]))} later in the bar did not "
                                "follow the sign printed before it")
                if said:
                    out.append({**where, "kind": KIND, "resolved": RESOLVED,
                                "detail": "; ".join(said) + "; written as the original has it"})
                if open_[staff]:
                    out.append({**where, "kind": UNSURE, "resolved": "",
                                "detail": f"{', '.join(dict.fromkeys(open_[staff]))}{NAMES_NOTES}"
                                          "sign in the bar, in the key or across a tie, and the "
                                          "original does not settle it: something stands before the "
                                          "note, a sign in the bar has lost its note, or the "
                                          "bar before ends on the same sound (a lost tie)"})
            for staff in sorted(number for pid, number, k in headless
                                if pid == id(part) and k == index and number not in open_):
                out.append({"page": home.get((id(part), index)), "part": part.get("id"),
                            "staff": int(staff) if several[id(part)] and staff.isdigit() else None,
                            "measure": index, "number": measure.get("number"), "suggestions": [],
                            "kind": UNSURE, "resolved": "",
                            "detail": "the original prints a sharp, flat or natural in this bar "
                                      "with no note read after it: a note may be missing"})
    return out


def _unpitched(parts: Sequence[ET.Element], heads: Mapping[int, tuple["Page", dict]],
               home: Mapping[tuple[int, int], int], several: Mapping[int, bool]) -> list[dict]:
    """Write the signs printed before notes of a percussion staff, and ask
    once for each such staff what plays them.  The sign has to be boxed and
    look like the page's own; a cross or a roll's strokes do not."""
    out: list[dict] = []
    for part in {id(part): part for part in parts}.values():
        bars: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
        measures = part.findall("measure")
        for index, measure in enumerate(measures):
            for note in measure.findall("note"):
                if note.find("unpitched") is None or note.find("accidental") is not None or id(note) not in heads:
                    continue
                page, head = heads[id(note)]
                sure, name = max(page.boxed.get(id(head), []), default=(0.0, ""))
                if sure < SEEN or name not in SIGNS or not page.patterns:
                    continue
                like, looks = page.likeness(head)
                if looks != name or like < (CLEAR if sure >= SURE else PRINTED):
                    continue
                _write(note, SIGNS[name][0])
                staff = (note.findtext("staff") or "1").strip()
                bars[staff][index].append(SIGNS[name][0])
        for staff, found in sorted(bars.items()):
            first, signs = min(found), [word for words in found.values() for word in words]
            out.append({"page": home.get((id(part), first)), "part": part.get("id"),
                        "staff": int(staff) if several[id(part)] and staff.isdigit() else None,
                        "measure": first, "number": measures[first].get("number"), "suggestions": [],
                        "kind": UNPITCHED, "resolved": "", "bars": sorted(found),
                        "detail": f"the original prints {len(signs)} sharp(s), flat(s) or natural(s) in "
                                  f"{len(found)} bar(s) that stand under a percussion clef: they are written "
                                  "before their notes.  Notes there have no pitch in the reading, and these "
                                  "look like a pitched instrument's (bells, a xylophone): if they are, give "
                                  "the bars a treble clef"})
    return out


def settled(tree: ET.ElementTree, doubts: Sequence) -> int:
    """Answer, in place, the unexplained notes a later step explained: the
    original's drawing gave the bar its sign, or the note the tie it had lost.
    Returns how many."""
    asked = [d for d in doubts if d.kind == UNSURE and not d.resolved and NAMES_NOTES in d.detail]
    if not asked:
        return 0
    bare: set[tuple] = set()
    for part in tree.getroot().findall("part"):
        keys: dict[str, int] = {}
        for index, measure in enumerate(part.findall("measure")):
            bare |= {(part.get("id"), index, _place(note)[0]) for note, meant in _walk(measure, keys)
                     if _alter(note) != meant and not _tied_in(note)}
    answered = [d for d in asked if not any(part == d.part and index == d.measure and (not d.staff or staff == str(d.staff))
                                            for part, index, staff in bare)]
    for doubt in answered:
        doubt.resolved = EXPLAINED
    return len(answered)
