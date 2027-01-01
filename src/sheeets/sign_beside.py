"""A repeat sign with notes of the bar's own printed over it: the groove goes on under them.

A drum part prints a bar of the groove, then signs that repeat it, and over
some of the signs the rhythm the band plays there (a cymbal, or small notes to
catch).  Copisteria's reader takes the notes and sets the sign aside, and its
writer copies "the bar before" for the next sign: those notes again.  From the
first such bar on the groove was gone: one drum kit part on the owner's shelf
lost it in 84 of 116 bars, asked about in 11 (2027-01-01).

Where a bar is known to print the sign, and everything it holds stands over
the staff (or under it), where the sign is not: the bar the signs repeat is
written under its notes, as voices of its own; and each sign after it is that
bar again, without the notes.  The sign is known by a PDF's drawing
(`confirm.AMONG`) or by its ink (`look`): the page's own sure signs as
patterns, held against the staff of each bar whose notes all stand off it.  Asked about once: whether the notes over the
sign are played besides the groove is for the player to say.
"""

from __future__ import annotations

import copy
from typing import Iterable, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import repeat_ink, repeat_signs, signs, witness

KIND = repeat_signs.INSIDE
_STEPS = "CDEFGAB"
# The first place over a staff of five lines and the first under it, as the
# treble and the percussion clef name them: G5 and D4.
OVER, UNDER = 7 * 5 + 4, 7 * 4 + 1

NOTE = "sheeets-beside"
# How like the page's sign the ink on the staff has to be: 0.92 and more in
# the bars that print one, as a clean picture and as a damaged one; at most
# 0.69 in 536 other bars with their notes off the staff, of 11 pieces.
ALIKE = 0.85


def look(tree: ET.ElementTree, spans: Sequence, pages: Mapping) -> int:
    """Note on each measure (`NOTE`) whose notes all stand off the staff that
    the page's repeat sign stands on it; how many.  `pages` as
    `repeat_ink.load` gives them, and the file as the reader wrote it."""
    staves, shapes, found = witness._staves(tree), repeat_ink.templates(pages), 0
    for span in spans:
        reading, gray = pages.get(span.page, (None, None))
        if not shapes.get(span.page):
            continue
        bars = witness.tokens_by_bar(reading, len(staves), witness.printed_bars(
            staves[0][0], span.first_measure, span.measures), witness.staves_on(staves, span)) or {}
        for (row, index), tokens in bars.items():
            heads = [t["box"] for t in tokens if "box" in t and witness._detected(t).startswith("note_")
                     and witness._real(t) >= witness.REAL]
            at = _between(reading, heads) if heads else None
            if at is None or not (max(y0 + y1 for _x, y0, _r, y1 in heads) < 2 * at[2]
                                  or min(y0 + y1 for _x, y0, _r, y1 in heads) > 2 * at[3]):
                continue
            match = repeat_ink.seen(reading, gray, tokens, shapes[span.page], at)
            if match and match["score"] >= ALIKE:
                staves[row][0].findall("measure")[index].set(NOTE, "yes")
                found += 1
    return found


def _between(reading: dict, heads: Sequence[Sequence[float]]) -> tuple[float, float, float, float] | None:
    """(left, right, top, bottom) of the staff between the barlines either
    side of these heads.  The reader runs a sign's bar into the bar before it
    now and then, and its bar then ends in two barlines (`repeat_ink.place`
    has no answer there)."""
    first, last = min(box[0] for box in heads), max(box[2] for box in heads)
    y = sum(box[1] + box[3] for box in heads) / (2 * len(heads))
    near = [t["box"] for t in repeat_ink._kept_barlines(reading)
            if t["box"][1] - (t["box"][3] - t["box"][1]) < y < 2 * t["box"][3] - t["box"][1]]
    closes = min((b for b in near if b[0] >= last - 2), key=lambda b: b[0], default=None)
    if closes is None:
        return None
    opens = [b[2] for b in near if b[2] <= first + 2] + [
        t["box"][2] for t in repeat_ink._tokens(reading) if "box" in t and witness._detected(t).startswith("clef")
        and t["box"][2] <= first + 2 and not (t["box"][3] < closes[1] or t["box"][1] > closes[3])]
    return (max(opens), closes[0], closes[1], closes[3]) if opens else None


def noted(tree: ET.ElementTree) -> set[tuple[str, int]]:
    """`look`'s notes, taken off: (part's id, measure index)."""
    return {(part.get("id") or "", k) for part in tree.getroot().findall("part")
            for k, measure in enumerate(part.findall("measure")) if measure.attrib.pop(NOTE, None)}


