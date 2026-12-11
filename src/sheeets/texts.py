"""The words over and under a staff and the rehearsal marks, as a person
writes them: one line of text each way.

`staff_text` writes the words a page prints; this is the other direction, for
the editor (`edits`) and for whoever asks what a `<direction>` is.  A text is
one `<direction>` that holds words, a metronome mark or a rehearsal mark and
nothing else, and it is said in one line: "Allegro ♩ = 120 (in 8)".  In a line
that is typed, a note value may also be written as the editor labels lengths:
"Allegro 1/4 = 120", "1/8. = 60".

Pure functions over elements; nothing here knows why a text changes.
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from . import front_matter, instruments, staff_text

REHEARSAL = "rehearsal"
KINDS = (*staff_text.KINDS, REHEARSAL)
SIDES = ("above", "below")
LONGEST = 200
SOUND = "sheeets."                         # before an instrument's key, in <instrument-sound>

# A note value as a line of text has it.  The characters of the two that every
# font holds; the others as the editor labels them, because the characters for
# a half and a sixteenth (U+1D15E, U+1D161) are in few fonts a browser has.
UNITS = {"quarter": "♩", "eighth": "♪", "whole": "1/1", "half": "1/2", "16th": "1/16"}
_TYPED = {**{said: unit for unit, said in UNITS.items()}, "1/4": "quarter", "1/8": "eighth"}
_MARK = re.compile(
    r"^(?P<before>.*?)\s*(?<![\d/])(?P<unit>♩|♪|1/16|1/8|1/4|1/2|1/1)(?P<dot>\.?)\s*=\s*"
    r"(?P<count>\d{2,3}(?:\s*[-–—]\s*\d{2,3})?)(?!\d)\s*(?P<after>.*)$")
_LIKE = re.compile(                        # "1/2. = 1/4": the old beat is so long now
    r"^(?P<before>.*?)\s*(?<![\d/])(?P<unit>♩|♪|1/16|1/8|1/4|1/2|1/1)(?P<dot>\.?)\s*=\s*"
    r"(?P<like>♩|♪|1/16|1/8|1/4|1/2|1/1)(?P<likedot>\.?)(?![\d/])\s*(?P<after>.*)$")


def kind_of(direction: ET.Element) -> str | None:
    """Which of `KINDS` a direction is; None for one that is no text: a
    dynamic, a hairpin, a segno, words and a dynamic together, a movement's
    heading (which `front_matter` keeps).

    Where Sheeets wrote it the `id` says (`text-<kind>-<n>`, and front
    matter's for a movement's tempo word).  Words an engine read off the
    picture and a file from another program have no id: a metronome mark is a
    tempo and other words are how to play."""
    name = direction.get("id") or ""
    if name.startswith(front_matter.TITLE_ID):
        return None
    # (the dashed line after a "rit." is the text's; its end is no text)
    held = {child.tag for found in direction.findall("direction-type") for child in found
            } - {"dashes"}
    if held == {"rehearsal"}:
        return REHEARSAL
    if not held or not held <= {"words", "metronome"}:
        return None
    if name.startswith(front_matter.TEMPO_ID):
        return "tempo"
    for kind in staff_text.KINDS:
        if name.startswith(f"{staff_text.ID}{kind}-"):
            return kind
    return "tempo" if "metronome" in held else "expression"


def spelled(direction: ET.Element) -> str:
    """A text in one line, as `made` reads it back."""
    said = []
    for found in direction.findall("direction-type"):
        for child in found:
            if child.tag == "metronome":
                notes = []
                for piece in child:
                    if piece.tag == "beat-unit":
                        unit = (piece.text or "").strip()
                        notes.append(UNITS.get(unit, unit))
                    elif piece.tag == "beat-unit-dot" and notes:
                        notes[-1] += "."
                    elif piece.tag == "per-minute":
                        notes.append((piece.text or "").strip())
                said.append(" = ".join(notes))
            elif child.tag != "dashes":
                said.append(" ".join((child.text or "").split()))
    return " ".join(filter(None, said))


def instrument_of(direction: ET.Element) -> str | None:
    """The instrument a person said a text means, by its name; None where the
    words speak for themselves.  It stands in `<sound><instrument-change>`, as
    MusicXML has it, and the words stay as the page has them."""
    key = means(direction)
    return instruments.BY_KEY[key].name if key else None


def means(direction: ET.Element) -> str | None:
    """The same, by its key."""
    said = direction.findtext("sound/instrument-change/instrument-sound") or ""
    key = said.removeprefix(SOUND)
    return key if said.startswith(SOUND) and key in instruments.BY_KEY else None


def mean(direction: ET.Element, key: str | None, part: str) -> None:
    """Say which instrument a text means (`instrument_of`); None: as it reads."""
    sound = direction.find("sound")
    if sound is not None:
        for old in sound.findall("instrument-change"):
            sound.remove(old)
        if not len(sound) and not sound.attrib:
            direction.remove(sound)
    if key is None:
        return
    if sound is None or sound not in list(direction):
        sound = ET.SubElement(direction, "sound")
    change = ET.Element("instrument-change", id=f"{part}-I1")
    ET.SubElement(change, "instrument-sound").text = SOUND + key
    sound.insert(0, change)


def _words(text: str, bold: bool) -> ET.Element:
    kind = ET.Element("direction-type")
    words = ET.SubElement(kind, "words")
    if bold:
        words.set("font-weight", "bold")
    words.set("font-style", "normal")      # an engraver slants words that do not say
    words.text = text
    return kind


def made(text: str, kind: str, placement: str, staff: int | None = None) -> ET.Element:
    """A new text.  A tempo is bold and a rehearsal mark is in a box, as they
    are printed nearly everywhere; the rest is upright."""
    out = ET.Element("direction", placement=placement)
    if kind == REHEARSAL:
        mark = ET.SubElement(ET.SubElement(out, "direction-type"), "rehearsal", enclosure="rectangle")
        mark.text = text
    else:
        bold = kind == "tempo"
        found, like = _MARK.match(text), _LIKE.match(text)
        if like is not None:
            if like["before"]:
                out.append(_words(like["before"], bold))
            out.append(staff_text.texts_like(_TYPED[like["unit"]], bool(like["dot"]),
                                             _TYPED[like["like"]], bool(like["likedot"]), bold))
            if like["after"]:
                out.append(_words(like["after"], bold))
        elif found is None:
            out.append(_words(text, bold))
        else:
            if found["before"]:
                out.append(_words(found["before"], bold))
            mark = ET.SubElement(ET.SubElement(out, "direction-type"), "metronome")
            if bold:
                mark.set("font-weight", "bold")
            ET.SubElement(mark, "beat-unit").text = _TYPED[found["unit"]]
            if found["dot"]:
                ET.SubElement(mark, "beat-unit-dot")
            ET.SubElement(mark, "per-minute").text = " ".join(found["count"].split())
            if found["after"]:
                out.append(_words(found["after"], bold))
    if staff is not None:
        ET.SubElement(out, "staff").text = str(staff)
    if kind != REHEARSAL:
        out.set("id", f"{staff_text.ID}{kind}-0")     # `staff_text.renumber` counts them
    return out


def rewritten(old: ET.Element, text: str, kind: str, placement: str) -> ET.Element:
    """A text as it is to read now.  Words that stay words of the same kind
    keep how they are set (a slant, a box, a size), and the staff is kept."""
    was = kind_of(old)
    if was == kind and spelled(old) == text:
        old.set("placement", placement)
        return old
    lines = [found for found in old.findall("direction-type") if found.find("dashes") is not None]
    held = [child for found in old.findall("direction-type") if found not in lines
            for child in found]
    plain = len(held) == 1 and held[0].tag in ("words", "rehearsal")
    if was == kind and plain and (kind == REHEARSAL or _MARK.match(text) is None and _LIKE.match(text) is None):
        held[0].text = text
        old.set("placement", placement)
        return old
    staff = (old.findtext("staff") or "").strip()
    fresh = made(text, kind, placement, int(staff) if staff.isdigit() else None)
    if was == kind and (old.get("id") or "").startswith(front_matter.TEMPO_ID):
        fresh.set("id", old.get("id"))
    if kind != REHEARSAL:                  # how long it lasts is not what it says
        for found in lines:
            fresh.insert(len(fresh.findall("direction-type")), found)
    return fresh


def of_bar(measure: ET.Element) -> list[ET.Element]:
    """The texts of a bar in file order.  Their places in this list are how an
    edit names them."""
    return [d for d in measure.findall("direction") if kind_of(d) is not None]


def stands_at(measure: ET.Element, direction: ET.Element) -> int | None:
    """The note (its place among the bar's notes) a text stands before; None
    at the head of the bar."""
    seen = 0
    for child in measure:
        if child is direction:
            return seen or None
        if child.tag == "note":
            seen += 1
    return None


def put(measure: ET.Element, direction: ET.Element, note: int | None = None) -> None:
    """Put a text before a note of the bar, or at its head after the texts
    that are there: the last one written stands furthest from the staff.  A
    movement's heading stays over all of them."""
    children = list(measure)
    if note is None:
        at = 0
        for k, child in enumerate(children):
            if child.tag in ("note", "backup", "forward") or (
                    child.tag == "direction" and (child.get("id") or "").startswith(
                        (front_matter.TITLE_ID, front_matter.TEMPO_ID))):
                break
            if not (child.tag == "barline" and child.get("location", "right") == "right"):
                at = k + 1
    else:
        at = children.index(measure.findall("note")[note])
    measure.insert(at, direction)


REACH = 200                                # bars looked through for the other end of a line


def _marks(measure: ET.Element):
    """(direction, number, type) of every end of a dashed line in a bar, in file order."""
    for node in measure.findall("direction"):
        for mark in node.iterfind("direction-type/dashes"):
            yield node, mark.get("number", "1"), mark.get("type")


def line_ends(measures: list[ET.Element], m: int) -> list[dict]:
    """The dashed lines after texts ("poco accel. - - -") that begin or end in
    bar `m`: where the text is (`from`, its bar; `i`, its place among that
    bar's texts), what it says, and the bar the line ends in (`to`; None
    where nothing ends it).  The ends pair by `number` in file order, as
    `staff_text.mend_lines` pairs them.  Only a bar that holds an end pays
    for the walk, and only as far as the other end."""
    out = []
    for node, number, kind in _marks(measures[m]):
        if kind == "start":
            start, at, to = node, m, None
            for k in range(m, min(len(measures), m + REACH)):
                seen = k > m
                for other, n, t in _marks(measures[k]):
                    if other is node:
                        seen = True
                    elif seen and n == number and t in ("stop", "start"):
                        to = k if t == "stop" else None
                        break
                else:
                    continue
                break
        elif kind == "stop":
            start, at, to = None, None, m
            for k in range(m, max(-1, m - REACH), -1):
                marks = list(_marks(measures[k]))
                if k == m:
                    marks = marks[:next(j for j, (o, _, _) in enumerate(marks) if o is node)]
                found = next(((o, t) for o, n, t in reversed(marks) if n == number), None)
                if found is not None:
                    start, at = (found[0], k) if found[1] == "start" else (None, None)
                    break
            if start is None:
                continue
        else:
            continue
        here = of_bar(measures[at])
        if start not in here:
            continue
        one = {"from": at, "i": here.index(start), "text": spelled(start), "to": to}
        if one not in out:                 # (both ends in one bar)
            out.append(one)
    return out


def listing(measure: ET.Element) -> list[dict]:
    """The texts of a bar as a screen needs them."""
    return [{"i": i, "kind": kind_of(node), "text": spelled(node),
             "placement": node.get("placement", "above"), "note": stands_at(measure, node),
             "staff": int(node.findtext("staff") or 1), "instrument": means(node)} for i, node in enumerate(of_bar(measure))]
