"""A repeat sign of two slashes in every bar: the two bars before go on.

The sign that repeats two bars, two slashes between two dots, stands once
across the barline between its two bars.  A part written by hand in a
notation program may have it in each bar instead.  Copisteria's detector
calls it a one-bar sign there and its writer copies the bar before, so a
pattern of two bars lost one of its halves for as long as the signs went on
(a mallet part on the owner's shelf: 14 bars, no question at any; 2027-01-01).

The slashes are counted in the ink (`count`), along their own slant, so that
a dot run into a slash on a worn print is none: on every other piece of the
owner's with such signs, drawn and scanned, one.  A run of bars marked with
one-bar signs whose signs are seen to have two is written out as the bar two
before, bar for bar, marked as two-bar signs, and asked about once: the player
knows whether the bar before was meant.

`look` leaves a note on each measure (`NOTE`) for `write_out`, which comes
after the last step that puts bars in or takes them out and removes it.
"""

from __future__ import annotations

from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import repeat_shape, repeat_signs, signs, witness

KIND = "repeat-sign-two-slashes"
NOTE = "sheeets-slashes"
# The detector's confidence from which its box is measured.
SURE = 0.5
# Two slashes make the sign this many times as wide as it is high (1.49 to 1.53;
# one slash 0.7 to 1.25): a worn print's dot and slash, 0.8 to 1.24, are not two.
WIDE = 1.35


def count(gray: np.ndarray, box: Sequence[float], space: float) -> int:
    """How many slashes stand in the box of a repeat sign; 0 where none is clear."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0 = max(x0 - 2, 0), max(y0, 0)
    ink = gray[y0:y1 + 1, x0:x1 + 3] < repeat_shape.DARK
    if min(ink.shape, default=0) < space:
        return 0
    middle = ink.shape[0] / 2
    strokes, _slope = repeat_shape._strokes(repeat_shape._off_the_lines(ink, middle, space), middle, space)
    return 1 if len(strokes) == 2 and x1 - x0 < WIDE * (y1 - y0) else len(strokes)


def look(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]]) -> int:
    """Note on each measure with a one-bar sign how many slashes it has
    (`pages` as `repeat_ink.load` gives them); returns how many have two."""
    from .repeat_ink import _staff_height

    staves, double = witness._staves(tree), 0
    for span in spans:
        reading, gray = pages.get(span.page, (None, None))
        height = _staff_height(reading) if reading else None
        if not height:
            continue
        bars = witness.tokens_by_bar(reading, len(staves), witness.printed_bars(
            staves[0][0], span.first_measure, span.measures), witness.staves_on(staves, span)) or {}
        for (row, index), tokens in bars.items():
            found = [(count(gray, t["box"], height / 4), witness._confidence(t)) for t in tokens
                     if witness._detected(t) == "mRpt" and t.get("box") and witness._confidence(t) >= SURE]
            if len(found) == 1 and found[0][0] in (1, 2) and sum(p is staves[row][0] for p, _n in staves) == 1:
                staves[row][0].findall("measure")[index].set(NOTE, "{}:{:.3f}".format(*found[0]))
                double += found[0][0] == 2
    return double


def noted(tree: ET.ElementTree) -> dict[tuple[str, int], tuple[int, float]]:
    """`look`'s notes, taken off: (part's id, measure index) -> (slashes, the
    detector's confidence)."""
    out = {}
    for part in tree.getroot().findall("part"):
        for k, measure in enumerate(part.findall("measure")):
            said = measure.attrib.pop(NOTE, None)
            if said:
                slashes, sure = said.split(":")
                out[part.get("id") or "", k] = int(slashes), float(sure)
    return out


def write_out(tree: ET.ElementTree, spans: Sequence, doubts: list,
              seen: Mapping[tuple[str, int], tuple[int, float]]) -> int:
    """Write each run of two-slash signs as the two bars before, going on, and
    ask about it; how many bars.  `seen` is what `noted` gives."""
    from .transcribe import Doubt

    written = 0
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        slashes = {k: many for (pid, k), (many, _sure) in seen.items() if pid == part.get("id")}
        if 2 not in slashes.values():
            continue
        under, longer = signs._signed(measures)
        runs: list[list[int]] = []
        for k in sorted(under):
            if runs and runs[-1][-1] == k - 1:
                runs[-1].append(k)
            else:
                runs.append([k])
        for run in runs:
            known = {slashes[k] for k in run if k in slashes}
            first = run[0]
            if known != {2} or first < 2 or not _pattern(measures, first):
                continue
            for k in run:
                repeat_signs._copy_bar(measures[k], measures[k - 2])
            under -= set(run)
            longer += [(k, k + 2, 2) for k in run[:-1:2]]
            written += len(run)
            names = [measures[k].get("number") or str(k + 1) for k in run]
            several = len(run) > 1
            doubts.append(Doubt(
                KIND, "the original prints a repeat sign with two slashes in "
                + (f"each of bars {names[0]} to {names[-1]}" if several else f"bar {names[0]}")
                + f": read as the two bars before ({measures[first - 2].get('number')} and "
                f"{measures[first - 1].get('number')}) going on, bar for bar.  A sign of two slashes "
                "usually stands once across two bars, so the bar just before may be meant instead",
                page=next((s.page for s in spans if s.first_measure <= first < s.first_measure + s.measures), None),
                part=part.get("id"), measure=first,
                number=measures[first].get("number"), bars=run if several else None))
            for doubt in doubts:
                if doubt.kind == repeat_signs.WRITTEN and doubt.part == part.get("id") \
                        and doubt.page == doubts[-1].page:
                    doubt.detail += (f"  But bars {names[0]} to {names[-1]} print a sign of two slashes and "
                                     "hold the two bars before, going on")
        signs._sign_bars(measures, under, longer)
    return written


def _pattern(measures: Sequence[ET.Element], first: int) -> bool:
    """Whether the two bars before `first` are two different bars of music
    of one metre with it."""
    one, two = (m.findall("note") for m in measures[first - 2:first])
    return all(any(n.find("rest") is None for n in bar) for bar in (one, two)) \
        and repeat_signs._shape(one) != repeat_signs._shape(two) \
        and not any(m.find("attributes/time") is not None for m in measures[first - 1:first + 1])