def _places(measure: ET.Element) -> list[int]:
    out = []
    for note in measure.findall("note"):
        if note.find("rest") is None:
            step = note.findtext("pitch/step") or note.findtext("unpitched/display-step")
            octave = note.findtext("pitch/octave") or note.findtext("unpitched/display-octave")
            if step and octave:
                out.append(7 * int(octave) + _STEPS.index(step))
    return out


def outside(measure: ET.Element) -> bool:
    """Every note of the bar stands over the staff, or every one under it."""
    places = _places(measure)
    return bool(places) and (min(places) >= OVER or max(places) <= UNDER)


def _under(measure: ET.Element, groove: Sequence[ET.Element]) -> None:
    """`groove`'s notes written under the bar's own, in voices of their own."""
    length = at = 0
    for child in measure:
        step = int(child.findtext("duration") or 0)
        if child.tag == "note" and child.find("chord") is None and child.find("grace") is None \
                or child.tag == "forward":
            at += step
        elif child.tag == "backup":
            at -= step
        length = max(length, at)
    voices = [int(n.findtext("voice") or 1) for n in measure.findall("note")]
    last = max(i for i, c in enumerate(measure) if c.tag in ("note", "backup", "forward")) + 1
    new = []
    if at:
        back = ET.Element("backup")
        ET.SubElement(back, "duration").text = str(at)
        new.append(back)
    for child in groove:
        twin = copy.deepcopy(child)
        voice = twin.find("voice")
        if voice is not None:
            voice.text = str(int(voice.text or 1) + max(voices, default=1))
        new.append(twin)
    for k, child in enumerate(new):
        measure.insert(last + k, child)


def write_out(tree: ET.ElementTree, spans: Sequence, known: Iterable[tuple[str, int]], doubts: list) -> int:
    """Write the bar repeated under the notes of each bar of `known` ((part's
    id, measure index) of a one-bar sign beside notes of the bar's own) that
    stand off the staff, and again in each sign's bar after it; how many bars."""
    from .transcribe import Doubt

    known, written = set(known), 0
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        under, longer = signs._signed(measures)
        beside = {k for pid, k in known if pid == part.get("id") and k < len(measures)
                  and outside(measures[k]) and measures[k].find("note/staff") is None}
        if not beside:
            continue
        source, groove, done, bare, metre = None, [], [], set(), None
        for k, measure in enumerate(measures):
            time = measure.find("attributes/time")
            said = (time.findtext("beats"), time.findtext("beat-type")) if time is not None else metre
            if said != metre:               # said again at the head of a page it is no change
                metre, source = said, None
            if k not in beside | under:
                source = k if any(n.find("rest") is None for n in measure.findall("note")) else None
                groove = [c for c in _bare(measure)] if source is not None else []
                continue
            if source is None:
                continue
            if k in beside:
                _under(measure, groove)
                done.append(k)
                written += 1
            elif done and done[-1] > source:
                repeat_signs._copy_bar(measure, measures[source])
                written += 1
                if k - 1 in beside:         # the sign would play the notes over the sign again
                    bare.add(k)
        if not done:
            continue
        signs._sign_bars(measures, under - set(done) - bare, longer)
        doubts[:] = [d for d in doubts if not (d.kind == KIND and not d.resolved and d.part == part.get("id")
                                               and d.measure in done)]
        number = lambda k: measures[k].get("number") or str(k + 1)
        names = ", ".join(map(number, done[:12])) + (f" and {len(done) - 12} more" if len(done) > 12 else "")
        doubts.append(Doubt(
            KIND, f"the original prints a sign that repeats the bar before in "
            f"{'these bars' if len(done) > 1 else 'this bar'}, with notes of the bar's own outside the staff "
            f"({names}): what the sign repeats is written under those notes, and goes on alone in the bars of "
            "the signs after.  If the notes outside the staff only show what others play, they are not for this player",
            page=next((s.page for s in spans if s.first_measure <= done[0] < s.first_measure + s.measures), None),
            part=part.get("id"), measure=done[0], number=number(done[0]),
            bars=done if len(done) > 1 else None))
    return written


def _bare(measure: ET.Element) -> list[ET.Element]:
    """A bar's notes as a copy under a sign holds them (`repeat_signs._copy_bar`)."""
    twin = ET.Element("measure")
    repeat_signs._copy_bar(twin, measure)
    return list(twin)
